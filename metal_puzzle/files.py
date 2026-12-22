"""Streaming input for UTF-8 Lichess exports and uncompressed test data."""

from pathlib import Path
from typing import TextIO

import zstandard


def open_text(path: Path) -> TextIO:
    if path.suffix == ".zst":
        return zstandard.open(path, "rt", encoding="utf-8-sig", newline="")
    return path.open(encoding="utf-8-sig", newline="")
