import asyncio
import unittest
from unittest.mock import patch

from ancestory.archive import Archive, ArchivePage
from ancestory.archive_search import ParallelArchiveSearch, SearchSource
from ancestory.internet_archive import CachedInternetArchive


def page(page_id: str, url: str | None = None) -> ArchivePage:
    return ArchivePage(
        id=page_id, document="test", title="Справочник", locator="Лист 12",
        text="Секретарь Новгородского статистического комитета Минцловъ", url=url,
    )


class ParallelSearchTest(unittest.IsolatedAsyncioTestCase):
    async def test_starts_both_sources_and_ignores_timeout(self):
        slow_started = asyncio.Event()
        local_started = asyncio.Event()

        async def local(_query, _limit):
            local_started.set()
            await slow_started.wait()
            return [page("local")]

        async def slow(_query, _limit):
            slow_started.set()
            await local_started.wait()
            await asyncio.Future()

        result = await ParallelArchiveSearch([
            SearchSource("Local", 0.3, local), SearchSource("Slow", 0.1, slow),
        ]).search("Минцлов", 3)
        self.assertEqual(["local"], [match.id for match in result.pages])
        self.assertEqual(["Local"], result.checked)
        self.assertEqual(["Slow"], result.unavailable)

    async def test_merges_and_deduplicates_scan_urls(self):
        url = "https://example.org/page/12"

        async def first(_query, _limit):
            return [page("first", url), page("local2")]

        async def second(_query, _limit):
            return [page("duplicate", url), page("online2")]

        report = await ParallelArchiveSearch([
            SearchSource("Local", 1, first), SearchSource("Online", 1, second),
        ]).search("Минцлов", 3)
        self.assertEqual(["first", "local2", "online2"], [match.id for match in report.pages])
        self.assertEqual(["Local", "Online"], report.checked)
        self.assertEqual([], report.unavailable)

    async def test_overlapping_and_repeated_queries_share_the_download(self):
        source = CachedInternetArchive()
        with (patch("ancestory.internet_archive.download_ocr", return_value=b"ocr") as download,
              patch("ancestory.internet_archive.parse_ocr", return_value=Archive([page("online")]))):
            first, second = await asyncio.gather(source.search("Минцлов", 3), source.search("Минцлов", 3))
            third = await source.search("Минцлов", 3)
            download.assert_called_once_with()
        self.assertEqual(["online"], [hit.id for hit in first])
        self.assertEqual(first, second)
        self.assertEqual(first, third)

    async def test_expired_index_is_loaded_again(self):
        source = CachedInternetArchive(ttl=5)
        with (patch("ancestory.internet_archive.download_ocr", return_value=b"ocr") as download,
              patch("ancestory.internet_archive.parse_ocr", return_value=Archive([page("online")])),
              patch("ancestory.internet_archive.monotonic", return_value=20) as clock):
            await source.search("Минцлов", 3)
            clock.return_value = 24
            await source.search("Минцлов", 3)
            self.assertEqual(1, download.call_count)
            clock.return_value = 25
            await source.search("Минцлов", 3)
            self.assertEqual(2, download.call_count)
