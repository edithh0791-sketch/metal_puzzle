"""Independent diagnostics. These never relax the prespecified quality gates."""

from .analysis import expected, full_board
from .proof import require, score_invariants

BUDGETS = (20_000, 200_000)
DEPTHS = range(8, 15)
LEAD_DEPTH = 24
LEAD_NODES = 5_000_000


def unrestricted(research, board):
    path = research.run(board, max(DEPTHS))
    return [path[n][0] for n in DEPTHS]


def missed_through(path, move, depth):
    require(depth in DEPTHS, "Unsupported comparison depth")
    require([s["depth"] for s in path] == list(DEPTHS), "Incomplete unrestricted trace")
    return all(s["pv"][0] != move for s in path if s["depth"] <= depth)


def filter_misses(directory, rows, depth):
    from .analysis import stockfish
    from .review import Research

    with stockfish(directory) as engine:
        research = Research(engine, directory / "lab")
        return [
            s
            for s in rows
            if missed_through(unrestricted(research, full_board(s["history"])), s["move"], depth)
        ]


def _original(seed):
    branch = seed["branch"]
    return full_board([*seed["history"][: branch["ply"]], branch["original"]])


def _check_fork(research, seed):
    branch = seed["branch"]
    b = full_board(seed["history"][: branch["ply"]])
    return {
        key: research.best(
            b,
            LEAD_DEPTH,
            None if u is None else [b.parse_uci(u)],
            nodes=LEAD_NODES,
        )
        for key, u in (
            ("free", None),
            ("original", branch["original"]),
            ("changed", branch["move"]),
        )
    }


def measure(research, seed, *, preview=False):
    # The frozen preview predates the deeper original/changed branch comparison.
    depth, minimum = (16, 0) if preview else (LEAD_DEPTH, LEAD_NODES)
    b = full_board(seed["history"])
    legal = b.legal_moves.count()
    path = unrestricted(research, b)
    ranked = research.run(b, 10, n=legal)[10]
    samples = []
    for nodes in BUDGETS:
        samples.append(
            {
                field: research.best(b, 1, [b.parse_uci(seed[field])], nodes=nodes)
                for field in ("move", "bait")
            }
        )
    context = []
    fork = None
    if seed.get("branch"):
        fork = None if preview else _check_fork(research, seed)
        # Inspect each inherited ply between the altered move and the last
        # move into the puzzle. A legal continuation can still be implausible.
        start = seed["branch"]["ply"] + 1
        lead = full_board(seed["history"][:start])
        original = _original(seed)
        for uci in seed["history"][start:-1]:
            pair = {}
            for prefix, board in (("", lead), ("original_", original)):
                pair[prefix + "free"] = research.best(board, depth, nodes=minimum)
                pair[prefix + "fixed"] = research.best(
                    board, depth, [board.parse_uci(uci)], nodes=minimum
                )
                board.push_uci(uci)
            context.append(pair)
    return {
        "unrestricted": path,
        "ranked": ranked,
        "samples": samples,
        "context": context,
        **({} if preview else {"fork": fork}),
    }


def _score(sample):
    return {k: sample[k] for k in ("cp", "mate", "depth", "nodes", "wdl")} | {
        "pv": sample["pv"][:8]
    }


def describe_fork(seed, tests):
    branch = seed.get("branch")
    if not branch:
        require(tests is None, "Unexpected branch analysis in a real game")
        return None
    require(
        isinstance(tests, dict) and set(tests) == {"original", "changed", "free"},
        "Missing branch check",
    )
    ply = branch["ply"]
    require(
        0 <= ply <= len(seed["history"]) - 2
        and seed["history"][ply] == branch["move"] != branch["original"],
        "Wrong branching move",
    )
    b = full_board(seed["history"][:ply])
    for key, u in (("free", None), ("original", branch["original"]), ("changed", branch["move"])):
        score_invariants(b, tests[key], depth=LEAD_DEPTH, nodes=LEAD_NODES, root=u)
    best = max(expected(s) for s in tests.values())
    return {
        "free": _score(tests["free"]),
        "original": _score(tests["original"]),
        "changed": _score(tests["changed"]),
        "loss": best - expected(tests["changed"]),
        "baseline": best - expected(tests["original"]),
    }


def describe(seed, record, *, preview=False):
    depth, minimum = (16, 0) if preview else (LEAD_DEPTH, LEAD_NODES)
    b = full_board(seed["history"])
    path = record["unrestricted"]
    missed = missed_through(path, seed["move"], 14)
    for entry in path:
        score_invariants(b, entry)
    free = path[DEPTHS.index(10)]
    ranked = record["ranked"]
    roots = []
    for score in ranked:
        score_invariants(b, score, depth=10)
        require(score["depth"] == 10, "Ranking depth mismatch")
        roots.append(score["pv"][0])
    require(sorted(roots) == sorted(m.uci() for m in b.legal_moves), "Incomplete shallow ranking")
    samples = record["samples"]
    require(len(samples) == len(BUDGETS), "Missing node comparison")
    comparison = []
    for n, pair in zip(BUDGETS, samples):
        for field in ("move", "bait"):
            score_invariants(b, pair[field], root=seed[field], nodes=n)
        comparison.append(
            {"budget": n, "correct": _score(pair["move"]), "lure": _score(pair["bait"])}
        )
    fork = None if preview else describe_fork(seed, record.get("fork"))
    start = seed["branch"]["ply"] + 1 if seed.get("branch") else len(seed["history"]) - 1
    moves = seed["history"][start:-1]
    require(len(record["context"]) == len(moves), "Missing lead-in analysis")
    lead = full_board(seed["history"][:start])
    original = _original(seed) if moves else None
    losses = []
    for u, pair in zip(moves, record["context"]):
        score_invariants(lead, pair["free"], depth=depth, nodes=minimum)
        score_invariants(lead, pair["fixed"], root=u, depth=depth, nodes=minimum)
        loss = max(0, expected(pair["free"]) - expected(pair["fixed"]))
        score_invariants(original, pair["original_free"], depth=depth, nodes=minimum)
        score_invariants(original, pair["original_fixed"], root=u, depth=depth, nodes=minimum)
        baseline = max(0, expected(pair["original_free"]) - expected(pair["original_fixed"]))
        losses.append({"uci": u, "ply": lead.ply(), "loss": loss, "baseline": baseline})
        lead.push_uci(u)
        original.push_uci(u)
    return {
        "free": _score(free),
        "path": [_score(sample) for sample in path],
        "missed": missed,
        "answerRank": roots.index(seed["move"]) + 1,
        "baitRank": roots.index(seed["bait"]) + 1,
        "samples": comparison,
        "context": losses,
        **({} if preview else {"fork": fork}),
    }


def measure_lead(research, seed):
    """Inspect the previous decision both on and off the path to the puzzle."""
    previous = full_board(seed["history"][:-1])
    played = previous.parse_uci(seed["history"][-1])
    others = sorted((m for m in previous.legal_moves if m != played), key=lambda m: m.uci())
    return {
        "last": research.best(previous, 24, [played], nodes=5_000_000),
        "instead": research.best(previous, 24, others, nodes=5_000_000) if others else None,
    }


def describe_lead(seed, samples):
    b = full_board(seed["history"][:-1])
    move = seed["history"][-1]
    last = samples["last"]
    other = samples["instead"]
    score_invariants(b, last, root=move, depth=24, nodes=5_000_000)
    require((other is None) == (b.legal_moves.count() == 1), "Missing alternative to setup move")
    if other:
        score_invariants(b, other, depth=24, nodes=5_000_000)
        require(other["pv"][0] != move, "Setup alternative repeats the played move")
    return {
        "last": _score(last),
        "instead": _score(other) if other else None,
        "difference": expected(other) - expected(last) if other else None,
    }


def _split(record):
    """First distinct continuation of the shallow median and the depth-30 PV.

    This compares two recorded lines. It cannot attribute the change in the
    root evaluation to a single cause inside the engine.
    """
    trace = record["confirmation"]["curves"][0]
    band = [s for s in trace if 8 <= s["depth"] <= 10]
    require(
        [s["depth"] for s in band] == [8, 9, 10] and trace[-1]["depth"] == 30,
        "Missing comparison depths",
    )
    require(all(s["cp"] is not None for s in band), "Missing shallow score")
    shallow = sorted(band, key=lambda s: s["cp"])[1]
    a, b = shallow["pv"], trace[-1]["pv"]
    require(a and b and a[0] == b[0] == record["seed"]["move"], "Different first moves")
    # Align with the two boards shown in the reader.
    for i, (x, y) in enumerate(zip(a[:12], b[:12])):
        if x != y:
            path = a[:i]
            board = full_board(record["seed"]["history"] + path)
            return board, path, shallow["depth"], (x, y)
    return None


def measure_split(research, record):
    split = _split(record)
    if split is None:
        return None
    board, _, _, moves = split
    return [research.best(board, 24, [board.parse_uci(m)], nodes=5_000_000) for m in moves]


def describe_split(record, evidence):
    split = _split(record)
    if split is None:
        require(evidence is None, "No divergence within the displayed lines")
        return None
    board, path, depth, moves = split
    require(isinstance(evidence, list) and len(evidence) == 2, "Missing divergence comparison")
    for move, sample in zip(moves, evidence):
        score_invariants(board, sample, root=move, depth=24, nodes=5_000_000)
    return {"path": path, "shallow": depth, "checks": [_score(sample) for sample in evidence]}
