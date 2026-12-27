# Contributing

The most useful contribution is a page that gives the wrong date. Open an issue
with its URL and the output of `article-date-extract --format explain URL`.

## Setup

```bash
git clone https://github.com/quiet-daemon/article-date-extract.git
cd article-date-extract
uv run pytest
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

Tests must not use the internet. Reduce a page to the few lines of HTML that
matter and add them to `tests/test_extract.py`.

## Where things are

| File | Purpose |
| --- | --- |
| `strategies.py` | Finds dates in a page. Most fixes belong here |
| `dates.py` | Turns text into dates. Add month names here |
| `core.py` | Ranks the dates and has the main functions |
| `page.py` | The parsed page that strategies work with |
| `metadata.py` | Title, authors and so on |
| `listing.py` | Feeds and sitemaps |
| `archive.py`, `fetch.py` | Downloading |
| `cli.py` | The command |

A wrong date is worse than none. When adding a pattern, also add a test for
something similar that must not match.

## Releasing

1. Update `__version__` in `articleDateExtract/__init__.py` and `CHANGELOG.md`.
2. Publish a GitHub release. The `publish.yml` workflow uploads it to PyPI. This
   needs a trusted publisher, set up once in the PyPI project's settings.
