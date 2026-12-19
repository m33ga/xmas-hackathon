"""Monitorul Oficial client and raw store (WS1, docs/data-pipeline.md).

Lists issues, downloads their PDFs and stores each original once under `data/raw/` by sha256,
with a `source_document` row. Originals are never modified, so every later stage can be re-run.
"""

from coliziune.sources.monitorul.client import BASE_URL, Download, GazetteError, MonitorulClient, pdf_url
from coliziune.sources.monitorul.pages import (
    ContentsEntry,
    ListedIssue,
    PdfLocation,
    parse_contents,
    parse_search,
    parse_viewer,
)

__all__ = [
    "BASE_URL",
    "ContentsEntry",
    "Download",
    "GazetteError",
    "ListedIssue",
    "MonitorulClient",
    "PdfLocation",
    "parse_contents",
    "parse_search",
    "parse_viewer",
    "pdf_url",
]
