"""Client for the Parliament portal JSON API.

- List: `POST /Routing/MakePostRequest` with `GetAllMaterialsForPublicPortal`.
- Details: the same endpoint with `GetMaterialDetails`.
- Documents: `GET /preview?id=&url=&method=GetDocumentContent`. Never `GetDocumentContent` through
  `MakePostRequest`: the server returns the file as text and corrupts every non-text byte.

Polite by default: one request at a time, a pause between requests, retries with backoff on server errors.
"""

import logging
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from coliziune import __version__

log = logging.getLogger(__name__)

BASE_URL = "https://www.parlament.md"
USER_AGENT = f"coliziune/{__version__} (+https://github.com/m33ga/xmas-hackathon)"
LANGUAGE_RO = 2
CHISINAU = ZoneInfo("Europe/Chisinau")
_DATE_RE = re.compile(r"/Date\((-?\d+)\)/")
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})


class PortalError(Exception):
    """The portal answered with an error, or kept failing after the retries."""


@dataclass(frozen=True, slots=True)
class Download:
    data: bytes
    media_type: str
    url: str


def portal_date(value: str | None) -> date | None:
    """`/Date(1797544800000)/` (milliseconds since 1970, UTC) as a date in Chișinău."""
    if not value:
        return None
    match = _DATE_RE.fullmatch(value.strip())
    if match is None:
        raise ValueError(f"not a portal date: {value!r}")
    return datetime.fromtimestamp(int(match[1]) / 1000, tz=UTC).astimezone(CHISINAU).date()


class PortalClient:
    def __init__(
        self,
        http: httpx.Client | None = None,
        *,
        delay: float = 1.0,
        retries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._http = http or httpx.Client(
            base_url=BASE_URL, timeout=httpx.Timeout(120.0), headers={"User-Agent": USER_AGENT}
        )
        self._delay = delay
        self._retries = retries
        self._sleep = sleep
        self._last: float | None = None

    def __enter__(self) -> "PortalClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def list_materials(self, page: int, per_page: int = 100) -> tuple[int, list[dict[str, Any]]]:
        """One page of the bill list: (total items, items)."""
        body = self._post(
            {
                "MethodName": "GetAllMaterialsForPublicPortal",
                "LanguageId": LANGUAGE_RO,
                "ItemsPerPage": per_page,
                "CurrentPage": page,
            }
        )
        return int(body["TotalItems"]), list(body.get("Items") or [])

    def iter_materials(self, per_page: int = 100) -> Iterator[dict[str, Any]]:
        """Every bill on the portal, newest first, page by page."""
        page, seen = 1, 0
        while True:
            total, items = self.list_materials(page, per_page)
            yield from items
            seen += len(items)
            if not items or seen >= total:
                return
            page += 1

    def material_details(self, material_id: str) -> dict[str, Any]:
        return self._post(
            {"MethodName": "GetMaterialDetails", "MaterialId": material_id, "LanguageId": LANGUAGE_RO}
        )

    def download(self, document_id: str, url: str) -> Download:
        """A bill document through `/preview`. Word documents arrive converted to PDF."""
        params = {"id": document_id, "url": url, "method": "GetDocumentContent"}
        response = self._request("GET", "/preview", params=params)
        media_type = response.headers.get("content-type", "application/octet-stream").split(";")[0]
        return Download(response.content, media_type, str(response.url))

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        response = self._request("POST", "/Routing/MakePostRequest", json=payload)
        try:
            body = response.json()
        except ValueError as error:
            raise PortalError(f"{payload['MethodName']}: response is not JSON") from error
        if not isinstance(body, dict):
            raise PortalError(f"{payload['MethodName']}: unexpected response")
        return body

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        for attempt in range(self._retries + 1):
            self._pace()
            try:
                response = self._http.request(method, path, **kwargs)
            except httpx.TransportError as error:
                failure: str = f"{type(error).__name__}: {error}"
            else:
                if response.status_code < 400:
                    return response
                if response.status_code not in _RETRY_STATUS:
                    raise PortalError(f"{method} {path}: HTTP {response.status_code}")
                failure = f"HTTP {response.status_code}"
            if attempt < self._retries:
                wait = self._delay * 2 ** (attempt + 1)
                log.warning("%s %s failed (%s), retrying in %.0fs", method, path, failure, wait)
                self._sleep(wait)
        raise PortalError(f"{method} {path}: {failure} after {self._retries + 1} attempts")

    def _pace(self) -> None:
        now = time.monotonic()
        if self._last is not None and (wait := self._delay - (now - self._last)) > 0:
            self._sleep(wait)
        self._last = time.monotonic()
