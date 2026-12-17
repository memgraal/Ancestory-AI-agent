"""Refresh a small attributed snapshot of public directory headings (no biographies)."""

import asyncio
import json
from pathlib import Path

from ancestory.directories import Directories

QUERIES = {
    "ua": ("Гончаренко", "Коваленко", "Петренко", "Шевченко"),
    "ru": ("Гончаренко", "Сидоров", "Петров", "Иванов", "Коваленко", "Соколов"),
}


async def main():
    path = Path(__file__).resolve().parents[1] / "src/ancestory/titles.json"
    titles = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    source = Directories()
    for language, names in QUERIES.items():
        for name in names:
            pages = await source.lookup(language, name)
            for page in pages:
                titles[page.id] = page.title
            print(language, len(pages))
            await asyncio.sleep(1)
    path.write_text(json.dumps(titles, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
