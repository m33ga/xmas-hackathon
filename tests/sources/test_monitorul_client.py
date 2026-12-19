"""Monitorul client against a fake transport: search paging, PDF location and download, retries."""

from datetime import date
from pathlib import Path

import httpx
import pytest

from coliziune.sources.monitorul import GazetteError, MonitorulClient, PdfLocation, pdf_url
from coliziune.sources.monitorul.client import USER_AGENT

FILES = Path(__file__).parent / "files" / "monitorul"
SEARCH = (FILES / "search-page.html").read_text(encoding="utf-8")
EMPTY = (FILES / "search-empty.html").read_text(encoding="utf-8")
VIEWER = (FILES / "viewer-1510.html").read_text(encoding="utf-8")


def _client(handler, sleeps: list[float] | None = None) -> MonitorulClient:
    http = httpx.Client(base_url="https://monitorul.test", transport=httpx.MockTransport(handler))
    return MonitorulClient(http, delay=1.0, retries=2, sleep=(sleeps if sleeps is not None else []).append)


def test_iter_issues_reads_pages_until_an_empty_one() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text=SEARCH if request.url.params["page"] == "1" else EMPTY)

    with _client(handler) as client:
        ids = [issue.id for issue in client.iter_issues(date(2009, 4, 1), date(2025, 4, 30))]
    assert ids == [3064, 1510]
    assert [r.url.params["page"] for r in requests] == ["1", "2"]
    assert requests[0].url.path == "/ro/search"
    assert (requests[0].url.params["from"], requests[0].url.params["to"]) == ("01.04.2009", "30.04.2025")


def test_iter_issues_stops_when_a_page_repeats() -> None:
    with _client(lambda request: httpx.Response(200, text=SEARCH)) as client:
        assert [issue.id for issue in client.iter_issues(date(2025, 4, 1), date(2025, 4, 30))] == [3064, 1510]


def test_locate_pdf_for_issue_and_part() -> None:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return httpx.Response(200, text=VIEWER)

    with _client(handler) as client:
        assert client.locate_pdf(1510) == PdfLocation("EuXcH0wla6fKjR6hyYy0.pdf", "December2021")
        client.locate_pdf(3064, part=1)
    assert paths == ["/ro/monitorul/view/pdf/1510", "/ro/monitorul/view/pdf/3064/part/1"]


def test_download_checks_that_it_got_a_pdf() -> None:
    location = PdfLocation("abc.pdf", "April2025")
    answers = iter(
        [
            httpx.Response(200, content=b"%PDF-1.5 body", headers={"content-type": "application/pdf"}),
            httpx.Response(200, text="<html>error</html>", headers={"content-type": "text/html"}),
        ]
    )
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return next(answers)

    with _client(handler) as client:
        download = client.download(location)
        assert (download.data, download.media_type, download.url) == (
            b"%PDF-1.5 body",
            "application/pdf",
            pdf_url(location),
        )
        with pytest.raises(GazetteError, match="not a PDF"):
            client.download(location)
    assert seen[0].url.params["subfolder"] == "April2025/"


def test_retries_server_errors_with_backoff_and_gives_up() -> None:
    sleeps: list[float] = []
    answers = iter([httpx.Response(503), httpx.Response(200, text=VIEWER)])
    with _client(lambda request: next(answers), sleeps) as client:
        assert client.locate_pdf(1510) is not None
    assert 2.0 in sleeps
    with (
        _client(lambda request: httpx.Response(502)) as client,
        pytest.raises(GazetteError, match="3 attempts"),
    ):
        client.locate_pdf(1510)


def test_client_errors_are_not_retried() -> None:
    with (
        _client(lambda request: httpx.Response(404)) as client,
        pytest.raises(GazetteError, match="HTTP 404"),
    ):
        client.locate_pdf(1)


def test_default_client_identifies_itself() -> None:
    with MonitorulClient() as client:
        assert client._http.headers["user-agent"] == USER_AGENT
