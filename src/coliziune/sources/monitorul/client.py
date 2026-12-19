"""Client for monitorul.gov.md (docs/data-pipeline.md, "Monitorul Oficial").

- Search: `GET /ro/search?keywords=&min=&max=&from=dd.mm.yyyy&to=dd.mm.yyyy&page=N`, 8 issues a page,
  newest first; an empty page ends the list.
- Viewer: `GET /ro/monitorul/view/pdf/{id}` (whole issue) or `.../part/{n}` (one part); its script names
  the file (`startDocument`) and the upload folder (`subfolder`, the upload month, not the issue date).
- PDF: `GET /flow/services/view.php?doc={file}&format=pdf&subfolder={folder}/`.

robots.txt allows everything. Polite anyway: one request at a time, a pause between requests, retries with
backoff on server errors, nothing fetched twice by the sync.
"""

import logging
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx

from coliziune import __version__
from coliziune.sources.monitorul.pages import ListedIssue, PdfLocation, parse_search, parse_viewer

log = logging.getLogger(__name__)

BASE_URL = "https://monitorul.gov.md"
USER_AGENT = f"coliziune/{__version__} (+https://github.com/m33ga/xmas-hackathon)"
_RETRY_STATUS = frozenset({429, 500, 502, 503, 504})


class GazetteError(Exception):
    """The site answered with an error or an unexpected page, or kept failing after the retries."""


@dataclass(frozen=True, slots=True)
class Download:
    data: bytes
    media_type: str
    url: str


def pdf_url(location: PdfLocation) -> str:
    return (
        f"{BASE_URL}/flow/services/view.php?doc={location.document}&format=pdf&subfolder={location.folder}/"
    )


class MonitorulClient:
    def __init__(
        self,
        http: httpx.Client | None = None,
        *,
        delay: float = 1.0,
        retries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._http = http or httpx.Client(
            base_url=BASE_URL,
            timeout=httpx.Timeout(120.0),
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        )
        self._delay = delay
        self._retries = retries
        self._sleep = sleep
        self._last: float | None = None

    def __enter__(self) -> "MonitorulClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def search_page(self, start: date, end: date, page: int) -> list[ListedIssue]:
        """One page of issues published between `start` and `end`, both included."""
        params = {
            "keywords": "",
            "min": "",
            "max": "",
            "from": start.strftime("%d.%m.%Y"),
            "to": end.strftime("%d.%m.%Y"),
            "page": str(page),
        }
        return parse_search(self._request("GET", "/ro/search", params=params).text)

    def iter_issues(self, start: date, end: date) -> Iterator[ListedIssue]:
        """Every issue published between `start` and `end`, newest first, page by page."""
        page, seen = 1, set()
        while True:
            issues = [issue for issue in self.search_page(start, end, page) if issue.id not in seen]
            if not issues:
                return
            for issue in issues:
                seen.add(issue.id)
                yield issue
            page += 1

    def locate_pdf(self, issue_id: int, part: int | None = None) -> PdfLocation | None:
        """Where the PDF of an issue (or one part of it) is stored; None when the viewer shows no file."""
        path = f"/ro/monitorul/view/pdf/{issue_id}" + (f"/part/{part}" if part is not None else "")
        return parse_viewer(self._request("GET", path).text)

    def download(self, location: PdfLocation) -> Download:
        url = pdf_url(location)
        response = self._request("GET", url)
        media_type = response.headers.get("content-type", "application/octet-stream").split(";")[0].strip()
        if not response.content.startswith(b"%PDF"):
            raise GazetteError(f"{location.document}: not a PDF ({media_type})")
        return Download(response.content, "application/pdf", url)

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        failure = ""
        for attempt in range(self._retries + 1):
            self._pace()
            try:
                response = self._http.request(method, path, **kwargs)
            except httpx.TransportError as error:
                failure = f"{type(error).__name__}: {error}"
            else:
                if response.status_code < 400:
                    return response
                if response.status_code not in _RETRY_STATUS:
                    raise GazetteError(f"{method} {path}: HTTP {response.status_code}")
                failure = f"HTTP {response.status_code}"
            if attempt < self._retries:
                wait = self._delay * 2 ** (attempt + 1)
                log.warning("%s %s failed (%s), retrying in %.0fs", method, path, failure, wait)
                self._sleep(wait)
        raise GazetteError(f"{method} {path}: {failure} after {self._retries + 1} attempts")

    def _pace(self) -> None:
        now = time.monotonic()
        if self._last is not None and (wait := self._delay - (now - self._last)) > 0:
            self._sleep(wait)
        self._last = time.monotonic()
