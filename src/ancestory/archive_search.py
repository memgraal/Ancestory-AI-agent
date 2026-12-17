"""Concurrent search across configured archives with bounded partial results."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from itertools import zip_longest

from pydantic import BaseModel

from ancestory.archive import ArchivePage

logger = logging.getLogger(__name__)


class ArchiveSearchResult(BaseModel):
    pages: list[ArchivePage]
    checked: list[str]
    unavailable: list[str]
    blocked: list[str] = []


@dataclass(frozen=True)
class SearchSource:
    label: str
    timeout: float
    search: Callable[[str, int], Awaitable[list[ArchivePage]]]


class ParallelArchiveSearch:
    def __init__(self, sources: list[SearchSource]) -> None:
        self.sources = sources

    async def search(self, query: str, limit: int, *, budget: int = 8) -> ArchiveSearchResult:
        limit = max(1, min(budget, limit))

        async def run(source: SearchSource) -> list[ArchivePage] | None:
            try:
                pages = await asyncio.wait_for(source.search(query, min(limit, 8)), timeout=source.timeout)
                logger.info("source=%s matches=%s", source.label, len(pages))
                return pages
            except Exception as error:
                logger.warning("source=%s search_error=%s", source.label, type(error).__name__)
                return None

        results = await asyncio.gather(*(run(source) for source in self.sources))
        checked, unavailable, groups = [], [], []
        for source, pages in zip(self.sources, results):
            if pages is None:
                unavailable.append(source.label)
            else:
                checked.append(source.label)
                groups.append(pages)

        # Alternate providers so one result list cannot consume the entire budget.
        unique: dict[str, ArchivePage] = {}
        for row in zip_longest(*groups):
            for page in row:
                if page is not None:
                    unique.setdefault(page.url or page.id, page)
                    if len(unique) == limit:
                        return ArchiveSearchResult(pages=list(unique.values()), checked=checked, unavailable=unavailable)
        return ArchiveSearchResult(pages=list(unique.values()), checked=checked, unavailable=unavailable)
