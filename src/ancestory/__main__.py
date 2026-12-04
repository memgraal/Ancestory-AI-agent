"""Check the configuration or run archival web research."""

import argparse
import asyncio
import json
from collections.abc import Sequence
from pathlib import Path

from agents import RunConfig, Runner
from openai import APIError
from pydantic import ValidationError

from ancestory.agents.researcher import build_researcher_agent
from ancestory.agents.verifier import VerificationReport, build_verifier_agent
from ancestory.config import Settings
from ancestory.constants import RESEARCHER_MAX_TURNS, VERIFIER_MAX_TURNS
from ancestory.mcp.web_search import open_web_search_mcp
from ancestory.services.gedcom_export import export_relationships
from ancestory.services.vision import compare_photos, read_scan
from ancestory.yandex import build_client, build_model, check_config


async def check_web_search_mcp() -> None:
    async with open_web_search_mcp() as web_search_mcp:
        tools = await web_search_mcp.list_tools()
        print(
            "Инструменты веб-поиска:", ", ".join(tool.name for tool in tools)
        )


async def run_research(
    settings: Settings,
    query: str,
    gedcom_directory: Path | None = None,
    *,
    scan: Path | None = None,
    pages: Sequence[int] = (),
) -> None:
    run_config = RunConfig(tracing_disabled=True)
    async with (
        build_client(settings) as client,
        open_web_search_mcp() as web_search_mcp,
    ):
        model = build_model(settings, client)
        researcher = build_researcher_agent(
            model, web_servers=[web_search_mcp]
        )
        observations = None
        research_input = query
        if scan is not None:
            readings = await read_scan(
                client, settings.vision_model, scan, pages
            )
            observations = {"filename": scan.name, "pages": readings}
            research_input = json.dumps(
                {"question": query, "scan_observations": observations},
                ensure_ascii=False,
            )
        result = await Runner.run(
            researcher,
            research_input,
            max_turns=RESEARCHER_MAX_TURNS,
            run_config=run_config,
        )
        print(result.final_output)
        if gedcom_directory is None:
            return

        verifier = build_verifier_agent(model, for_export=True)
        verification = await Runner.run(
            verifier,
            json.dumps(
                {
                    "question": query,
                    "research": str(result.final_output),
                    "scan_observations": observations,
                },
                ensure_ascii=False,
            ),
            max_turns=VERIFIER_MAX_TURNS,
            run_config=run_config,
        )
        report = verification.final_output_as(
            VerificationReport, raise_if_incorrect_type=True
        )
        print(report.summary)
        files = export_relationships(report.relationships, gedcom_directory)
        if not files:
            print(
                "GEDCOM не создан: нет документированных связей с источником."
            )
        for path in files:
            print(f"GEDCOM: {path.resolve()}")


async def show_scan(
    settings: Settings, path: Path, pages: Sequence[int]
) -> None:
    async with build_client(settings) as client:
        readings = await read_scan(client, settings.vision_model, path, pages)
    for number, text in readings.items():
        print(f"Страница {number}\n{text}\n")


async def show_photo_comparison(
    settings: Settings, first: Path, second: Path
) -> None:
    async with build_client(settings) as client:
        print(
            await compare_photos(client, settings.vision_model, first, second)
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Поиск архивных источников")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check-web-search",
        action="store_true",
        help="Проверить подключение MCP",
    )
    mode.add_argument(
        "--research", metavar="ЗАПРОС", help="Запустить агента поиска"
    )
    mode.add_argument(
        "--read-scan",
        type=Path,
        metavar="ФАЙЛ",
        help="Прочитать локальный скан",
    )
    mode.add_argument(
        "--compare-photos",
        type=Path,
        nargs=2,
        metavar="ФОТО",
        help="Сравнить два снимка",
    )
    parser.add_argument(
        "--scan", type=Path, metavar="ФАЙЛ", help="Добавить скан к --research"
    )
    parser.add_argument(
        "--page",
        type=int,
        action="append",
        default=[],
        help="Выбрать страницу скана",
    )
    parser.add_argument(
        "--gedcom-dir",
        type=Path,
        metavar="ПАПКА",
        help="Экспортировать документированные связи",
    )
    args = parser.parse_args()

    if args.gedcom_dir is not None and args.research is None:
        parser.error("--gedcom-dir используется вместе с --research")
    if args.scan is not None and args.research is None:
        parser.error("--scan используется вместе с --research")
    if args.page and args.read_scan is None and args.scan is None:
        parser.error("--page используется вместе с --read-scan или --scan")

    if args.check_web_search:
        asyncio.run(check_web_search_mcp())
        return

    try:
        # BaseSettings reads required fields from env vars and .env.
        settings = Settings()  # pyright: ignore[reportCallIssue]
    except ValidationError:
        raise SystemExit(
            "Заполните YANDEX_API_KEY и YANDEX_FOLDER_ID "
            "в .env или переменных окружения."
        ) from None

    try:
        if args.research is not None:
            asyncio.run(
                run_research(
                    settings,
                    args.research,
                    args.gedcom_dir,
                    scan=args.scan,
                    pages=args.page,
                )
            )
        elif args.read_scan is not None:
            asyncio.run(show_scan(settings, args.read_scan, args.page))
        elif args.compare_photos is not None:
            asyncio.run(show_photo_comparison(settings, *args.compare_photos))
        else:
            asyncio.run(check_config(settings))
            print("Настройки загружены, клиент Yandex AI Studio создан.")
    except ValueError as error:
        raise SystemExit(str(error)) from None
    except APIError as error:
        raise SystemExit(
            "Запрос к Yandex AI Studio завершился ошибкой "
            f"({type(error).__name__})."
        ) from None


if __name__ == "__main__":
    main()
