"""Optional acquisition of official, user-selected monthly game files.

One-shot commands only. Verify a supplied digest before importing any game.
Never fall back to a different month or a mirror under the same source id.
"""

import re
from pathlib import Path

from . import sources
from .corpus import add_games
from .theory import connect


def monthly_source(month, digest):
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[012])", month) or month < "2013-01":
        raise ValueError("Invalid Lichess month")
    if not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("Supply the expected SHA-256 digest")
    file = f"lichess_db_standard_rated_{month}.pgn.zst"
    return sources.Source(file, f"https://database.lichess.org/standard/{file}", digest)


def import_month(directory: Path, month, digest, local=None):
    item = monthly_source(month, digest)
    path = local if local else sources.fetch(item, directory / "monthly")
    sources.check(path, digest)
    with connect(directory, readonly=False, references=False) as db:
        return add_games(db, path, month)
