"""The ways of finding a date in a page, and the registry that holds them.

A strategy is a function that takes a :class:`~articleDateExtract.page.Page`
and yields :class:`~articleDateExtract.models.Candidate` objects. Add your own
with :func:`register_strategy`.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator
from urllib.parse import urljoin, urlsplit

from bs4.element import Tag

from .dates import date_from_url
from .models import MODIFIED, PUBLISHED, Candidate
from .page import Page, attr

Strategy = Callable[[Page], Iterable[Candidate]]
STRATEGIES: dict[str, Strategy] = {}


def register_strategy(name: str) -> Callable[[Strategy], Strategy]:
    """Decorator that adds a strategy, or replaces the one with that name."""

    def decorate(function: Strategy) -> Strategy:
        STRATEGIES[name] = function
        return function

    return decorate


def unregister_strategy(name: str) -> None:
    """Remove a strategy. Unknown names are ignored."""
    STRATEGIES.pop(name, None)


ARTICLE_TYPE = re.compile(r"(?:Article|Posting|Report|Review)$")


@register_strategy("json-ld")
def from_json_ld(page: Page) -> Iterator[Candidate]:
    for node in page.json_ld:
        types = node.get("@type") or ""
        names = types if isinstance(types, list) else [types]
        if any(ARTICLE_TYPE.search(str(name)) for name in names):
            weight = 1.0
        elif any("Page" in str(name) for name in names):
            weight = 0.85
        else:
            weight = 0.5
        for key, confidence, kind in (
            ("datePublished", 0.97, PUBLISHED),
            ("dateCreated", 0.8, PUBLISHED),
            ("uploadDate", 0.7, PUBLISHED),
            ("dateModified", 0.95, MODIFIED),
        ):
            value = node.get(key)
            value = value[0] if isinstance(value, list) and value else value
            yield from page.candidate(value, confidence * weight, f"json-ld:{key}", kind=kind)


_META_PUBLISHED = {
    "article:published_time": 0.95, "og:article:published_time": 0.95, "article:published": 0.93,
    "og:published_time": 0.92, "datepublished": 0.92, "article.published": 0.92,
    "published-date": 0.9, "publishdate": 0.9, "publish-date": 0.9, "publish_date": 0.9,
    "published_date": 0.9, "published_time": 0.9, "date_published": 0.9, "pubdate": 0.9,
    "bt:pubdate": 0.9, "parsely-pub-date": 0.9, "sailthru.date": 0.88,
    "article_date_original": 0.88, "cxenseparse:recs:publishtime": 0.88,
    "cxenseparse:publishtime": 0.88, "citation_publication_date": 0.88,
    "citation_online_date": 0.88, "citation_date": 0.86, "dc.date.issued": 0.88,
    "dcterms.issued": 0.88, "dcterms.date": 0.82, "dc.date": 0.82, "dcterms.created": 0.8,
    "dc.date.created": 0.8, "article.created": 0.8, "datecreated": 0.8, "date": 0.75,
    "timestamp": 0.7,
}  # fmt: skip
_META_MODIFIED = {
    "article:modified_time": 0.95, "og:updated_time": 0.85, "datemodified": 0.9,
    "article.updated": 0.9, "dcterms.modified": 0.88, "dc.date.modified": 0.88,
    "last-modified": 0.7, "lastmod": 0.7, "revised": 0.7,
}  # fmt: skip


@register_strategy("meta")
def from_meta(page: Page) -> Iterator[Candidate]:
    for name, content in page.metas:
        if name in _META_PUBLISHED:
            yield from page.candidate(content, _META_PUBLISHED[name], f"meta:{name}")
        elif name in _META_MODIFIED:
            yield from page.candidate(content, _META_MODIFIED[name], f"meta:{name}", kind=MODIFIED)
        elif name in ("og:image", "image"):
            yield from page.candidate(date_from_url(content), 0.35, f"meta:{name}")


# Parts of a page whose dates belong to other articles, or to comments.
_ASIDE = re.compile(
    r"(?:^|[\s_-])(?:comments?|related|recommend\w*|sidebar|widget|footer|trending|"
    r"most-?read|more-?(?:news|stories)|teasers?|carousel|copyright)(?:$|[\s_-])",
    re.IGNORECASE,
)
_UPDATED = re.compile(r"updat|modif|revis", re.IGNORECASE)
_PUBLISHED = re.compile(r"publi|posted|pub-?date|entry-date|dateline|byline", re.IGNORECASE)


def _in_aside(tag: Tag) -> bool:
    for parent in [tag, *tag.parents]:
        if parent.name in ("body", "html"):
            return False
        if parent.name in ("aside", "footer", "nav"):
            return True
        if _ASIDE.search(f"{attr(parent, 'class')} {attr(parent, 'id')}"):
            return True
    return False


def _links_elsewhere(page: Page, tag: Tag) -> bool:
    """Whether a date is inside a link to another article, as in a teaser."""
    link = tag.find_parent("a", href=True)
    if link is None or "bookmark" in attr(link, "rel"):  # rel=bookmark is a permalink
        return False
    own = {urlsplit(url).path.rstrip("/") for url in (page.url, page.meta("og:url")) if url}
    return urlsplit(urljoin(page.url or "", attr(link, "href"))).path.rstrip("/") not in own


def _is_update(tag: Tag) -> bool:
    label = f"{attr(tag, 'class')} {attr(tag, 'itemprop')} {tag.get_text(' ')[:80]}"
    previous = tag.previous_sibling
    if isinstance(previous, str):
        label += previous[-40:]
    return bool(_UPDATED.search(label)) and not _PUBLISHED.search(label)


@register_strategy("html")
def from_html(page: Page) -> Iterator[Candidate]:
    """Microdata, ``<time>`` and elements whose class or id suggests a date."""
    for tag in page.soup.find_all(itemprop=re.compile(r"^date(Published|Created|Modified)$", re.I)):
        if tag.name == "meta" or _in_aside(tag):
            continue  # <meta> is handled by from_meta
        name = attr(tag, "itemprop")
        kind = MODIFIED if name.lower() == "datemodified" else PUBLISHED
        value = attr(tag, "content") or attr(tag, "datetime") or tag.get_text(" ")
        yield from page.candidate(value, 0.88, f"html:itemprop={name}", kind=kind)

    for tag in page.soup.find_all("time", limit=40):
        kind = MODIFIED if _is_update(tag) else PUBLISHED
        if _in_aside(tag) or _links_elsewhere(page, tag):
            confidence = 0.2
        elif tag.has_attr("pubdate") or _PUBLISHED.search(attr(tag, "class")):
            confidence = 0.85
        elif tag.find_parent(["article", "header", "main"]):
            confidence = 0.75
        else:
            confidence = 0.6
        for value in (attr(tag, "datetime"), tag.get_text(" ")):
            found = list(page.candidate(value, confidence, "html:time", kind=kind, relative=True))
            if found:
                yield from found
                break

    pattern = re.compile(
        r"(?:^|[\s_-])(?:(?:pub|publish|published|article|post|posted|entry|story|news)[_-]?"
        r"(?:date|time|on)|pubdate|date|datetime|dateline|timestamp|published|posted|decided|"
        r"byline)(?:$|[\s_-])|(?:publish|article|post|entry)(?:ed)?(?:Date|Time)",
    )
    names = ["span", "p", "div", "li", "small", "abbr", "em", "td", "dd"]
    for key in ("class", "id"):
        for tag in page.soup.find_all(names, attrs={key: True}, limit=3000):
            if not pattern.search(attr(tag, key)):
                continue
            text = attr(tag, "title") if tag.name == "abbr" else ""
            text = text or tag.get_text(" ", strip=True)
            if len(text) > 200:
                continue
            kind = MODIFIED if _is_update(tag) else PUBLISHED
            confidence = 0.2 if _in_aside(tag) or _links_elsewhere(page, tag) else 0.6
            yield from page.candidate(text, confidence, f"html:{key}", kind=kind, relative=True)


_SCRIPT_DATE = re.compile(
    r"""\\?["'](date_?published|published_?(?:at|date|time|on)|publish_?(?:date|time)|"""
    r"""publication_?date|first_?published(?:_?(?:at|date))?|pub_?date|"""
    r"""date_?modified|modified_?(?:at|date)|updated_?at)\\?["']\s*:\s*"""
    r"""(?:\\?["']([^"'\\]{8,40})\\?["']|(\d{10}(?:\d{3})?)\b)""",
    re.IGNORECASE,
)


@register_strategy("script")
def from_script(page: Page) -> Iterator[Candidate]:
    """Data embedded for JavaScript apps, such as Next.js page props."""
    seen = 0
    for script in page.soup.find_all("script"):
        if "ld+json" in attr(script, "type").lower():
            continue
        for match in _SCRIPT_DATE.finditer(script.string or ""):
            kind = MODIFIED if re.match(r"date_?mod|mod|upd", match[1], re.I) else PUBLISHED
            source = f"script:{match[1]}"
            yield from page.candidate(match[2] or match[3], 0.55, source, kind=kind)
            seen += 1
            if seen >= 20:
                return


@register_strategy("text")
def from_text(page: Page) -> Iterator[Candidate]:
    """Visible phrases such as "Published on 26 November 2015"."""
    label = re.compile(
        r"\b(published|posted|first published|publié|publicado|veröffentlicht|pubblicato|"
        r"last updated|updated|опубликовано)\b",
        re.IGNORECASE,
    )
    for text in page.soup.find_all(string=label, limit=20):
        parent = text.parent
        if parent is None or parent.name in ("script", "style", "title", "a") or _in_aside(parent):
            continue
        match = label.search(text)
        if match is None:
            continue
        # The date itself is often in a child or sibling element.
        block = parent.get_text(" ", strip=True)
        tail = block[block.find(match[0]) :][:70]
        kind = MODIFIED if "updated" in match[0].lower() else PUBLISHED
        yield from page.candidate(tail, 0.5, "text", kind=kind, relative=True)


@register_strategy("url")
def from_url(page: Page) -> Iterator[Candidate]:
    for url in (page.url, page.meta("og:url")):
        if url:
            found = list(page.candidate(date_from_url(url), 0.7, "url"))
            if found:
                yield from found
                return
