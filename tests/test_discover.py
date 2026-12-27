"""Feeds, sitemaps, the Internet Archive and pacing, with canned responses."""

import asyncio
import gzip
import json
import sys
import time
from datetime import datetime, timezone

import pytest

from articleDateExtract import FetchError, discover, extract, extract_async, extract_many
from articleDateExtract import archive as archive_module
from articleDateExtract import core as core_module
from articleDateExtract.cli import main
from articleDateExtract.fetch import Response

RSS = b"""<?xml version="1.0"?>
<rss xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><title>Site</title>
<link>https://x.com</link>
<item><title>One</title><link>https://x.com/1</link><dc:creator>Ann</dc:creator>
<pubDate>Thu, 26 Nov 2015 06:42:00 GMT</pubDate></item>
<item><title>Two</title><link>/2</link><pubDate>Fri, 27 Nov 2015 06:42:00 GMT</pubDate></item>
<item><title>Undated</title><link>/3</link></item></channel></rss>"""
ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><title>S</title><entry><title>One</title>
<link rel="self" href="/self"/><link href="/1"/><published>2015-11-26T00:00:00Z</published>
<updated>2015-11-28T00:00:00Z</updated><author><name>Ann</name></author></entry></feed>"""
INDEX = b"""<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<sitemap><loc>https://x.com/old.xml</loc><lastmod>2010-01-01</lastmod></sitemap>
<sitemap><loc>https://x.com/new.xml.gz</loc><lastmod>2015-12-01</lastmod></sitemap>
<sitemap><loc>https://x.com/index.xml</loc></sitemap></sitemapindex>"""
URLSET = b"""<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
<url><loc>https://x.com/a</loc><lastmod>2015-11-29</lastmod></url>
<url><loc>https://x.com/b</loc><news:news><news:publication_date>2015-11-26</news:publication_date>
<news:title>B</news:title></news:news></url></urlset>"""


@pytest.fixture
def web(monkeypatch):
    """A fake web: fill the dict with URL -> body."""
    pages, asked = {}, []

    def fake(url, **options):
        asked.append(url)
        if url not in pages:
            raise FetchError("HTTP 404 Not Found")
        return Response(url, pages[url])

    monkeypatch.setattr(sys.modules["articleDateExtract.listing"], "fetch", fake)
    monkeypatch.setattr(archive_module, "fetch", fake)
    monkeypatch.setattr(core_module, "fetch", fake)
    pages["asked"] = asked
    return pages


def test_rss(web):
    web["https://x.com/rss"] = RSS
    one, two, undated = discover("https://x.com/rss")
    assert (one.url, one.title, one.authors) == ("https://x.com/1", "One", ["Ann"])
    assert one.published == datetime(2015, 11, 26, 6, 42, tzinfo=timezone.utc)
    assert two.url == "https://x.com/2"
    assert undated.published is None
    since = list(discover("https://x.com/rss", since=datetime(2015, 11, 27)))
    assert [a.title for a in since] == ["Two"]
    until = list(discover("https://x.com/rss", until=datetime(2015, 11, 27)))
    assert [a.title for a in until] == ["One"]


def test_atom(web):
    web["https://x.com/atom"] = ATOM
    (article,) = discover("https://x.com/atom")
    assert (article.url, article.authors) == ("https://x.com/1", ["Ann"])
    assert article.published.day == 26
    assert article.modified.day == 28


def test_page_with_feed_link(web):
    web["https://x.com/"] = b'<link rel="alternate" type="application/rss+xml" href="/rss">'
    web["https://x.com/rss"] = RSS
    assert len(list(discover("https://x.com/"))) == 3


def test_page_with_sitemap(web):
    web["https://x.com/"] = b"<p>hello</p>"
    web["https://x.com/robots.txt"] = b"User-agent: *\nSitemap: https://x.com/index.xml\n"
    web["https://x.com/index.xml"] = INDEX
    web["https://x.com/new.xml.gz"] = URLSET
    a, b = discover("https://x.com/", since=datetime(2015, 1, 1))
    assert (a.published, a.modified) == (None, datetime(2015, 11, 29))
    assert (b.published, b.title) == (datetime(2015, 11, 26), "B")
    assert "https://x.com/old.xml" not in web["asked"]
    assert web["asked"].count("https://x.com/index.xml") == 1


def test_nothing_to_discover(web):
    web["https://x.com/"] = b"<p>hello</p>"
    with pytest.raises(FetchError):
        list(discover("https://x.com/"))


def test_entities_are_not_expanded(web, tmp_path):
    secret = tmp_path / "secret"
    secret.write_text("SECRET")
    web["https://x.com/rss"] = (
        f'<!DOCTYPE rss [<!ENTITY e SYSTEM "file://{secret}">]><rss><channel><item>'
        "<title>&e;</title><link>/1</link></item></channel></rss>"
    ).encode()
    (article,) = discover("https://x.com/rss")
    assert "SECRET" not in (article.title or "")


def _archive(web, url, page):
    query = "https://archive.org/wayback/available?url=https%3A%2F%2Fx.com%2Fgone&timestamp=1996"
    assert url == "https://x.com/gone"
    closest = {
        "timestamp": "20160107111716",
        "url": f"http://web.archive.org/web/20160107111716/{url}",
    }
    web[query] = json.dumps({"archived_snapshots": {"closest": closest}}).encode()
    web[f"https://web.archive.org/web/20160107111716id_/{url}"] = page


@pytest.mark.parametrize("live", [None, b"<p>We moved</p>"])
def test_archive(web, live):
    url = "https://x.com/gone"
    if live:
        web[url] = live
    _archive(web, url, b'<time class="published">2 days ago</time>')
    article = extract(url, archive=True)
    assert article.published.date() == datetime(2016, 1, 5).date()
    assert article.archived_url == f"https://web.archive.org/web/20160107111716/{url}"


def test_archive_is_only_asked_when_wanted(web):
    with pytest.raises(FetchError, match="404"):
        extract("https://x.com/gone")
    web["https://x.com/ok"] = b'<meta name="date" content="2015-11-26">'
    assert extract("https://x.com/ok", archive=True).archived_url is None
    assert not [url for url in web["asked"] if "archive.org" in url]


@pytest.mark.parametrize("reply", [None, b"<html>Offline</html>", b'{"archived_snapshots": {}}'])
def test_archive_without_a_copy_reports_the_original_error(web, reply):
    if reply:
        _archive(web, "https://x.com/gone", b"")
        web[next(url for url in web if "available" in url)] = reply
    with pytest.raises(FetchError, match="404"):
        extract("https://x.com/gone", archive=True)


def test_async(web):
    web["https://x.com/ok"] = b'<meta name="date" content="2015-11-26">'
    assert asyncio.run(extract_async("https://x.com/ok")).published == datetime(2015, 11, 26)


def test_delay_is_per_host(web):
    start = time.monotonic()
    list(extract_many(["https://a.com/1", "https://b.com/1"], delay=5))
    assert time.monotonic() - start < 4
    start = time.monotonic()
    list(extract_many(["https://a.com/1", "https://a.com/2", "https://a.com/3"], delay=0.1))
    assert time.monotonic() - start >= 0.19


def test_many_accepts_an_iterator_of_strategies(web):
    web["https://x.com/ok"] = b'<meta name="date" content="2015-11-26">'
    results = extract_many(["https://x.com/ok"] * 3, strategies=iter(["meta"]))
    assert all(article.published for article in results)
    with pytest.raises(ValueError):
        list(extract_many(["https://x.com/ok"], strategies=["nope"]))


def test_cli_discover(web, capsys):
    web["https://x.com/rss"] = RSS
    args = ["--discover", "https://x.com/rss", "--since", "2015-11-26", "-f", "jsonl"]
    assert main([*args, "--limit", "1"]) == 0
    assert json.loads(capsys.readouterr().out)["title"] == "One"
    assert main(["--discover", "https://x.com/none"]) == 1


def test_cli_explain(web, capsys):
    web["https://x.com/2015/11/26/a"] = b'<title>T</title><meta name="date" content="2015-11-26">'
    assert main(["-f", "explain", "https://x.com/2015/11/26/a", "https://x.com/no"]) == 1
    out = capsys.readouterr().out
    assert "meta:date" in out
    assert "error: HTTP 404" in out


@pytest.mark.parametrize("args", [["--since", "2015-01-01"], ["--discover", "--since", "May"]])
def test_cli_rejects(args, capsys):
    with pytest.raises(SystemExit) as error:
        main([*args, "https://x.com"])
    assert error.value.code == 2


def test_gzip_file():
    from articleDateExtract.fetch import _decompress

    assert _decompress(gzip.compress(b"hi"), "gzip") == b"hi"
