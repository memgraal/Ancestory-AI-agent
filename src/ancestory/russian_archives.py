"""User-initiated name searches. A search snippet is never a primary record."""

import asyncio
import base64
import hashlib
import re
import xml.etree.ElementTree as ET
from time import monotonic
from urllib.parse import urlsplit

import httpx
from selectolax.parser import HTMLParser

from ancestory.archive import ArchivePage
from ancestory.archive_search import SearchSource
from ancestory.config import Settings
from ancestory.family_dialogue import ATTACK, WORD, Family
from ancestory.memorial import parse_card

OBD = "ОБД «Мемориал» · первая страница"
POLK = "Бессмертный полк · истории ветеранов"
MILITARY = "Яндекс · военные базы РФ (веб-индекс)"
ARCHIVES = "Яндекс · архивы РФ (веб-индекс)"
DOMAINS = {
    MILITARY: ("pamyat-naroda.ru", "gwar.mil.ru", "podvignaroda.ru", "1418museum.ru", "poisk.re"),
    ARCHIVES: ("rusarchives.ru", "archives.gov.ru", "spbarchives.ru", "cgamos.ru", "rgia.su",
               "rgada.info", "rgavmf.ru", "rgali.ru", "rgaspi.info", "statearchive.ru"),
}


def _words(text):
    return re.findall(r"[^\W_]+", text.casefold().replace("ё", "е"))


def _match(name, prefix):
    parts = _words(prefix)
    return _words(name)[:len(parts)] == parts


def _text(node, selector):
    item = node.css_first(selector)
    return " ".join(item.text(separator=" ").split())[:180] if item else ""


def memorial_rows(html: str, prefix: str) -> list[ArchivePage]:
    doc = HTMLParser(html)
    rows = doc.css(".search-result")
    if not rows and "не найдено документов" not in doc.text().lower():
        raise ValueError("Incomplete Memorial search")
    pages = []
    for row in rows[:50]:
        name = _text(row, ".search-result__col-name")
        if not re.fullmatch(r"[1-9]\d{0,11}", row.id or "") or not _match(name, prefix):
            continue
        image = row.css_first("img")
        kind = (image.attributes.get("title") if image else None) or "Запись"
        lines = [f"ФИО: {name}", f"Тип: {kind[:100]}"]
        for field, column in (("Дата рождения/Возраст", "date-birth"), ("Дата выбытия", "date-out"),
                              ("Место рождения", "place")):
            if value := _text(row, ".search-result__col-" + column):
                lines.append(f"{field}: {value}")
        pages.append(ArchivePage(
            id=f"memorial-{row.id}", document=f"memorial-{row.id}", title=name,
            locator=f"ОБД «Мемориал» · строка выдачи №{row.id} · {kind[:90]}",
            text="\n".join(lines), kind="reference", url=f"https://obd-memorial.ru/html/info.htm?id={row.id}",
        ))
    return pages


def _reference(url, title, text, label):
    key = "ru-" + hashlib.sha256(url.encode()).hexdigest()[:20]
    return ArchivePage(id=key, document=key, title=title[:180], locator=label[:180],
                       text=text[:750], url=url, kind="reference")


def indexed_pages(raw: bytes, prefix: str, label: str) -> list[ArchivePage]:
    root = ET.fromstring(raw)
    error = root.find(".//error")
    if error is not None and error.get("code") != "15":
        raise ValueError("Search index error")
    pages = []
    for doc in root.findall(".//doc")[:20]:
        url = doc.findtext("url", "")
        parts = urlsplit(url)
        host = parts.hostname or ""
        if (parts.scheme != "https" or parts.username is not None or len(url) > 1000
                or not any(host == d or host.endswith("." + d) for d in DOMAINS[label])):
            continue
        title = "".join(doc.find("title").itertext()).strip() if doc.find("title") is not None else ""
        passages = " ".join("".join(p.itertext()) for p in doc.findall(".//passage"))
        text = " ".join((title + " " + passages).split())[:750]
        if not title or not set(_words(prefix)).issubset(_words(text)) or ATTACK.search(text):
            continue
        pages.append(_reference(url, title, text, f"{host} · фрагмент Яндекс Поиска, оригинал не прочитан"))
    return pages


class RussianArchives:
    def __init__(self, settings: Settings | None):
        self.settings = settings
        self.cache = {}
        self._next_index = 0.0
        self._index_lock = asyncio.Lock()

    async def _memorial(self, client, prefix):
        surname, _, given = prefix.partition(" ")
        params = {"f": surname, "ps": 50}
        if given:
            params["n"] = given
        for attempt in range(3):
            response = await client.get("https://obd-memorial.ru/html/search.htm", params=params)
            response.raise_for_status()
            if "location.reload();" not in response.text:
                return memorial_rows(response.text, prefix)
            await asyncio.sleep(0.55 * (attempt + 1))
        raise TimeoutError("Memorial search pending")

    async def _polk(self, client, prefix):
        response = await client.get("https://www.moypolk.ru/search/soldiers", params={"s": prefix})
        response.raise_for_status()
        doc = HTMLParser(response.text)
        cards = doc.css("a.search-card__caption")
        if not cards and "результатов не найдено" not in doc.text().lower():
            raise ValueError("Incomplete veteran search")
        pages = []
        for item in cards[:50]:
            url = item.attributes.get("href") or ""
            name = " ".join(item.text().split())
            if not re.fullmatch(r"https://www\.moypolk\.ru/soldier/[\w-]+", url) or not _match(name, prefix):
                continue
            text = " ".join(item.parent.parent.text(separator=" ").split())
            pages.append(_reference(url, name, text, "Бессмертный полк · семейная публикация, фрагмент"))
        return pages

    async def _index(self, client, prefix, label):
        async with self._index_lock:
            await asyncio.sleep(max(0, self._next_index - monotonic()))
            self._next_index = monotonic() + 1.1
        operator = "host" if label == MILITARY else "site"
        sites = " | ".join(f"{operator}:{domain}" for domain in DOMAINS[label])
        response = await client.post(
            "https://searchapi.api.cloud.yandex.net/v2/web/search",
            headers={"Authorization": "Api-Key " + self.settings.api_key.get_secret_value()},
            json={"folderId": self.settings.folder_id,
                  "query": {"searchType": "SEARCH_TYPE_RU", "queryText": f'"{prefix}" ({sites})'},
                  "groupSpec": {"groupMode": "GROUP_MODE_FLAT", "groupsOnPage": 20, "docsInGroup": 1}},
        )
        response.raise_for_status()
        return indexed_pages(base64.b64decode(response.json()["rawData"]), prefix, label)

    async def _load(self, client, prefix, label):
        key = (prefix, label)
        if key in self.cache and self.cache[key][0] > monotonic():
            return self.cache[key][1]
        if label == OBD:
            pages = await self._memorial(client, prefix)
        elif label == POLK:
            pages = await self._polk(client, prefix)
        else:
            pages = await self._index(client, prefix, label)
        if len(self.cache) >= 128:
            self.cache.pop(next(iter(self.cache)))
        self.cache[key] = monotonic() + 300, pages
        return pages

    def sources(self, family: Family, prefix: str) -> list[SearchSource]:
        if not re.fullmatch(rf"{WORD}(?: {WORD})?", prefix, re.I):
            return []

        def rank(page):
            place = family.place.casefold()
            text = page.text.casefold()
            # Keep spelling differences visible. Never merge people on this score.
            score = 4 * bool(family.patronymic and family.patronymic.lower() in text)
            score += 3 * bool(family.year and family.year in text)
            score += 2 * bool(place and place in text)
            score += bool(len(place) >= 5 and place[:-1] in text)
            return -score

        def source(label):
            async def find(_query, size):
                async with httpx.AsyncClient(timeout=6) as client:
                    pages = await self._load(client, prefix, label)
                    return sorted(pages, key=rank)[:size]
            return SearchSource(label, 10, find)

        labels = [OBD, POLK]
        if self.settings:
            labels.extend(DOMAINS)
        return [source(label) for label in labels]


async def read_memorial(number: str) -> ArchivePage:
    if not re.fullmatch("[1-9][0-9]{0,11}", number):
        raise ValueError("Invalid card number")
    async with httpx.AsyncClient(timeout=6) as client:
        response = await client.get("https://obd-memorial.ru/html/info.htm", params={"id": number})
        response.raise_for_status()
        page = parse_card(number, response.text)
        page.title = page.search_aliases or page.title
        page.locator = f"ОБД «Мемориал» · карточка {number} · электронная расшифровка"
        return page
