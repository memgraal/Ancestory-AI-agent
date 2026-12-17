"""Loopback HTTP API for the Ancestory workspace."""

import argparse
import asyncio
import json
import logging
import os
import tempfile
from time import monotonic
from uuid import uuid4
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from openai import AuthenticationError, PermissionDeniedError
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.applications import Starlette
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.staticfiles import StaticFiles

from ancestory.chat_history import HistoryTurn
from ancestory.config import Settings
from ancestory.family_dialogue import ATTACK
from ancestory.internet_archive import EXAMPLE_QUERY
from ancestory.memorial import record_id
from ancestory.mcp.archive import configured_search
from ancestory.services.dialogue_agents import chat
from ancestory.services.family_search import FamilySearch, SOURCES, VERIFY, search_without_model
from ancestory.actions import ActionStore, AlreadyDecided, decide, propose_for
from ancestory.memory import MemoryCorrupted, MemoryStore, memory_discrepancies
from ancestory.observability import BudgetExceeded, EventLog, LoggingHooks, SessionMonitor
from ancestory.constants import VISION_MAX_INPUT_BYTES
from ancestory.security.guard import GuardUnavailable, contains_suspicious, screen
from ancestory.services.vision import read_scan
from ancestory.yandex import build_client
from ancestory.services.archive_demo import FIRST_QUESTION, SAME, SECOND_QUESTION, research_demo
from ancestory.services.archive_research import ArchiveToolFailure, Usage, archive_transport, blocked_question, research_archive

logger = logging.getLogger(__name__)
_LOCAL_HOSTS = ["localhost", "127.0.0.1"]
_MAX_REQUEST_BYTES = 5 * 1024 * 1024


class FactRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    text: str = Field(min_length=1, max_length=1500)


def _foreign_origin(request: Request) -> JSONResponse | None:
    origin = request.headers.get("origin")
    if not origin:
        return None
    try:
        parsed = urlsplit(origin)
        if parsed.scheme in {"http", "https"} and parsed.hostname in _LOCAL_HOSTS:
            return None
        return JSONResponse({"error": "Запрос получен не с локальной страницы."}, status_code=403)
    except ValueError:
        return JSONResponse({"error": "Некорректный адрес запроса."}, status_code=403)


async def _fact_text(request: Request) -> str | JSONResponse:
    try:
        return FactRequest.model_validate_json(await request.body()).text
    except ValidationError:
        return JSONResponse({"error": "Введите текст длиной до 1500 символов."}, status_code=422)


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approve: bool = Field(strict=True)


class ResearchRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=1500)
    history: list[HistoryTurn] = Field(default_factory=list)
    tree: str = Field(default="", max_length=1500)


_MEMORY_CORRUPTED = ("Файл памяти повреждён: исправьте или удалите data/runtime/memory.json "
                     "(и data/runtime/actions.json). Автоматически он не перезаписывается.")


def create_app(
    archive_path: Path | None = None, settings: Settings | None = None, *, internet_archive: bool = False,
    memorial_records: tuple[str, ...] = (),
    public_search: bool = True,
    frontend: Path | None = None,
    memory: MemoryStore | None = None, actions: ActionStore | None = None,
) -> Starlette:
    if len(memorial_records) > 8:
        raise ValueError("Можно выбрать до восьми карточек")
    memorial_records = tuple(dict.fromkeys(record_id(value) for value in memorial_records))
    if public_search and archive_path is None:
        archive_path = Path(__file__).with_name("amherst.jsonl")
    if archive_path is not None:
        archive_path = archive_path.resolve()
    selected = archive_path is not None or internet_archive or bool(memorial_records)
    archive_mode = selected or public_search
    sources = configured_search(archive_path, internet_archive, memorial_records).sources if selected else []
    monitor = SessionMonitor(budget_rub=float(os.environ.get("ANCESTORY_BUDGET_RUB",
                                                             settings.budget_rub if settings else 50)))
    family = FamilySearch(sources, settings, monitor=monitor) if public_search else None
    active = asyncio.Semaphore(2)
    evidence = {}

    @asynccontextmanager
    async def lifespan(app: Starlette):
        if settings is None or not (public_search or internet_archive or memorial_records):
            yield
            return
        async with archive_transport(
            archive_path, internet_archive=internet_archive, memorial_records=memorial_records, public_search=public_search,
        ) as shared:
            app.state.archive_transport = shared
            yield

    async def status(_request: Request) -> JSONResponse:
        if archive_mode:
            suggestions = [EXAMPLE_QUERY] if internet_archive else []
            if public_search:
                suggestions.extend(["Мой дед Александр Гончаренко из Украины", "Ищу предков из Молдовы, фамилия Лунгу", SOURCES])
                if archive_path and archive_path.name == "amherst.jsonl":
                    suggestions.insert(2, "Кто родители Ethel Eliza Merrill в записи о браке?")
            return JSONResponse({
                "mode": "archive", "seed": None, "suggestions": suggestions,
                "public_search": public_search, "ai": settings is not None,
            })
        return JSONResponse({
            "mode": "demo",
            "seed": {"id": "demo-first", "question": FIRST_QUESTION, "finding": SAME.model_dump(mode="json")},
            "suggestions": [FIRST_QUESTION, SECOND_QUESTION],
        })

    async def investigate(payload: ResearchRequest, request: Request):
        if ATTACK.search(payload.question) or contains_suspicious(payload.question, source="user"):
            return blocked_question()
        context = memory.context_for_agents() if settings else None
        if family and settings and payload.question != VERIFY:
            shared = getattr(request.app.state, "archive_transport", None)
            if shared:
                return await chat(settings, payload.question, payload.history, shared, evidence, payload.tree,
                                  monitor=monitor, memory=context)
            async with archive_transport(archive_path, public_search=True, internet_archive=internet_archive,
                                         memorial_records=memorial_records) as transport:
                return await chat(settings, payload.question, payload.history, transport, evidence, payload.tree,
                                  monitor=monitor, memory=context)
        if family:
            result = await family.answer(payload.question, payload.history)
            if result is not None:
                return result
        if settings is None or not selected:
            return await search_without_model(payload.question, sources)
        return await research_archive(
            settings, archive_path, payload.question, internet_archive=internet_archive,
            shared=getattr(request.app.state, "archive_transport", None),
            memorial_records=memorial_records, history=payload.history, monitor=monitor, memory=context,
        )

    memory = memory or MemoryStore()
    # Unapproved suggestions may contain a private family clue. Only approvals go to disk.
    actions = actions or ActionStore(path=None)
    # Fail at startup, not on the first click: a damaged file is never silently replaced.
    memory.snapshot()
    actions.validate()

    async def read_memory(_request: Request) -> JSONResponse:
        try:
            return JSONResponse(memory.snapshot())
        except MemoryCorrupted:
            return JSONResponse({"error": "Файл памяти повреждён. Исправьте или удалите data/runtime/memory.json."},
                                status_code=500)

    async def tree(_request: Request) -> JSONResponse:
        try:
            return JSONResponse(memory.tree())
        except MemoryCorrupted:
            return JSONResponse({"error": "Файл памяти повреждён."}, status_code=500)

    async def add_fact(request: Request) -> Response:
        if (denied := _foreign_origin(request)) is not None:
            return denied
        text = await _fact_text(request)
        if isinstance(text, JSONResponse):
            return text
        return JSONResponse(json.loads(memory.add_fact(text).model_dump_json()), status_code=201)

    async def change_fact(request: Request) -> Response:
        if (denied := _foreign_origin(request)) is not None:
            return denied
        fact_id = request.path_params["id"]
        try:
            if request.method == "DELETE":
                memory.delete_fact(fact_id)
                return Response(status_code=204)
            text = await _fact_text(request)
            if isinstance(text, JSONResponse):
                return text
            return JSONResponse(json.loads(memory.update_fact(fact_id, text).model_dump_json()))
        except KeyError:
            return JSONResponse({"error": "Запись не найдена."}, status_code=404)

    async def delete_link(request: Request) -> Response:
        if (denied := _foreign_origin(request)) is not None:
            return denied
        try:
            memory.delete_link(request.path_params["id"])
        except KeyError:
            return JSONResponse({"error": "Связь не найдена."}, status_code=404)
        return Response(status_code=204)

    async def decide_action(request: Request) -> JSONResponse:
        if (denied := _foreign_origin(request)) is not None:
            return denied
        try:
            approve = DecisionRequest.model_validate_json(await request.body()).approve
            proposal = decide(actions, memory, request.path_params["id"], approve)
        except ValidationError:
            return JSONResponse({"error": "Ожидается решение approve: true или false."}, status_code=422)
        except KeyError:
            return JSONResponse({"error": "Предложение устарело. Повторите поиск или добавьте сведения в память вручную."}, status_code=404)
        except AlreadyDecided:
            return JSONResponse({"error": "Решение по этому предложению уже принято."}, status_code=409)
        except MemoryCorrupted:
            return JSONResponse({"error": "Файл памяти повреждён, запись не выполнена."}, status_code=500)
        logger.info("action=%s kind=%s status=%s", proposal.id[:8], proposal.kind, proposal.status)
        return JSONResponse(json.loads(proposal.model_dump_json()))

    async def scan(request: Request) -> JSONResponse:
        """Transcribe one uploaded scan with the VLM; the text is screened like any tool output."""
        if (denied := _foreign_origin(request)) is not None:
            return denied
        if settings is None:
            return JSONResponse({"error": "Для чтения сканов нужна настройка Yandex AI Studio."}, status_code=503)
        if int(request.headers.get("content-length") or 0) > VISION_MAX_INPUT_BYTES + 64_000:
            return JSONResponse({"error": "Файл больше 50 МБ."}, status_code=413)
        async with request.form(max_files=1, max_fields=1, max_part_size=VISION_MAX_INPUT_BYTES) as form:
            upload = form.get("file")
            if upload is None or isinstance(upload, str):
                return JSONResponse({"error": "Приложите файл скана."}, status_code=422)
            suffix = Path(upload.filename or "").suffix.lower()
            if suffix not in {".jpg", ".jpeg", ".png", ".webp", ".pdf"}:
                return JSONResponse({"error": "Поддерживаются JPG, PNG, WebP и PDF."}, status_code=415)
            content = await upload.read(VISION_MAX_INPUT_BYTES + 1)
            if len(content) > VISION_MAX_INPUT_BYTES:
                return JSONResponse({"error": "Файл больше 50 МБ."}, status_code=413)
        started = monotonic()
        hooks = LoggingHooks(monitor, EventLog(), settings.vision_model, uuid4().hex[:12])
        if active.locked():
            return JSONResponse({"error": "Уже идут два запроса. Повторите чуть позже."}, status_code=429)
        try:
            async with active:
                monitor.check_budget()
                with tempfile.TemporaryDirectory() as work:
                    path = Path(work) / f"scan{suffix}"
                    path.write_bytes(content)
                    async with build_client(settings) as client:
                        readings = await asyncio.wait_for(read_scan(
                            client, settings.vision_model, path, [1] if suffix == ".pdf" else [],
                            on_usage=lambda usage: hooks.record_completion("vision", usage, settings.vision_model),
                        ), 120)
                        text = "\n\n".join(readings.values())
                        monitor.check_budget()
                        verdict = await screen(
                            {"scan": text}, source="tool", client=client, model=settings.fast_model,
                            check_budget=monitor.check_budget,
                            on_usage=lambda usage: hooks.record_completion("guard", usage, settings.fast_model))
        except BudgetExceeded:
            return JSONResponse({"error": "Исчерпан бюджет сессии или расход вызова неизвестен. "
                                          "Проверьте журнал и перезапустите API."}, status_code=503)
        except TimeoutError:
            return JSONResponse({"error": "Чтение скана заняло слишком много времени."}, status_code=504)
        except ValueError as error:
            return JSONResponse({"error": str(error).split(": ", 1)[0]}, status_code=422)
        except GuardUnavailable:
            return JSONResponse({"error": "Проверка безопасности недоступна, расшифровка не показана."},
                                status_code=503)
        except Exception as error:
            logger.warning("scan_error=%s", type(error).__name__)
            return JSONResponse({"error": "Не удалось прочитать скан."}, status_code=502)
        blocked = bool(verdict.flagged)
        if blocked:
            logger.warning("scan_blocked")
            text = "Расшифровка скрыта: в тексте скана найдена попытка управлять ассистентом."
        return JSONResponse({"filename": (upload.filename or "")[:120], "text": text, "blocked": blocked,
                             "usage": Usage.from_hooks(hooks, started).model_dump()})

    async def ask(request: Request) -> JSONResponse:
        if (denied := _foreign_origin(request)) is not None:
            return denied
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            return JSONResponse({"error": "Ожидается запрос в формате JSON."}, status_code=415)
        try:
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > _MAX_REQUEST_BYTES:
                    return JSONResponse({"error": "Вопрос и история диалога превышают 5 МБ."}, status_code=413)
                body.extend(chunk)
            payload = ResearchRequest.model_validate_json(body)
            question = payload.question
        except ValidationError:
            return JSONResponse({"error": "Введите вопрос длиной до 1500 символов."}, status_code=422)
        try:
            if archive_mode:
                if active.locked():
                    return JSONResponse({"error": "Уже идут два исследования. Повторите чуть позже."}, status_code=429)
                async with active:
                    finding = await asyncio.wait_for(investigate(payload, request), 90)
            else:
                finding = research_demo(question)
        except AuthenticationError:
            logger.warning("research_error=yandex_authentication")
            return JSONResponse({"error": "Yandex AI Studio отклонил API-ключ. Проверьте срок действия ключа."},
                                status_code=503)
        except PermissionDeniedError:
            logger.warning("research_error=yandex_permission")
            return JSONResponse({"error": "У ключа нет доступа к каталогу или модели Yandex AI Studio."},
                                status_code=503)
        except BudgetExceeded:
            logger.warning("research_error=budget")
            return JSONResponse({"error": "Исчерпан бюджет сессии или расход вызова неизвестен. "
                                          "Проверьте журнал и перезапустите API."}, status_code=503)
        except GuardUnavailable:
            logger.warning("research_error=guard_unavailable")
            return JSONResponse({"error": "Проверка безопасности источников недоступна, поэтому ответ не выдан. "
                                          "Повторите позже."}, status_code=503)
        except TimeoutError:
            logger.warning("research_error=timeout")
            return JSONResponse({"error": "Поиск занял слишком много времени."}, status_code=504)
        except MemoryCorrupted:
            logger.warning("research_error=memory_corrupted")
            return JSONResponse({"error": _MEMORY_CORRUPTED}, status_code=500)
        except ArchiveToolFailure:
            logger.warning("research_error=archive_tool")
            return JSONResponse({"error": "Не удалось получить сведения из архива. Повторите позже."},
                                status_code=502)
        except Exception as error:
            logger.warning("research_error=%s", type(error).__name__)
            return JSONResponse({"error": "Архивный поиск сейчас недоступен."}, status_code=502)
        if archive_mode:
            notes = memory_discrepancies(finding, memory.links())
            if notes:
                finding.caution = " ".join(filter(None, [finding.caution, *notes]))
            finding.proposals = propose_for(finding, actions)
        return JSONResponse(finding.model_dump(mode="json"))

    async def memory_corrupted(_request: Request, _error: Exception) -> JSONResponse:
        return JSONResponse({"error": _MEMORY_CORRUPTED}, status_code=500)

    app = Starlette(lifespan=lifespan, exception_handlers={MemoryCorrupted: memory_corrupted}, routes=[
        Route("/api/status", status),
        Route("/api/research", ask, methods=["POST"]),
        Route("/api/scan", scan, methods=["POST"]),
        Route("/api/memory", read_memory),
        Route("/api/tree", tree),
        Route("/api/actions/{id}", decide_action, methods=["POST"]),
        Route("/api/memory/facts", add_fact, methods=["POST"]),
        Route("/api/memory/facts/{id}", change_fact, methods=["PUT", "DELETE"]),
        Route("/api/memory/links/{id}", delete_link, methods=["DELETE"]),
    ])
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=_LOCAL_HOSTS)
    if frontend and (frontend / "index.html").is_file():
        app.mount("/", StaticFiles(directory=frontend, html=True))
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Локальный API веб-интерфейса")
    parser.add_argument("--demo", action="store_true", help="Только вымышленные учебные примеры")
    parser.add_argument("--sources-only", action="store_true", help="Искать только в явно подключённых источниках")
    parser.add_argument("--archive", type=Path, help="Индекс архивных страниц в формате JSONL")
    parser.add_argument("--internet-archive", action="store_true", help="Искать также в открытом издании")
    parser.add_argument(
        "--memorial-record", action="append", type=record_id, default=[], metavar="ID",
        help="Прочитать конкретную публичную карточку ОБД «Мемориал» (до восьми)",
    )
    args = parser.parse_args()
    if args.demo and (args.archive or args.internet_archive or args.memorial_record or args.sources_only):
        parser.error("--demo не совмещается с архивным поиском")
    if args.sources_only and not (args.archive or args.internet_archive or args.memorial_record):
        parser.error("--sources-only требует хотя бы один источник")
    public_search = not args.demo and not args.sources_only
    try:
        settings = Settings() if not args.demo else None
    except ValidationError:
        settings = None
        logger.info("Поиск по указателям и страницам без Yandex AI Studio.")
    try:
        app = create_app(args.archive, settings, internet_archive=args.internet_archive,
                         memorial_records=tuple(args.memorial_record), public_search=public_search,
                         frontend=Path("web/dist"))
    except MemoryCorrupted:
        parser.exit(2, _MEMORY_CORRUPTED + "\n")
    except (OSError, ValueError):
        parser.exit(2, "Не удалось открыть JSONL с архивом. Проверьте путь и формат страниц.\n")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    uvicorn.run(app, host="127.0.0.1", port=8765, access_log=False)


if __name__ == "__main__":
    main()
