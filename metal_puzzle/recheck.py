"""Final re-search, overlooked defenses, and proof-carrying mate variations."""

import json
from pathlib import Path

from .analysis import IncompleteSearch, expected, full_board, stockfish, winning
from .proof import Incomplete, mate_tree, score_invariants, verify_puzzle, verify_tree
from .review import Reject, Research, check_puzzle, defer, resolved, write_json

FINAL_DEPTH = 30
FINAL_NODES = 20_000_000


def _lead(research, seed):
    history = seed["history"]
    original = full_board(history[:-1])
    lead = original.parse_uci(history[-1])
    summary = {"last": research.best(original, 16, [lead]), "instead": research.best(original, 16)}
    branch = seed.get("branch")
    if branch:
        first = full_board(history[: branch["ply"]])
        chosen = first.parse_uci(branch["move"])
        benchmark = research.best(first, 18)
        alternative = research.best(first, 18, [chosen])
        summary["branch"] = {
            "best": benchmark,
            "candidate": alternative,
            "loss": max(0, expected(benchmark) - expected(alternative)),
        }
    return summary


def extend(research, item):
    """Preserve the verified prefix if the position becomes non-unique."""
    seed = item["seed"]
    step = item["steps"][0]
    score = step["evaluations"][step["answer"]][-1]
    if item["stop"] == "choice_limit" and (score["mate"] or 0) > len(item["steps"]):
        updated = check_puzzle(research, seed, limit=min(score["mate"], 6))
        if len(updated["steps"]) > len(item["steps"]):
            item = updated
    verify_puzzle(item)
    board = full_board(seed["history"])
    answer = board.parse_uci(seed["move"])
    bait = board.parse_uci(seed["bait"])
    free = research.best(board, FINAL_DEPTH, nodes=FINAL_NODES)
    print(
        seed["id"],
        "independent root",
        free["depth"],
        free["nodes"],
        free["cp"],
        free["mate"],
        flush=True,
    )
    if free["pv"][0] != seed["move"] or not winning(free):
        raise Reject("Unstable at final depth")
    forced = research.run(board, FINAL_DEPTH, [answer], nodes=FINAL_NODES)
    top = forced[max(forced)][0]
    if not winning(top):
        raise Reject("Final fixed move did not remain winning")
    # Exclude the chosen move afresh in canonical order so that a runner-up
    # hidden by the first pass also gets the larger budget.
    others = sorted((m for m in board.legal_moves if m != answer), key=lambda m: m.uci())
    excluded = research.best(board, 25, others, nodes=FINAL_NODES)
    if expected(excluded) > 0.55:
        raise Reject("Competing winning move at final budget")
    lead = _lead(research, seed)
    # Use the same cleared, candidate-restricted search for both curves.
    # A forcing line may need depth 40+ to reach the node floor while the
    # alternative takes orders of magnitude longer at that depth. Reserve
    # the larger budget for the independent verification and compare
    # candidates at the same pre-registered depths in the chart.
    lure = research.run(board, FINAL_DEPTH, [bait])
    depths = [5, 6, 7, 8, 9, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, FINAL_DEPTH]
    curves = [[data[d][0] for d in depths] for data in (forced, lure)]
    if not winning(curves[0][-1]):
        raise Reject("Not yet winning at the comparison depth")
    if expected(curves[1][-1]) > 0.55:
        raise Reject("Lure unexpectedly survives")
    result = {
        **item,
        "confirmation": {
            "fixed": top,
            "free": free,
            "excluded": excluded,
            "depths": depths,
            "curves": curves,
            "lead": lead,
        },
    }
    mate = top["mate"]
    if mate and 1 <= mate <= 8:
        try:
            tree = mate_tree(research, board, mate, top["pv"])
            leaves = verify_tree(board, mate, tree, seed["move"])
            result["confirmation"]["mate"] = {"tree": tree, "leaves": leaves, "bound": mate}
        except Incomplete as exc:
            raise Reject(f"Mate certificate incomplete: {exc}") from exc
    return result


def confirm_record(record):
    decisions = verify_puzzle(record)
    seed = record["seed"]
    root = full_board(seed["history"])
    data = record["confirmation"]
    score_invariants(root, data["free"], root=seed["move"], depth=FINAL_DEPTH, nodes=FINAL_NODES)
    score_invariants(root, data["excluded"], depth=25, nodes=FINAL_NODES)
    if (
        not winning(data["free"])
        or expected(data["excluded"]) > 0.55
        or (data["excluded"]["pv"][0] == seed["move"])
    ):
        raise Incomplete("Final exclusion failed")
    if len(data["curves"]) != 2 or data["depths"] != [
        5,
        6,
        7,
        8,
        9,
        10,
        12,
        14,
        16,
        18,
        20,
        22,
        24,
        26,
        28,
        FINAL_DEPTH,
    ]:
        raise Incomplete("Missing comparator")
    for move, curve, shallow in zip(
        (seed["move"], seed["bait"]), data["curves"], record["shallow"]
    ):
        if [s["depth"] for s in curve] != data["depths"] or curve[:6] != shallow:
            raise Incomplete("Search series differ")
        for sample in curve:
            score_invariants(root, sample, root=move)
    top = data["fixed"]
    score_invariants(root, top, root=seed["move"], depth=FINAL_DEPTH, nodes=FINAL_NODES)
    if (
        not winning(top)
        or not winning(data["curves"][0][-1])
        or expected(data["curves"][1][-1]) > 0.55
    ):
        raise Incomplete("Failed forced search")
    previous = root.copy()
    played = previous.pop()
    lead = data["lead"]
    score_invariants(previous, lead["last"], root=played.uci(), depth=16)
    score_invariants(previous, lead["instead"], depth=16)
    if ("branch" in lead) != bool(seed.get("branch")):
        raise Incomplete("Missing or unexpected branch evidence")
    if "branch" in lead:
        branch = lead["branch"]
        at = full_board(seed["history"][: seed["branch"]["ply"]])
        score_invariants(at, branch["candidate"], root=seed["branch"]["move"], depth=18)
        score_invariants(at, branch["best"], depth=18)
        loss = max(0, expected(branch["best"]) - expected(branch["candidate"]))
        if abs(loss - branch["loss"]) > 1e-9:
            raise Incomplete("Incorrect branch score")
    if 1 <= (top["mate"] or 0) <= 8 and "mate" not in data:
        raise Incomplete("Missing mate certificate")
    if "mate" in data:
        proof = data["mate"]
        leaves = verify_tree(root, proof["bound"], proof["tree"], seed["move"])
        if leaves != proof["leaves"] or top["mate"] != proof["bound"]:
            raise Incomplete("Inconsistent mate certificate")
    return decisions


def recheck(directory: Path, paths=None):
    lab = directory / "lab"
    passed = []
    with stockfish(directory) as engine:
        research = Research(engine, lab)
        for source in sorted((lab / "verified").glob("*.json")) if paths is None else paths:
            target = lab / "confirmed" / source.name
            quarantine = lab / "quarantine" / source.name
            if not target.exists() and not quarantine.exists():
                print("Confirm", source.name, flush=True)
                item = json.loads(source.read_text())
                try:
                    updated = extend(research, item)
                    count = confirm_record(updated)
                except IncompleteSearch as exc:
                    defer(lab, "confirm", source.stem, exc)
                    continue
                except (Reject, Incomplete) as exc:
                    write_json(quarantine, {"reason": str(exc), "seed": item["seed"]})
                    print("Quarantined", source.name, exc, flush=True)
                else:
                    write_json(target, updated)
                    print("Confirmed", source.name, count, flush=True)
            resolved(lab, "confirm", source.stem)
            if target.exists():
                passed.append(source.name)
    return passed
