"""Find when a web article was published, and how sure we can be about it."""

from __future__ import annotations

import logging
from datetime import datetime

from bs4 import BeautifulSoup

__version__ = "1.0.0"

from .core import extract, extract_async, extract_many, find_candidates
from .dates import date_from_url, parse_date
from .fetch import FetchError
from .listing import discover
from .models import MODIFIED, PUBLISHED, Article, Candidate
from .page import Page
from .strategies import STRATEGIES, register_strategy, unregister_strategy

__all__ = [
    "MODIFIED",
    "PUBLISHED",
    "STRATEGIES",
    "Article",
    "Candidate",
    "FetchError",
    "Page",
    "date_from_url",
    "discover",
    "extract",
    "extractArticlePublishedDate",
    "extractPossibleDate",
    "extract_async",
    "extract_many",
    "find_candidates",
    "parseStrDate",
    "parse_date",
    "register_strategy",
    "unregister_strategy",
]

logging.getLogger(__name__).addHandler(logging.NullHandler())


# The 0.x API, kept so existing code goes on working.


def parseStrDate(dateString: object) -> datetime | None:
    """0.x name of :func:`parse_date`."""
    return parse_date(dateString)


def extractPossibleDate(bsouparsedHTML: BeautifulSoup) -> datetime | None:
    """Return the publication date of already parsed HTML, or ``None``."""
    return extract(html=bsouparsedHTML).published


def extractArticlePublishedDate(
    articleLink: str, html: str | bytes | None = None
) -> datetime | None:
    """Return the publication date of an article, or ``None``.

    Never raises: when the page cannot be downloaded, the date in the URL is
    used if there is one.
    """
    try:
        return extract(articleLink, html).published
    except Exception as error:
        logging.getLogger(__name__).warning("could not read %s: %s", articleLink, error)
        return date_from_url(articleLink)
