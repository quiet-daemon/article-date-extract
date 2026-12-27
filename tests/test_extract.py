import json
from datetime import datetime, timezone

import pytest
from bs4 import BeautifulSoup

import articleDateExtract as ade
from articleDateExtract import Candidate, extract

NOW = datetime(2024, 6, 1, 12, tzinfo=timezone.utc)
DAY = datetime(2015, 11, 26)


def day(html, url=None, **options):
    published = extract(url, html, now=NOW, **options).published
    return published and published.replace(hour=0, minute=0, second=0, tzinfo=None)


def ld(data):
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


@pytest.mark.parametrize(
    "html",
    [
        ld({"@type": "NewsArticle", "datePublished": "2015-11-26"}),
        ld([{"@type": "Organization"}, {"@type": "BlogPosting", "datePublished": "2015-11-26"}]),
        ld(
            {
                "@graph": [
                    {"@type": "WebSite", "publisher": {"name": "x"}},
                    {"@type": "WebPage", "datePublished": "2011-01-01"},
                    {"@type": ["Article", "Thing"], "datePublished": "2015-11-26"},
                ]
            }
        ),
        # 0.x let dateCreated override datePublished.
        ld({"@type": "Article", "dateCreated": "2015-01-01", "datePublished": "2015-11-26"}),
        ld(
            {
                "@type": "Article",
                "comment": [{"@type": "Comment", "datePublished": "2016-01-01"}],
                "datePublished": "2015-11-26",
            }
        ),
        '<script type="application/ld+json">//<![CDATA[\n{"@type":"Article",\n'
        '"articleBody":"raw\nnewline","datePublished":"2015-11-26"}\n//]]></script>',
        '<script type="application/ld+json">{broken</script>'
        '<meta property="article:published_time" content="2015-11-26">',
        '<meta name="DC.date.issued" content="2015-11-26">',
        '<meta itemprop="datePublished" content="2015-11-26T11:53:00Z">',
        '<span itemprop="datePublished">26 November 2015</span>',
        '<time datetime="2015-11-26T10:00">Thursday</time>',
        "<time>26 November 2015</time>",
        '<aside><time datetime="2019-01-01"></time></aside><time datetime="2015-11-26"></time>',
        '<div class="comments"><time datetime="2019-01-01"></time></div>'
        '<p class="post-date">26 November 2015</p>',
        '<p class="updated">Updated 28 November 2015</p><p class="date">26 November 2015</p>',
        '<div id="article-date">Nov 26, 2015</div>',
        '<script id="__NEXT_DATA__">{"props":{"publishedAt":"2015-11-26T10:00:00Z"}}</script>',
        '<script>self.push("{\\"publishedAt\\":\\"2015-11-26T10:00:00Z\\"}")</script>',
        "<p>Published on <b>26 November 2015</b> by Ann</p>",
    ],
)
def test_finds_publication_date(html):
    assert day(html) == DAY


@pytest.mark.parametrize(
    "html",
    [
        "",
        "<p>Nothing here</p>",
        '<p class="candidate">26 November 2015</p>',
        '<meta property="article:published_time" content="2099-01-01">',
        '<meta property="article:published_time" content="1970-01-01">',
        '<p class="date">12</p>',
        '<footer><time datetime="2015-11-26"></time></footer>',
        "<p>In a meeting on 26 November 2015 they met.</p>",
    ],
)
def test_no_date_rather_than_a_wrong_one(html):
    article = extract(html=html, now=NOW)
    assert article.published is None
    assert article.confidence == 0


def test_url_is_used_when_the_page_has_nothing():
    article = extract("http://x.com/2015/11/26/a", "<p>hi</p>", now=NOW)
    assert (article.published, article.source) == (DAY, "url")


def test_agreement_raises_confidence():
    meta = '<meta name="date" content="2015-11-26">'
    alone = extract("http://x.com/a", meta, now=NOW)
    backed = extract("http://x.com/2015/11/26/a", meta, now=NOW)
    assert alone.confidence < backed.confidence < 1


def test_date_inside_a_link():
    html = '<article><a {}><time datetime="2015-11-26">x</time></a></article>'
    url = "https://x.com/story"
    assert day(html.format('href="/other"'), url) is None
    assert day(html.format('href="/story/"'), url) == DAY
    assert day(html.format('href="/other" rel="bookmark"'), url) == DAY


def test_modified():
    html = ld(
        {"@type": "Article", "datePublished": "2015-11-26", "dateModified": "2015-12-01T08:00Z"}
    )
    article = extract(html=html, now=NOW)
    assert article.published == DAY
    assert article.modified == datetime(2015, 12, 1, 8, tzinfo=timezone.utc)
    impossible = html.replace("2015-12-01", "2014-12-01")
    assert extract(html=impossible, now=NOW).modified is None


def test_ambiguous_dates_follow_language_and_domain():
    html = '<html lang="{}"><p class="date">03/04/2021</p></html>'
    march, april = datetime(2021, 3, 4), datetime(2021, 4, 3)
    assert day(html.format("en-US")) == march
    assert day(html.format("en-GB")) == april
    assert day(html.format("fr")) == april
    assert day(html.format("en"), "https://x.com/a") == march
    assert day(html.format("en"), "https://x.co.uk/a") == april
    assert day(html.format("en-US"), day_first=True) == april


def test_relative_date_counts_from_now():
    assert day('<time class="published">2 days ago</time>') == datetime(2024, 5, 30)


def test_options():
    html = '<meta name="date" content="2015-11-26"><p class="date">1 May 2016</p>'
    assert day(html, strategies=["html"]) == datetime(2016, 5, 1)
    assert day(html, min_confidence=0.99) is None
    assert day(html, min_date=datetime(2016, 1, 1)) == datetime(2016, 5, 1)
    with pytest.raises(ValueError, match="nope"):
        extract(html=html, strategies=["nope"])
    with pytest.raises(ValueError):
        extract()


def test_custom_strategy():
    @ade.register_strategy("mine")
    def mine(page):
        for tag in page.soup.select("[data-when]"):
            yield from page.candidate(tag["data-when"], 0.99, "mine")

    @ade.register_strategy("broken")
    def broken(page):
        yield Candidate(DAY, 0.1)
        raise RuntimeError

    try:
        article = extract(html='<i data-when="2015-11-26"></i>', now=NOW)
    finally:
        ade.unregister_strategy("mine")
        ade.unregister_strategy("broken")
    assert (article.published, article.source) == (DAY, "mine")
    assert "mine" not in ade.STRATEGIES


def test_metadata():
    node = {
        "@type": "NewsArticle",
        "headline": "Big  news &#038; more",
        "author": [{"@type": "Person", "name": "Ann Lee"}, "Bo", "https://x.com/ann"],
        "publisher": {"@type": "Organization", "name": "The Paper"},
        "articleSection": ["World"],
        "keywords": "a, b,a",
    }
    html = f"""<html lang="en-GB"><head>{ld(node)}
        <meta property="og:description" content="What happened">
        <meta property="og:image" content="/a.jpg">
        <link rel="canonical" href="/story"></head></html>"""
    article = extract("https://x.com/story?utm=1", html)
    assert article.title == "Big news & more"
    assert article.authors == ["Ann Lee", "Bo"]
    assert article.site_name == "The Paper"
    assert article.description == "What happened"
    assert article.image == "https://x.com/a.jpg"
    assert article.canonical_url == "https://x.com/story"
    assert article.language == "en-GB"
    assert (article.section, article.keywords) == ("World", ["a", "b"])


def test_metadata_without_structured_data():
    html = '<title>T</title><h1>Head <b>line</b></h1><a rel="author">Ann</a>'
    article = extract(html=html)
    assert (article.title, article.authors) == ("Head line", ["Ann"])


def test_to_dict_is_json():
    article = extract("http://x.com/2015/11/26/a", "<p>hi</p>", now=NOW)
    data = json.loads(json.dumps(article.to_dict(candidates=True)))
    assert data["published"] == "2015-11-26T00:00:00"
    assert data["candidates"][0]["source"] == "url"


def test_legacy_api(capsys):
    html = '<meta name="pubdate" content="2015-11-26">'
    assert ade.extractArticlePublishedDate("http://x.com/a", html) == DAY
    assert ade.extractArticlePublishedDate("http://x.com/a", html=html.encode()) == DAY
    assert ade.extractArticlePublishedDate("ftp://x.com/2015/11/26/a") == DAY
    assert ade.extractArticlePublishedDate("ftp://x.com/a") is None
    assert ade.extractPossibleDate(BeautifulSoup(html, "lxml")) == DAY
    assert ade.parseStrDate("26 Nov 2015") == DAY
    assert ade.parseStrDate("nonsense") is None
    assert capsys.readouterr().out == ""
