"""Use a second archive of opening prefixes strictly to reject precedents.

Chess Mangrove buckets scores by exact SAN prefix. Reconstruct the tree from
the public file format, replay the retained scores, and look up the resulting
board positions, including transpositions. No names or results are exported.
"""

import json
import re
import sqlite3
import tarfile
from pathlib import Path

import chess

from . import sources

COMMIT = "f793bd483b6841541dbf4c23c6d66d8c1e4677a5"
PROJECT = f"https://github.com/Stravix86/chess-mangrove-masters/tree/{COMMIT}"
ARCHIVE = sources.Source(
    "mangrove.tar.gz",
    f"https://codeload.github.com/Stravix86/chess-mangrove-masters/tar.gz/{COMMIT}",
    "72bdd11f231d3687440da25ad9506cf3592f5a7dd769e8b1cb526988798631b7",
)
MAX_PLY = 31  # Every candidate is reached by at most 30 plies + the proposal.


def _address(moves):
    """FNV-1a path id used in the file layout. Never used for board matching."""
    value = 2166136261
    for octet in " ".join(moves).encode("ascii"):
        value = ((value ^ octet) * 16777619) & 0xFFFFFFFF
    return f"{value:08x}"


def _tables(path):
    nodes = {}
    leaves = {}
    metadata = None
    with tarfile.open(path, "r:gz") as archive:
        for file in archive:
            if not file.isfile() or not file.name.endswith(".json"):
                continue
            if file.size > 4_000_000:
                raise ValueError("Unexpected large opening bucket")
            if file.name.endswith("/index.json"):
                metadata = json.load(archive.extractfile(file))
                continue
            match = re.fullmatch(r"[^/]+/([ln])/([a-f0-9]{2})/([a-f0-9]{8})\.json", file.name)
            if not match or match[2] != match[3][:2] or match[3] in nodes or match[3] in leaves:
                raise ValueError("Unexpected archive structure")
            if match[1] == "n":
                nodes[match[3]] = json.load(archive.extractfile(file))
            else:
                leaves[match[3]] = archive.extractfile(file).read()
    if (
        not metadata
        or metadata["games"] != sum(metadata["sources"].values())
        or (set(re.findall(".{8}", metadata["nodes"])) != nodes.keys())
    ):
        raise ValueError("Invalid prefix manifest")
    return metadata, nodes, leaves


def _paths(nodes, leaves, total):
    """Cross-check every prefix, count, depth and lookup key."""
    pending = [([], total)]
    seen = set()
    while pending:
        moves, n = pending.pop()
        k = _address(moves)
        if k in seen:
            raise ValueError("Duplicate bucket")
        seen.add(k)
        if k in nodes:
            row = nodes[k]
            if sum(entry[1] for entry in row["next"]) > n:
                raise ValueError("Bad successor counts")
            for token, count, *_ in reversed(row["next"]):
                pending.append(([*moves, token], count))
        elif k in leaves:
            row = json.loads(leaves[k])
        else:
            raise ValueError("Missing game prefix")
        if row["p"] != len(moves) or row["total"] != n:
            raise ValueError("Inconsistent SAN prefix")
        if k in leaves:
            yield moves, row["g"]
    if len(seen) != len(nodes) + len(leaves):
        raise ValueError("Unreachable file")


def _slow(start, tokens):
    b = start.copy(stack=False)
    for token in tokens:
        if not b.push_san(token):
            raise ValueError("Unexpected null move")
        yield b.epd()


def _accelerated(c):
    from .audit import _position

    def replay(start, tokens):
        b = start.copy()
        for token in tokens:
            move = c.Move.from_san(token, b)
            b.apply(move)
            fen = b.fen().rsplit(" ", 2)[0]
            if b.en_passant_square:
                fen = _position(b, fen.rsplit(" ", 1)[0], c)
            yield fen

    return replay


def build(directory: Path):
    """Use a unique key per exact EPD. No frequency or game identifiers."""
    lab = directory / "lab"
    target = lab / "precedents.sqlite"
    tmp = target.with_suffix(".building")
    if tmp.exists():
        raise FileExistsError(f"Check unfinished index: {tmp}")
    path = sources.fetch(ARCHIVE, lab)
    try:
        import bulletchess as c
    except ImportError:
        replay = _slow
        start_from = chess.Board
    else:
        replay = _accelerated(c)
        start_from = c.Board.from_fen
    metadata, nodes, leaves = _tables(path)
    print(len(nodes), "nodes", len(leaves), "leaves", flush=True)
    db = sqlite3.connect(tmp)
    n = 0
    fallbacks = 0
    invalid = 0
    batch = set()

    def flush():
        db.executemany(
            "INSERT OR IGNORE INTO observed VALUES(?)", ((fen,) for fen in sorted(batch))
        )
        batch.clear()

    try:
        # This temporary database is never used before a successful atomic rename.
        db.executescript("""
            PRAGMA journal_mode=OFF;
            PRAGMA synchronous=OFF;
            PRAGMA cache_size=-3145728;
            CREATE TABLE observed(epd TEXT PRIMARY KEY) WITHOUT ROWID;
            CREATE TABLE coverage(games INTEGER, skipped INTEGER, maxply INTEGER, digest TEXT);
        """)
        for moves, rows in _paths(nodes, leaves, metadata["games"]):
            b = chess.Board()
            for san in moves[:MAX_PLY]:
                if not b.push_san(san):
                    raise ValueError("Null move in master prefix")
                batch.add(b.epd())
            start = start_from(b.fen())
            remaining = max(0, MAX_PLY - len(moves))
            for row in rows:
                n += 1
                if remaining:
                    tokens = row[-1].split()[:remaining]
                    try:
                        positions = list(replay(start, tokens))
                    except ValueError:
                        fallbacks += 1
                        try:
                            positions = list(_slow(b, tokens))
                        except ValueError:
                            invalid += 1
                            positions = []
                    batch.update(positions)
                if n % 100000 == 0:
                    print(
                        n, "replayed", db.total_changes, "positions", fallbacks, invalid, flush=True
                    )
                if len(batch) >= 120000:
                    flush()
        flush()
        if n != 2_199_852 or invalid:
            raise ValueError(f"Incomplete reference replay: {n} entries, {invalid} invalid")
        print(n, "games", db.total_changes, "unique opening positions", flush=True)
        db.execute("INSERT INTO coverage VALUES(?,?,?,?)", (n, invalid, MAX_PLY, ARCHIVE.sha256))
        db.commit()
    finally:
        db.close()
    tmp.replace(target)
    return target
