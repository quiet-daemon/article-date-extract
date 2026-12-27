"""Downloading pages with nothing but the standard library."""

from __future__ import annotations

import time
import urllib.error
import urllib.request
import zlib
from collections.abc import Mapping
from dataclasses import dataclass
from http.client import HTTPException
from urllib.parse import quote, urlsplit

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; articleDateExtract/1.0; "
    "+https://github.com/quiet-daemon/article-date-extract)",
    "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
    "Accept-Language": "en;q=0.8,*;q=0.5",
}
MAX_BYTES = 10 * 1024 * 1024
_RETRY_STATUS = {429, 500, 502, 503, 504}


class FetchError(Exception):
    """The page could not be downloaded."""


@dataclass(frozen=True)
class Response:
    url: str
    body: bytes
    encoding: str | None = None


class _Redirects(urllib.request.HTTPRedirectHandler):
    # Python only handles 308 itself from 3.11 on.
    def http_error_308(self, req, fp, code, msg, headers):  # type: ignore[no-untyped-def]
        return self.http_error_302(req, fp, 301, msg, headers)


def _decompress(body: bytes, encoding: str) -> bytes:
    """Undo gzip or deflate, which some servers send without being asked."""
    if encoding not in ("gzip", "x-gzip", "deflate"):
        return body
    for wbits in (47, -15):  # zlib or gzip header, then raw deflate
        try:
            return zlib.decompressobj(wbits).decompress(body, MAX_BYTES)
        except zlib.error:
            continue
    raise FetchError("could not decompress the response")


def fetch(
    url: str,
    *,
    timeout: float = 15,
    headers: Mapping[str, str] | None = None,
    retries: int = 1,
) -> Response:
    """Download ``url``, reading at most :data:`MAX_BYTES`.

    ``retries`` applies to connection problems, rate limits and server errors.
    """
    if urlsplit(url).scheme.lower() not in ("http", "https"):
        raise FetchError(f"not an http(s) URL: {url}")
    url = quote(url, safe="%/:=&?~#+!$,;'@()*[]")
    opener = urllib.request.build_opener(_Redirects)
    attempt = 0
    while True:
        try:
            request = urllib.request.Request(url, headers={**DEFAULT_HEADERS, **(headers or {})})
            with opener.open(request, timeout=timeout) as reply:
                kind = reply.headers.get_content_type()
                if kind.split("/")[0] in ("image", "audio", "video") or kind == "application/pdf":
                    raise FetchError(f"not a web page: {kind}")
                encoding = (reply.headers.get("Content-Encoding") or "").lower()
                body = _decompress(reply.read(MAX_BYTES), encoding)
                if body[:2] == b"\x1f\x8b":  # a .gz file, as sitemaps often are
                    body = _decompress(body, "gzip")
                return Response(reply.url, body, reply.headers.get_content_charset())
        except urllib.error.HTTPError as error:
            error.close()
            if error.code not in _RETRY_STATUS or attempt >= retries:
                raise FetchError(f"HTTP {error.code} {error.reason}") from error
        except (OSError, HTTPException, ValueError) as error:
            if attempt >= retries or isinstance(error, ValueError):
                raise FetchError(str(error) or type(error).__name__) from error
        time.sleep(min(2**attempt, 10))
        attempt += 1
