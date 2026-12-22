"""Index every published solver turn, including continuations of duplicate roots.

The comparison database keeps one line per starting position for ranking. A
different second solution move can still appear in the raw sources. Replay
every line independently here and store full position keys, not fuzzy scores.
"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

import chess

from . import similarity, sources
from .corpus import _puzzle_rows, key
from .proof import require


def turns(fen, moves):
    """Emit the positions *before* each move made by the solving side."""
    board = chess.Board(fen)
    line = moves.split()
    if len(line) < 2 or not board.is_valid():
        raise ValueError("Missing solver turn or invalid source FEN")
    for i, uci in enumerate(line):
        if i % 2:
            yield key(similarity.normalize(board)), i // 2 + 1
        if not board.push_uci(uci):
            raise ValueError("Null move in a published continuation")


def _sources(directory):
    for item in sources.PUZZLES:
        path = directory / item.name
        sources.check(path, item.sha256)
        yield item.name, _puzzle_rows(path)
    lab = directory / "lab"
    yield "seeds", _puzzle_rows(lab / "seeds.jsonl")
    yield "themes", similarity.extra(sources.fetch(similarity.THEMES, lab))


def build(directory: Path):
    target = directory / "lab" / "turns.sqlite"
    tmp = target.with_suffix(".building")
    if tmp.exists():
        raise FileExistsError(f"Check unfinished turn index: {tmp}")
    db = sqlite3.connect(tmp)
    try:
        db.executescript("""
            PRAGMA cache_size=-262144;
            CREATE TABLE turns(position BLOB PRIMARY KEY, ref TEXT, decision INTEGER) WITHOUT ROWID;
            CREATE TABLE batches(label TEXT PRIMARY KEY, puzzles INTEGER, decisions INTEGER, added INTEGER);
        """)
        for label, rows in _sources(directory):
            with db:
                baseline = db.total_changes
                puzzles = decisions = 0
                buffer = []
                for ref, fen, moves in rows:
                    puzzles += 1
                    for k, n in turns(fen, moves):
                        decisions += 1
                        buffer.append((k, ref, n))
                    if len(buffer) >= 2_000:
                        db.executemany("INSERT OR IGNORE INTO turns VALUES (?,?,?)", buffer)
                        buffer.clear()
                    if puzzles % 100_000 == 0:
                        print(label, puzzles, decisions, flush=True)
                db.executemany("INSERT OR IGNORE INTO turns VALUES (?,?,?)", buffer)
                added = db.total_changes - baseline
                print(label, puzzles, decisions, added, flush=True)
                db.execute(
                    "INSERT INTO batches VALUES (?,?,?,?)", (label, puzzles, decisions, added)
                )
        with similarity.archive(directory) as archive:
            validate(db, archive)
    finally:
        db.close()
    tmp.replace(target)
    return target


def validate(db, archive):
    batches = dict(archive.execute("SELECT label, read FROM batches"))
    require(
        dict(db.execute("SELECT label, puzzles FROM batches")) == batches and batches,
        "The two comparison indexes cover different puzzle sources",
    )
    rows, decisions, unique = db.execute(
        "SELECT sum(puzzles),sum(decisions),sum(added) FROM batches"
    ).fetchone()
    require(
        decisions >= rows and unique == db.execute("SELECT count(*) FROM turns").fetchone()[0],
        "Incomplete continuation count",
    )
    return {"lines": rows, "visited": decisions, "unique": unique}


@contextmanager
def archive(directory):
    path = (directory / "lab" / "turns.sqlite").resolve()
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        yield db
    finally:
        db.close()


def positions(record):
    """Every decision has a validated FEN in the accompanying analysis."""
    for step in record["steps"]:
        yield key(similarity.normalize(chess.Board(step["fen"])))


def investigate(db, record):
    results = []
    for index, position in enumerate(positions(record), 1):
        match = db.execute(
            "SELECT ref, decision FROM turns WHERE position=?", (position,)
        ).fetchone()
        if match:
            results.append({"step": index, "ref": match[0], "decision": match[1]})
    return results
