"""A parsed page: what every extraction strategy gets to look at."""

from __future__ import annotations

import codecs
import json
import re
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from functools import cached_property
from typing import Any
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from bs4.element import Tag

from .dates import parse_date
from .models import PUBLISHED, Candidate

# Sites where 03/04/2021 means 3 April even though the page is in English.
_DAY_FIRST_TLDS = {"uk", "ie", "au", "nz", "in", "za", "sg", "mt", "ng", "ke", "pk", "my", "hk"}
# Structured data describing something other than the article itself.
_SKIPPED_KEYS = {
    "author", "comment", "comments", "publisher", "review", "reviews", "itemListElement",
    "mentions", "citation", "isPartOf", "hasPart", "video", "image", "relatedLink",
}  # fmt: skip


def attr(tag: Tag, name: str) -> str:
    """Return an attribute as text, joining multi-valued ones such as class."""
    value = tag.get(name)
    if value is None:
        return ""
    return value.strip() if isinstance(value, str) else " ".join(value)


class Page:
    """Parsed HTML plus the context needed to read the dates in it."""

    def __init__(
        self,
        html: str | bytes | BeautifulSoup,
        url: str | None = None,
        *,
        day_first: bool | None = None,
        now: datetime | None = None,
        min_date: datetime | None = None,
        encoding: str | None = None,
    ) -> None:
        self.url = url
        if isinstance(html, BeautifulSoup):
            self.soup = html
        elif isinstance(html, bytes):
            self.soup = BeautifulSoup(_decode(html, encoding), "lxml")
        else:
            self.soup = BeautifulSoup(html, "lxml")
        self.now = _aware(now or datetime.now(timezone.utc))
        self.min_date = _aware(min_date or datetime(1990, 1, 1))
        self.day_first = self._guess_day_first() if day_first is None else day_first

    @cached_property
    def language(self) -> str | None:
        html = self.soup.find("html")
        value = attr(html, "lang") or attr(html, "xml:lang") if isinstance(html, Tag) else ""
        value = value or self.meta("content-language") or self.meta("og:locale") or ""
        return value.replace("_", "-") or None

    def _guess_day_first(self) -> bool | None:
        language = (self.language or "").lower()
        if language in ("en-us", "en-ph"):
            return False
        if language and language.split("-")[0] != "en":
            return True
        if language.startswith("en-") and language != "en-ca":
            return True
        host = urlsplit(self.url or "").hostname or ""
        return True if host.rsplit(".", 1)[-1] in _DAY_FIRST_TLDS else None

    @cached_property
    def metas(self) -> list[tuple[str, str]]:
        """Every ``<meta>`` as ``(lowercase name, content)``, in page order."""
        found = []
        for tag in self.soup.find_all("meta"):
            content = attr(tag, "content")
            if content:
                for key in ("property", "name", "itemprop", "http-equiv"):
                    if attr(tag, key):
                        found.append((attr(tag, key).lower(), content))
        return found

    def meta(self, *names: str) -> str | None:
        """Return the content of the first of ``names`` present in the page."""
        for name in names:
            for key, content in self.metas:
                if key == name:
                    return content
        return None

    @cached_property
    def json_ld(self) -> list[dict[str, Any]]:
        """Every JSON-LD object about this page, flattened, in page order."""
        nodes: list[dict[str, Any]] = []
        for script in self.soup.find_all("script", type=re.compile(r"ld\+json", re.I)):
            text = re.sub(r"^\s*(?:<!--|//\s*<!\[CDATA\[|<!\[CDATA\[)", "", script.string or "")
            text = re.sub(r"(?:-->|//\s*\]\]>|\]\]>|;)\s*$", "", text)
            try:
                nodes.extend(_walk(json.loads(text, strict=False)))
            except (ValueError, RecursionError):
                continue
        return nodes

    def candidate(
        self,
        value: object,
        confidence: float,
        source: str,
        *,
        kind: str = PUBLISHED,
        relative: bool = False,
    ) -> Iterator[Candidate]:
        """Yield a candidate if ``value`` is, or parses as, a plausible date."""
        date: datetime | None
        if isinstance(value, datetime):
            date = value
        else:
            date = parse_date(
                value, day_first=self.day_first, relative_to=self.now if relative else None
            )
        # A day of slack: a naive date may be from a timezone ahead of ours.
        if date and self.min_date <= _aware(date) <= self.now + timedelta(days=1):
            yield Candidate(date, confidence, kind, source, str(value).strip()[:200])


def _decode(html: bytes, encoding: str | None) -> str | bytes:
    """Decode with the charset the server named, or leave it to be detected."""
    try:
        name = codecs.lookup(encoding or "").name
        # Like browsers, read Latin-1 as its Windows superset.
        return html.decode("cp1252" if name == "iso8859-1" else name)
    except (LookupError, ValueError):
        return html


def _aware(date: datetime) -> datetime:
    return date if date.tzinfo else date.replace(tzinfo=timezone.utc)


def _walk(data: Any) -> Iterator[dict[str, Any]]:
    stack = [data]
    while stack:
        item = stack.pop()
        if isinstance(item, list):
            stack.extend(reversed(item))
        elif isinstance(item, dict):
            yield item
            stack.extend(
                value
                for key, value in reversed(list(item.items()))
                if key not in _SKIPPED_KEYS and isinstance(value, (dict, list))
            )
