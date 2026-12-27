"""Finding a site's articles through its feeds and sitemaps."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from datetime import datetime
from typing import Any
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from lxml import etree

from .dates import parse_date
from .fetch import FetchError, fetch
from .models import Article
from .page import _aware, attr

_FEED_TYPES = re.compile(r"application/(?:rss|atom)\+xml", re.I)
_MAX_SITEMAPS = 50


def _parse_xml(body: bytes) -> Any:
    """Return the root element, or ``None`` if this is not a feed or sitemap."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=True)
    try:
        root = etree.fromstring(body.lstrip(), parser)
    except (etree.XMLSyntaxError, ValueError):
        return None
    known = ("rss", "feed", "rdf", "urlset", "sitemapindex")
    return root if root is not None and _name(root).lower() in known else None


def _name(element: Any) -> str:
    return etree.QName(element).localname if isinstance(element.tag, str) else ""


def _texts(element: Any) -> dict[str, str]:
    """The text of every descendant by local name, keeping the first of each."""
    found: dict[str, str] = {}
    for child in element.iterdescendants():
        text = " ".join((child.text or "").split())
        if text:
            found.setdefault(_name(child), text)
    return found


def _article(
    url: str, texts: Mapping[str, str], published: str | None, modified: str | None, source: str
) -> Article:
    date = parse_date(published)
    return Article(
        url=url,
        published=date,
        modified=parse_date(modified),
        confidence=0.9 if date else 0.0,
        source=source if date else None,
        title=texts.get("title"),
    )


def _from_feed(root: Any, base: str) -> Iterator[Article]:
    for item in root.iter("{*}item", "{*}entry"):
        texts = _texts(item)
        link = texts.get("link")
        if not link:  # Atom keeps the address in an attribute
            links = [e for e in item.iterchildren("{*}link") if e.get("href")]
            links.sort(key=lambda e: e.get("rel", "alternate") != "alternate")
            link = links[0].get("href") if links else None
        if not link:
            continue
        published = texts.get("pubDate") or texts.get("published") or texts.get("date")
        article = _article(urljoin(base, link), texts, published, texts.get("updated"), "feed")
        # Atom authors are <author><name>. RSS has <author> or <dc:creator>.
        author = texts.get("name") or texts.get("creator") or texts.get("author")
        article.authors = [author] if author else []
        yield article


def _from_sitemap(root: Any, base: str) -> Iterator[Article]:
    for item in root.iterchildren("{*}url"):
        texts = _texts(item)
        if "loc" in texts:
            published, modified = texts.get("publication_date"), texts.get("lastmod")
            yield _article(urljoin(base, texts["loc"]), texts, published, modified, "sitemap")


def _entry_points(url: str, body: bytes, options: Mapping[str, Any]) -> list[str]:
    """The feeds a page links to, or else the site's sitemaps."""
    soup = BeautifulSoup(body, "lxml")
    feeds = [
        urljoin(url, attr(link, "href"))
        for link in soup.find_all("link", type=_FEED_TYPES, href=True)
        if "/comments/" not in attr(link, "href")
    ]
    if feeds:
        return feeds
    root = "{0.scheme}://{0.netloc}".format(urlsplit(url))
    try:
        robots = fetch(root + "/robots.txt", **options).body.decode("utf-8", "replace")
    except FetchError:
        robots = ""
    listed = re.findall(r"^\s*sitemap:\s*(\S+)", robots, re.I | re.M)
    return [urljoin(root, address) for address in listed] or [root + "/sitemap.xml"]


def discover(
    url: str,
    *,
    since: datetime | None = None,
    until: datetime | None = None,
    timeout: float = 15,
    headers: Mapping[str, str] | None = None,
    retries: int = 1,
) -> Iterator[Article]:
    """Yield the articles listed by a site, feed or sitemap.

    ``url`` can be an RSS or Atom feed, a sitemap, or an ordinary page. For a
    page, the feeds it links to are used, or else the site's sitemaps.

    Articles have the dates and titles given in the listing. Their pages are
    not downloaded, so pass their URLs to :func:`extract_many` for the rest.

    :param since: only articles published, or failing that modified, from then
        on. Articles without any date are then left out.
    :param until: the same, for articles before then.
    :raises FetchError: if ``url`` cannot be downloaded or lists nothing.
    """
    options = {"timeout": timeout, "headers": headers, "retries": retries}
    first = fetch(url, **options)  # type: ignore[arg-type]
    root = _parse_xml(first.body)
    queue: list[str] = []
    documents = []
    if root is None:
        queue = _entry_points(first.url, first.body, options)
    else:
        documents.append((first.url, root))

    visited, seen = {url, first.url}, set()
    error: FetchError | None = None
    understood = root is not None
    while documents or queue:
        if not documents:
            address = queue.pop(0)
            if address in visited or len(visited) > _MAX_SITEMAPS:
                continue
            visited.add(address)
            try:
                reply = fetch(address, **options)  # type: ignore[arg-type]
            except FetchError as problem:
                error = problem
                continue
            root = _parse_xml(reply.body)
            if root is None:
                continue
            understood = True
            documents.append((reply.url, root))
        base, root = documents.pop()
        kind = _name(root).lower()
        if kind == "sitemapindex":
            for item in root.iterchildren("{*}sitemap"):
                texts = _texts(item)
                changed = parse_date(texts.get("lastmod"))
                stale = since and changed and _aware(changed) < _aware(since)
                if "loc" in texts and not stale:
                    queue.append(urljoin(base, texts["loc"]))
            continue
        for article in (_from_sitemap if kind == "urlset" else _from_feed)(root, base):
            date = article.published or article.modified
            if (since or until) and date is None:
                continue
            if since and date and _aware(date) < _aware(since):
                continue
            if until and date and _aware(date) >= _aware(until):
                continue
            if article.url not in seen:
                seen.add(article.url)
                yield article
    if not understood:
        raise error or FetchError(f"no feed or sitemap found for {url}")
