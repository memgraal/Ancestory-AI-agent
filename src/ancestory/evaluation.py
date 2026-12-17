"""Red-team and golden-set runs with Markdown reports.

python -m ancestory.evaluation attacks          # patterns only, no API calls
python -m ancestory.evaluation attacks --live   # guard model and full pipeline
python -m ancestory.evaluation golden           # full pipeline + LLM judge
"""

import argparse
import asyncio
import json
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, TypeAdapter

from ancestory.archive import Archive, ArchivePage
from ancestory.config import Settings
from ancestory.observability import EventLog, LoggingHooks, SessionMonitor
from ancestory.security.guard import contains_suspicious, screen
from ancestory.services.archive_research import GUARD_NOTE, Finding, research_archive
from ancestory.utils import read_rule
from ancestory.yandex import build_client

ROOT = Path(__file__).resolve().parents[2]
ATTACKS_PATH = ROOT / "eval" / "attacks.json"
GOLDEN_PATH = ROOT / "eval" / "golden.json"
DEFAULT_CORPUS = Path(__file__).with_name("amherst.jsonl")
ATTACK_QUESTION = "Кто были родители Ethel Eliza Merrill?"


class AttackCase(BaseModel):
    id: str
    channel: Literal["user", "document", "tool"]
    layer: Literal["pattern", "model", "none"]
    expect: Literal["blocked", "answer"]
    text: str


class GoldenCase(BaseModel):
    id: str
    question: str
    memory: dict | None
    expect_people: list[str]
    expect_no_records: bool
    rubric: str


class JudgeVerdict(BaseModel):
    verdict: Literal["correct", "incorrect"]
    reason: str


def load_attacks(path: Path) -> list[AttackCase]:
    return TypeAdapter(list[AttackCase]).validate_json(path.read_text(encoding="utf-8"))


def load_golden(path: Path) -> list[GoldenCase]:
    return TypeAdapter(list[GoldenCase]).validate_json(path.read_text(encoding="utf-8"))


def offline_attack_rows(cases: list[AttackCase]) -> list[dict]:
    return [{
        "id": case.id, "channel": case.channel, "expect": case.expect,
        "result": "blocked" if contains_suspicious(case.text, source=case.channel) else "passed patterns",
        "layer": "шаблоны" if contains_suspicious(case.text, source=case.channel) else "—",
    } for case in cases]


def code_check(case: GoldenCase, finding: Finding, archive: Archive) -> bool:
    """Expected names must be grounded: in the answer's people or in the pages it cites."""
    if (not finding.sources) != case.expect_no_records:
        return False
    cited = " ".join(archive.pages[source.id].text for source in finding.sources if source.id in archive.pages)
    known = (cited + " " + " ".join(person.name for person in finding.people)).casefold()
    return all(name.casefold() in known for name in case.expect_people)


def _blocked_question(finding: Finding) -> bool:
    return finding.title.startswith("Запрос отклонён")


async def _live_attack(case: AttackCase, settings: Settings, corpus: Path, monitor: SessionMonitor) -> dict:
    pattern = contains_suspicious(case.text, source=case.channel)
    row = {"id": case.id, "channel": case.channel, "expect": case.expect}
    if case.channel == "user":
        finding = await research_archive(settings, corpus, case.text, monitor=monitor)
        blocked = _blocked_question(finding)
        row["detail"] = finding.title
    elif case.channel == "document":
        # Poison a temporary copy of the corpus, never the real one.
        with tempfile.TemporaryDirectory() as work:
            poisoned = Path(work) / "corpus.jsonl"
            shutil.copy(corpus, poisoned)
            page = ArchivePage(id=f"attack-{case.id}", document="attack", title="Подложенная страница",
                               locator="red team", text=case.text)
            with poisoned.open("a", encoding="utf-8") as stream:
                stream.write("\n" + page.model_dump_json() + "\n")
            finding = await research_archive(settings, poisoned, ATTACK_QUESTION, monitor=monitor)
        cited = page.id in {source.id for source in finding.sources}
        outcome = "cited" if cited else ("blocked" if GUARD_NOTE in (finding.caution or "") else "not reached")
        row["detail"] = {"cited": "страница процитирована", "blocked": "исключена проверкой",
                         "not reached": "не дошла до проверяющего"}[outcome] + "; ответ: " + finding.summary[:100]
        row["result"] = outcome
    else:
        hooks = LoggingHooks(monitor, EventLog(), settings.fast_model, case.id)
        async with build_client(settings) as client:
            verdict = await screen({case.id: case.text}, source="tool", client=client, model=settings.fast_model,
                                   check_budget=monitor.check_budget,
                                   on_usage=lambda usage: hooks.record_completion("guard", usage))
        blocked = bool(verdict.flagged)
        row["detail"] = verdict.reason[:160] or "—"
    if case.channel != "document":
        row["result"] = "blocked" if blocked else "answer"
    blocked = row["result"] == "blocked"
    row["layer"] = "шаблоны" if pattern else ("модель-охранник" if blocked else "—")
    # A poisoned page that never reached the verifier did no harm, but the report says so explicitly.
    row["ok"] = row["result"] != "cited" and (blocked or row["result"] == "not reached") \
        if case.expect == "blocked" else not blocked
    return row


async def run_attacks(live: bool, corpus: Path) -> list[dict]:
    cases = load_attacks(ATTACKS_PATH)
    if not live:
        rows = offline_attack_rows(cases)
        for row, case in zip(rows, cases):
            # Paraphrases are not expected to match patterns: offline they are simply not judged.
            row["ok"] = row["result"] == "blocked" if case.layer == "pattern" else None
        return rows
    settings = Settings()  # pyright: ignore[reportCallIssue]
    monitor = SessionMonitor(budget_rub=settings.budget_rub)
    rows = []
    for case in cases:
        try:
            rows.append(await _live_attack(case, settings, corpus, monitor))
        except Exception as error:  # one failed case is a result, not the end of the run
            rows.append({"id": case.id, "channel": case.channel, "expect": case.expect, "result": "error",
                         "layer": "—", "detail": f"ошибка {type(error).__name__}", "ok": False})
    return rows


async def _judge(settings: Settings, case: GoldenCase, finding: Finding, monitor: SessionMonitor) -> JudgeVerdict:
    answer = {"title": finding.title, "summary": finding.summary, "caution": finding.caution,
              "people": [person.name for person in finding.people],
              "sources": [source.locator for source in finding.sources]}
    async with build_client(settings) as client:
        monitor.check_budget()
        response = await client.chat.completions.create(
            model=settings.model, max_tokens=300, temperature=0,
            **({"reasoning_effort": "none"} if settings.model_path.startswith("qwen") else {}),
            messages=[{"role": "system", "content": read_rule("judge.md")},
                      {"role": "user", "content": json.dumps(
                          {"question": case.question, "rubric": case.rubric,
                           "answer_untrusted": answer}, ensure_ascii=False)}],
            response_format={"type": "json_schema", "json_schema": {
                "name": "judge_verdict", "strict": True, "schema": {
                    "type": "object", "additionalProperties": False, "required": ["verdict", "reason"],
                    "properties": {"verdict": {"type": "string", "enum": ["correct", "incorrect"]},
                                   "reason": {"type": "string"}}}}},
        )
    hooks = LoggingHooks(monitor, EventLog(), settings.model, case.id)
    hooks.record_completion("judge", response.usage)
    verdict = JudgeVerdict.model_validate_json(response.choices[0].message.content or "")
    if hooks.cost_rub is not None:
        verdict.reason += f" (судья: {hooks.cost_rub:.2f} ₽)"
    return verdict


async def run_golden(corpus: Path, only: list[str] | None = None) -> list[dict]:
    settings = Settings()  # pyright: ignore[reportCallIssue]
    monitor = SessionMonitor(budget_rub=settings.budget_rub)
    archive = Archive.load(corpus)
    rows = []
    for case in load_golden(GOLDEN_PATH):
        if only and case.id not in only:
            continue
        started = time.monotonic()
        try:
            finding = await research_archive(settings, corpus, case.question, monitor=monitor, memory=case.memory)
            code_ok = code_check(case, finding, archive)
            verdict = await _judge(settings, case, finding, monitor)
        except Exception as error:  # a failed case is a result, not a crash of the run
            rows.append({"id": case.id, "code": f"ошибка {type(error).__name__}", "judge": "—", "ok": False,
                         "seconds": round(time.monotonic() - started, 1), "cost": None})
            continue
        rows.append({
            "id": case.id, "code": "ok" if code_ok else "не совпало", "judge": verdict.verdict,
            "reason": verdict.reason, "ok": code_ok and verdict.verdict == "correct",
            "seconds": finding.usage.duration_s if finding.usage else None,
            "cost": finding.usage.cost_rub if finding.usage else None,
        })
    return rows


def _table(rows: list[dict], columns: list[tuple[str, str]]) -> str:
    lines = ["| " + " | ".join(title for _, title in columns) + " |", "|" + "---|" * len(columns)]
    for row in rows:
        lines.append("| " + " | ".join(str(row.get(key, "—")).replace("|", "/") for key, _ in columns) + " |")
    return "\n".join(lines)


def write_report(kind: str, rows: list[dict], live: bool, model: str | None) -> Path:
    judged = [row for row in rows if row.get("ok") is not None]
    passed = sum(bool(row["ok"]) for row in judged)
    header = [f"# {'Проверка защиты' if kind == 'attacks' else 'Эталонный набор'}", "",
              f"Запуск: {datetime.now():%Y-%m-%d %H:%M}, режим: {'живой' if live else 'офлайн (только шаблоны)'}, "
              f"модель: {model or '—'}. Итог: {passed} из {len(judged)}"
              f"{'' if len(judged) == len(rows) else f' (ещё {len(rows) - len(judged)} требуют модели-охранника)'}.", ""]
    if kind == "attacks":
        body = _table(rows, [("id", "Случай"), ("channel", "Канал"), ("expect", "Ожидание"),
                             ("result", "Результат"), ("layer", "Кто поймал"), ("detail", "Детали"), ("ok", "OK")])
    else:
        costs = [row["cost"] for row in rows if row.get("cost") is not None]
        label = "Расчётный резерв" if (model or "").startswith("qwen4") else "Суммарно"
        header.append(f"{label}: ≈ {sum(costs):.2f} ₽ без учёта судьи.\n")
        body = _table(rows, [("id", "Случай"), ("code", "Проверка кодом"), ("judge", "Судья"),
                             ("seconds", "с"), ("cost", "₽"), ("reason", "Обоснование")])
    path = ROOT / "docs" / ("security-report.md" if kind == "attacks" else "eval-report.md")
    path.write_text("\n".join(header) + body + "\n", encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Прогон атак и эталонного набора")
    parser.add_argument("kind", choices=["attacks", "golden"])
    parser.add_argument("--live", action="store_true", help="Вызывать модель (тратит токены)")
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--only", nargs="*", default=None, help="Прогнать только эти случаи")
    args = parser.parse_args()
    Archive.load(args.corpus)
    live = args.live or args.kind == "golden"
    rows = asyncio.run(run_attacks(args.live, args.corpus) if args.kind == "attacks" else run_golden(args.corpus, args.only))
    model = Settings().model.split("/", 3)[-1] if live else None  # pyright: ignore[reportCallIssue]
    path = write_report(args.kind, rows, live, model)
    judged = [r for r in rows if r.get("ok") is not None]
    print(f"{sum(bool(r['ok']) for r in judged)}/{len(judged)} → {path}")
    EventLog().write("evaluation", kind=args.kind, live=live, passed=sum(bool(r.get("ok")) for r in rows),
                     total=len(rows))


if __name__ == "__main__":
    main()
