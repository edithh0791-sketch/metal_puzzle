from copy import deepcopy

import chess
import pytest

from metal_puzzle import preparation, resistance
from metal_puzzle.analysis import full_board
from metal_puzzle.proof import Incomplete
from metal_puzzle.review import Reject


class Draws:
    """Small synthetic histories test the verifier without a Stockfish binary."""

    def best(self, board, depth, roots=None, *, nodes=0):
        move = (roots or list(board.legal_moves))[0]
        return dict(pv=[move.uci()], depth=depth, nodes=nodes, wdl=[0, 1000, 0], cp=0, mate=None)


class LosingSide(Draws):
    def best(self, *args, **kwargs):
        return super().best(*args, **kwargs) | {"wdl": [0, 0, 1000], "cp": -530}


def test_publication_rechecks_every_legal_reply():
    record = {"seed": {"history": []}, "steps": [{"answer": "e2e4", "fen": chess.STARTING_FEN}]}
    sample = resistance.measure(LosingSide(), record)
    assert resistance.validate(record, sample) == 20
    assert all(r["depth"] >= 24 and r["nodes"] >= 5_000_000 for r in sample[0]["forced"].values())
    for field, value in (
        ("nodes", 4999999),
        ("depth", 23),
        ("wdl", [0, 1000, 0]),
        ("pv", ["e7e6"]),
    ):
        forged = deepcopy(sample)
        forged[0]["forced"]["e7e5"][field] = value
        with pytest.raises(Incomplete):
            resistance.validate(record, forged)
    del sample[0]["forced"]["e7e5"]
    with pytest.raises(Incomplete, match="individual"):
        resistance.validate(record, sample)
    with pytest.raises(Incomplete, match="exceeds"):
        resistance.measure(Draws(), record)


def test_no_responses_to_actual_mate():
    history = ["f2f3", "e7e5", "g2g4"]
    row = {
        "seed": {"history": history},
        "steps": [{"answer": "d8h4", "fen": full_board(history).fen()}],
    }
    assert resistance.measure(None, row) == [None]
    assert resistance.validate(row, [None]) == 0
    with pytest.raises(Incomplete, match="after checkmate"):
        resistance.validate(row, [{"forced": {}}])


def test_opening_comparison_uses_largest_single_group_and_legal_lines():
    record = {
        "history": ["e2e4", "c7c5"],
        "move": "a2a4",
        "stats": [
            {"source": "A", "lines": [{"move": "b1c3"}], "count": 228},
            {"source": "B", "lines": [{"move": "g1f3"}], "count": 300},
        ],
    }
    pair = preparation.comparison(Draws(), record)
    assert pair["source"] == "B" and pair["popular"]["pv"][0] == "g1f3"
    assert pair["loss"] == 0 and pair["fixed"]["pv"] == ["a2a4"]
    record["comparison"] = pair
    preparation.validate_comparison(record)
    for name, field, value in (
        ("popular", "pv", ["b1c3"]),
        ("defense", "nodes", 9999999),
        ("free", "nodes", 19999999),
        ("control", "wdl", [950, 50, 0]),
        ("fixed", "wdl", [50, 30, 920]),
    ):
        corrupted = deepcopy(record)
        corrupted["comparison"][name][field] = value
        with pytest.raises(Incomplete):
            preparation.validate_comparison(corrupted)
    with pytest.raises(Reject):
        preparation.comparison(LosingSide(), record)


def test_interruption_is_a_retry_not_a_rejection(tmp_path, monkeypatch):
    from contextlib import nullcontext

    from metal_puzzle import review
    from metal_puzzle.analysis import IncompleteSearch
    from metal_puzzle.selection import puzzle_code

    seeds = [{"id": k, "ply": 0, "move": "a2a3"} for k in ("slow", "fast")]
    names = [puzzle_code(row) for row in seeds]
    lab = tmp_path / "lab"
    calls = []

    def fake(research, row, limit):
        if not calls:
            calls.append(row["id"])
            raise IncompleteSearch("Insufficient nodes")
        calls.append(row["id"])
        return {"seed": row}

    monkeypatch.setattr(review, "check_puzzle", fake)
    monkeypatch.setattr(review, "stockfish", lambda d: nullcontext())
    assert review.review_rows(tmp_path, seeds) == names[1:]
    assert not (lab / "rejected").exists()
    assert not (lab / "verified" / (names[0] + ".json")).exists()
    pending = lab / "incomplete" / ("review-" + names[0] + ".json")
    assert pending.exists()
    assert review.review_rows(tmp_path, seeds) == names
    assert not pending.exists()
    assert calls == ["slow", "fast", "slow"]


def test_previous_turn_does_not_compare_a_move_to_itself():
    from metal_puzzle import sensitivity

    seed = {"history": ["e2e4", "c7c5", "g1f3"]}
    checks = sensitivity.measure_lead(Draws(), seed)
    result = sensitivity.describe_lead(seed, checks)
    assert result["last"]["pv"][0] == "g1f3"
    assert result["instead"]["pv"][0] != "g1f3"
    assert result["difference"] == 0
    checks["instead"] = checks["last"]
    with pytest.raises(Incomplete, match="repeats"):
        sensitivity.describe_lead(seed, checks)
    checks["instead"] = None
    with pytest.raises(Incomplete, match="alternative"):
        sensitivity.describe_lead(seed, checks)


def test_diverging_continuations_are_evaluated_at_the_shared_node():
    from metal_puzzle import sensitivity

    a = ["e2e4", "e7e5", "f1c4"]
    b = ["e2e4", "e7e5", "g1f3"]
    trace = [
        dict(depth=8, cp=-121, pv=a[:1]),
        dict(depth=9, cp=-198, pv=a),
        dict(depth=10, cp=-405, pv=b),
        dict(depth=30, cp=530, pv=b),
    ]
    r = {"seed": {"move": "e2e4", "history": []}, "confirmation": {"curves": [trace]}}
    evidence = sensitivity.measure_split(Draws(), r)
    assert [s["pv"][0] for s in evidence] == ["f1c4", "g1f3"]
    for sample in evidence:
        sample.setdefault("seldepth", sample["depth"])
    report = sensitivity.describe_split(r, evidence)
    assert report["shallow"] == 9 and report["path"] == a[:2]
    with pytest.raises(Incomplete, match="principal variation"):
        sensitivity.describe_split(r, evidence[::-1])
    evidence[0]["depth"] = 23
    with pytest.raises(Incomplete, match="depth"):
        sensitivity.describe_split(r, evidence)
    trace[1]["pv"] = a[:2]
    assert sensitivity.measure_split(None, r) is None
    assert sensitivity.describe_split(r, None) is None
    with pytest.raises(Incomplete, match="No divergence"):
        sensitivity.describe_split(r, evidence)
