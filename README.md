# articleDateExtract

[![Version](https://img.shields.io/pypi/v/articleDateExtract.svg)](https://pypi.org/project/articleDateExtract/)
[![Test](https://github.com/quiet-daemon/article-date-extract/actions/workflows/test.yml/badge.svg)](https://github.com/quiet-daemon/article-date-extract/actions/workflows/test.yml)
[![License](https://img.shields.io/pypi/l/articleDateExtract.svg)](https://github.com/quiet-daemon/article-date-extract/blob/main/LICENSE)
[![Downloads](https://img.shields.io/pypi/dm/articleDateExtract.svg)](https://pypi.org/project/articleDateExtract/)

Find when a web article was published, how sure that is, and who wrote it.

- Reads structured data, meta tags, HTML, embedded scripts, visible text and URLs
- Shows where each date came from
- Lists a site's articles from its feeds and sitemaps
- Finds pages that are gone in the Internet Archive
- Works from Python or the command line, with only two dependencies

```bash
pip install articleDateExtract
```

```python
from articleDateExtract import extract

article = extract(
    "https://timesofmalta.com/articles/view/ubs-chief-apologises-for-banks-role-in-tax-evasion.302762"
)

article.published  # datetime(2010, 4, 15, 9, 37, 24, tzinfo=UTC+02:00)
article.modified  # datetime(2022, 10, 25, 15, 44, 59, tzinfo=UTC+02:00)
article.confidence  # 0.985
article.source  # 'json-ld:datePublished'
article.title  # "UBS chief apologises for bank's role in tax evasion"
article.authors  # ['AFP']
```

There is also `description`, `site_name`, `language`, `section`, `keywords`,
`image`, `canonical_url`, and `candidates`, which lists every date found with its source and confidence.
`article.to_dict()` gives JSON-ready data.

If there is no believable date, `published` is `None`. Missing parts of a date
are never guessed. A date without a timezone in the page gives a naive
`datetime`.

## Usage

### HTML you already have

Nothing is downloaded when you pass `html`. The URL is optional, but it can
contain a date and helps to read ambiguous ones.

```python
extract("https://example.com/2015/11/26/story", html=page_source)
extract(html=page_source)
```

This is also the way to handle pages that need a browser or a login: render
them with the tool of your choice, then pass the result.

### Many URLs

```python
from articleDateExtract import extract_many

for article in extract_many(urls, workers=16):
    print(article.url, article.published or article.error)
```

Results arrive in input order. A page that cannot be downloaded has `error` set,
whereas `extract()` raises `FetchError`. Use `delay=1` to leave a second between
requests to the same site. For asyncio there is `await extract_async(url)`.

### All articles of a site

```python
from datetime import datetime
from articleDateExtract import discover

for article in discover("https://example.com", since=datetime(2026, 12, 1)):
    print(article.published, article.title, article.url)
```

Give it a feed, a sitemap, or any page: it then finds the feeds, or else the
sitemaps. Only the listing is downloaded, so many sitemaps give just a
modification date. Pass the URLs to `extract_many()` for the rest.

### Pages that are gone

```python
article = extract(url, archive=True)
article.archived_url  # set if the Internet Archive supplied the page
```

If the page cannot be downloaded or has no publication date, its oldest archived
copy is used. This sends the URL to archive.org, so it is off by default.

### Command line

```bash
article-date-extract https://example.com/story
article-date-extract --input urls.txt --format csv > dates.csv
article-date-extract --format json --candidates https://example.com/story
article-date-extract --discover https://example.com --since 2026-12-01 --limit 20
article-date-extract --archive https://example.com/deleted-story
curl -s https://example.com/story | article-date-extract --html -
```

To see why a date was chosen, use `--format explain`:

```text
$ article-date-extract -f explain https://gatehouselaw.co.uk/jsc-vtb-bank-v-skurikhin-ors-2020-ewca-civ-1337/
https://gatehouselaw.co.uk/jsc-vtb-bank-v-skurikhin-ors-2020-ewca-civ-1337/
  title:     JSC VTB Bank v Skurikhin & Ors [2020] EWCA Civ 1337
  published: 2021-01-28 17:33:56+00:00
  modified:  2021-07-13 10:49:20+00:00
    0.990  published  2021-01-28 17:33:56+00:00  json-ld:datePublished
    0.983  published  2021-01-28 17:33:56+00:00  meta:article:published_time
    ...
```

The other formats are `text`, `json`, `jsonl` and `csv`. The exit status is 1 if any page
gave no publication date.

### Options

| Option | Meaning |
| --- | --- |
| `min_confidence=0.3` | Ignore dates less certain than this |
| `day_first=None` | How to read 03/04/2021. By default, guessed from the page's language and domain |
| `now=None` | When the page was saved, for "3 hours ago" and to reject future dates |
| `min_date=None` | Reject dates before this, by default 1990 |
| `strategies=None` | Names of the strategies to use, by default all |
| `archive=False` | Fall back to the Internet Archive |
| `timeout=15`, `headers=None`, `retries=1` | For downloading |

### Your own strategy

```python
from articleDateExtract import register_strategy


@register_strategy("my-site")
def my_site(page):
    for tag in page.soup.select("[data-story-date]"):
        yield from page.candidate(tag["data-story-date"], 0.99, "my-site")
```

`page` has the parsed `soup`, the `url`, and shortcuts such as `page.meta(name)`
and `page.json_ld`. `page.candidate()` parses the value and drops implausible
dates.

### Only parsing dates

```python
from articleDateExtract import parse_date

parse_date("26 de noviembre de 2015")  # datetime(2015, 11, 26)
parse_date("Nov. 26, 2015 at 6:42 AM EST")  # datetime(2015, 11, 26, 6, 42, tzinfo=UTC-05:00)
parse_date("2015年11月26日")  # datetime(2015, 11, 26)
parse_date("November 2015")  # None
```

Month names are understood in English, Spanish, French, German, Portuguese,
Italian, Dutch, Swedish, Danish, Norwegian, Polish, Russian, Ukrainian, Turkish
and Indonesian.

## How it works

Each strategy proposes dates with a confidence. When several strategies find the
same day, its confidence goes up. The most confident date wins.

| Strategy | Looks at |
| --- | --- |
| `json-ld` | schema.org data, preferring articles over other types |
| `meta` | `article:published_time`, Dublin Core, and other `<meta>` tags |
| `html` | Microdata, `<time>`, and classes such as `post-date` |
| `script` | Data embedded for JavaScript apps such as Next.js |
| `text` | Phrases such as "Published on ..." |
| `url` | Dates such as `/2015/11/26/` |

Confidence is a ranking score based on rules, not a measured probability.

## Upgrading from 0.x

`extractArticlePublishedDate(url, html=None)` still works and still returns a
`datetime` or `None`. See the [changelog](https://github.com/quiet-daemon/article-date-extract/blob/main/CHANGELOG.md)
for what behaves differently.

## Untrusted URLs

Only `http` and `https` are fetched, up to 10 MB per page. Private network
addresses are not blocked, and `discover()` follows addresses found in listings, so check URLs first if strangers supply them to your
server.

## Contributing

See [CONTRIBUTING.md](https://github.com/quiet-daemon/article-date-extract/blob/main/CONTRIBUTING.md).
Pages that give the wrong date are especially welcome.

## License

MIT. Made by [Krishna Kishore](https://krishnakishore.co.in).
