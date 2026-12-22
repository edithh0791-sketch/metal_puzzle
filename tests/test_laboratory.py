import argparse
import json
import sqlite3
from pathlib import Path

import chess
import pytest

from metal_puzzle import corpus, explain, lab, precedents, publication, theory, uncertainty
from metal_puzzle.analysis import full_board
from metal_puzzle.proof import Incomplete


def test_disabled_provider_via_cli(tmp_path):
    parser = argparse.ArgumentParser()
    lab.commands(parser.add_subparsers())
    args = parser.parse_args(["lab", "model"])
    args.data_dir = tmp_path
    assert lab.run(args) == {
        "model": "Astra 6.3",
        "transport": "Codex CLI",
        "enabled": False,
        "fallback": None,
    }
    with pytest.raises(SystemExit):
        parser.parse_args(["lab", "scan", "--shards", "0"])


def test_reconstruct_file_buckets_and_reject_bad_counts():
    nodes = {"811c9dc5": {"p": 0, "total": 1, "next": [["e4", 1]]}}
    leaves = {"871ad3bc": json.dumps({"p": 1, "total": 1, "g": [["c5 Nf3"]]})}
    assert list(precedents._paths(nodes, leaves, 1)) == [(["e4"], [["c5 Nf3"]])]
    with pytest.raises(ValueError, match="Missing"):
        list(precedents._paths(nodes, {}, 1))
    nodes["811c9dc5"]["total"] = 2
    with pytest.raises(ValueError, match="Inconsistent"):
        list(precedents._paths(nodes, leaves, 1))


def test_vetoes_remove_aggregate_and_transposed_destinations():
    db = sqlite3.connect(":memory:")
    try:
        db.executescript(
            corpus.SCHEMA
            + """
            ATTACH ':memory:' AS veto;
            CREATE TABLE veto.seen(position BLOB,uci TEXT,child BLOB);
            ATTACH ':memory:' AS archive;
            CREATE TABLE archive.sample(position BLOB);
            ATTACH ':memory:' AS prefixes;
            CREATE TABLE prefixes.observed(epd TEXT PRIMARY KEY);
        """
        )
        b = chess.Board()
        after = full_board(["e2e4"])
        db.execute("INSERT INTO prefixes.observed VALUES(?)", (after.epd(),))
        db.execute("INSERT INTO veto.seen VALUES(?,?,?)", (corpus.key(b), "d2d4", None))
        remaining = {m.uci() for m in theory.unseen_moves(db, b)}
        assert len(remaining) == 18 and not remaining & {"e2e4", "d2d4"}
        assert theory.statistics(db, b) == []
    finally:
        db.close()


def test_nullable_cluster_intervals_are_deterministic():
    groups = {str(i): [1, 1] for i in range(12)}
    assert uncertainty.resample(groups, seed=5, repeats=100) == [0.5, 0.5]
    assert uncertainty.resample({"a": [2, 1]}, seed=0) is None
    mixed = {str(i): [i % 3, 1] for i in range(30)}
    a = uncertainty.resample(mixed, seed=1, repeats=100)
    assert a == uncertainty.resample(mixed, seed=1, repeats=100)
    assert a[0] < 0.5 < a[1]


@pytest.mark.parametrize("bad", ["../secret", "/tmp/x", "", "a.b", "a b"])
def test_invalid_selection_paths_are_never_opened(bad):
    selection = {"puzzles": [bad], "openings": ["abc-abc"], "date": "2026-12-22", "version": "test"}
    with pytest.raises(Incomplete):
        publication.manifest(Path("missing"), selection)


def test_explanations_follow_the_moves():
    b = full_board(["f2f3", "e7e5", "g2g4"])
    assert "체크메이트" in explain.describe(b, b.parse_uci("d8h4"))
    assert "안티" in explain.family("Indian Defense: Anti-Nimzo-Indian", "E10")
    b = chess.Board()
    assert "나이트가" in explain.describe(b, b.parse_uci("g1f3"))
    assert explain.conversion(b, ["e2e4", "c7c5", "g1f3"]) is None
