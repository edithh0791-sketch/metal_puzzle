"""Shortlist tactical reversals. Publication requires separate, deeper checks."""

import json
from pathlib import Path
from statistics import median

import chess

from .analysis import evaluate, full_board, stockfish, trace
from .mining import _centipawns


def shallow(group):
    return [_centipawns(group[d][0]) for d in range(5, 11)]


def pair(values):
    return (median(values[:3]), median(values[3:]))


def deceptive(scores, bait):
    """The same alternative must look better in both preregistered windows."""
    return len(scores) == len(bait) == 6 and all(
        x <= -100 and y - x >= 100 for x, y in zip(pair(scores), pair(bait))
    )


def bait_moves(engine, board, best, played=None):
    others = [m for m in board.legal_moves if m != best]
    if not others:
        return []
    samples = trace(engine, board, depth=10, roots=others, multipv=2)
    picks = [chess.Move.from_uci(s["pv"][0]) for d in (7, 10) for s in samples[d]]
    if played is not None and played in others:
        picks.append(played)
    return list(dict.fromkeys(picks))


def grade(engine, row, *, depth=16):
    board = full_board(row["history"])
    best = board.parse_uci(row["move"])
    played = chess.Move.from_uci(row["played"])
    data = trace(engine, board, depth=depth, roots=[best])
    scores = shallow(data)
    deep = data[depth][0]
    record = {
        **row,
        "screen": scores,
        "strong": _centipawns(deep),
        "line": deep["pv"],
        "bait": None,
        "reversal": False,
    }
    if record["strong"] < 75:
        return record
    options = bait_moves(engine, board, best, played)
    gap = -99999
    for move in options:
        other = shallow(trace(engine, board, depth=10, roots=[move]))
        diff = min(y - x for x, y in zip(pair(scores), pair(other)))
        if diff > gap:
            gap = diff
            record.update(bait=move.uci(), bait_scores=other, reversal=deceptive(scores, other))
        if record["reversal"]:
            break
    if options:
        alt = evaluate(engine, board, depth=14, roots=[m for m in board.legal_moves if m != best])[
            0
        ]
        record.update(second=_centipawns(alt), other=alt["pv"][0])
    return record


def grade_batch(directory: Path, *, strict=True, max_records=None, branch=False):
    lab = directory / "lab"
    target = lab / ("branch-graded.jsonl" if branch else "graded.jsonl")
    sources = sorted(lab.glob("branch-*.candidates" if branch else "scout-*.jsonl"))
    cache = set()
    if target.exists():
        for line in target.open():
            r = json.loads(line)
            cache.add((tuple(r["history"]), r["move"]))
    count = 0
    with stockfish(directory) as engine, target.open("a") as out:
        for path in sources:
            with path.open() as data:
                for line in data:
                    if not line.endswith("\n"):
                        continue  # A scout may still be writing its last row.
                    row = json.loads(line)
                    address = tuple(row["history"]), row["move"]
                    if address in cache or (row["known"] and not branch):
                        continue
                    if strict and max(pair(row["screen"])) > -100:
                        continue
                    if max_records is not None and count >= max_records:
                        return count
                    result = grade(engine, row)
                    print(json.dumps(result, separators=(",", ":")), file=out, flush=True)
                    count += 1
                    cache.add(address)
    return count


def make_branches(directory: Path, *, cap=150):
    """Compose new positions by changing a move earlier in a real game.

    Preserve a legal path from the initial position. Never move pieces by
    editing a FEN or take the original published position as a new puzzle.
    """
    lab = directory / "lab"
    output = lab / "branch-v1.candidates"
    seen = set()
    if output.exists():
        with output.open() as old:
            seen.update(tuple(json.loads(line)["history"]) for line in old)
    count = 0
    with (
        stockfish(directory, screening=True) as engine,
        (lab / "graded.jsonl").open() as grades,
        output.open("a") as target,
    ):
        for line in grades:
            seed = json.loads(line)
            if not seed["reversal"] or seed["strong"] < 150 or seed["known"]:
                continue
            root = full_board(seed["history"])
            for distance in (3, 4, 2, 5):
                start = root.copy()
                for _ in range(distance):
                    start.pop()
                changes = evaluate(engine, start, depth=10, multipv=5)
                for choice in changes:
                    candidate = start.copy()
                    move = choice["pv"][0]
                    if move == seed["history"][-distance]:
                        continue
                    candidate.push_uci(move)
                    try:
                        for uci in seed["history"][start.ply() + 1 :]:
                            candidate.push_uci(uci)
                        idea = candidate.parse_uci(seed["move"])
                    except ValueError:
                        continue
                    history = tuple(m.uci() for m in candidate.move_stack)
                    if (
                        history in seen
                        or candidate.epd() == root.epd()
                        or candidate.can_claim_draw()
                        or candidate.is_game_over()
                    ):
                        continue
                    series = trace(engine, candidate, depth=10, roots=[idea])
                    scores = shallow(series)
                    if max(pair(scores)) > -100:
                        continue
                    row = {
                        "id": seed["id"],
                        "ply": candidate.ply(),
                        "move": seed["move"],
                        "played": seed["played"],
                        "known": False,
                        "branch": {
                            "ply": start.ply(),
                            "original": seed["history"][start.ply()],
                            "move": move,
                            "engine_rank": changes.index(choice) + 1,
                        },
                        "screen": scores,
                        "history": history,
                    }
                    print(json.dumps(row, separators=(",", ":")), file=target, flush=True)
                    seen.add(history)
                    count += 1
                    if count >= cap:
                        return count
    return count


def motif_branches(directory: Path, *, cap=120):
    """Look farther back and require a concrete tactical refutation to remain legal.

    Change a move by a different piece in the lead-in, preserve the principal
    tactical exchange as a hypothesis, and let a fresh search try to refute it.
    """
    lab = directory / "lab"
    path = lab / "branch-motifs.candidates"
    previous = set()
    if path.exists():
        with path.open() as old:
            previous.update(r["id"] for r in map(json.loads, old))
    written = 0
    with (
        stockfish(directory, screening=True) as engine,
        path.open("a") as out,
        (lab / "graded.jsonl").open() as grades,
    ):
        for seed in map(json.loads, grades):
            if (
                not seed["reversal"]
                or seed["id"] in previous
                or seed["strong"] < 200
                or seed.get("second", 999) > 55
                or seed["known"]
            ):
                continue
            root = full_board(seed["history"])
            proposals = []
            for distance in (3, 5, 4, 6, 7, 8):
                before = root.copy()
                for _ in range(distance):
                    old = before.pop()
                for move in before.legal_moves:
                    if move == old or before.is_capture(move) != before.is_capture(old):
                        continue
                    b = before.copy()
                    b.push(move)
                    try:
                        for uci in seed["history"][before.ply() + 1 :]:
                            b.push_uci(uci)
                        if b.epd() == root.epd() or b.can_claim_draw() or b.is_game_over():
                            continue
                        b.parse_uci(seed["bait"])
                        test = b.copy()
                        for uci in seed["line"][:6]:
                            test.push_uci(uci)
                    except ValueError:
                        continue
                    # Break ties deterministically, avoid meaningless edits.
                    proposals.append((move.from_square != old.from_square, distance, move.uci(), b))
            hits = 0
            for _, distance, move, b in sorted(proposals, key=lambda p: p[:3])[:36]:
                idea = b.parse_uci(seed["move"])
                series = trace(engine, b, depth=10, roots=[idea], warm=True)
                if max(pair(shallow(series))) > -65:
                    continue
                series = trace(engine, b, depth=14, roots=[idea])
                scores = shallow(series)
                if max(pair(scores)) > -100 or _centipawns(series[14][0]) < 50:
                    continue
                row = {
                    "id": seed["id"],
                    "ply": b.ply(),
                    "move": seed["move"],
                    "played": seed["played"],
                    "known": False,
                    "branch": {
                        "ply": b.ply() - distance,
                        "original": seed["history"][-distance],
                        "move": move,
                    },
                    "screen": scores,
                    "history": [m.uci() for m in b.move_stack],
                }
                print(json.dumps(row, separators=(",", ":")), file=out, flush=True)
                hits += 1
                written += 1
                if written >= cap:
                    return written
                if hits >= 3:
                    break
    return written
