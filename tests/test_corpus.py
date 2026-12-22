import gzip
import sqlite3
from collections import Counter

import chess
import pytest

from metal_puzzle import corpus, monthly, theory
from metal_puzzle.analysis import full_board

LINE = ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6", "b5a4", "g8f6"]
PGN = """[Event "Rated"]
[Site "https://lichess.org/gOOd0123"]
[Result "1-0"]
[UTCDate "2013.01.15"]
[TimeControl "180+0"]
[WhiteElo "1700"]
[BlackElo "1800"]

1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O 1-0
"""


@pytest.fixture
def db():
    database = sqlite3.connect(":memory:")
    database.executescript(corpus.SCHEMA + corpus.INDEXES)
    yield database
    database.close()


def test_keys_include_rule_state():
    board = chess.Board()
    same = board.copy()
    same.halfmove_clock = 22
    assert corpus.key(same) == corpus.key(board)
    same.turn = False
    assert corpus.key(same) != corpus.key(board)
    same.turn = True
    same.castling_rights = 0
    assert corpus.key(same) != corpus.key(board)
    board.push_san("e4")
    same = board.copy()
    same.ep_square = None
    assert corpus.key(board) == corpus.key(same)
    board.push_san("a6")
    board.push_san("e5")
    board.push_san("f5")
    same = board.copy()
    same.ep_square = None
    assert corpus.key(board) != corpus.key(same)
    pinned = chess.Board("k3r3/8/8/3pP3/8/8/8/4K3 w - d6 0 2")
    same = pinned.copy()
    same.ep_square = None
    assert corpus.key(pinned) == corpus.key(same)


def test_count_first_visits_and_terminal_state():
    rows = list(corpus.visits(["g1f3", "g8f6", "f3g1", "f6g8", "e2e4"]))
    assert len(rows) == 5
    assert rows[0] == (corpus.key(chess.Board()), "g1f3", 0)
    assert rows[-1][1:] == (None, 5)
    assert max(Counter(k for k, *_ in rows).values()) == 1
    with pytest.raises(ValueError):
        list(corpus.visits(["0000"]))


def test_atomic_idempotent_and_transposition(db, tmp_path):
    p = tmp_path / "sample.pgn"
    p.write_text(PGN)
    assert corpus.add_games(db, p, "2013-01") == 1
    assert corpus.add_games(db, p, "2013-01") == 0
    assert corpus.add_games(db, p, "other") == 0
    p.write_text(PGN + "\n")
    with pytest.raises(ValueError, match="changed"):
        corpus.add_games(db, p, "2013-01")
    position = full_board(LINE)
    assert theory.is_seen(db, position)
    other = full_board(["g1f3", "b8c6", "e2e4", "e7e5", *LINE[4:]])
    assert theory.known_moves(db, other) == {"e1g1"}
    assert theory.statistics(db, position, "e1g1") == theory.statistics(db, other, "e1g1")
    first = theory.statistics(db, position, "e1g1")[0]
    assert first["n"] == first["count"] == 1
    assert first["groups"]["2013/blitz/1600-1999"] == {"e1g1": 1}
    assert first["lines"] == [{"move": "e1g1", "w": 1, "d": 0, "b": 0}]
    assert theory.statistics(db, full_board(LINE + ["e1g1"]))[0]["count"] == 0


def test_rollback_partial_input(db, tmp_path):
    p = tmp_path / "broken.pgn"
    p.write_text(PGN + "\n" + PGN.replace("gOOd0123", "gOOd0124").replace("Bb5", "Bad"))
    with pytest.raises(ValueError):
        corpus.add_games(db, p, "test")
    assert not db.execute("SELECT * FROM games").fetchall()


def test_invalid_elite_row_has_no_partial_game(db, tmp_path):
    p = tmp_path / "elite.csv.gz"
    with gzip.open(p, "wt") as target:
        target.write("result,utc_date,time_control,moves\n")
        target.write("1-0,2025.05.01,180+0,['e2e4' 'a7a4']\n")
        target.write("0-1,2025.05.01,180+0,['e2e4' 'd7d5']\n")
    assert corpus.add_games(db, p, "elite", kind="elite") == 1
    assert db.execute("SELECT count(*) FROM visit").fetchone()[0] == 3
    assert theory.statistics(db, chess.Board())[0]["lines"][0]["b"] == 1


def test_supplement_is_negative_evidence_only(db, tmp_path):
    f = tmp_path / "seed"
    f.write_text('{"id":"test1234","history":["e2e4","c7c5"]}\n')
    corpus.add_games(db, f, "puzzle-games", kind="supplement")
    assert theory.statistics(db, chess.Board()) == []
    assert theory.known_moves(db, chess.Board()) == {"e2e4"}
    assert theory.is_seen(db, full_board(["e2e4", "c7c5"]))


def test_reject_transposition_without_direct_evidence(db):
    before = full_board(["g1f3", "d7d5"])
    child = full_board(["d2d4", "d7d5", "g1f3"])
    db.execute("INSERT INTO theory VALUES(?,?,?)", (b"first", "g1f3", corpus.key(child)))
    assert "d2d4" not in theory.known_moves(db, before)
    assert before.parse_uci("d2d4") not in theory.unseen_moves(db, before)


def test_separate_attached_cohorts(tmp_path):
    lab = tmp_path / "lab"
    lab.mkdir()
    for file, label, move in [("corpus", "old", "e2e4"), ("reference", "new", "d2d4")]:
        db = sqlite3.connect(lab / (file + ".sqlite"))
        db.executescript(corpus.SCHEMA + corpus.INDEXES)
        db.execute("INSERT INTO files VALUES(?,?,?,?)", (label, "sha", 1, "{}"))
        db.execute(
            "INSERT INTO games(id,ref,source,outcome,moves) VALUES(1,?,?,?,?)",
            (label, label, "0-1", move),
        )
        db.execute("INSERT INTO visit VALUES(?,?,?,?)", (corpus.key(chess.Board()), move, 1, 0))
        db.commit()
        db.close()
    with theory.connect(tmp_path) as db:
        assert theory.known_moves(db, chess.Board()) == {"e2e4", "d2d4"}
        stats = theory.statistics(db, chess.Board(), "d2d4")
        assert [(s["source"], s["n"], s["count"]) for s in stats] == [("old", 0, 1), ("new", 1, 1)]
        assert stats[0]["upper95"] == pytest.approx(0.95)


@pytest.mark.parametrize(
    "value", ["2012-12", "2026-13", "2025-0", "2026-10?foo", "/tmp/x", "2026-02\n"]
)
def test_invalid_month(value):
    with pytest.raises(ValueError):
        monthly.monthly_source(value, "f" * 64)


def test_official_locator():
    item = monthly.monthly_source("2026-03", "c" * 64)
    assert (
        item.url
        == "https://database.lichess.org/standard/lichess_db_standard_rated_2026-03.pgn.zst"
    )
    with pytest.raises(ValueError):
        monthly.monthly_source("2026-01", "bad")
