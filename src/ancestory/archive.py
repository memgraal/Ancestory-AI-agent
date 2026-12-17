"""Page-level archive corpus and bounded lexical retrieval."""

import argparse
import json
import re
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator

_TOKEN = re.compile(r"[^\W_]+")
_STOP = frozenset(
    ("для кто были была есть каких найдите найти запись записи рождения родился каком родилась около "
     "who were was the and find records record born about town annual report").split()
)
MAX_RESULTS = 8
MAX_PAGE_CHARS = 4800


def exact_page_ids(query: str) -> list[str] | None:
    if not query.startswith("id:"):
        return None
    return list(dict.fromkeys(query[3:].split()[:MAX_RESULTS]))


class ArchivePage(BaseModel):
    id: Annotated[str, Field(pattern=r"^[a-zA-Z0-9._-]{1,80}$")]
    document: Annotated[str, Field(min_length=1, max_length=100)]
    title: Annotated[str, Field(min_length=1, max_length=200)]
    locator: Annotated[str, Field(min_length=1, max_length=200)]
    text: Annotated[str, Field(min_length=1, max_length=MAX_PAGE_CHARS)]
    url: Annotated[str, Field(max_length=1000)] | None = None
    kind: Literal["record", "reference"] = "record"
    search_aliases: Annotated[str, Field(max_length=180, exclude=True)] = ""

    @field_validator("url")
    @classmethod
    def public_url(cls, value: str | None) -> str | None:
        if value is not None:
            parts = urlsplit(value)
            if parts.scheme not in {"https", "http"} or not parts.hostname or parts.username is not None:
                raise ValueError("Expected a public HTTP(S) source URL")
        return value


# Abbreviated given names in English registers ("Chas. H. Wetherbee" is "Charles H. Wetherbee").
_ABBREVIATIONS = {"chas": "charles", "wm": "william", "geo": "george", "jas": "james", "thos": "thomas",
                  "jno": "john", "benj": "benjamin", "saml": "samuel", "edw": "edward", "fred'k": "frederick"}


def _tokens(text: str) -> set[str]:
    normalized = text.casefold().translate(str.maketrans({"ё": "е", "ѣ": "е", "і": "и", "ѳ": "ф"}))
    return {_ABBREVIATIONS.get(word, word).rstrip("ъ") for word in _TOKEN.findall(normalized)}


def _one_edit(left: str, right: str) -> bool:
    if abs(len(left) - len(right)) > 1:
        return False
    if len(left) == len(right):
        mismatches = [i for i, (a, b) in enumerate(zip(left, right)) if a != b]
        if len(mismatches) == 1:
            return True
        if len(mismatches) == 2:
            a, b = mismatches
            return b == a + 1 and left[a] == right[b] and left[b] == right[a]
        return False
    short, long = sorted((left, right), key=len)
    i = next((i for i, pair in enumerate(zip(short, long)) if pair[0] != pair[1]), len(short))
    return short[i:] == long[i + 1:]


class Archive:
    def __init__(self, pages: list[ArchivePage]) -> None:
        self.pages = {page.id: page for page in pages}
        if len(self.pages) != len(pages):
            raise ValueError("Duplicate archive page ID")
        self.index = {
            page.id: _tokens(f"{page.title} {page.locator} {page.text} {page.search_aliases}") for page in pages
        }

    @classmethod
    def load(cls, path: Path) -> "Archive":
        pages = []
        with path.open(encoding="utf-8-sig") as stream:
            for number, line in enumerate(stream, start=1):
                if not line.strip():
                    continue
                try:
                    pages.append(ArchivePage.model_validate(json.loads(line)))
                except ValueError:
                    raise ValueError(f"Invalid archive JSONL at line {number}") from None
        if not pages:
            raise ValueError("Archive is empty")
        return cls(pages)

    def search(self, query: str, limit: int = MAX_RESULTS) -> list[ArchivePage]:
        if (page_ids := exact_page_ids(query)) is not None:
            return [self.pages[page_id] for page_id in page_ids if page_id in self.pages][:max(1, min(limit, MAX_RESULTS))]
        terms = _tokens(query[:360]) - _STOP
        words = {term for term in terms if len(term) >= 3 and term.isalpha()}
        years = {int(term) for term in terms if len(term) == 4 and term.isdecimal()}
        ranked = []
        for page_id, tokens in self.index.items():
            exact = words & tokens
            nearby = {
                term for term in words - exact if len(term) >= 5
                and any(token.isalpha() and _one_edit(term, token) for token in tokens)
            }
            if not exact and not nearby:
                continue
            dates = {int(token) for token in tokens if len(token) == 4 and token.isdecimal()}
            score = 4 * len(exact) + 2 * len(nearby)
            score += 2 * bool(years & dates) + bool(any(y - 1 in dates or y + 1 in dates for y in years))
            ranked.append((-score, page_id))
        return [self.pages[page_id] for _, page_id in sorted(ranked)[:max(1, min(limit, MAX_RESULTS))]]


def main() -> None:
    parser = argparse.ArgumentParser(description="Проверить индекс архивных страниц")
    parser.add_argument("index", type=Path)
    parser.add_argument("--check-minimum", action="store_true", help="Проверить минимум из ТЗ")
    parser.add_argument("--query", help="Показать найденные страницы без вызова модели")
    args = parser.parse_args()
    try:
        archive = Archive.load(args.index)
    except (OSError, ValueError) as error:
        parser.exit(2, f"Ошибка индекса: {error}\n")
    documents = len({page.document for page in archive.pages.values()})
    pages = len(archive.pages)
    print(f"Документов: {documents}, страниц: {pages}")
    if args.check_minimum and (documents < 10 or pages < 50):
        parser.exit(1, "Нужно не менее 10 документов и 50 страниц.\n")
    if args.query:
        for page in archive.search(args.query, limit=5):
            print(f"{page.id}: {page.locator}\n{page.url or 'Нет ссылки на оригинал'}")


if __name__ == "__main__":
    main()
