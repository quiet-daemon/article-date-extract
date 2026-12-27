"""Fetching and the command line, against a local server."""

import csv
import gzip
import io
import json
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from articleDateExtract import FetchError, extract, extract_many
from articleDateExtract import fetch as fetch_module
from articleDateExtract.cli import main

PAGE = '<meta name="pubdate" content="2015-11-26"><title>Caf\xe9</title>'


class Handler(BaseHTTPRequestHandler):
    flaky_calls = 0

    def do_GET(self):
        status, headers, body = 200, {"Content-Type": "text/html; charset=utf-8"}, PAGE.encode()
        if self.path == "/moved":
            status, headers["Location"] = 308, "/ok"
        elif self.path == "/gzip":
            headers["Content-Encoding"], body = "gzip", gzip.compress(body)
        elif self.path == "/latin":
            headers["Content-Type"], body = "text/html; charset=latin-1", PAGE.encode("latin-1")
        elif self.path == "/missing":
            status = 404
        elif self.path == "/image":
            headers["Content-Type"] = "image/png"
        elif self.path == "/flaky":
            Handler.flaky_calls += 1
            status = 503 if Handler.flaky_calls == 1 else 200
        elif self.path == "/agent":
            body = f"<title>{self.headers['User-Agent']}</title>".encode()
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("path", ["/ok", "/moved", "/gzip", "/latin", "/ok?q=caf\xe9 x"])
def test_fetch(site, path):
    article = extract(site + path)
    assert article.published == datetime(2015, 11, 26)
    assert article.title == "Caf\xe9"


def test_retry(site, monkeypatch):
    monkeypatch.setattr(fetch_module.time, "sleep", lambda seconds: None)
    Handler.flaky_calls = 0
    with pytest.raises(FetchError, match="503"):
        extract(site + "/flaky", retries=0)
    Handler.flaky_calls = 0
    assert extract(site + "/flaky").published


def test_headers(site):
    assert extract(site + "/agent", headers={"User-Agent": "me"}).title == "me"


@pytest.mark.parametrize("url", ["file:///etc/passwd", "nonsense", ""])
def test_only_http(url):
    with pytest.raises(FetchError):
        extract(url)


def test_many_keeps_order_and_reports_errors(site):
    results = list(extract_many([site + "/ok", site + "/missing", site + "/image", "bad"]))
    assert [bool(r.published) for r in results] == [True, False, False, False]
    assert "404" in results[1].error
    assert "image/png" in results[2].error
    assert results[0].error is None


def test_cli_text(site, capsys):
    assert main([site + "/ok"]) == 0
    assert capsys.readouterr().out == f"2015-11-26T00:00:00\t{site}/ok\n"
    assert main([site + "/ok", site + "/missing"]) == 1
    assert "404" in capsys.readouterr().err


def test_cli_formats(site, capsys, tmp_path):
    urls = tmp_path / "urls.txt"
    urls.write_text(f"# comment\n{site}/ok\n\n{site}/gzip\n")
    assert main(["-i", str(urls), "-f", "jsonl"]) == 0
    assert len([json.loads(line) for line in capsys.readouterr().out.splitlines()]) == 2
    assert main(["-i", str(urls), "-f", "json", "--candidates"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["candidates"]
    assert main(["-i", str(urls), "-f", "csv"]) == 0
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert rows[1]["url"] == site + "/gzip"


def test_cli_saved_page(capsys, tmp_path):
    page = tmp_path / "page.html"
    page.write_text(PAGE, encoding="utf-8")
    assert main(["--html", str(page)]) == 0
    assert capsys.readouterr().out.startswith("2015-11-26")


@pytest.mark.parametrize("args", [[], ["--html", "/no/such/file"], ["-i", "/no/such/file"]])
def test_cli_usage_errors(args, capsys):
    with pytest.raises(SystemExit) as error:
        main(args)
    assert error.value.code == 2
