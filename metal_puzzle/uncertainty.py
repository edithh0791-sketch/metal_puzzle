"""Describe the support behind a *played* opening move, by source.

Resample groups of games, not individuals' names. Cluster intervals describe
sensitivity to repeated players or tournaments. They cannot measure the
score or human difficulty of an unplayed proposal.
"""

import random
from collections import defaultdict

from .corpus import key
from .references import _anon

REPLICATES = 1000
_UNKNOWN = {_anon(s) for s in ("", "?", "unknown", "anonymous", "-")}


def resample(groups, *, seed, repeats=REPLICATES):
    """95% percentile interval for the mover's historical game score."""
    values = sorted(groups.values())
    n = len(values)
    if n < 10:
        return None
    rng = random.Random(seed)
    points = []
    for _ in range(repeats):
        numerator = denominator = 0
        for _ in range(n):
            halfpoints, games = values[rng.randrange(n)]
            numerator += halfpoints
            denominator += games
        points.append(numerator / (2 * denominator))
    points.sort()
    return [round(points[int(0.025 * repeats)], 4), round(points[int(0.975 * repeats) - 1], 4)]


def _group(values, index, seed):
    totals = defaultdict(lambda: [0, 0])
    missing = 0
    for row in values:
        group = row[index]
        if group in _UNKNOWN:
            missing += 1
            continue
        sums = totals[group]
        sums[0] += row[0]
        sums[1] += 1
    return {
        "count": len(totals),
        "missing": missing,
        "interval": None if missing else resample(totals, seed=seed),
    }


def support(db, board, stats):
    """Summaries for the most played alternative, where metadata exists."""
    moves = {
        s["source"]: s["lines"][0]["move"]
        for s in stats
        if s["source"] in ("rapid", "otb") and s["lines"]
    }
    groups = defaultdict(list)
    wins = "1-0" if board.turn else "0-1"
    for source, uci, outcome, white, black, cluster in db.execute(
        """
        SELECT source,uci,outcome,white,black,cluster
        FROM reference.visit AS v
        JOIN reference.games AS g ON g.id=v.game
        JOIN reference.context AS c ON c.ref=g.ref
        WHERE v.position=? AND v.uci IS NOT NULL
    """,
        (key(board),),
    ):
        if uci != moves.get(source):
            continue
        value = 1 if outcome == "1/2-1/2" else 2 if outcome == wins else 0
        groups[source].append((value, white if board.turn else black, cluster))
    output = {}
    for s in stats:
        pool = s["source"]
        if pool not in moves:
            continue
        uci = moves[pool]
        history = groups[pool]
        record = s["lines"][0]
        points = sum(r[0] for r in history)
        if (
            len(history) != sum(record[k] for k in "wdb")
            or points != record["d"] + 2 * record["w" if board.turn else "b"]
        ):
            raise ValueError("Incomplete context for historical score")
        output[pool] = {
            "move": uci,
            "games": len(history),
            "score": points / (2 * len(history)),
            "players": _group(history, 1, pool + uci + "p"),
            "events": _group(history, 2, pool + uci + "e") if pool == "otb" else None,
        }
    return output
