"""Result types returned by the public API."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

PUBLISHED = "published"
MODIFIED = "modified"


@dataclass(frozen=True)
class Candidate:
    """One date found in a page, and where it came from."""

    date: datetime
    confidence: float
    kind: str = PUBLISHED
    source: str = ""
    raw: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date.isoformat(),
            "kind": self.kind,
            "confidence": self.confidence,
            "source": self.source,
            "raw": self.raw,
        }


@dataclass
class Article:
    """Everything extracted from one page.

    ``archived_url`` is set if the Internet Archive had to supply the page.

    ``error`` is only set by :func:`extract_many`, which reports a page that
    could not be fetched instead of raising.
    """

    url: str | None = None
    published: datetime | None = None
    modified: datetime | None = None
    confidence: float = 0.0
    source: str | None = None
    title: str | None = None
    authors: list[str] = field(default_factory=list)
    description: str | None = None
    site_name: str | None = None
    language: str | None = None
    image: str | None = None
    canonical_url: str | None = None
    section: str | None = None
    keywords: list[str] = field(default_factory=list)
    archived_url: str | None = None
    candidates: list[Candidate] = field(default_factory=list)
    error: str | None = None

    def to_dict(self, *, candidates: bool = False) -> dict[str, Any]:
        """Return a JSON-serialisable dict, with ISO 8601 dates."""
        data: dict[str, Any] = {
            "url": self.url,
            "published": self.published.isoformat() if self.published else None,
            "modified": self.modified.isoformat() if self.modified else None,
            "confidence": self.confidence,
            "source": self.source,
            "title": self.title,
            "authors": list(self.authors),
            "description": self.description,
            "site_name": self.site_name,
            "language": self.language,
            "image": self.image,
            "canonical_url": self.canonical_url,
            "section": self.section,
            "keywords": list(self.keywords),
            "archived_url": self.archived_url,
            "error": self.error,
        }
        if candidates:
            data["candidates"] = [c.to_dict() for c in self.candidates]
        return data
