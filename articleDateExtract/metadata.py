"""Title, authors and other facts about the article."""

from __future__ import annotations

from html import unescape
from typing import Any
from urllib.parse import urljoin

from bs4.element import Tag

from .page import Page, attr
from .strategies import ARTICLE_TYPE


def _clean(value: object) -> str | None:
    # JSON-LD often holds HTML entities, which the HTML parser leaves alone.
    text = " ".join(unescape(value).split()) if isinstance(value, str) else ""
    return text or None


def _names(value: Any) -> list[str]:
    """Names from a JSON-LD author: a string, an object, or a list of either."""
    names = []
    for item in value if isinstance(value, list) else [value]:
        name = item.get("name") if isinstance(item, dict) else item
        for part in name if isinstance(name, list) else [name]:
            text = _clean(part)
            if text and not text.startswith(("http://", "https://")):
                names.append(text)
    return names


def _keywords(value: Any) -> list[str]:
    """Keywords from a list, or from text separated by commas."""
    items = value if isinstance(value, list) else [value]
    parts = [part for item in items if isinstance(item, str) for part in item.split(",")]
    return list(dict.fromkeys(text for text in map(_clean, parts) if text))


def _image(value: Any) -> str | None:
    value = value[0] if isinstance(value, list) and value else value
    return _clean(value.get("url") if isinstance(value, dict) else value)


def _article_node(page: Page) -> dict[str, Any]:
    for node in page.json_ld:
        types = node.get("@type") or ""
        for name in types if isinstance(types, list) else [types]:
            if ARTICLE_TYPE.search(str(name)):
                return node
    return {}


def extract_metadata(page: Page) -> dict[str, Any]:
    """Return the metadata fields of :class:`~articleDateExtract.Article`."""
    node = _article_node(page)

    heading = page.soup.find("h1") or page.soup.find("title")
    title = (
        _clean(node.get("headline"))
        or _clean(page.meta("og:title", "twitter:title"))
        or (_clean(heading.get_text(" ")) if heading else None)
    )

    authors = _names(node.get("author"))
    if not authors:
        wanted = ("author", "article:author", "citation_author", "dc.creator", "parsely-author")
        for name in wanted:
            authors = _names([content for key, content in page.metas if key == name])
            if authors:
                break
    if not authors:
        links = page.soup.find_all("a", rel="author", limit=5)
        authors = _names([link.get_text(" ") for link in links])

    section = node.get("articleSection")
    section = section[0] if isinstance(section, list) and section else section
    tags = [content for key, content in page.metas if key == "article:tag"]
    keywords = _keywords(node.get("keywords")) or _keywords(tags)
    keywords = keywords or _keywords(page.meta("news_keywords", "keywords"))

    publisher = node.get("publisher")
    canonical = page.soup.find("link", rel="canonical")
    canonical_url = attr(canonical, "href") if isinstance(canonical, Tag) else ""
    canonical_url = canonical_url or page.meta("og:url") or ""
    image = page.meta("og:image", "twitter:image") or _image(node.get("image"))
    base = page.url or ""

    return {
        "title": title,
        "authors": list(dict.fromkeys(authors)),
        "description": _clean(page.meta("og:description", "description"))
        or _clean(node.get("description")),
        "site_name": _clean(page.meta("og:site_name"))
        or (_clean(publisher.get("name")) if isinstance(publisher, dict) else None),
        "language": page.language,
        "section": _clean(section) or _clean(page.meta("article:section")),
        "keywords": keywords,
        "image": urljoin(base, image) if image else None,
        "canonical_url": urljoin(base, canonical_url) if canonical_url else None,
    }
