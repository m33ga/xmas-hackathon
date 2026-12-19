"""Parliament portal client against a fake transport: paging, retries, errors, document download."""

import json
from datetime import date

import httpx
import pytest

from coliziune.sources.parlament import PortalClient, PortalError, portal_date
from coliziune.sources.parlament.client import USER_AGENT


def _client(handler, sleeps: list[float] | None = None) -> PortalClient:
    http = httpx.Client(base_url="https://portal.test", transport=httpx.MockTransport(handler))
    return PortalClient(http, delay=1.0, retries=2, sleep=(sleeps if sleeps is not None else []).append)


def test_iter_materials_pages_until_total() -> None:
    pages: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["MethodName"] == "GetAllMaterialsForPublicPortal"
        assert body["LanguageId"] == 2
        pages.append(body["CurrentPage"])
        start = (body["CurrentPage"] - 1) * body["ItemsPerPage"]
        items = [{"Id": str(n)} for n in range(start, min(start + body["ItemsPerPage"], 5))]
        return httpx.Response(200, json={"TotalItems": 5, "Items": items})

    with _client(handler) as client:
        ids = [item["Id"] for item in client.iter_materials(per_page=2)]
    assert ids == ["0", "1", "2", "3", "4"]
    assert pages == [1, 2, 3]


def test_requests_are_paced_and_retried_on_server_errors() -> None:
    answers = iter([httpx.Response(503), httpx.Response(200, json={"Id": "x"})])
    sleeps: list[float] = []
    with _client(lambda request: next(answers), sleeps) as client:
        assert client.material_details("x") == {"Id": "x"}
    assert 2.0 in sleeps  # backoff after the 503


def test_client_errors_are_not_retried() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(404)

    with _client(handler) as client, pytest.raises(PortalError, match="HTTP 404"):
        client.material_details("x")
    assert calls == 1


def test_gives_up_after_retries() -> None:
    with (
        _client(lambda request: httpx.Response(502)) as client,
        pytest.raises(PortalError, match="3 attempts"),
    ):
        client.material_details("x")


def test_download_goes_through_preview() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == "/preview"
        assert request.url.params["id"] == "doc-1"
        assert request.url.params["url"] == "https://ep-sp.parlament.md/a.docx"
        assert request.url.params["method"] == "GetDocumentContent"
        return httpx.Response(200, content=b"%PDF-1.5", headers={"content-type": "application/pdf"})

    with _client(handler) as client:
        download = client.download("doc-1", "https://ep-sp.parlament.md/a.docx")
    assert (download.data, download.media_type) == (b"%PDF-1.5", "application/pdf")


def test_default_client_names_itself() -> None:
    client = PortalClient()
    assert client._http.headers["User-Agent"] == USER_AGENT
    client.close()


def test_portal_date_is_the_day_in_chisinau() -> None:
    assert portal_date("/Date(1797544800000)/") == date(2026, 12, 18)  # 22:00 UTC is midnight in Chișinău
    assert portal_date(None) is None
    with pytest.raises(ValueError):
        portal_date("2026-12-18")
