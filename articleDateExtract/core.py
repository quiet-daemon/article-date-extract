"""Combining strategies into one answer."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Iterable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date as Date
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from .archive import fetch_archived
from .fetch import FetchError, fetch
from .metadata import extract_metadata
from .models import MODIFIED, PUBLISHED, Article, Candidate
from .page import Page
from .strategies import STRATEGIES

logger = logging.getLogger("articleDateExtract")


def _days(date: datetime) -> set[Date]:
    """The calendar days a date can be written as: its own, and the UTC one."""
    return {date.date(), date.astimezone(timezone.utc).date()} if date.tzinfo else {date.date()}


def _rank(candidates: list[Candidate], kind: str) -> list[Candidate]:
    """Sort best first, raising the confidence of days several strategies agree on."""
    chosen = [c for c in candidates if c.kind == kind]
    ranked = []
    for candidate in chosen:
        days = _days(candidate.date)
        own = candidate.source.split(":")[0]
        agreeing = {c.source.split(":")[0] for c in chosen if days & _days(c.date)} - {own}
        boost = 1 - (1 - candidate.confidence) * 0.7 ** len(agreeing)
        ranked.append(replace(candidate, confidence=round(boost, 3)))
    # sorted() is stable, so equally good candidates stay in page order.
    return sorted(ranked, key=lambda c: -c.confidence)


def check_strategies(names: Iterable[str]) -> None:
    unknown = [name for name in names if name not in STRATEGIES]
    if unknown:
        raise ValueError(f"unknown strategies: {', '.join(unknown)}")


def find_candidates(page: Page, strategies: Iterable[str] | None = None) -> list[Candidate]:
    """Run strategies over a page and return every date found, best first."""
    names = list(STRATEGIES) if strategies is None else list(strategies)
    check_strategies(names)
    found: list[Candidate] = []
    for name in names:
        try:
            for candidate in STRATEGIES[name](page):
                found.append(replace(candidate, source=candidate.source or name))
        except Exception:
            # One strategy tripping over odd markup must not lose the others.
            logger.warning("strategy %r failed on %s", name, page.url, exc_info=True)
    return _rank(found, PUBLISHED) + _rank(found, MODIFIED)


def extract(
    url: str | None = None,
    html: str | bytes | BeautifulSoup | None = None,
    *,
    strategies: Iterable[str] | None = None,
    min_confidence: float = 0.3,
    day_first: bool | None = None,
    now: datetime | None = None,
    min_date: datetime | None = None,
    timeout: float = 15,
    headers: Mapping[str, str] | None = None,
    retries: int = 1,
    archive: bool = False,
) -> Article:
    """Extract dates and metadata from a page.

    Give a ``url`` to download, or ``html`` you already have. Passing both
    avoids the download and still lets the URL count as evidence.

    :param strategies: names of the strategies to use, by default all.
    :param min_confidence: ignore dates less certain than this (0 to 1).
    :param day_first: how to read dates like 03/04/2021. By default this is
        guessed from the page's language and domain.
    :param now: when the page was downloaded, if not just now. Relative dates
        count back from it, and later dates are rejected.
    :param min_date: reject dates before this, by default 1990.
    :param archive: if the page is gone or has no publication date, use its
        oldest copy in the Internet Archive. This sends the URL to archive.org.
    :raises FetchError: if the page cannot be downloaded.
    """
    if html is not None:
        page = Page(html, url, day_first=day_first, now=now, min_date=min_date)
        return _read(page, url, strategies, min_confidence)
    if url is None:
        raise ValueError("give a url, html, or both")

    article = None
    try:
        response = fetch(url, timeout=timeout, headers=headers, retries=retries)
        page = Page(
            response.body,
            response.url,
            day_first=day_first,
            now=now,
            min_date=min_date,
            encoding=response.encoding,
        )
        article = _read(page, url, strategies, min_confidence)
    except FetchError:
        if not archive:
            raise
        try:
            return _read_archived(url, strategies, min_confidence, day_first, min_date, timeout)
        except FetchError as error:
            logger.info("no archived copy of %s: %s", url, error)
        raise
    if archive and article.published is None:
        try:
            old = _read_archived(url, strategies, min_confidence, day_first, min_date, timeout)
        except FetchError as error:
            logger.info("no archived copy of %s: %s", url, error)
        else:
            return old if old.published else article
    return article


def _read_archived(
    url: str,
    strategies: Iterable[str] | None,
    min_confidence: float,
    day_first: bool | None,
    min_date: datetime | None,
    timeout: float,
) -> Article:
    response, address, taken = fetch_archived(url, timeout=timeout)
    page = Page(
        response.body,
        url,
        day_first=day_first,
        now=taken,  # The page cannot be newer than its copy.
        min_date=min_date,
        encoding=response.encoding,
    )
    return replace(_read(page, url, strategies, min_confidence), archived_url=address)


def _read(
    page: Page, url: str | None, strategies: Iterable[str] | None, min_confidence: float
) -> Article:
    """Pick the best dates of a page and add the metadata."""
    candidates = find_candidates(page, strategies)
    usable = [c for c in candidates if c.confidence >= min_confidence]
    published = next((c for c in usable if c.kind == PUBLISHED), None)
    modified = next((c for c in usable if c.kind == MODIFIED), None)
    if published and modified and max(_days(modified.date)) < min(_days(published.date)):
        modified = None  # A page cannot change before it exists.

    return Article(
        url=url,
        published=published.date if published else None,
        modified=modified.date if modified else None,
        confidence=published.confidence if published else 0.0,
        source=published.source if published else None,
        candidates=candidates,
        **extract_metadata(page),
    )


async def extract_async(
    url: str | None = None, html: str | bytes | BeautifulSoup | None = None, **options: Any
) -> Article:
    """:func:`extract` for asyncio, run in a thread so it does not block."""
    return await asyncio.to_thread(extract, url, html, **options)


class _Pace:
    """Spaces out the requests to each host."""

    def __init__(self, delay: float) -> None:
        self.delay = delay
        self.next: dict[str, float] = {}
        self.lock = threading.Lock()

    def wait(self, url: str) -> None:
        if self.delay <= 0:
            return
        host = urlsplit(url).netloc.lower()
        with self.lock:
            now = time.monotonic()
            start = max(now, self.next.get(host, now))
            self.next[host] = start + self.delay
        time.sleep(start - now)


def extract_many(
    urls: Iterable[str], *, workers: int = 8, delay: float = 0, **options: Any
) -> Iterator[Article]:
    """Extract many pages in parallel, yielding results in input order.

    A page that fails gives an :class:`Article` with ``error`` set.

    :param delay: seconds between the starts of requests to the same host.
    :param options: passed on to :func:`extract`.
    """
    pace = _Pace(delay)

    def one(url: str) -> Article:
        try:
            pace.wait(url)
            return extract(url, **options)
        except (FetchError, ValueError) as error:
            return Article(url=url, error=str(error))

    if options.get("strategies") is not None:
        options["strategies"] = list(options["strategies"])  # Used once per page.
        check_strategies(options["strategies"])
    with ThreadPoolExecutor(max_workers=workers) as pool:
        yield from pool.map(one, urls)
