import json
from pathlib import Path

import pytest

from metal_puzzle import lab, selection
from metal_puzzle.analysis import expected, full_board
from metal_puzzle.proof import score_invariants
from metal_puzzle.theory import opening_code

FOUR_KNIGHTS = "e4 e5 Nf3 Nc6 Nc3 Nf6 d4 exd4 Nxd4 Bb4 Nxc6 bxc6 Bd3 d5 exd5".split()


def test_opening_pitch_converts_san_and_uci_to_the_same_recipe():
    board, proposed = lab.parse_proposal(FOUR_KNIGHTS, "Bxc3+")
    assert board.san(proposed) == "Bxc3+"
    history = [m.uci() for m in board.move_stack]
    assert opening_code(history, proposed.uci()) == "9d9b50a71d-b4c3"
    assert lab.parse_proposal(history, "b4c3") == (board, proposed)
    castle = "e4 e5 Nf3 Nc6 Bc4 Nf6 O-O d6".split()
    assert lab.parse_proposal(castle, "d4") == lab.parse_proposal(
        [move if move != "O-O" else "e1g1" for move in castle], "d2d4"
    )


@pytest.mark.parametrize(
    "history,move",
    [
        (FOUR_KNIGHTS[:7], "exd4"),
        (FOUR_KNIGHTS, "--"),
        (FOUR_KNIGHTS, "a7a4"),
        (["--"] + FOUR_KNIGHTS[1:], "Bxc3+"),
        ("Nf3 Nf6 Ng1 Ng8 Nf3 Nf6 Ng1 Ng8".split(), "e4"),
        ("f3 e5 g4 Qh4# a3 a6 a4 a5".split(), "e4"),
    ],
)
def test_opening_pitch_rejects_invalid_games(history, move):
    with pytest.raises(ValueError):
        lab.parse_proposal(history, move)


def test_candidate_selects_a_quiet_move_by_side_and_origin():
    candidate = {"id": "abc", "ply": 0, "history": [], "move": "g1f3", "line": ["g1f3", "b8c6"]}
    reply = {
        "id": "def",
        "ply": 1,
        "history": ["g1f3"],
        "move": "b8c6",
        "line": ["b8c6"],
        "branch": {"ply": 0},
    }
    rows = [candidate, reply]
    assert list(selection.matching(rows, origin="real", side="white", pattern="quiet")) == [
        candidate
    ]
    assert list(selection.matching(rows, origin="branch", side="black")) == [reply]
    assert list(selection.matching(rows, pattern="capture")) == []
    assert selection.describe(candidate)["legal"] == 20
    assert selection.describe(reply)["candidate"].endswith("Nc6")


def test_documented_near_miss_is_legal_and_fails_at_first_checkpoint():
    record = json.loads(
        (Path(__file__).resolve().parents[1] / "docs/rejected-example.json").read_text()
    )
    b = full_board(record["history"])
    assert b.san(b.parse_uci(record["candidate"])) == "Qc5"
    b.push_uci(record["candidate"])
    score_invariants(b, record["defense"], root="g5h6", depth=22, nodes=1_000_000)
    b.push_uci("g5h6")
    assert b.fen() == record["decision"]
    for i, n in enumerate(record["checkpoints"]):
        score_invariants(b, record["free"][i], root="d5c7", nodes=n)
        score_invariants(b, record["excluded"][i], root="e2g4", nodes=n)
        for move, scores in record["alternatives"].items():
            score_invariants(b, scores[i], root=move, nodes=n)
    first, last = map(expected, record["alternatives"]["e2g4"])
    assert (first, last) == (0.554, 0.538)
    assert last < record["threshold"] == 0.55 < first
    assert record["verdict"] == "hold"


def test_cli_progress_and_parseable_result_are_separate(monkeypatch, capsys):
    import sys

    from metal_puzzle import __main__

    def report(args):
        print("Searching", args.stage)
        return {"ok": True}

    monkeypatch.setattr(sys, "argv", ["metal_puzzle", "lab", "model"])
    monkeypatch.setattr(lab, "run", report)
    assert __main__.main() == 0
    streams = capsys.readouterr()
    assert json.loads(streams.out) == {"ok": True}
    assert "Searching" in streams.err


def test_new_cohort_can_promote_or_disqualify_a_proposal(monkeypatch, tmp_path):
    from contextlib import nullcontext

    from metal_puzzle import preparation, theory
    from metal_puzzle.analysis import IncompleteSearch
    from metal_puzzle.review import Reject

    proposal = {"history": ["e2e4"], "move": "e7e5"}
    code = opening_code(**proposal)
    path = tmp_path / "lab"
    outcomes = iter(
        (
            Reject("Small cohort"),
            {"loss": [0, 0]},
            Reject("New precedent"),
            IncompleteSearch("Retry"),
        )
    )

    def result(*args):
        outcome = next(outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(theory, "verify_candidate", result)
    monkeypatch.setattr(theory, "connect", lambda *a, **k: nullcontext())
    monkeypatch.setattr(theory, "stockfish", lambda *a, **k: nullcontext())
    monkeypatch.setattr(theory, "reentries", lambda *a: {})
    for name in ["deepen", "validate", "comparison", "validate_comparison"]:
        monkeypatch.setattr(preparation, name, lambda *a: {})
    for verdict in ["declined", "openings", "declined", "incomplete"]:
        assert theory.publish_candidates(tmp_path, [proposal]) == (
            [code] if verdict == "openings" else []
        )
        found = {f.parent.name for f in path.glob("*/*" + code + ".json")}
        assert found == {verdict}


def test_opening_notes_only_call_out_replayed_structural_changes():
    from metal_puzzle import explain

    board, move = lab.parse_proposal(FOUR_KNIGHTS, "Bxc3+")
    assert "c2·c3" in explain.plan(board, move.uci(), [{"line": ["b2c3", "e8g8", "e1g1", "c6d5"]}])
    assert "겹칩니다" not in explain.plan(board, move.uci(), [{"line": ["e1f1", "c3b4"]}])

    start = "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6 Bc4 e6".split()
    board, move = lab.parse_proposal(start, "Bd2")
    previous = board.fen()
    assert "c3의 나이트를" in explain.opening_effect(board, move)
    assert board.fen() == previous
    lines = [{"line": ["f8e7", "c4d3", "e8g8", "e1g1"]}, {"line": ["d8c7", "d1e2", "f8e7", "e1g1"]}]
    plan = explain.plan(board, move.uci(), lines)
    assert "O-O" in plan and "모두" in plan and "2가지 중 2가지" not in plan


def test_real_transposition_example_matches_replayed_position():
    import sqlite3

    from metal_puzzle import theory

    record = json.loads(
        (Path(__file__).resolve().parents[1] / "docs/transposition-example.json").read_text()
    )
    parent = full_board(record["history"])
    assert parent.fen() == record["fen"]
    assert record["parents"]["otb"] == [0, 482] and all(
        x[0] == 0 for x in record["parents"].values()
    )
    result = record["strong"]["fixed"]
    score_invariants(parent, result, root="a2a4", depth=30, nodes=20_000_000)
    assert result["depth"] == 36 and result["cp"] == 17
    parent.push_uci("a2a4")
    other = record["example"]["history"]
    assert other != record["history"] + ["a2a4"]
    assert full_board(other).epd() == parent.epd() == record["after"]
    db = sqlite3.connect(":memory:")
    try:
        db.executescript("""
         CREATE TABLE visit (position BLOB, game INTEGER, ply INTEGER);
         CREATE TABLE games (id INTEGER,source TEXT,date TEXT,outcome TEXT,moves TEXT);
        """)
        assert theory.game_route(db, parent) is None
        for i, name in enumerate(("puzzle-games", "otb")):
            db.execute(
                "INSERT INTO games VALUES(?,?,?,'1-0',?)",
                (i, name, "2025.11.06", " ".join(other) + " e8g8"),
            )
            db.execute("INSERT INTO visit VALUES(?,?,?)", (theory.key(parent), i, len(other)))
        assert theory.game_route(db, parent) == record["example"]
        db.execute("UPDATE visit SET ply=10")
        with pytest.raises(ValueError, match="historical"):
            theory.game_route(db, parent)
    finally:
        db.close()
