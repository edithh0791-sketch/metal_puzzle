"""Novelty screening must include later decisions and mirrored transpositions."""

import copy
import sqlite3

import chess
import pytest

from metal_puzzle import continuations, similarity
from metal_puzzle.analysis import full_board
from metal_puzzle.corpus import key
from metal_puzzle.proof import Incomplete


def test_decision_index_includes_only_solver_turns_across_color_swap():
    raw = "e2e4 e7e5 g1f3 b8c6 f1b5"
    line = list(continuations.turns(chess.STARTING_FEN, raw))
    reflected = list(continuations.turns(chess.Board().mirror().fen(), "e7e5 e2e4 g8f6 b1c3 f8b4"))
    assert line == reflected
    assert [n for _, n in line] == [1, 2]
    b = full_board(raw.split()[:3])
    assert line[1][0] == key(b.mirror())
    b.push_uci("b8c6")
    assert key(b) not in {pos for pos, _ in line}


def test_later_solver_turn_is_found_even_when_first_is_new():
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE turns(position BLOB PRIMARY KEY, ref TEXT, decision INTEGER)")
        seq = "d2d4 d7d5 c2c4 e7e6"
        for k, n in continuations.turns(chess.STARTING_FEN, seq):
            db.execute("INSERT INTO turns VALUES (?,?,?)", (k, "sample", n))
        # Move order transposes at the second decision. The first turn is new.
        row = {
            "steps": [
                {"fen": full_board(path.split()).fen()} for path in ("c2c4", "c2c4 d7d5 d2d4")
            ]
        }
        assert continuations.investigate(db, row) == [{"step": 2, "ref": "sample", "decision": 2}]
    finally:
        db.close()


@pytest.mark.parametrize("moves", ["e2e4", "0000 e7e5", "e2e4 e7e6 0000", "e2e4 e7e4"])
def test_incomplete_or_illegal_published_lines_fail(moves):
    with pytest.raises(ValueError):
        list(continuations.turns(chess.STARTING_FEN, moves))


def test_provenance_of_both_indexes_must_agree():
    db = sqlite3.connect(":memory:")
    archive = sqlite3.connect(":memory:")
    try:
        db.executescript("""CREATE TABLE turns(k INT); INSERT INTO turns VALUES (1);
            CREATE TABLE batches(label TEXT,puzzles INT,decisions INT,added INT);
            INSERT INTO batches VALUES ('source', 2, 2, 1);""")
        archive.executescript("""CREATE TABLE batches(label TEXT,read INT);
                              INSERT INTO batches VALUES ('source',2);""")
        assert continuations.validate(db, archive) == {"lines": 2, "visited": 2, "unique": 1}
        db.execute("UPDATE batches SET added=2")
        with pytest.raises(Incomplete, match="count"):
            continuations.validate(db, archive)
        archive.execute("UPDATE batches SET label='unrelated'")
        with pytest.raises(Incomplete, match="different"):
            continuations.validate(db, archive)
    finally:
        db.close()
        archive.close()


def test_offline_similarity_recalculation_rejects_inflated_components():
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE sample(ref,position,setup,fen,path,features)")
        for i, opening in enumerate(["a2a3", "b2b3", "c2c3", "d2d3", "h2h3", "e2e4"]):
            db.execute(
                "INSERT INTO sample VALUES (?,?,?,?,?,?)",
                similarity.features(str(i), chess.STARTING_FEN, opening + " g8f6 g1f3 d7d6"),
            )
        record = {"seed": {"history": ["g2g4"]}, "steps": [{"answer": "g8f6"}]}
        shortlist = similarity.nearest(db, {"test": record})["test"]
        similarity.check_shortlist(record, shortlist)
        for k in ("placement", "relations", "themes", "path", "shared"):
            wrong = copy.deepcopy(shortlist)
            wrong["closest"][0][k] += 1
            with pytest.raises(Incomplete):
                similarity.check_shortlist(record, wrong)
        shortlist["closest"][1] = shortlist["closest"][0]
        with pytest.raises(Incomplete):
            similarity.check_shortlist(record, shortlist)
    finally:
        db.close()
