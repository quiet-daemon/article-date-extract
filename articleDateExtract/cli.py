"""The ``article-date-extract`` command."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Iterable, Iterator, Sequence
from datetime import datetime
from itertools import islice

from . import __version__
from .core import extract, extract_many
from .dates import parse_date
from .fetch import FetchError
from .listing import discover
from .models import Article
from .strategies import STRATEGIES

_CSV_FIELDS = ["url", "published", "modified", "confidence", "source", "title", "error"]


def _date(text: str) -> datetime:
    date = parse_date(text)
    if date is None:
        raise argparse.ArgumentTypeError(f"not a complete date: {text!r}")
    return date


def _explain(article: Article) -> None:
    """Print an article with every date that was considered."""
    print(article.url or "(no URL)")
    if article.error:
        print(f"  error: {article.error}")
        return
    print(f"  title:     {article.title or '-'}")
    print(f"  published: {article.published or '-'}")
    print(f"  modified:  {article.modified or '-'}")
    if article.archived_url:
        print(f"  archived:  {article.archived_url}")
    for candidate in article.candidates:
        marks = f"{candidate.confidence:.3f}  {candidate.kind:<9}  {candidate.date}"
        print(f"    {marks}  {candidate.source}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="article-date-extract",
        description="Find when web articles were published.",
        epilog="Exits with 1 if any page gave no publication date, or a listing failed.",
    )
    parser.add_argument("urls", nargs="*", metavar="URL", help="pages to download")
    parser.add_argument("-i", "--input", metavar="FILE", help="read URLs from FILE, one per line")
    parser.add_argument(
        "--html", metavar="FILE", help="read a saved page ('-' for stdin); URL is then optional"
    )
    parser.add_argument(
        "-f", "--format", choices=["text", "json", "jsonl", "csv", "explain"], default="text"
    )
    parser.add_argument("--candidates", action="store_true", help="include every date found (JSON)")
    parser.add_argument("--strategy", action="append", choices=list(STRATEGIES), dest="strategies")
    parser.add_argument("--min-confidence", type=float, default=0.3, metavar="0-1")
    parser.add_argument("--day-first", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument(
        "--archive", action="store_true", help="fall back to the Internet Archive (sends it URLs)"
    )
    group = parser.add_argument_group("listing a site's articles")
    group.add_argument(
        "--discover",
        action="store_true",
        help="list the articles of a site, feed or sitemap instead of reading the page",
    )
    group.add_argument("--since", type=_date, metavar="DATE")
    group.add_argument("--until", type=_date, metavar="DATE")
    group.add_argument("--limit", type=int, metavar="N", help="at most N articles per URL")
    parser.add_argument(
        "--delay", type=float, default=0, metavar="SECONDS", help="between requests to one host"
    )
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--timeout", type=float, default=15, metavar="SECONDS")
    parser.add_argument("--version", action="version", version=__version__)
    return parser


def _write(articles: Iterable[Article], style: str, candidates: bool) -> Iterator[Article]:
    """Print articles as they arrive, passing them on."""
    if style == "json":
        everything = list(articles)
        data = [article.to_dict(candidates=candidates) for article in everything]
        print(json.dumps(data, indent=2, ensure_ascii=False))
        yield from everything
        return
    table = csv.DictWriter(sys.stdout, _CSV_FIELDS, extrasaction="ignore")
    if style == "csv":
        table.writeheader()
    for article in articles:
        row = article.to_dict(candidates=candidates)
        if style == "csv":
            table.writerow(row)
        elif style == "jsonl":
            print(json.dumps(row, ensure_ascii=False), flush=True)
        elif style == "explain":
            _explain(article)
        else:
            print(row["published"] or "-", article.url or "-", sep="\t", flush=True)
            if article.error:
                print(f"{article.url}: {article.error}", file=sys.stderr)
        yield article


def _discover(urls: Iterable[str], args: argparse.Namespace) -> Iterator[Article]:
    for url in urls:
        try:
            found = discover(url, since=args.since, until=args.until, timeout=args.timeout)
            yield from islice(found, args.limit)
        except FetchError as error:
            yield Article(url=url, error=str(error))


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("--workers must be at least 1")
    if (args.since or args.until or args.limit is not None) and not args.discover:
        parser.error("--since, --until and --limit need --discover")
    if args.limit is not None and args.limit < 0:
        parser.error("--limit cannot be negative")
    if args.discover and args.html:
        parser.error("--discover and --html do not go together")
    options = {
        "strategies": args.strategies,
        "min_confidence": args.min_confidence,
        "day_first": args.day_first,
    }

    articles: Iterable[Article]
    try:
        if args.html:
            if len(args.urls) > 1 or args.input:
                parser.error("--html takes at most one URL")
            if args.html == "-":
                html = sys.stdin.buffer.read()
            else:
                with open(args.html, "rb") as file:
                    html = file.read()
            articles = [extract(args.urls[0] if args.urls else None, html, **options)]
        else:
            urls = list(args.urls)
            if args.input:
                with open(args.input, encoding="utf-8") as lines:
                    stripped = (line.strip() for line in lines)
                    urls += [line for line in stripped if line and not line.startswith("#")]
            if not urls:
                parser.error("give at least one URL, --input or --html")
            if args.discover:
                articles = _discover(urls, args)
            else:
                articles = extract_many(
                    urls,
                    workers=args.workers,
                    delay=args.delay,
                    timeout=args.timeout,
                    archive=args.archive,
                    **options,
                )
    except OSError as error:
        parser.error(str(error))

    count = failures = 0
    for article in _write(articles, args.format, args.candidates):
        count += 1
        # Listings often lack dates, so there only errors count as failures.
        failures += bool(article.error) if args.discover else article.published is None
    return 1 if failures or not count else 0
