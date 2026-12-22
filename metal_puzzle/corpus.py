"""Local, queryable chess evidence. A position is counted once per game.

Compact position keys store the full board, not a lossy opening code or a
hash. Never use this index alone to adjudicate draws: replay the source game.
"""

import csv
import gzip
import json
import sqlite3
import struct
from collections import Counter
from pathlib import Path

import chess

from . import sources
from .files import open_text
from .games import iter_games

ELITE = sources.Source(
    "elite.csv.gz",
    "https://raw.githubusercontent.com/nickmvega/chess-opening-recommender/"
    "75306cdd17feb8a5af45bf49ee701d1e268ac5f6/frontend/data/lichess_elite_2025-05.csv.gz",
    "f867a282ca2948710056cd859b546930c7268599e6b5813e39351dc4567f67d3",
)
_KEY = struct.Struct("<8QB")
SCHEMA = """
CREATE TABLE files(name TEXT PRIMARY KEY, digest TEXT, rows INTEGER, excluded TEXT);
CREATE TABLE games(
    id INTEGER PRIMARY KEY, ref TEXT UNIQUE, source TEXT, date TEXT, clock TEXT,
    white_elo INTEGER, black_elo INTEGER, outcome TEXT, moves TEXT NOT NULL
);
CREATE TABLE visit(position BLOB, uci TEXT, game INTEGER, ply INTEGER);
CREATE TABLE names(position BLOB, eco TEXT, name TEXT, moves TEXT);
CREATE TABLE theory(position BLOB, uci TEXT, child BLOB, PRIMARY KEY(position, uci));
CREATE TABLE puzzles(id TEXT PRIMARY KEY, position BLOB, reflected BLOB, fen TEXT, moves TEXT);
"""
INDEXES = """
CREATE INDEX by_position ON visit(position);
CREATE INDEX by_name ON names(position);
CREATE INDEX by_child ON theory(child);
CREATE INDEX by_puzzle ON puzzles(position);
CREATE INDEX by_reflection ON puzzles(reflected);
"""


def key(board: chess.Board) -> bytes:
    ep = board.ep_square if board.has_legal_en_passant() else 0
    return _KEY.pack(
        board.pawns,
        board.knights,
        board.bishops,
        board.rooks,
        board.queens,
        board.kings,
        board.occupied_co[chess.WHITE],
        board.clean_castling_rights(),
        ep * 2 + int(board.turn),
    )


def _elite(path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as data:
        for index, row in enumerate(csv.DictReader(data), 1):
            history = row["moves"].strip("[]").replace("'", "").split()
            yield (
                f"elite-{index}",
                row["utc_date"],
                row["time_control"],
                None,
                None,
                row["result"],
                history,
            )


def _standard(path, skipped):
    for ref, header, board, _ in iter_games(path, skipped):

        def elo(field):
            value = header.get(field, "")
            return int(value) if value.isdigit() else None

        yield (
            ref,
            header.get("UTCDate"),
            header.get("TimeControl"),
            elo("WhiteElo"),
            elo("BlackElo"),
            header["Result"],
            [m.uci() for m in board.move_stack],
        )


def _supplement(path):
    # These games are selected for having puzzles. Only use them to reject
    # pre-existing ideas. They cannot be part of the opening frequency sample.
    with path.open() as stream:
        for line in stream:
            seed = json.loads(line)
            yield (seed["id"], None, None, None, None, None, seed["history"])


def visits(history, *, validate=True):
    """Record every reached position, even after move 20, including terminal nodes."""
    board = chess.Board()
    seen = set()
    for ply, uci in enumerate(history):
        k = key(board)
        if k not in seen:
            seen.add(k)
            yield k, uci, ply
        move = board.parse_uci(uci) if validate else chess.Move.from_uci(uci)
        if not move:
            raise ValueError("null move")
        board.push(move)
    k = key(board)
    if k not in seen:
        yield k, None, len(history)


def add_games(db, path: Path, source: str, *, kind="standard", stream=None):
    """Import one file atomically. Re-importing the same file is idempotent."""
    sha = sources.digest(path)
    old = db.execute("SELECT digest FROM files WHERE name=?", (source,)).fetchone()
    if old:
        if old[0] != sha:
            raise ValueError(f"Input for {source} changed. Rebuild the index.")
        return 0
    skipped = Counter()
    if stream is not None:
        kind = "reference"
    elif kind == "elite":
        stream = _elite(path)
    elif kind == "supplement":
        stream = _supplement(path)
    else:
        stream = _standard(path, skipped)
    count = 0
    batch = []
    with db:
        for ref, date, clock, white, black, result, history in stream:
            if not history or (kind != "supplement" and result not in ("1-0", "0-1", "1/2-1/2")):
                skipped["incomplete"] += 1
                continue
            cursor = db.execute(
                "INSERT OR IGNORE INTO games(ref,source,date,clock,white_elo,black_elo,outcome,moves)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (ref, source, date, clock, white, black, result, " ".join(history)),
            )
            if not cursor.rowcount:
                skipped["duplicate"] += 1
                continue
            try:
                rows = [
                    (k, m, cursor.lastrowid, i)
                    for k, m, i in visits(history, validate=kind == "elite")
                ]
            except ValueError:
                if kind != "elite":
                    raise
                # The historical CSV can contain truncated records. Never count a prefix.
                db.execute("DELETE FROM games WHERE id=?", (cursor.lastrowid,))
                skipped["invalid"] += 1
                continue
            batch.extend(rows)
            count += 1
            if count % 500 == 0:
                db.executemany("INSERT INTO visit VALUES(?,?,?,?)", batch)
                batch.clear()
            if count % 10000 == 0:
                print(f"{source}: {count:,} games", flush=True)
        db.executemany("INSERT INTO visit VALUES(?,?,?,?)", batch)
        db.execute("INSERT INTO files VALUES(?,?,?,?)", (source, sha, count, json.dumps(skipped)))
    return count


def add_books(db, directory):
    with db:
        for item in sources.BOOKS:
            path = directory / item.name
            sources.check(path, item.sha256)
            with path.open(encoding="utf8") as raw:
                for row in csv.DictReader(raw, delimiter="\t"):
                    b = chess.Board()
                    for token in row["pgn"].split():
                        if token.endswith("."):
                            continue
                        parent = key(b)
                        m = b.push_san(token)
                        db.execute(
                            "INSERT OR IGNORE INTO theory VALUES (?,?,?)", (parent, m.uci(), key(b))
                        )
                    db.execute(
                        "INSERT INTO names VALUES(?,?,?,?)",
                        (key(b), row["eco"], row["name"], row["pgn"]),
                    )


def _puzzle_rows(path):
    if path.suffix == ".jsonl":
        with path.open() as stream:
            for line in stream:
                yield json.loads(line)["puzzle"]
    else:
        with open_text(path) as stream:
            for row in csv.DictReader(stream):
                yield row["PuzzleId"], row["FEN"], row["Moves"]


def add_puzzles(db, path):
    with db:
        for puzzle_id, fen, moves in _puzzle_rows(path):
            board = chess.Board(fen)
            setup, solution = moves.split(maxsplit=1)
            if not board.is_valid() or not board.push_uci(setup):
                raise ValueError(f"{puzzle_id}: invalid setup")
            db.execute(
                "INSERT OR IGNORE INTO puzzles VALUES(?,?,?,?,?)",
                (puzzle_id, key(board), key(board.mirror()), board.fen(), solution),
            )


def build(directory: Path, *, extended=True):
    """Build off to the side; the old index remains readable until successful."""
    lab = directory / "lab"
    lab.mkdir(exist_ok=True, parents=True)
    target = lab / "corpus.sqlite"
    tmp = lab / "corpus.building"
    if tmp.exists():
        raise FileExistsError(f"Check unfinished build: {tmp}")
    db = sqlite3.connect(tmp)
    try:
        db.executescript("PRAGMA cache_size=-262144; PRAGMA temp_store=FILE;" + SCHEMA)
        add_books(db, directory)
        for source in sources.PUZZLES:
            sources.check(directory / source.name, source.sha256)
            add_puzzles(db, directory / source.name)
        if extended:
            add_puzzles(db, lab / "seeds.jsonl")
        print("Puzzles:", db.execute("SELECT count(*) FROM puzzles").fetchone()[0], flush=True)
        sources.check(directory / sources.GAMES.name, sources.GAMES.sha256)
        add_games(db, directory / sources.GAMES.name, "2013-01")
        if extended:
            add_games(db, lab / "seeds.jsonl", "puzzle-games", kind="supplement")
            add_games(db, sources.fetch(ELITE, lab), "elite-2025-05", kind="elite")
        db.executescript(INDEXES)
        print(db.execute("SELECT * FROM files").fetchall(), flush=True)
    finally:
        db.close()
    tmp.replace(target)
    return target
