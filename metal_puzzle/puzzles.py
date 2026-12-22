"""Validate a round-robin sample of Lichess puzzle exports."""

import csv
import re
from collections import Counter, deque
from contextlib import ExitStack
from pathlib import Path

import chess

from .files import open_text

_FIELDS = [
    "PuzzleId",
    "FEN",
    "Moves",
    "Rating",
    "RatingDeviation",
    "Popularity",
    "NbPlays",
    "Themes",
    "GameUrl",
    "OpeningTags",
]
_GAME_URL = re.compile(
    r"https://lichess\.org/(?:game/)?[a-zA-Z0-9]{8}(?:/(?:white|black))?(?:#[0-9]+)?"
)


def _validate(row: dict[str, str]) -> str:
    """Check metadata, replay the setup and full solution, return the solver's color."""
    if not re.fullmatch(r"[a-zA-Z0-9]{5}", row["PuzzleId"]):
        raise ValueError("invalid PuzzleId")
    for field, minimum in (("Rating", 1), ("RatingDeviation", 1), ("NbPlays", 0)):
        if not re.fullmatch(r"[0-9]+", row[field]) or int(row[field]) < minimum:
            raise ValueError(f"invalid {field}")
    popularity = row["Popularity"]
    if not re.fullmatch(r"-?[0-9]+", popularity) or not -100 <= int(popularity) <= 100:
        raise ValueError("invalid Popularity")
    if not re.fullmatch(r"[a-zA-Z0-9]+(?: [a-zA-Z0-9]+)*", row["Themes"]):
        raise ValueError("invalid Themes")
    if not _GAME_URL.fullmatch(row["GameUrl"]):
        raise ValueError("invalid GameUrl")
    if row.get("DailyDate") and not re.fullmatch(r"[0-9]{13}", row["DailyDate"]):
        raise ValueError("DailyDate must be a Unix timestamp in milliseconds")

    fen = row["FEN"]
    if len(fen.split()) != 6 or not re.search(r" [0-9]+ [1-9][0-9]*$", fen):
        raise ValueError("expected a full FEN with move counters")
    board = chess.Board(fen)
    if not board.is_valid():
        raise ValueError("invalid FEN position")
    moves = row["Moves"].split()
    if len(moves) < 2 or len(moves) % 2:
        raise ValueError("Moves must start with the opponent and end with the solver")
    if "0000" in moves:
        raise ValueError("null move 0000")
    board.push_uci(moves[0])
    solver = chess.COLOR_NAMES[board.turn]
    for uci in moves[1:]:
        board.push_uci(uci)
    return solver


def _read(reader, path: Path):
    try:
        return next(reader, None)
    except (csv.Error, UnicodeError) as exc:
        raise ValueError(f"{path}:{max(reader.line_num, 1)}: {exc}") from exc


def validate_puzzles(paths: list[Path], limit: int) -> dict:
    """Read one row per active file per round, stopping at limit unique IDs."""
    if not paths or limit < 1:
        raise ValueError("expected puzzle files and a positive limit")

    seen = set()
    sources = []
    active = deque()
    solvers = Counter()
    themes = Counter()
    duplicates = daily_dates = 0
    with ExitStack() as stack:
        for path in paths:
            reader = csv.reader(stack.enter_context(open_text(path)), strict=True)
            fields = _read(reader, path)
            if fields not in (_FIELDS, _FIELDS + ["DailyDate"]):
                raise ValueError(f"{path}:1: expected 10 or 11 Lichess puzzle columns")
            source = {"path": str(path), "count": 0, "daily_date_column": "DailyDate" in fields}
            sources.append(source)
            active.append((path, reader, fields, source))

        while active and len(seen) < limit:
            path, reader, fields, source = active.popleft()
            values = _read(reader, path)
            if values is None:
                continue
            active.append((path, reader, fields, source))
            try:
                if len(values) != len(fields):
                    raise ValueError(f"expected {len(fields)} columns, got {len(values)}")
                row = dict(zip(fields, values))
                solver = _validate(row)
            except ValueError as exc:
                raise ValueError(f"{path}:{reader.line_num}: {exc}") from exc
            if row["PuzzleId"] in seen:
                duplicates += 1
                continue
            seen.add(row["PuzzleId"])
            source["count"] += 1
            solvers[solver] += 1
            themes.update(row["Themes"].split())
            daily_dates += bool(row.get("DailyDate"))

    if len(seen) < limit:
        files = ", ".join(map(str, paths))
        raise ValueError(f"{files}: expected {limit} unique puzzles, found {len(seen)}")
    return {
        "count": len(seen),
        "sources": sources,
        "duplicates": duplicates,
        "daily_dates": daily_dates,
        "solvers": dict(solvers),
        "themes": dict(themes),
    }
