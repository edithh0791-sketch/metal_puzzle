"""Verify publication records independently of UI state and the search cache.

A mate certificate gives an upper bound on mate length against *every* legal
reply. It makes no claim that a different strategy could not mate faster.
"""

from .analysis import expected, full_board, winning
from .qualify import deceptive
from .review import BUDGETS


class Incomplete(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Incomplete(reason)


def replay(board, moves):
    b = board.copy()
    for m in moves:
        require(not b.is_game_over(), "Move after checkmate or draw")
        require(b.push_uci(m), "Null move")
    return b


def score_invariants(board, sample, *, root=None, depth=1, nodes=0):
    cp, mate = sample["cp"], sample["mate"]
    require((cp is None) != (mate is None), "Ambiguous score units")
    require(mate != 0 and (type(cp) is int or type(mate) is int), "Invalid score")
    require(sample["depth"] >= depth and sample["nodes"] > 0, "Incomplete depth")
    require(sample["nodes"] >= nodes or mate is not None, "Incomplete node budget")
    wdl = sample["wdl"]
    require(
        len(wdl) == 3 and sum(wdl) == 1000 and all(type(v) is int and v >= 0 for v in wdl),
        "Invalid WDL",
    )
    require(
        sample["pv"] and (root is None or sample["pv"][0] == root), "Unexpected principal variation"
    )
    replay(board, sample["pv"])


def _fixed_samples(board, samples, *, depth, root=None):
    require(len(samples) == 2, "Missing checkpoint")
    for s, d, n in zip(samples, (16, depth), BUDGETS):
        score_invariants(board, s, root=root, depth=d, nodes=n)
    require(samples[0]["depth"] <= samples[1]["depth"], "Checkpoints out of order")


def verify_puzzle(record):
    seed = record["seed"]
    board = full_board(seed["history"])
    steps = record["steps"]
    require(seed["ply"] == board.ply() and not seed["known"], "Wrong root or source puzzle")
    require(len(steps) >= 2 and steps[0]["answer"] == seed["move"], "Missing solver decisions")
    require(seed["bait"] != seed["move"], "Lure is the answer")
    require(len(record["shallow"]) == 2, "Missing shallow comparison")
    numbers = []
    for move, curve in zip((seed["move"], seed["bait"]), record["shallow"]):
        require([s["depth"] for s in curve] == list(range(5, 11)), "Invalid shallow depths")
        values = []
        for s in curve:
            score_invariants(board, s, root=move)
            require(s["mate"] is None, "Do not convert shallow mate into centipawns")
            values.append(s["cp"])
        numbers.append(values)
    require(deceptive(*numbers), "Both shallow reversal windows are required")
    for index, step in enumerate(steps):
        require(
            step["fen"] == board.fen() and not board.can_claim_draw(), "Different decision board"
        )
        require(len(board.piece_map()) > 7, "Needs tablebase confirmation")
        answer = step["answer"]
        legal = {m.uci() for m in board.legal_moves}
        require(
            len(legal) == step["legal"] >= 2 and legal == set(step["evaluations"]),
            "Not all legal choices examined",
        )
        depth = 26 if index == 0 else 23
        _fixed_samples(board, step["free"], depth=depth, root=answer)
        _fixed_samples(board, step["excluded"], depth=22)
        require(all(winning(s) for s in step["free"]), "No stable free-search win")
        require(
            all(s["pv"][0] != answer and expected(s) <= 0.55 for s in step["excluded"]),
            "Another move survives exclusion",
        )
        for move, pair in step["evaluations"].items():
            _fixed_samples(board, pair, depth=depth if move == answer else 18, root=move)
            if move == answer:
                require(all(winning(s) for s in pair), "Forced move does not win")
            else:
                require(all(expected(s) <= 0.55 for s in pair), "Non-unique answer")
        board.push_uci(answer)
        if board.is_game_over():
            require(
                index == len(steps) - 1 and board.is_checkmate() and "defense" not in step,
                "Invalid terminal position",
            )
            continue
        require(not board.can_claim_draw(), "Claimable draw for defender")
        defense = step["defense"]
        options = {m.uci() for m in board.legal_moves}
        screened = defense["screen"]
        require(
            options == {s["move"] for s in screened} and len(screened) == len(options),
            "Incomplete defensive screening",
        )
        require(
            all(s["depth"] >= 11 and sum(s["wdl"]) == 1000 for s in screened),
            "Incomplete defensive depth",
        )
        required = {s["move"] for s in screened[:2]} | {defense["move"]}
        required.update(s["move"] for s in screened if expected(s) >= 0.10)
        for capture in (True, False):
            for s in screened:
                if board.is_capture(board.parse_uci(s["move"])) == capture:
                    required.add(s["move"])
                    break
        require(required <= set(defense["examined"]), "Missing critical defense")
        for move, s in defense["examined"].items():
            primary = move == defense["move"]
            score_invariants(
                board,
                s,
                root=move,
                depth=22 if primary else 19,
                nodes=1_000_000 if primary else 200_000,
            )
            require(expected(s) <= 0.10, "Strong defense remains")
        board.push_uci(defense["move"])
    return sum(s["legal"] for s in steps)


def verify_opening(record):
    from .theory import MAX_LOSS, MIN_EXPECTED, MIN_PARENT

    b = full_board(record["history"])
    require(8 <= b.ply() <= 30 and not b.can_claim_draw(), "Ineligible opening parent")
    cohorts = record["stats"]
    require(
        len({c["source"] for c in cohorts}) == len(cohorts)
        and max((c["count"] for c in cohorts), default=0) >= MIN_PARENT,
        "Insufficient cohort",
    )
    for c in cohorts:
        require(
            c["n"] == 0 and all(r["move"] != record["move"] for r in c["lines"]), "Observed move"
        )
        require(
            sum(r["w"] + r["d"] + r["b"] for r in c["lines"]) == c["count"], "Frequency mismatch"
        )
    _fixed_samples(b, record["free"], depth=24)
    _fixed_samples(b, record["tested"], depth=24, root=record["move"])
    require(
        {s["pv"][0] for s in record["free"]} == set(record["controls"]), "Missing forced reference"
    )
    for uci, pair in record["controls"].items():
        _fixed_samples(b, pair, depth=24, root=uci)
    for i, s in enumerate(record["tested"]):
        loss = max(
            0,
            max(expected(pair[i]) for pair in [record["free"], *record["controls"].values()])
            - expected(s),
        )
        require(
            abs(record["loss"][i] - loss) < 1e-9
            and loss <= MAX_LOSS + 1e-9
            and expected(s) >= MIN_EXPECTED,
            "Opening below threshold",
        )
    b.push_uci(record["move"])
    replies = record["replies"]
    root = replies["free"]
    score_invariants(b, root, depth=23, nodes=1_000_000)
    checked = {line["move"] for line in replies["lines"]}
    require(
        root["pv"][0] in checked
        and len(checked) >= 3
        and (not replies["tactical"] or replies["tactical"] in checked),
        "Missing replies",
    )
    require(expected(root) <= 1 - MIN_EXPECTED, "Refutation at free search")
    for line in replies["lines"]:
        score_invariants(b, line["score"], root=line["move"], depth=21, nodes=1_000_000)
        require(expected(line["score"]) <= 1 - MIN_EXPECTED, "Refutation at forced search")
    return len(checked)


def mate_tree(research, board, bound, line, *, limit=4000):
    """One winning strategy and all defenses. Search suggests, chess rules prove."""
    winner = board.turn
    remaining = limit

    def build(b, left, plan):
        nonlocal remaining
        remaining -= 1
        require(remaining >= 0, "Certificate size limit")
        if b.is_checkmate():
            require(b.turn != winner, "Wrong side wins")
            return {}
        require(left > 0 and not b.is_game_over(), "No mate within claimed bound")
        if b.turn != winner:
            require(not b.can_claim_draw(), "Draw claim in mating strategy")
            replies = {}
            for m in b.legal_moves:
                path = plan[1:] if plan and m.uci() == plan[0] else []
                replies[m.uci()] = build(replay(b, [m.uci()]), left - 1, path)
            return replies
        if not plan and left == 1:
            for m in b.legal_moves:
                if b.gives_check(m) and replay(b, [m.uci()]).is_checkmate():
                    return {m.uci(): {}}
        if not plan:
            for depth in [13, 18, 22]:
                sample = research.best(b, depth)
                if sample["mate"] and 0 < sample["mate"] <= (left + 1) // 2:
                    plan = sample["pv"]
                    break
        require(plan, "Engine did not supply a continuation")
        return {plan[0]: build(replay(b, [plan[0]]), left - 1, plan[1:])}

    require(1 <= bound <= 8 and line, "Missing finite mate proposal")
    return build(board, 2 * bound - 1, line)


def verify_tree(board, bound, tree, first):
    """No engine needed. Every opponent node must equal the full legal move set."""
    winner = board.turn

    def visit(b, remaining, node):
        if not node:
            require(b.is_checkmate() and b.turn != winner, "Invalid mate leaf")
            return 1
        require(remaining > 0 and not b.is_game_over(), "Mate tree exceeds bound")
        if b.turn == winner:
            require(len(node) == 1, "Solver strategy must pick a single move")
        else:
            require(not b.can_claim_draw(), "Draw claim in defense")
            require(set(node) == {m.uci() for m in b.legal_moves}, "Omitted a legal defense")
        return sum(visit(replay(b, [m]), remaining - 1, child) for m, child in node.items())

    require(set(tree) == {first}, "Proof does not start with the proposed move")
    return visit(board, 2 * bound - 1, tree)
