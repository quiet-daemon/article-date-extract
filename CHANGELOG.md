# Changelog

## 1.0.0

A rewrite. The 0.x functions `extractArticlePublishedDate`, `extractPossibleDate`
and `parseStrDate` still work.

### Added

- `extract()` returns the publication and modification dates, a confidence
  score, the source of the date, and the title, authors, description, site
  name, language, section, keywords, image and canonical URL.
- `extract_many()` processes many URLs in parallel, with an optional delay
  between requests to the same site. `extract_async()` is for asyncio.
- `discover()` lists a site's articles from its feeds and sitemaps.
- `archive=True` falls back to the Internet Archive for pages that are gone.
- `register_strategy()` adds your own way of finding dates.
- `article-date-extract` command with text, JSON, JSON Lines and CSV output,
  and an `explain` format that shows every date considered.
- Month names in more than a dozen languages, Chinese, Japanese and Korean
  dates, Unix timestamps, and phrases such as "3 hours ago".
- New places to look: data embedded for JavaScript apps, visible "Published
  on ..." text, and many more meta tags.
- Ambiguous dates such as 03/04/2021 are read according to the page's language
  and domain.
- Type annotations.

### Fixed

- `dateCreated` no longer overrides `datePublished`.
- JSON-LD is searched completely, including `@graph` and nested objects.
- The date in the URL is used when the page has none. Before, it was lost.
- Dates of comments, related articles and footers are no longer picked up.
- HTTP 308 redirects, compressed responses and declared charsets are handled.

### Changed

- Requires Python 3.9 or later. `python-dateutil` is no longer needed.
- Incomplete dates such as "November 2015" give `None`. Before, the missing day
  was taken from today's date.
- Dates before 1990 or in the future are rejected. See `min_date` and `now`.
- Messages go to the `articleDateExtract` logger instead of being printed.
- Downloads identify themselves as articleDateExtract rather than as Chrome.
  Pass `headers` to change that.
- The private `_extractFrom...` functions and `recursivejson` are gone.
