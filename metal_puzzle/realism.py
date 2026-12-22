"""Empirical position profiles from a reproducible, non-puzzle game sample.

Compare a playing position with other games that reached the same half-move.
Only marginal histograms are exported. They describe context and cannot tell
us whether a person would actually have played the last move.
"""

import json
import random
import sqlite3
from collections import Counter
from pathlib import Path

import chess

from .library import LABELS
from .proof import require
from .review import write_json

SIZE = 2500
VERSION = "first-visit-profile-1"
MAX_PLY = 180
GROUPS = {"corpus": ("2013-01", "elite-2025-05"), "reference": ("rapid", "otb")}
SIGNALS = ("occupied", "pawns", "balance", "pressure")


def features(b):
    """Piece values exclude kings. Count attacked neighbours of the enemy king."""
    mover = b.turn
    own = b.occupied_co[mover]
    other = b.occupied_co[not mover]
    balance = sum(
        value * ((mask & own).bit_count() - (mask & other).bit_count())
        for mask, value in ((b.pawns, 1), (b.knights | b.bishops, 3), (b.rooks, 5), (b.queens, 9))
    )
    zone = chess.BB_KING_ATTACKS[b.king(not mover)]
    pressure = sum(bool(b.attackers_mask(mover, sq)) for sq in chess.scan_forward(zone))
    return (b.occupied.bit_count(), b.pawns.bit_count(), balance, pressure)


def _sample(db, pool):
    ids = [
        i
        for (i,) in db.execute(
            "SELECT id FROM games WHERE source=? AND outcome IS NOT NULL ORDER BY id", (pool,)
        )
    ]
    require(len(ids) >= SIZE, "Missing source for position comparison")
    selected = random.Random(VERSION + "/" + pool).sample(ids, SIZE)
    stats = {}
    for gid in sorted(selected):
        (moves,) = db.execute("SELECT moves FROM games WHERE id=?", (gid,)).fetchone()
        b = chess.Board()
        for i, u in enumerate(moves.split()[: MAX_PLY + 1]):
            if i >= 8:
                if i not in stats:
                    stats[i] = [Counter() for _ in SIGNALS]
                for hist, n in zip(stats[i], features(b)):
                    hist[n] += 1
            # The canonical games were already replayed legally at index time.
            b.push(chess.Move.from_uci(u))
    return {str(i): [sorted(hist.items()) for hist in cells] for i, cells in stats.items()}


def build(directory: Path, names=tuple(GROUPS)):
    lab = directory / "lab"
    result = {}
    for name in names:
        uri = (lab / (name + ".sqlite")).resolve().as_uri() + "?mode=ro"
        db = sqlite3.connect(uri, uri=True)
        try:
            files = dict(db.execute("SELECT name,digest FROM files"))
            for pool in GROUPS[name]:
                path = lab / ("profiles-" + pool + ".json")
                info = {"version": VERSION, "pool": pool, "size": SIZE, "digest": files[pool]}
                if path.exists():
                    saved = json.loads(path.read_text())
                    if saved["info"] == info:
                        result[pool] = saved
                        continue
                observed = _sample(db, pool)
                result[pool] = {"info": info, "positions": observed}
                write_json(path, result[pool])
                print(pool, SIZE, "sampled games", flush=True)
        finally:
            db.close()
    return result


def select(directory, plies):
    profiles = build(directory)
    out = {}
    for pool, sample in profiles.items():
        out[pool] = {
            "info": sample["info"],
            "positions": {str(i): sample["positions"].get(str(i)) for i in set(plies)},
        }
    return out


def check(records, digests, plies):
    require(set(records) == set(LABELS), "Missing sample pool")
    for pool, record in records.items():
        require(
            record["info"]
            == {"version": VERSION, "pool": pool, "size": SIZE, "digest": digests[pool]},
            "Different reference sample",
        )
        require(set(record["positions"]) == {str(p) for p in plies}, "Wrong comparison turns")
        for i, units in record["positions"].items():
            if units is None:
                require(not 8 <= int(i) <= 100, "Missing representative games")
                continue
            require(len(units) == len(SIGNALS), "Missing profile")
            counts = {sum(n for _, n in hist) for hist in units}
            require(len(counts) == 1 and 0 < min(counts) <= SIZE, "Wrong reference game counts")
            for hist in units:
                values = [k for k, _ in hist]
                require(
                    values == sorted(set(values))
                    and all(type(k) is int and type(n) is int and n > 0 for k, n in hist),
                    "Invalid empirical histogram",
                )


def quantiles(hist):
    n = sum(count for _, count in hist)

    def ranked(p):
        accumulated = 0
        for k, count in hist:
            accumulated += count
            if accumulated * 100 >= p * n:
                return k

    return [ranked(p) for p in (10, 50, 90)]


def describe(board, records):
    rows = []
    for pool in LABELS:
        units = records[pool]["positions"].get(str(board.ply()))
        if not units:
            continue
        n = sum(count for _, count in units[0])
        if n >= 100:
            rows.append({"source": LABELS[pool], "n": n, "bands": [quantiles(h) for h in units]})
    return {"values": list(features(board)), "samples": rows}
