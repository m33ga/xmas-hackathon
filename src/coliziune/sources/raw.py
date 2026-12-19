"""Raw store: original files by sha256 under data/raw/, each recorded in `source_document`.

Files are never modified. Storing the same bytes twice changes nothing.
"""

import hashlib
import mimetypes
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import psycopg

DEFAULT_ROOT = Path("data/raw")


def raw_root() -> Path:
    """`RAW_DIR` from the environment, or data/raw."""
    return Path(os.environ.get("RAW_DIR", DEFAULT_ROOT))


@dataclass(frozen=True, slots=True)
class RawStore:
    root: Path

    def put(
        self,
        conn: psycopg.Connection,
        data: bytes,
        *,
        source: str,
        url: str,
        media_type: str,
        retrieved_at: datetime,
    ) -> str:
        """Write `data` once and record it; return its sha256."""
        sha256 = hashlib.sha256(data).hexdigest()
        relative = Path(sha256[:2]) / f"{sha256}{_extension(media_type)}"
        path = self.root / relative
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(path.suffix + ".part")
            tmp.write_bytes(data)
            tmp.replace(path)
        conn.execute(
            "insert into source_document (sha256, source, url, retrieved_at, media_type, path)"
            " values (%s, %s, %s, %s, %s, %s) on conflict (sha256) do nothing",
            (sha256, source, url, retrieved_at, media_type, relative.as_posix()),
        )
        return sha256

    def read(self, relative: str) -> bytes:
        return (self.root / relative).read_bytes()


def _extension(media_type: str) -> str:
    base = media_type.split(";")[0].strip().lower()
    return {"application/pdf": ".pdf", "application/json": ".json"}.get(base) or (
        mimetypes.guess_extension(base) or ".bin"
    )
