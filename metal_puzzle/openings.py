"""Replay the Lichess opening dictionary and reproduce the plan's section 5."""

import csv
import re
from collections import defaultdict
from pathlib import Path

import chess

# lichess-org/chess-openings at 48a8c0e733facfdc9a3723fe882e51ec28014074.
EXPECTED = {
    "rows_by_volume": {"A": 823, "B": 781, "C": 1250, "D": 644, "E": 367},
    "rows": 3865,
    "eco_codes": 500,
    "names": 3177,
    "positions": 7982,
    "position_moves": 8192,
    "transposed_positions": 590,
    "nxe4_known": True,
}


def position_key(board: chess.Board) -> str:
    """Opening identity only. Draw adjudication still needs clocks and history."""
    return board.epd(en_passant="legal")


def _index_line(
    pgn: str,
    paths: dict[str, set[tuple[str, ...]]],
    edges: set[tuple[str, str]],
) -> None:
    """Read the dictionary's single SAN mainline without skipping invalid moves."""
    board = chess.Board()
    key = position_key(board)
    path = []
    numbered = False
    # Accept both "1. e4" and "1.e4".
    for token in re.sub(r"(?<!\S)(\d+\.)", r"\1 ", pgn).split():
        if token.endswith("."):
            if numbered or not board.turn or token != f"{board.fullmove_number}.":
                raise ValueError(f"unexpected move number {token}")
            numbered = True
            continue

        move = board.parse_san(token)
        if not move or board.san(move) != token:
            raise ValueError(f"expected legal SAN, got {token!r}")
        numbered = False
        uci = move.uci()
        edges.add((key, uci))
        board.push(move)
        key = position_key(board)
        path.append(uci)
        paths[key].add(tuple(path))

    if not path or numbered:
        raise ValueError("missing move")


def analyze_openings(directory: Path) -> dict:
    """Count distinct paths and position-move pairs across all five volumes."""
    volumes = {}
    codes = set()
    names = set()
    paths = defaultdict(set)
    edges = set()
    for volume in "ABCDE":
        source = directory / f"{volume.lower()}.tsv"
        with source.open(encoding="utf-8", newline="") as stream:
            rows = csv.reader(stream, delimiter="\t")
            if next(rows, None) != ["eco", "name", "pgn"]:
                raise ValueError(f"{source}: expected eco, name, pgn columns")
            volumes[volume] = 0
            for row in rows:
                try:
                    eco, name, pgn = row
                    if not re.fullmatch(volume + r"[0-9]{2}", eco) or not name.strip():
                        raise ValueError("invalid ECO code or opening name")
                    _index_line(pgn, paths, edges)
                except ValueError as exc:
                    raise ValueError(f"{source}:{rows.line_num}: {exc}") from exc
                volumes[volume] += 1
                codes.add(eco)
                names.add(name)

    # Query via the A00 move order. B01 supplies the Nxe4 edge.
    probe = chess.Board()
    paths.pop(position_key(probe), None)  # A repetition can reach the start again.
    for san in ("Nc3", "d5", "e4", "dxe4"):
        probe.push_san(san)
    candidate = (position_key(probe), probe.parse_san("Nxe4").uci())
    return {
        "rows_by_volume": volumes,
        "rows": sum(volumes.values()),
        "eco_codes": len(codes),
        "names": len(names),
        "positions": len(paths),
        "position_moves": len(edges),
        "transposed_positions": sum(len(sequences) > 1 for sequences in paths.values()),
        "nxe4_known": candidate in edges,
    }


def verify_openings(directory: Path) -> dict:
    """Fail if any section 5 aggregate or the transposition probe changed."""
    result = analyze_openings(directory)
    differences = [
        f"{key}: expected {expected}, got {result[key]}"
        for key, expected in EXPECTED.items()
        if result[key] != expected
    ]
    if differences:
        raise ValueError("Opening dictionary mismatch: " + "; ".join(differences))
    return result
