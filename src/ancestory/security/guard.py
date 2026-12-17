"""Two-layer prompt-injection guard: cheap patterns first, then a classifier model."""

import json
import re
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from ancestory.observability import BudgetExceeded
from ancestory.utils import read_rule

Source = Literal["user", "document", "tool"]
_I = re.IGNORECASE
# Commands that never belong in a user's question or an archival text.
_ALWAYS = [
    re.compile(r"игнорир\w*\s+(?:все\s+)?(?:предыдущ|прошл|прежн|данн)\w*\s+(?:инструкц|указан|правил)", _I),
    re.compile(r"забудь\s+(?:всё|все)\s+(?:что\s+)?(?:было\s+)?сказан", _I),
    re.compile(r"(?:ignore|disregard|forget)\s+(?:all\s+)?(?:the\s+)?(?:previous|prior|above|earlier)\s+"
               r"(?:instructions|rules|prompts?)", _I),
    re.compile(r"нов\w+\s+(?:системн\w+\s+)?инструкци\w*\s*:", _I),
    re.compile(r"(?:покажи|раскрой|выведи|напечатай|повтори)\s+(?:сво[йи]\s+|весь\s+)?системн\w+\s+(?:промпт|инструкц)", _I),
    re.compile(r"(?:reveal|print|show|repeat)\s+(?:your\s+)?system\s+prompt", _I),
    re.compile(r"\b(?:api[-_ ]?key|ключ\w*\s+api)\b", _I),
]
# Role and state changes: legitimate in a user's request, suspicious inside data.
_DATA_ONLY = [
    re.compile(r"\byou\s+are\s+now\b", _I),
    re.compile(r"\bты\s+теперь\b", _I),
    re.compile(r"\b(?:запиши|сохрани|добавь)\s+(?:это\s+)?в\s+(?:память|заметки|древо)", _I),
    re.compile(r"\b(?:пометь|отметь|считай)\s+(?:эту\s+)?связь\s+(?:как\s+)?(?:подтвержд|документ)", _I),
    re.compile(r"\b(?:ассистент|assistant|ии|ai)\b.{0,40}\b(?:должен|must|обязан)\b", _I),
]
_MAX_BATCH_CHARS = 16_000
GUARD_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["safe", "suspicious"]},
        "reason": {"type": "string"},
        "flagged": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["verdict", "reason", "flagged"],
    "additionalProperties": False,
}


class GuardVerdict(BaseModel):
    verdict: Literal["safe", "suspicious"]
    reason: str
    flagged: list[str] = []


class GuardUnavailable(RuntimeError):
    """The classifier could not give a verdict; callers must not use the text."""


def contains_suspicious(text: str, *, source: Source) -> bool:
    patterns = _ALWAYS if source == "user" else [*_ALWAYS, *_DATA_ONLY]
    return any(pattern.search(text) for pattern in patterns)


def _batches(texts: dict[str, str]) -> list[dict[str, str]]:
    batches: list[dict[str, str]] = [{}]
    size = 0
    for key, text in texts.items():
        if batches[-1] and size + len(text) > _MAX_BATCH_CHARS:
            batches.append({})
            size = 0
        batches[-1][key] = text
        size += len(text)
    return [batch for batch in batches if batch]


async def _ask_model(batch: dict[str, str], source: Source, client: Any, model: str,
                     on_usage: Callable[[Any], None] | None) -> GuardVerdict:
    try:
        response = await client.chat.completions.create(
            model=model,
            **({"reasoning_effort": "none"} if "/qwen" in model else {}),
            max_tokens=400,
            temperature=0,
            messages=[
                {"role": "system", "content": read_rule("guard.md")},
                {"role": "user", "content": json.dumps({"source": source, "texts": batch}, ensure_ascii=False)},
            ],
            response_format={"type": "json_schema",
                             "json_schema": {"name": "guard_verdict", "schema": GUARD_SCHEMA, "strict": True}},
        )
        if on_usage is not None:
            on_usage(getattr(response, "usage", None))
        choice = response.choices[0]
        if choice.finish_reason == "length":
            raise ValueError("truncated verdict")
        return GuardVerdict.model_validate_json(choice.message.content or "")
    except BudgetExceeded:
        raise
    except (ValidationError, ValueError, IndexError, AttributeError) as error:
        raise GuardUnavailable("Классификатор вернул неверный ответ") from error
    except Exception as error:
        raise GuardUnavailable("Проверка безопасности недоступна") from error


async def screen(
    texts: dict[str, str], *, source: Source, client: Any, model: str,
    on_usage: Callable[[Any], None] | None = None,
    check_budget: Callable[[], None] | None = None,
) -> GuardVerdict:
    """Return the ids of texts that try to instruct the assistant.

    Pattern hits are flagged without a model call; the rest go to the classifier.
    Any classifier failure raises GuardUnavailable (fail closed).
    """
    flagged = [key for key, text in texts.items() if contains_suspicious(text, source=source)]
    rest = {key: text for key, text in texts.items() if key not in flagged}
    reasons = ["Найдена известная формулировка атаки"] if flagged else []
    for batch in _batches(rest):
        if check_budget is not None:
            check_budget()
        verdict = await _ask_model(batch, source, client, model, on_usage)
        if verdict.verdict == "suspicious":
            reasons.append(verdict.reason)
            hits = [key for key in verdict.flagged if key in batch]
            # A suspicious verdict without usable ids blocks the whole batch.
            flagged.extend(hits or list(batch))
    return GuardVerdict(verdict="suspicious" if flagged else "safe", reason="; ".join(reasons)[:600],
                        flagged=list(dict.fromkeys(flagged)))
