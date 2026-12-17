"""Read-only public finding aids. Never treat an index entry as a birth record."""

import asyncio
import json
import re
import unicodedata
from functools import lru_cache
from importlib.resources import files
from time import monotonic

import httpx

from ancestory.archive import ArchivePage
from ancestory.archive_search import ParallelArchiveSearch, SearchSource
from ancestory.family_dialogue import ATTACK, Family, WORD
from ancestory.internet_archive import CachedInternetArchive
from ancestory.memorial_kinship import memorial_matches_surname
from ancestory.russian_archives import RussianArchives, read_memorial

BOOK = "Книга памяти Молдовы · 7 томов"
NOVGOROD = "Новгородская губерния · 1912"
BOOK_SITE = "https://arhiva.gov.md/lista-basarabenilor-cazuti-in-al-doilea-razboi-mondial-56-000-persoane/"
VOLUMES = (
    "1957crjDHXh3IFJPultmfmu_LEsLxq2E3", "1vI9CWMUyu211Sgnw8WMHW7lPK472UbOQ",
    "1LqM3gdE6bqr3kH8NqRVFmZhqqsH7dl4H", "169EmvV0e4uzAOs5wIplhKEKzzilVzkXi",
    "19PVC07kAOw_YCNvFlTbKxfRJy79py98q", "1NSVZHNVD6ExkLl3P1gVAnH1iZoA93mUJ",
    "1tm87G1cYWgjYXFjSjyjyhctWzO1Y5A1G",
)
EDITIONS = {"ru": "Открытый список · RU", "ua": "Відкритий список · UA", "by": "Адкрыты спіс · BY"}
UKRAINIAN = {
    "Александр": "Олександр", "Алексей": "Олексій", "Александра": "Олександра",
    "Николай": "Микола", "Владимир": "Володимир", "Григорий": "Григорій",
    "Иван": "Іван", "Михаил": "Михайло", "Василий": "Василь", "Сергей": "Сергій",
    "Павел": "Павло", "Пётр": "Петро", "Петр": "Петро", "Анна": "Ганна",
    "Андрей": "Андрій", "Дмитрий": "Дмитро", "Мария": "Марія", "Елена": "Олена",
}
ROMANIAN = {
    "александр": "alexandru", "пётр": "petru", "петр": "petru", "иван": "ion", "василий": "vasile",
    "николай": "nicolae", "афанасий": "atanasie", "лаврентий": "lavrentie", "михаил": "mihail",
    "андрей": "andrei", "георгий": "gheorghe", "сергей": "sergiu", "дмитрий": "dumitru",
}
LATIN = str.maketrans(dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
                              ("a", "b", "v", "g", "d", "e", "io", "j", "z", "i", "i", "c", "l",
                               "m", "n", "o", "p", "r", "s", "t", "u", "f", "h", "t", "ci",
                               "s", "sc", "", "i", "", "e", "iu", "ia"), strict=True)))


def latin(value: str) -> str:
    value = value.casefold().replace("ча", "cea").replace("че", "ce").replace("чи", "ci")
    value = value.replace("ки", "chi").replace("ке", "che")
    return "".join(c for c in unicodedata.normalize("NFD", value.translate(LATIN)) if not unicodedata.combining(c))


@lru_cache(maxsize=1)
def book_index():
    result = {}
    with files("ancestory").joinpath("moldova.txt").open(encoding="utf-8") as data:
        for line in data:
            volume, page, heading, *names = line.strip().split("|")
            for name in names:
                surname = latin(name.split()[0])
                result.setdefault(surname, {}).setdefault((volume, page, heading), []).append(name)
    return result


def book_pages(family: Family, limit: int) -> list[ArchivePage]:
    surname, place = latin(family.surname), latin(family.place)
    given = {latin(family.given), ROMANIAN.get(family.given.casefold(), "")}
    ranked = []
    for (volume, page, heading), names in book_index().get(surname, {}).items():
        start, _, location = heading.partition(":")
        # OCR headings can be missed or apply to only part of a page.
        near = location and int(page) - int(start) <= 3
        matching = [name for name in names if not family.given or latin(name.split()[1]) in given]
        if family.given and not matching and family.country != "Молдова":
            continue
        rows = matching or names
        score = 4 * bool(place and near and latin(location) == place) + 2 * bool(matching)
        if family.year:
            rows = sorted(rows, key=lambda row: f"({family.year})" not in row)
            score += 3 * (f"({family.year})" in rows[0])
        label = f"Том {volume} · PDF, стр. {page}"
        if near:
            label += f" · заголовок {location}, стр. {start}"
        ranked.append((-score, ArchivePage(
            id=f"cartea-{volume}-{page}", document=f"cartea-{volume}",
            title=f"Cartea Memoriei · {volume}, стр. {page}", locator=label,
            text="\n".join(rows), kind="reference",
            url=f"https://drive.google.com/file/d/{VOLUMES[int(volume)-1]}/view#page={page}",
        )))
    return [page for _, page in sorted(ranked, key=lambda item: item[0])[:limit]]


def name_prefix(family: Family, edition: str) -> str:
    given = family.given
    if edition == "ua":
        given = UKRAINIAN.get(given, given)
    elif edition == "ru":
        given = next((ru for ru, ua in UKRAINIAN.items() if ua == given), given)
    return " ".join(filter(None, (family.surname, given)))


def title_page(edition: str, number: int, title: str, *, saved: bool = False) -> ArchivePage:
    page_id = f"openlist-{edition}-{number}"
    status = "локальная копия заголовка" if saved else "заголовок"
    return ArchivePage(
        id=page_id, document=page_id, title=title, text=title, kind="reference",
        locator=f"{EDITIONS[edition]} · {status} №{number} · CC BY-SA 3.0",
        url=f"https://{edition}.openlist.wiki/?curid={number}",
    )


@lru_cache(maxsize=1)
def saved_titles() -> list[ArchivePage]:
    data = json.loads(files("ancestory").joinpath("titles.json").read_text(encoding="utf-8"))
    result = []
    for key, title in data.items():
        _, edition, number = key.split("-")
        result.append(title_page(edition, int(number), title, saved=True))
    return result


class Directories:
    def __init__(self, settings=None):
        self.cache: dict[tuple[str, str], tuple[float, list[ArchivePage]]] = {}
        self.russia = RussianArchives(settings)
        self.novgorod = CachedInternetArchive()

    async def lookup(self, edition: str, prefix: str) -> list[ArchivePage]:
        if edition not in EDITIONS or not re.fullmatch(rf"{WORD}(?: {WORD})?", prefix, re.I):
            return []
        key = (edition, prefix)
        if key in self.cache and self.cache[key][0] > monotonic():
            return self.cache[key][1]
        base = f"https://{edition}.openlist.wiki"
        # Title metadata only; no full-text export, scraping or user-provided URLs.
        async with httpx.AsyncClient(timeout=4, headers={
            "User-Agent": "Ancestory/0.1 (https://github.com/memgraal/Ancestory-AI-agent)",
        }) as client:
            params = {
                "action": "query", "list": "allpages", "apprefix": prefix + " ",
                "aplimit": 40, "format": "json",
            }
            response = await client.get(f"{base}/api.php", params=params)
            if response.status_code in {502, 503, 504} and "retry-after" not in response.headers:
                await asyncio.sleep(0.6)
                response = await client.get(f"{base}/api.php", params=params)
            response.raise_for_status()
            items = response.json()["query"]["allpages"]
        pages = []
        for item in items[:40]:
            title, number = item["title"], item["pageid"]
            if not isinstance(number, int) or number <= 0 or not title.casefold().startswith(prefix.casefold() + " "):
                continue
            if not re.fullmatch(r"[\w .()'’?-]{3,160}", title):
                continue
            pages.append(title_page(edition, number, title))
        if len(self.cache) >= 128:
            self.cache.pop(next(iter(self.cache)))
        self.cache[key] = monotonic() + 300, pages
        return pages

    async def search(self, family: Family, extra: list[SearchSource], limit: int = 14, *, novgorod=False):
        async def book(_query, size):
            return book_pages(family, size)

        def wiki(edition):
            async def find(_query, size):
                pages = await self.lookup(edition, name_prefix(family, edition))
                if not pages and family.given:
                    pages = await self.lookup(edition, family.surname)
                terms = [v.lower() for v in (family.patronymic, family.year) if v]
                return sorted(pages, key=lambda p: -sum(t in p.title.lower() for t in terms))[:size]
            return SearchSource(EDITIONS[edition], 7, find)

        sources = [*self.russia.sources(family, name_prefix(family, "ru"))]
        extra = [s for s in extra if not s.label.startswith("Амхерст") or re.search("[a-z]", family.surname, re.I)]
        if novgorod and not any(s.label == "Internet Archive" for s in extra):
            extra.append(SearchSource(NOVGOROD, 15, self.novgorod.search))
        if family.country in ("", "Молдова", "Румыния", "Украина"):
            sources.append(SearchSource(BOOK, 2, book))
        if family.country in ("Украина", ""):
            sources.append(wiki("ua"))
        if family.country == "Беларусь":
            sources.append(wiki("by"))
        sources.append(wiki("ru"))
        # Local and explicitly selected providers receive the surname only.
        report = await ParallelArchiveSearch(sources + extra).search(family.surname, limit, budget=14)
        for edition, label in EDITIONS.items():
            if label not in report.unavailable:
                continue
            prefix = name_prefix(family, edition).casefold() + " "
            saved = [p for p in saved_titles() if p.id.startswith(f"openlist-{edition}-")
                     and p.title.casefold().startswith(prefix)]
            if saved:
                report.checked.append(f"Копия заголовков · {edition.upper()}")
                report.pages.extend(saved[:4])
        def matches(page):
            if ATTACK.search(f"{page.title} {page.locator} {page.text}"):
                return False
            if page.id.startswith(("openlist-", "cartea-", "ru-")):
                return True
            if page.id.startswith("memorial-") and page.text.startswith("Фамилия:"):
                return memorial_matches_surname(page, family.surname)
            surname = family.surname.lower().replace("ё", "е")
            return bool(re.search(rf"\b{re.escape(surname)}(?:а|у|ым|ъ)?\b",
                                  page.text.lower().replace("ё", "е")))

        report.pages = [p for p in report.pages if matches(p)][:limit]
        # A partial card fetch must not destroy the indexed row or other hits.
        async def enrich(row):
            try:
                page = await read_memorial(row.id.removeprefix("memorial-"))
                if matches(page):
                    report.pages[report.pages.index(row)] = page
                    return
            except (httpx.HTTPError, ValueError):
                pass
            report.unavailable.append(f"полная карточка ОБД №{row.id[9:]}")

        rows = [p for p in report.pages if p.id.startswith("memorial-") and p.text.startswith("ФИО:")]
        await asyncio.gather(*(enrich(row) for row in rows[:3]))
        return report
