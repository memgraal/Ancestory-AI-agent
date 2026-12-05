"""Loopback HTTP API for the Ancestory workspace."""

import argparse
import asyncio
import logging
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

from ancestory.archive import Archive
from ancestory.config import Settings
from ancestory.services.archive_demo import FIRST_QUESTION, SAME, SECOND_QUESTION, research_demo
from ancestory.services.archive_research import research_archive

logger = logging.getLogger(__name__)
_LOCAL_HOSTS = ["localhost", "127.0.0.1"]
_MAX_REQUEST_BYTES = 12_000


class ResearchRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=1500)


def create_app(archive_path: Path | None = None, settings: Settings | None = None) -> Starlette:
    if archive_path is not None:
        archive_path = archive_path.resolve()
    archive = Archive.load(archive_path) if archive_path else None
    active = asyncio.Semaphore(2)

    async def status(_request: Request) -> JSONResponse:
        if archive is not None:
            return JSONResponse({"mode": "archive", "seed": None, "suggestions": []})
        return JSONResponse({
            "mode": "demo",
            "seed": {"id": "demo-first", "question": FIRST_QUESTION, "finding": SAME.model_dump(mode="json")},
            "suggestions": [FIRST_QUESTION, SECOND_QUESTION],
        })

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
                body.extend(chunk)
                if len(body) > _MAX_REQUEST_BYTES:
                    return JSONResponse({"error": "Вопрос слишком длинный."}, status_code=413)
            question = ResearchRequest.model_validate_json(body).question
        except ValidationError:
            return JSONResponse({"error": "Введите вопрос длиной до 1500 символов."}, status_code=422)
        try:
            if archive is not None and archive_path is not None and settings is not None:
                if active.locked():
                    return JSONResponse({"error": "Уже идут два исследования. Повторите чуть позже."}, status_code=429)
                async with active:
                    finding = await asyncio.wait_for(research_archive(settings, archive_path, archive, question), 90)
            elif archive is None:
                finding = research_demo(question)
            else:
                return JSONResponse({"error": "Не заданы настройки Yandex AI Studio."}, status_code=503)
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
        except Exception as error:
            logger.warning("research_error=%s", type(error).__name__)
            return JSONResponse({"error": "Архивный поиск сейчас недоступен."}, status_code=502)
        return JSONResponse(finding.model_dump(mode="json"))

    app = Starlette(routes=[
        Route("/api/status", status),
        Route("/api/research", ask, methods=["POST"]),
    ])
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=_LOCAL_HOSTS)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Локальный API веб-интерфейса")
    parser.add_argument("--archive", type=Path, help="Индекс архивных страниц в формате JSONL")
    args = parser.parse_args()
    try:
        settings = Settings() if args.archive else None
        app = create_app(args.archive, settings)
    except ValidationError:
        parser.exit(2, "Для архивного режима заполните YANDEX_API_KEY и YANDEX_FOLDER_ID в .env.\n")
    except (OSError, ValueError):
        parser.exit(2, "Не удалось открыть JSONL с архивом. Проверьте путь и формат страниц.\n")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    uvicorn.run(app, host="127.0.0.1", port=8765, access_log=False)


if __name__ == "__main__":
    main()
