"""On-demand OCR retrieval for a curated Internet Archive edition."""

import argparse
import asyncio
import json
import re
import xml.etree.ElementTree as ET
from time import monotonic
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, build_opener

from ancestory.archive import Archive, ArchivePage, exact_page_ids

ITEM = "pamyatnaya-knizhka-novgorodskoy-gubernii-na-1912-god"
TITLE = "Памятная книжка Новгородской губернии, 1912"
EXAMPLE_QUERY = "Кто редактировал издание «Памятная книжка Новгородской губернии» за 1912 год? Ищи фамилию Минцлов."
_MIRROR = re.compile(r"ia[0-9]+\.(?:us|ca)\.archive\.org")
_MAX_OCR_BYTES = 16_000_000
_MAX_SCANS = 500
_CHUNK_LENGTH = 1600
_CHECKED_TITLE_PAGE = (
    "Новгородскій Губернскій Статистическій Комитетъ.\n"
    "Памятная книжка Новгородской губерніи на 1912 годъ.\n"
    "Издана подъ редакціей секретаря Комитета С. Р. Минцлова.\n"
    "Новгородъ. Губернская Типографія. 1912."
)


class ArchiveUnavailable(RuntimeError):
    """The selected public source is currently unreadable."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _read(url: str, maximum: int, timeout: int) -> bytes:
    with build_opener(_NoRedirect).open(url, timeout=timeout) as response:
        body = response.read(maximum + 1)
    if len(body) > maximum:
        raise ArchiveUnavailable("Unexpected response size")
    return body


def download_ocr() -> bytes:
    """The user query never leaves the process through this client."""
    try:
        metadata = json.loads(_read(f"https://archive.org/metadata/{ITEM}", 500_000, 6))
        directory = metadata["dir"]
        details = metadata["metadata"]
        if details.get("access-restricted-item") == "true" or not str(details.get("licenseurl", "")).startswith(
            "https://creativecommons.org/publicdomain/mark/"
        ):
            raise ArchiveUnavailable("Edition is not marked public domain")
        if not re.fullmatch(rf"/[0-9]+/items/{re.escape(ITEM)}", directory):
            raise ArchiveUnavailable("Unexpected storage directory")
        filename = next(item["name"] for item in metadata["files"] if item["name"].endswith("_djvu.xml"))
        if "/" in filename or "\\" in filename or len(filename) > 200:
            raise ArchiveUnavailable("Unexpected OCR filename")
    except (OSError, ValueError, KeyError, TypeError, StopIteration) as error:
        raise ArchiveUnavailable("Could not resolve the public edition") from error
    for mirror in (metadata.get("d2"), metadata.get("d1")):
        if isinstance(mirror, str) and _MIRROR.fullmatch(mirror):
            try:
                return _read(f"https://{mirror}{directory}/{quote(filename, safe='')}", _MAX_OCR_BYTES, 10)
            except (URLError, OSError):
                continue
    raise ArchiveUnavailable("Could not download OCR")


def _chunks(lines):
    chunk = ""
    for line in lines:
        if not line:
            continue
        if len(chunk) + len(line) + 1 > _CHUNK_LENGTH and chunk:
            yield chunk
            chunk = ""
        while len(line) > _CHUNK_LENGTH:
            yield line[:_CHUNK_LENGTH]
            line = line[_CHUNK_LENGTH:]
        chunk = f"{chunk}\n{line}" if chunk else line
    if chunk:
        yield chunk


def parse_ocr(data: bytes) -> Archive:
    if len(data) > _MAX_OCR_BYTES or b"<!ENTITY" in data:
        raise ArchiveUnavailable("Unexpected OCR structure")
    pages = []
    try:
        root = ET.fromstring(data)
    except ET.ParseError as error:
        raise ArchiveUnavailable("Invalid OCR XML") from error
    for index, obj in enumerate(root.findall("./BODY/OBJECT")[:_MAX_SCANS]):
        lines = (" ".join((word.text or "").strip() for word in line.findall("WORD")).strip()
                 for line in obj.findall(".//LINE"))
        method = "OCR"
        if index == 5:
            lines = iter(_CHECKED_TITLE_PAGE.splitlines())
            method = "сверено по скану"
        for number, text in enumerate(_chunks(lines), start=1):
            if len(text) < 40:
                continue
            pages.append(ArchivePage(
                id=f"ia-novgorod-1912-n{index}-{number}", document=ITEM,
                title=TITLE, locator=f"Скан n{index} · фрагмент {number} · {method}",
                text=text, url=f"https://archive.org/details/{ITEM}/page/n{index}/mode/1up",
                kind="reference",
                search_aliases="Минцлов редактор титульный лист Новгородская губерния" if index == 5 else "",
            ))
    if not pages:
        raise ArchiveUnavailable("Edition has no searchable OCR")
    return Archive(pages)


class InternetArchive:
    def __init__(self) -> None:
        self._archive: Archive | None = None

    def search(self, query: str, limit: int = 4) -> list[ArchivePage]:
        if not query.strip():
            return []
        if self._archive is None:
            self._archive = parse_ocr(download_ocr())
        return _search_edition(self._archive, query, limit)


def _search_edition(archive: Archive, query: str, limit: int) -> list[ArchivePage]:
    # A single scan may contain several matches but remains one source.
    unique = {}
    for page in archive.search(query, limit=8):
        unique.setdefault(page.url, page)
    return list(unique.values())[:max(1, min(limit, 4))]


class CachedInternetArchive:
    """Keep only one parsed edition for a short time in the MCP process."""

    def __init__(self, ttl: float = 300) -> None:
        self.ttl = ttl
        self._entry: tuple[Archive, float] | None = None
        self._loading: asyncio.Task[Archive] | None = None

    async def _load(self) -> Archive:
        try:
            archive = await asyncio.to_thread(lambda: parse_ocr(download_ocr()))
            self._entry = archive, monotonic() + self.ttl
            return archive
        finally:
            self._loading = None

    async def search(self, query: str, limit: int) -> list[ArchivePage]:
        if not query.strip():
            return []
        if (ids := exact_page_ids(query)) is not None and not any(
            page_id.startswith("ia-novgorod-1912-") for page_id in ids
        ):
            return []
        entry = self._entry
        if entry is not None and monotonic() < entry[1]:
            archive = entry[0]
        else:
            self._entry = None
            if self._loading is None:
                self._loading = asyncio.create_task(self._load())
                # If callers time out, consume any eventual exception from the shared load.
                self._loading.add_done_callback(lambda task: None if task.cancelled() else task.exception())
            archive = await asyncio.shield(self._loading)
        return await asyncio.to_thread(_search_edition, archive, query, limit)


def main() -> None:
    parser = argparse.ArgumentParser(description="Поиск по выпускам Internet Archive без локального импорта")
    parser.add_argument("query", help="Имя, должность или место")
    args = parser.parse_args()
    try:
        pages = InternetArchive().search(args.query)
    except ArchiveUnavailable:
        parser.exit(1, "Не удалось получить OCR из Internet Archive. Повторите позже.\n")
    if not pages:
        print("Подходящих страниц нет.")
    for page in pages:
        print(f"{page.locator}\n{page.url}\n{page.text}\n")


if __name__ == "__main__":
    main()
