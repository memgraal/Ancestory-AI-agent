"""Loopback HTTP API for the Ancestory workspace."""

import argparse
import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from openai import AuthenticationError, PermissionDeniedError
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.applications import Starlette
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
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
from ancestory.services.archive_demo import FIRST_QUESTION, SAME, SECOND_QUESTION, research_demo
from ancestory.services.archive_research import ArchiveToolFailure, archive_transport, research_archive

logger = logging.getLogger(__name__)
_LOCAL_HOSTS = ["localhost", "127.0.0.1"]
_MAX_REQUEST_BYTES = 5 * 1024 * 1024


class ResearchRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=1500)
    history: list[HistoryTurn] = Field(default_factory=list)
    tree: str = Field(default="", max_length=1500)


def create_app(
    archive_path: Path | None = None, settings: Settings | None = None, *, internet_archive: bool = False,
    memorial_records: tuple[str, ...] = (),
    public_search: bool = True,
    frontend: Path | None = None,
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
    family = FamilySearch(sources, settings) if public_search else None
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
        if family and settings and not ATTACK.search(payload.question) and payload.question != VERIFY:
            shared = getattr(request.app.state, "archive_transport", None)
            if shared:
                return await chat(settings, payload.question, payload.history, shared, evidence, payload.tree)
            async with archive_transport(archive_path, public_search=True, internet_archive=internet_archive,
                                         memorial_records=memorial_records) as transport:
                return await chat(settings, payload.question, payload.history, transport, evidence, payload.tree)
        if family:
            result = await family.answer(payload.question, payload.history)
            if result is not None:
                return result
        if settings is None or not selected:
            return await search_without_model(payload.question, sources)
        return await research_archive(
            settings, archive_path, payload.question, internet_archive=internet_archive,
            shared=getattr(request.app.state, "archive_transport", None),
            memorial_records=memorial_records, history=payload.history,
        )

    async def ask(request: Request) -> JSONResponse:
        origin = request.headers.get("origin")
        if origin:
            try:
                parsed = urlsplit(origin)
                if parsed.scheme not in {"http", "https"} or parsed.hostname not in _LOCAL_HOSTS:
                    return JSONResponse({"error": "Запрос получен не с локальной страницы."}, status_code=403)
            except ValueError:
                return JSONResponse({"error": "Некорректный адрес запроса."}, status_code=403)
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
        except TimeoutError:
            logger.warning("research_error=timeout")
            return JSONResponse({"error": "Поиск занял слишком много времени."}, status_code=504)
        except ArchiveToolFailure:
            logger.warning("research_error=archive_tool")
            return JSONResponse({"error": "Не удалось получить сведения из архива. Повторите позже."},
                                status_code=502)
        except Exception as error:
            logger.warning("research_error=%s", type(error).__name__)
            return JSONResponse({"error": "Архивный поиск сейчас недоступен."}, status_code=502)
        return JSONResponse(finding.model_dump(mode="json"))

    app = Starlette(lifespan=lifespan, routes=[
        Route("/api/status", status),
        Route("/api/research", ask, methods=["POST"]),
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
    except (OSError, ValueError):
        parser.exit(2, "Не удалось открыть JSONL с архивом. Проверьте путь и формат страниц.\n")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    uvicorn.run(app, host="127.0.0.1", port=8765, access_log=False)


if __name__ == "__main__":
    main()
