"""A separate deduplicated index for position and tactical comparisons.

The exact index is invariant under colour swap plus vertical reflection.
Horizontal reflection is useful for ranking, never for rejecting an exact match.
The extra theme sample contains no Lichess ids, so its ids are explicitly local.
"""

import json
import sqlite3
import struct
import zipfile
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

import chess

from . import sources
from .corpus import _puzzle_rows, key

COMMIT = "84a1ce66d64e9bbbdb83196b22022bae71aedc1c"
THEMES = sources.Source(
    "puzzles.zip",
    f"https://raw.githubusercontent.com/devyash-cb/lichess-puzzle-extractor/{COMMIT}/puzzles.zip",
    "4832faa9d25694982c306715f85fca5f0e97804965ee5de9b5009c8797226f22",
)


def _records(data, *, reserve=False):
    count = struct.unpack_from("<I", data, 0)[0]
    offset = 4
    for _ in range(count):
        offset += 3 if reserve else 2  # theme id only in reserve, then uint16 rating
        length = data[offset]
        offset += 1
        fen = data[offset : offset + length].decode("ascii")
        offset += length
        length = data[offset]
        offset += 1
        moves = data[offset : offset + length].decode("ascii")
        offset += length
        if not fen or not moves or offset > len(data):
            raise ValueError("Truncated puzzle")
        yield fen, moves
    if len(data) != offset:
        raise ValueError("Unconsumed puzzle bytes")


def extra(path):
    # Never extract paths or execute files from the archive.
    sources.check(path, THEMES.sha256)
    with zipfile.ZipFile(path) as archive:
        for entry in sorted(archive.namelist()):
            if not entry.endswith(".bin"):
                continue
            for index, (fen, moves) in enumerate(
                _records(archive.read(entry), reserve=entry.startswith("reserve/")), 1
            ):
                yield f"local/{entry[:-4]}/{index}", fen, moves


def normalize(board):
    return board if board.turn else board.mirror()


def _flip(uci, mask):
    m = chess.Move.from_uci(uci)
    return chess.Move(m.from_square ^ mask, m.to_square ^ mask, promotion=m.promotion).uci()


def signature(board):
    """One bit per occupied (square, colour, type), independent of piece order."""
    return sum(
        int(board.pieces_mask(piece, color)) << (64 * (piece - 1 + 6 * int(color)))
        for color in chess.COLORS
        for piece in chess.PIECE_TYPES
    )


def features(puzzle_id, fen, moves):
    b = chess.Board(fen)
    if not b.is_valid():
        raise ValueError(f"Invalid source board {puzzle_id}")
    before = key(normalize(b))
    setup, *solution = moves.split()
    if not b.push_uci(setup) or not solution:
        raise ValueError("Invalid game-to-puzzle transition")
    initial = normalize(b)
    mask = 0 if b.turn else 56
    path = [_flip(uci, mask) for uci in solution]
    item = (
        puzzle_id,
        key(initial),
        before,
        initial.fen(),
        " ".join(path),
        signature(initial).to_bytes(96, "little"),
    )
    for step in path:
        if not initial.push_uci(step):
            raise ValueError(f"Null move at {puzzle_id}")
    return item


def build(directory: Path):
    lab = directory / "lab"
    archive = sources.fetch(THEMES, lab)
    target = lab / "similar.sqlite"
    tmp = target.with_suffix(".building")
    if tmp.exists():
        raise FileExistsError(f"Check unfinished similarity index: {tmp}")
    db = sqlite3.connect(tmp)
    try:
        db.executescript("""
            PRAGMA cache_size=-196608;
            CREATE TABLE sample(ref TEXT, position BLOB UNIQUE, setup BLOB,
                                fen TEXT, path TEXT, features BLOB);
            CREATE TABLE batches(label TEXT PRIMARY KEY, read INTEGER, added INTEGER);
        """)
        paths = []
        for item in sources.PUZZLES:
            path = directory / item.name
            sources.check(path, item.sha256)
            paths.append((item.name, _puzzle_rows(path)))
        paths.extend([("seeds", _puzzle_rows(lab / "seeds.jsonl")), ("themes", extra(archive))])
        for name, records in paths:
            with db:
                baseline = db.total_changes
                count = 0
                batch = []
                for ref, fen, moves in records:
                    batch.append(features(ref, fen, moves))
                    count += 1
                    if len(batch) >= 1000:
                        db.executemany("INSERT OR IGNORE INTO sample VALUES (?,?,?,?,?,?)", batch)
                        batch.clear()
                    if count % 100000 == 0:
                        print(name, count, flush=True)
                db.executemany("INSERT OR IGNORE INTO sample VALUES (?,?,?,?,?,?)", batch)
                added = db.total_changes - baseline
                print(name, count, added, flush=True)
                db.execute("INSERT INTO batches VALUES (?,?,?)", (name, count, added))
        db.execute("CREATE INDEX by_setup ON sample(setup)")
        db.execute("CREATE INDEX by_identifier ON sample(ref)")
        print("Positions:", db.execute("SELECT count(*) FROM sample").fetchone()[0], flush=True)
    finally:
        db.close()
    tmp.replace(target)
    return target


@contextmanager
def archive(directory):
    path = (directory / "lab" / "similar.sqlite").resolve()
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    try:
        yield db
    finally:
        db.close()


def _sequence(solution):
    seq = []
    for i, step in enumerate(solution["steps"]):
        seq.append(step["answer"])
        if i < len(solution["steps"]) - 1:
            seq.append(step["defense"]["move"])
    return seq


def _normal_path(board, path):
    return [_flip(s, 56) for s in path] if not board.turn else path


def _graph(board):
    """Directed attack and defense relations keyed by colour and piece type."""
    pieces = board.piece_map()
    edges = Counter()
    for square, piece in pieces.items():
        for dst in chess.scan_forward(board.attacks_mask(square) & board.occupied):
            other = pieces[dst]
            edges[piece.symbol(), other.symbol(), piece.color == other.color] += 1
    return edges


def _motif(board, moves):
    seq = []
    b = board.copy(stack=False)
    for m in moves[:5]:
        move = b.parse_uci(m)
        piece = b.piece_type_at(move.from_square)
        taken = chess.PAWN if b.is_en_passant(move) else b.piece_type_at(move.to_square)
        b.push(move)
        seq.append((piece, taken, move.promotion, b.is_check(), b.is_checkmate()))
    return seq


def _agreement(a, b):
    return sum(x == y for x, y in zip(a, b)) / max(len(a), len(b), 1)


def _rank(query, ref, fen, line, invert, overlap):
    source = chess.Board(fen)
    graph = _graph(source)
    similarity = sum((query["graph"] & graph).values()) / max(
        1, sum((query["graph"] | graph).values())
    )
    src = line.split()[:5]
    if invert:
        src = [_flip(m, 7) for m in src]
    prefix = _agreement(query["moves"], src)
    shapes = _agreement(query["motif"], _motif(source, line.split()))
    value = 0.45 * overlap + 0.18 * similarity + 0.22 * prefix + 0.15 * shapes
    return {
        "id": ref,
        "fen": fen,
        "moves": line.split()[:5],
        "shared": round(value * 100),
        "placement": round(overlap * 100),
        "relations": round(similarity * 100),
        "path": round(prefix * 100),
        "themes": round(shapes * 100),
        "horizontal": invert,
    }


def nearest(db, records, *, size=5, shortlist=100):
    """First rank by occupied piece squares. Rerank a shortlist by relations,
    solver/defender moves and check/capture sequence. This is not a plagiarism
    classifier. It returns comparisons for editorial review.
    """
    from heapq import heappush, heapreplace

    from .analysis import full_board

    queries = {}
    for label, record in records.items():
        root = full_board(record["seed"]["history"])
        board = normalize(root)
        k = key(board)
        match = db.execute("SELECT ref FROM sample WHERE position=?", (k,)).fetchone()
        setup = sorted(x for (x,) in db.execute("SELECT ref FROM sample WHERE setup=?", (k,)))
        moves = _normal_path(root, _sequence(record))[:5]
        queries[label] = {
            "match": match[0] if match else None,
            "setup": setup,
            "heap": [],
            "bits": (signature(board), signature(board.transform(chess.flip_horizontal))),
            "count": len(board.piece_map()),
            "graph": _graph(board),
            "moves": moves,
            "motif": _motif(board, moves),
        }
    active = [(r["heap"], *r["bits"], r["count"]) for r in queries.values() if r["match"] is None]
    if active:
        for rid, raw in db.execute("SELECT rowid,features FROM sample"):
            mask = int.from_bytes(raw, "little")
            count = mask.bit_count()
            for heap, b1, b2, n in active:
                normal = (mask & b1).bit_count()
                mirror = (mask & b2).bit_count()
                shared = normal if normal >= mirror else mirror
                score = shared / (n + count - shared)
                if len(heap) < shortlist:
                    heappush(heap, (score, rid, mirror > normal))
                elif score > heap[0][0]:
                    heapreplace(heap, (score, rid, mirror > normal))
    result = {}
    for name, query in queries.items():
        scored = []
        for overlap, rid, flip in query["heap"]:
            row = db.execute("SELECT ref,fen,path FROM sample WHERE rowid=?", (rid,)).fetchone()
            scored.append(_rank(query, *row, flip, overlap))
        scored.sort(key=lambda s: (-s["shared"], s["id"]))
        result[name] = {"exact": query["match"], "setup": query["setup"], "closest": scored[:size]}
    return result


def compare(directory, paths=None):
    from . import continuations
    from .review import write_json

    lab = directory / "lab"
    paths = paths if paths is not None else sorted((lab / "confirmed").glob("*.json"))
    items = {path.stem: json.loads(path.read_text()) for path in paths}
    if not items:
        raise ValueError("No confirmed items to compare")
    with archive(directory) as db, continuations.archive(directory) as turns:
        coverage = continuations.validate(turns, db)
        findings = nearest(db, items)
        for name, item in items.items():
            findings[name]["turns"] = coverage
            findings[name]["overlap"] = continuations.investigate(turns, item)
    for name, obj in findings.items():
        write_json(lab / "compared" / (name + ".json"), obj)
        print(
            name,
            "exact",
            obj["exact"],
            "overlap",
            obj["overlap"],
            "closest",
            [row["shared"] for row in obj["closest"]],
            flush=True,
        )
    return findings


def check_shortlist(record, comparison):
    """Recompute every displayed similarity component from the archived boards."""
    from .analysis import full_board
    from .proof import require

    root = full_board(record["seed"]["history"])
    board = normalize(root)
    moves = _normal_path(root, _sequence(record))[:5]
    query = {"graph": _graph(board), "moves": moves, "motif": _motif(board, moves)}
    normal = signature(board)
    mirror = signature(board.transform(chess.flip_horizontal))
    scored = comparison["closest"]
    require(
        len(scored) == len({row["id"] for row in scored}) == 5
        and scored == sorted(scored, key=lambda row: (-row["shared"], row["id"])),
        "Invalid shortlist order",
    )
    for row in scored:
        other = chess.Board(row["fen"])
        require(
            other.is_valid()
            and other.turn
            and key(other) != key(board)
            and 1 <= len(row["moves"]) <= 5,
            "Invalid comparison board",
        )
        bits = signature(other)
        a = (normal & bits).bit_count()
        b = (mirror & bits).bit_count()
        overlap = max(a, b) / (bits.bit_count() + normal.bit_count() - max(a, b))
        require(
            row == _rank(query, row["id"], row["fen"], " ".join(row["moves"]), b > a, overlap),
            "Comparison score mismatch",
        )
