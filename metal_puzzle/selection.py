"""Deterministic curation order. These preferences never replace the gates."""

import hashlib
import json
from collections import Counter
from pathlib import Path

from .analysis import expected, full_board
from .qualify import pair


def puzzle_code(row):
    tag = row["id"] + "-" + str(row["ply"]) + "-" + row["move"]
    if row.get("branch"):
        tag += "-" + hashlib.sha256(str(row["history"]).encode()).hexdigest()[:10]
    return tag


def puzzles(directory):
    lab = directory / "lab"
    rows = []
    for filename in ["graded.jsonl", "branch-graded.jsonl", "late-graded.jsonl"]:
        path = lab / filename
        if not path.exists():
            continue
        with path.open() as lines:
            rows.extend(
                r
                for r in map(json.loads, lines)
                if r["reversal"]
                and r["strong"] >= 180
                and r.get("second", 999) <= 50
                and (not r.get("branch") or 2 <= r["ply"] - r["branch"]["ply"] <= 8)
            )

    # Prefer two strongly negative medians and a meaningful alternative.
    def rank(t):
        return max(pair(t["screen"])) + 0.1 * t["second"], puzzle_code(t)

    return sorted(rows, key=rank)


def order_puzzles(rows, *, skip=()):
    """Alternate sides and origins, deferring near-duplicates from one game."""
    seen = set(skip)
    counts = Counter()
    pending = sorted(rows, key=lambda t: (max(pair(t["screen"])), puzzle_code(t)))
    while pending:
        options = [r for r in pending if r["id"] not in seen]
        if not options:
            return

        def key(r):
            branch = bool(r.get("branch"))
            return (
                counts[branch, r["ply"] % 2],
                not branch,
                max(pair(r["screen"])),
                puzzle_code(r),
            )

        row = min(options, key=key)
        counts[bool(row.get("branch")), row["ply"] % 2] += 1
        seen.add(row["id"])
        yield row


def _opening_key(r):
    # A sorted, reproducible search queue. Prefer agreement at screening depth,
    # active play, late deviations, and a large single-source denominator.
    b = full_board(r["history"])
    m = b.parse_uci(r["move"])
    after = b.copy(stack=False)
    after.push(m)
    pressure = (after.attacks_mask(m.to_square) & after.occupied_co[after.turn]).bit_count()
    tested = r.get("tested", r["initial"])
    best = r.get("best", r["reference"])
    if best["cp"] is None or tested["cp"] is None:
        return 100000
    diff = best["cp"] - tested["cp"]
    flank = 8 if m.uci() in ("a2a4", "h2h4", "a7a5", "h7h5", "b2b4", "g2g4", "b7b5", "g7g5") else 0
    return (
        diff
        + 300 * max(0, expected(best) - expected(tested))
        - min(15, b.ply() - 8)
        - min(max(r["totals"].values()), 1500) / 200
        - 2 * pressure
        - flank
    )


def order_openings(entries):
    seen = set()
    groups = Counter()
    pending = []
    for row in entries:
        ident = (tuple(row["history"]), row["move"])
        if ident in seen:
            continue
        seen.add(ident)
        sample = row.get("tested", row["initial"])
        if expected(sample) < 0.435 or row.get("loss", 0) > 0.055:
            continue
        pending.append((_opening_key(row), ident, row))
    visited = set()
    while pending:

        def cost(pair):
            base, identity, r = pair
            family = r["name"].split(":")[0]
            bonus = 10 * groups[family] + 5 * groups[identity[1]] + 1.5 * groups[r["eco"][0]]
            return (base + bonus, identity)

        chosen = min(pending, key=cost)
        _, identity, r = chosen
        pending.remove(chosen)
        if identity[0] in visited:
            continue
        visited.add(identity[0])
        groups[r["name"].split(":")[0]] += 1
        groups[identity[1]] += 1
        groups[r["eco"][0]] += 1
        yield r


def screened(folder: Path):
    for path in sorted(folder.glob("theory-*.jsonl")):
        with path.open() as source:
            for row in map(json.loads, source):
                yield from row["picks"]


def describe(row):
    """Early first-move labels for picking what to analyze, never a verdict."""
    from . import explain

    board = full_board(row["history"])
    m = board.parse_uci(row["move"])
    line = row["line"]
    reply = line[1] if len(line) > 1 and line[0] == row["move"] else None
    hints = explain.tags(board, row["move"], reply)
    kinds = []
    if board.gives_check(m):
        kinds.append("check")
    if board.is_capture(m):
        kinds.append("capture")
    if m.promotion:
        kinds.append("promotion")
    if "조용한 수" in hints:
        kinds.append("quiet")
    if any(tag.endswith(" 희생") for tag in hints):
        kinds.append("sacrifice")
    return {
        "id": puzzle_code(row),
        "origin": "branch" if row.get("branch") else "real",
        "side": "white" if board.turn else "black",
        "candidate": explain.san(board, row["move"], numbered=True),
        "patterns": kinds,
        "hints": hints,
        "legal": board.legal_moves.count(),
    }


def matching(rows, *, origin=None, side=None, pattern=None):
    for row in rows:
        if origin and (origin == "branch") != bool(row.get("branch")):
            continue
        if side and (side == "white") != (row["ply"] % 2 == 0):
            continue
        if pattern and pattern not in describe(row)["patterns"]:
            continue
        yield row
