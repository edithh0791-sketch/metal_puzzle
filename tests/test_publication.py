import copy

import chess
import pytest

from metal_puzzle import library, publication, realism, selection, sensitivity, theory
from metal_puzzle.analysis import full_board
from metal_puzzle.proof import Incomplete

MOVES = "e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 g8f6".split()


def sample():
    idea = {"history": MOVES.copy(), "move": "e1g1", "name": "Ruy Lopez", "eco": "C78"}
    puzzle = {
        "history": MOVES.copy(),
        "ply": 8,
        "move": "e1g1",
        "id": "game1234",
        "played": "d2d3",
        "bait": "b1c3",
        "known": False,
    }
    return {
        "inputs": [puzzle, idea],
        "puzzles": [selection.puzzle_code(puzzle)],
        "openings": [theory.opening_code(idea["history"], idea["move"])],
        "date": "2026-12-22",
        "version": "test",
    }


def test_manifest_validation_replays_source_and_candidate():
    spec = sample()
    publication._minimal_inputs(spec)
    for k, v in (
        ("bait", "e1g1"),
        ("played", "0000"),
        ("known", True),
        ("ply", 9),
        ("branch", {"original": "b5c6", "move": "b5a4", "ply": 7}),
        ("foreign", 1),
    ):
        altered = copy.deepcopy(spec)
        altered["inputs"][0][k] = v
        with pytest.raises(ValueError):
            publication._minimal_inputs(altered)
    spec["inputs"].reverse()
    with pytest.raises(Incomplete):
        publication._minimal_inputs(spec)


def test_position_profile_from_mover_and_empirical_ranks():
    b = full_board(["e2e4", "d7d5", "e4d5"])
    a = realism.features(b)
    assert a[:3] == (31, 15, -1)
    assert realism.features(b.mirror()) == a
    assert realism.quantiles([[-2, 2], [0, 4], [3, 3], [8, 1]]) == [-2, 0, 3]
    assert realism.features(chess.Board())[3] == 0


def test_profile_uses_separate_cohorts():
    board = full_board(MOVES)
    digests = {name: str(i) for i, name in enumerate(library.LABELS)}
    sample = {
        pool: {
            "info": {
                "version": realism.VERSION,
                "pool": pool,
                "digest": digest,
                "size": realism.SIZE,
            },
            "positions": {"8": [[[n, 200]] for n in realism.features(board)]},
        }
        for pool, digest in digests.items()
    }
    realism.check(sample, digests, {8})
    report = realism.describe(board, sample)
    assert len(report["samples"]) == 4
    assert report["samples"][0]["bands"] == [[n] * 3 for n in realism.features(board)]
    sample["otb"]["positions"]["8"][0][0][1] += 1
    with pytest.raises(Incomplete):
        realism.check(sample, digests, {8})


def test_publication_checks_all_count_arithmetic():
    root = full_board(MOVES)
    raw = {
        **sample()["inputs"][1],
        "stats": [
            {
                "source": "rapid",
                "lines": [{"move": "d2d3", "w": 102, "b": 98, "d": 100}],
                "count": 300,
                "upper95": 1 - 0.05 ** (1 / 300),
                "groups": {"x": {"d2d3": 300}},
            }
        ],
        "support": {
            "rapid": {
                "games": 300,
                "score": 304 / 600,
                "move": "d2d3",
                "events": None,
                "players": {"count": 200, "missing": 0, "interval": [0.48, 0.53]},
            }
        },
    }
    atlas = {
        "pools": [library.LABELS["rapid"]],
        "positions": {root.epd(): [[], [["d2d3", -1, [102, 100, 98]]]]},
    }

    def check():
        publication._opening_statistics(raw, atlas, {"rapid": 300})

    check()
    raw["support"]["rapid"]["score"] += 0.01
    with pytest.raises(Incomplete, match="support"):
        check()
    raw["stats"][0]["groups"]["x"]["d2d3"] = 299
    with pytest.raises(Incomplete, match="Cohort"):
        check()


def test_separate_search_constraints_and_replay():
    b = full_board(MOVES)
    seed = sample()["inputs"][0]

    def candidate(m):
        return dict(cp=0, mate=None, wdl=[0, 1000, 0], depth=10, nodes=250000, pv=[m])

    samples = [
        {"move": candidate(seed["move"]), "bait": candidate(seed["bait"])}
        for _ in sensitivity.BUDGETS
    ]
    ranking = [candidate(m.uci()) for m in b.legal_moves]
    trace = [dict(ranking[0], depth=n) for n in sensitivity.DEPTHS]
    trace[-1] = dict(candidate(seed["move"]), depth=14)
    item = {"ranked": ranking, "unrestricted": trace, "samples": samples, "context": []}
    report = sensitivity.describe(seed, item)
    assert report["answerRank"] > 0 and report["baitRank"] != report["answerRank"]
    assert not report["missed"] and report["free"] == report["path"][2]
    trace[0]["depth"] = 7
    with pytest.raises(Incomplete, match="trace"):
        sensitivity.describe(seed, item)
    trace[0]["depth"] = 8
    item["samples"][-1]["move"]["nodes"] = 199999
    with pytest.raises(Incomplete, match="budget"):
        sensitivity.describe(seed, item)
    item["ranked"].pop()
    with pytest.raises(Incomplete, match="ranking"):
        sensitivity.describe(seed, item)


def test_filter_is_consecutive_from_eight_inclusive():
    path = [dict(depth=n, pv=["b1c3"]) for n in sensitivity.DEPTHS]
    path[3]["pv"] = ["d2d4"]
    assert sensitivity.missed_through(path, "d2d4", 10)
    assert not sensitivity.missed_through(path, "d2d4", 11)
    assert not sensitivity.missed_through(path, "d2d4", 14)
    with pytest.raises(Incomplete, match="trace"):
        sensitivity.missed_through(path[1:], "d2d4", 10)
    with pytest.raises(Incomplete, match="depth"):
        sensitivity.missed_through(path, "d2d4", 7)


def test_replay_branch_against_the_actual_game_at_a_deep_budget():
    seed = {
        "history": ["e2e4", "e7e5", "g1f3", "b8c6"],
        "branch": {"ply": 0, "move": "e2e4", "original": "d2d4"},
    }
    calls = []

    class Stub:
        def best(self, board, depth, roots, *, nodes):
            assert board.fen() == chess.STARTING_FEN
            move = roots[0].uci() if roots else "g1f3"
            calls.append((move, depth, nodes))
            wins = {"g1f3": 54, "e2e4": 12, "d2d4": 60}[move]
            return dict(
                cp=0, mate=None, wdl=[wins, 1000 - wins, 0], depth=depth, nodes=nodes, pv=[move]
            )

    tests = sensitivity._check_fork(Stub(), seed)
    assert calls == [(u, 24, 5_000_000) for u in ["g1f3", "d2d4", "e2e4"]]
    result = sensitivity.describe_fork(seed, tests)
    assert result["loss"] == pytest.approx(0.024)
    assert result["baseline"] == 0
    for key, value, reason in [
        ("nodes", 4_999_999, "node budget"),
        ("depth", 23, "depth"),
        ("pv", ["e2e4"], "principal variation"),
    ]:
        tampered = copy.deepcopy(tests)
        tampered["original"][key] = value
        with pytest.raises(Incomplete, match=reason):
            sensitivity.describe_fork(seed, tampered)
    with pytest.raises(Incomplete, match="Missing branch"):
        sensitivity.describe_fork(seed, None)
    with pytest.raises(Incomplete, match="Unexpected branch"):
        sensitivity.describe_fork({}, tests)
    with pytest.raises(Incomplete, match="Wrong branching"):
        sensitivity.describe_fork(dict(seed, history=["d2d4", "e7e5"]), tests)
