"""Look for reversals outside the ordinary depth-16 discovery window.

Rank by when the engine can find the idea. A missed move at depth ten
is interesting for curation, but it is not evidence of human difficulty.
"""

import json
from pathlib import Path

from .analysis import full_board, stockfish, winning
from .mining import _centipawns
from .qualify import grade, pair
from .review import Research, write_json
from .selection import puzzle_code

PROBE = 20_000


def scan(directory: Path):
    lab = directory / "lab"
    pool = []
    for filename in ("graded.jsonl", "branch-graded.jsonl"):
        with (lab / filename).open() as data:
            for row in map(json.loads, data):
                if row.get("known") or max(pair(row["screen"])) > -100:
                    continue
                if row.get("branch") and not 2 <= row["ply"] - row["branch"]["ply"] <= 8:
                    continue
                promising = (
                    row["reversal"] and row["strong"] >= 180 and row.get("second", 999) <= 50
                )
                if promising or row["strong"] < 180:
                    pool.append((not promising, row["strong"], puzzle_code(row), row))
    pool.sort(key=lambda p: p[:3])
    selected = {}
    summary = {}
    with stockfish(directory) as engine:
        research = Research(engine, lab)
        for i, (retry, _, tag, row) in enumerate(pool, 1):
            b = full_board(row["history"])
            fixed = research.best(b, 1, [b.parse_uci(row["move"])], nodes=PROBE)
            sample = {
                "depth": fixed["depth"],
                "nodes": fixed["nodes"],
                "cp": fixed["cp"],
                "mate": fixed["mate"],
                "retry": retry,
            }
            summary[tag] = sample
            if i % 25 == 0:
                print(i, "probes", len(selected), "late reversals", flush=True)
            if fixed["mate"] is not None or fixed["cp"] > -100:
                continue
            free = research.best(b, 10)
            sample["first"] = free["pv"][0]
            if retry:
                # Screen early, keeping the exact same forced move. These
                # tests cannot promote a hypothesis without full verification.
                delayed = research.best(b, 1, [b.parse_uci(row["move"])], nodes=200_000)
                sample["at200k"] = _centipawns(delayed)
                if not winning(delayed) and _centipawns(delayed) < -75:
                    continue
                better = grade(engine, row, depth=21)
                sample["rescored"] = better["strong"]
                if (
                    not better["reversal"]
                    or better["strong"] < 180
                    or better.get("second", 999) > 50
                ):
                    continue
                row = better
            selected[tag] = row
            print(
                "Later", tag, fixed["cp"], sample["first"], row["strong"], row["second"], flush=True
            )
    write_json(lab / "horizon.json", summary)
    out = lab / "late-graded.jsonl"
    tmp = out.with_suffix(".part")
    with tmp.open("w") as lines:
        for key, row in selected.items():
            if summary[key]["retry"]:
                print(json.dumps(row, separators=(",", ":")), file=lines)
    tmp.replace(out)
    return {
        "probes": len(summary),
        "retained": list(selected),
        "additional": sum(summary[key]["retry"] for key in selected),
    }
