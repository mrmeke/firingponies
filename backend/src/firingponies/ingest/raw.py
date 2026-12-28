"""Raw store: exactly what each source sent, kept under its own hash and never overwritten."""

from __future__ import annotations

import gzip
import hashlib
import os
from pathlib import Path

from ..config import get_settings


def root() -> Path:
    return get_settings().data_dir / "raw"


def save(provider: str, payload: bytes) -> tuple[str, str]:
    """Store bytes once. Returns (sha256, path inside the store)."""
    digest = hashlib.sha256(payload).hexdigest()
    rel = Path(provider) / digest[:2] / f"{digest}.gz"
    path = root() / rel
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_bytes(gzip.compress(payload, mtime=0))
        tmp.chmod(0o444)
        tmp.replace(path)
    return digest, str(rel)


def adopt(path: Path) -> tuple[str, str, int]:
    """Hash a large file that already sits in the data folder and make it read-only, instead of copying it."""
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    path.chmod(0o444)
    return digest, str(path.relative_to(get_settings().data_dir)), path.stat().st_size


def load(stored_as: str) -> bytes:
    """Read a payload back and check it still matches its name."""
    payload = gzip.decompress((root() / stored_as).read_bytes())
    if hashlib.sha256(payload).hexdigest() != Path(stored_as).stem:
        raise ValueError(f"raw file {stored_as} has been altered")
    return payload
