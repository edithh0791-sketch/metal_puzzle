"""Try each legal defense separately after every scored move.

The preliminary gate screens the opponent's replies and studies the leading
ones. The publication gate has no short list. Every reply gets an individual
search with history intact and a second, unrestricted search tests the set.
"""

import json
from pathlib import Path

from .analysis import IncompleteSearch, expected, full_board, stockfish
from .proof import Incomplete, require, score_invariants
from .review import Research, defer, resolved, write_json

MIN_DEPTH = 24
MIN_NODES = 5_000_000
FREE_DEPTH = 26
FREE_NODES = 10_000_000


def positions(record):
    board = full_board(record["seed"]["history"])
    for step in record["steps"]:
        require(board.fen() == step["fen"], "Unexpected solver position")
        board.push_uci(step["answer"])
        yield board
        if "defense" in step:
            board.push_uci(step["defense"]["move"])


def measure(research, record):
    result = []
    for board in positions(record):
        if board.is_checkmate():
            result.append(None)
            continue
        require(not board.is_game_over() and not board.can_claim_draw(), "A draw is available")
        free = research.best(board, FREE_DEPTH, nodes=FREE_NODES)
        require(expected(free) <= 0.10, "Unrestricted defense exceeds ceiling")
        forced = {}
        for m in sorted(board.legal_moves, key=lambda m: m.uci()):
            sample = research.best(board, MIN_DEPTH, [m], nodes=MIN_NODES)
            require(expected(sample) <= 0.10, f"Defense {m.uci()} exceeds ceiling")
            forced[m.uci()] = sample
        result.append({"free": free, "forced": forced})
    return result


def validate(record, evidence):
    require(len(evidence) == len(record["steps"]), "Missing defensive rechecks")
    count = 0
    for board, entry in zip(positions(record), evidence):
        if board.is_checkmate():
            require(entry is None, "Reply after checkmate")
            continue
        require(
            entry and not board.is_game_over() and not board.can_claim_draw(),
            "No defense checked or game drawn",
        )
        required = {m.uci() for m in board.legal_moves}
        require(set(entry["forced"]) == required, "Missing individual reply")
        score_invariants(board, entry["free"], depth=FREE_DEPTH, nodes=FREE_NODES)
        require(expected(entry["free"]) <= 0.10, "Free defense contradicts solution")
        for uci, sample in entry["forced"].items():
            score_invariants(board, sample, root=uci, depth=MIN_DEPTH, nodes=MIN_NODES)
            require(expected(sample) <= 0.10, "Fixed defense contradicts solution")
        count += len(required)
    return count


def audit(directory: Path, paths=None):
    lab = directory / "lab"
    passed = []
    if paths is None:
        paths = sorted((lab / "confirmed").glob("*.json"))
    with stockfish(directory) as engine:
        research = Research(engine, lab)
        for path in paths:
            record = json.loads(path.read_text())
            print("Defenses", path.stem, flush=True)
            try:
                evidence = measure(research, record)
                count = validate(record, evidence)
            except IncompleteSearch as exc:
                defer(lab, "defenses", path.stem, exc)
                continue
            except Incomplete as exc:
                resolved(lab, "defenses", path.stem)
                print("Hold", path.stem, str(exc), flush=True)
                write_json(lab / "defense-hold" / path.name, {"reason": str(exc)})
            else:
                resolved(lab, "defenses", path.stem)
                passed.append(path.stem)
                print("Validated", path.stem, count, flush=True)
    return passed
