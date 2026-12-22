"""Independent publication checks for a candidate, with resumable per-search evidence."""

import hashlib
import json
import os
from pathlib import Path

from .analysis import IncompleteSearch, expected, full_board, stockfish, trace, winning
from .qualify import deceptive, shallow
from .selection import puzzle_code
from .sources import ENGINE_SHA

BUDGETS = (1_000_000, 5_000_000)
CACHE_VERSION = "sf19-clear64-v1"


class Reject(Exception):
    """A completed search contradicted the proposed solution."""


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")
    tmp.replace(path)


def defer(lab, stage, tag, error):
    """Keep timeouts retryable, separate from a completed, negative result."""
    print("Deferred", stage, tag, error, flush=True)
    write_json(
        lab / "incomplete" / f"{stage}-{tag}.json",
        {"stage": stage, "id": tag, "reason": str(error)},
    )


def resolved(lab, stage, tag):
    (lab / "incomplete" / f"{stage}-{tag}.json").unlink(missing_ok=True)


class Research:
    def __init__(self, engine, lab):
        self.engine = engine
        self.cache = lab / "searches"

    def cache_path(self, board, depth, roots=None, *, nodes=0, n=1):
        """The position history and every search constraint determine the key."""
        key = (
            ENGINE_SHA,
            CACHE_VERSION,
            board.root().fen(),
            [m.uci() for m in board.move_stack],
            depth,
            [m.uci() for m in roots] if roots is not None else None,
            nodes,
            n,
        )
        name = hashlib.sha256(json.dumps(key).encode()).hexdigest()
        return self.cache / name[:2] / f"{name}.json"

    def run(self, board, depth, roots=None, *, nodes=0, n=1):
        """Cache complete iterations only."""
        path = self.cache_path(board, depth, roots, nodes=nodes, n=n)
        if path.exists():
            return {int(k): v for k, v in json.loads(path.read_text()).items()}
        results = trace(self.engine, board, depth=depth, roots=roots, multipv=n, min_nodes=nodes)
        write_json(path, results)
        return results

    def best(self, board, depth, roots=None, *, nodes=0):
        results = self.run(board, depth, roots, nodes=nodes)
        return results[max(results)][0]

    def checkpoints(self, board, roots, depth):
        # Each independent search starts from a cleared table. Record its first
        # completed iteration past 1M nodes and another past 5M. Mate is distinct.
        series = self.run(board, depth, roots, nodes=BUDGETS[-1])
        first = next(
            samples[0]
            for d, samples in series.items()
            if d >= 16 and (samples[0]["nodes"] >= BUDGETS[0] or samples[0]["mate"] is not None)
        )
        return [first, series[max(series)][0]]


def _uncontested(samples):
    return all(expected(s) <= 0.55 for s in samples)


def _leader(samples, move):
    return all(winning(s) and s["pv"][0] == move for s in samples)


def _validate_action(research, board, answer, *, root):
    legal = sorted(m.uci() for m in board.legal_moves)
    if answer not in legal or len(legal) < 2 or board.can_claim_draw():
        raise Reject("No meaningful choice or a draw can be claimed")
    best = board.parse_uci(answer)
    others = [board.parse_uci(m) for m in legal if m != answer]
    depth = 26 if root else 23
    principal = research.checkpoints(board, None, depth)
    if not _leader(principal, answer):
        raise Reject("Unstable winner in free search")
    excluded = research.checkpoints(board, others, 22)
    if not _uncontested(excluded):
        raise Reject("Another move survives exclusion search")
    correct = research.checkpoints(board, [best], depth)
    if not _leader(correct, answer):
        raise Reject("Forced and free search disagree")
    return {
        "fen": board.fen(),
        "answer": answer,
        "free": principal,
        "excluded": excluded,
        "legal": len(legal),
        "evaluations": {answer: correct},
    }


def _defenses(research, board):
    """Screen all replies and recheck direct challenges and sacrifice refusals."""
    if board.can_claim_draw():
        raise Reject("Defender can claim a draw")
    count = board.legal_moves.count()
    reply = research.best(board, 22, nodes=BUDGETS[0])
    screen = research.run(board, 11, n=count)[11]
    if {s["pv"][0] for s in screen} != {m.uci() for m in board.legal_moves}:
        raise ValueError("Incomplete defensive search")
    answers = {reply["pv"][0]: reply}
    choices = [s["pv"][0] for s in screen[:2]]
    # Include a plausible recapture, a refusal, and every close challenger.
    for capture in (True, False):
        for s in screen:
            move = board.parse_uci(s["pv"][0])
            if board.is_capture(move) == capture:
                choices.append(move.uci())
                break
    choices.extend(s["pv"][0] for s in screen if expected(s) >= 0.10)
    for uci in dict.fromkeys(choices):
        if uci not in answers:
            answers[uci] = research.best(board, 19, [board.parse_uci(uci)], nodes=200_000)
    if any(expected(s) > 0.10 for s in answers.values()):
        raise Reject("Defensive line needs further analysis")
    return {
        "move": reply["pv"][0],
        "examined": answers,
        "screen": [
            {k: s[k] for k in ("cp", "mate", "wdl", "nodes", "depth")} | {"move": s["pv"][0]}
            for s in screen
        ],
    }


def _complete(research, board, step):
    """Search every other legal first move separately, not only the top MultiPV."""
    checks = step["evaluations"]
    others = [m for m in board.legal_moves if m.uci() != step["answer"]]
    for move in others:
        samples = research.checkpoints(board, [move], 18)
        if not _uncontested(samples):
            raise Reject(f"Alternative {move.uci()} scored above the publication ceiling")
        checks[move.uci()] = samples
    if len(checks) != step["legal"]:
        raise ValueError("Missing move evidence")


def _preflight(research, board, row):
    if not row["bait"] or row["known"]:
        raise Reject("Already published or no alternative")
    chosen, lure = (board.parse_uci(row[k]) for k in ("move", "bait"))
    groups = [research.run(board, 10, [move]) for move in (chosen, lure)]
    if not deceptive(*(shallow(group) for group in groups)):
        raise Reject("Both shallow windows must favor the same alternative")
    comparison = [[data[d][0] for d in range(5, 11)] for data in groups]
    return comparison


def check_puzzle(research, row, limit=3):
    """Only a contiguous prefix of fully verified solver choices may be shown."""
    board = full_board(row["history"])
    shallow_pair = _preflight(research, board, row)
    steps = []
    reason = "choice_limit"
    for index in range(limit):
        choice = row["move"] if not index else research.best(board, 18)["pv"][0]
        alternatives = [m for m in board.legal_moves if m.uci() != choice]
        if not alternatives or expected(research.best(board, 16, alternatives)) > 0.6:
            reason = "no_clear_choice"
            break
        try:
            step = _validate_action(research, board, choice, root=not index)
            after = board.copy()
            after.push_uci(choice)
            if after.is_game_over():
                if after.outcome().winner != board.turn:
                    raise Reject("Terminal move does not win")
            else:
                step["defense"] = _defenses(research, after)
            steps.append((board, step))
            print(row["id"], "prevalidated", board.ply(), choice, flush=True)
            if after.is_game_over():
                reason = "mate"
                break
            after.push_uci(step["defense"]["move"])
            board = after
        except Reject as exc:
            reason = str(exc)
            break

    if len(steps) < 2:
        raise Reject("Fewer than two independent choices: " + reason)
    validated = []
    for board, step in steps:
        try:
            _complete(research, board, step)
        except Reject as exc:
            if len(validated) < 2:
                raise
            reason = str(exc)
            break
        validated.append(step)
        print(row["id"], "verified", len(validated), step["legal"], flush=True)
    return {
        "seed": row,
        "shallow": shallow_pair,
        "steps": validated,
        "stop": reason,
    }


def review_rows(directory: Path, rows, *, maximum=10, decisions=3):
    lab = directory / "lab"
    passed = []
    with stockfish(directory) as engine:
        research = Research(engine, lab)
        for row in rows:
            name = puzzle_code(row)
            output = lab / "verified" / f"{name}.json"
            rejection = lab / "rejected" / f"{name}.json"
            if not output.exists() and not rejection.exists():
                print("Review", name, flush=True)
                try:
                    write_json(output, check_puzzle(research, row, decisions))
                except IncompleteSearch as exc:
                    defer(lab, "review", name, exc)
                    continue
                except Reject as exc:
                    print(name, "reject", exc, flush=True)
                    write_json(rejection, {"reason": str(exc), "seed": row})
            resolved(lab, "review", name)
            if output.exists():
                passed.append(name)
                if len(passed) >= maximum:
                    break
    return passed
