import chess

from metal_puzzle import metrics
from metal_puzzle.review import Research, write_json


def test_free_search_ignores_absent_and_constrained_traces(tmp_path):
    r = Research(None, tmp_path)
    b = chess.Board()
    move = b.parse_uci("e2e4")
    candidates = [
        {"history": [], "move": "e2e4"},
        {"history": [], "move": "g1f3"},
        {"history": ["e2e4"], "move": "e7e5"},
    ]
    trace = {d: [{"depth": d, "pv": ["e2e4" if d == 11 else "d2d4"]}] for d in range(8, 15)}
    write_json(r.cache_path(b, 14, [move]), trace)
    assert metrics._free_search(tmp_path, candidates)["checked"] == 0
    write_json(r.cache_path(b, 14), trace)
    result = metrics._free_search(tmp_path, candidates)
    assert (result["checked"], result["unchecked"]) == (2, 1)
    assert result["missed_through"] == {8: 2, 9: 2, 10: 2, 11: 1, 12: 1, 13: 1, 14: 1}


def test_opening_screen_counts_unique_positions_and_moves_in_current_inventory(tmp_path):
    first = ["e2e4", "c7c5"]
    roots = [
        {"history": first, "candidates": ["f1b5", "d2d4"]},
        {"history": ["d2d4"], "candidates": ["g8f6"]},
        {"history": ["g1f3"], "candidates": []},
    ]
    write_json(tmp_path / "theory-0.jsonl", {"history": first, "picks": [{"move": "d2d4"}]})
    write_json(
        tmp_path / "theory-1.jsonl",
        {"history": first, "picks": [{"move": "d2d4"}, {"move": "e4e5"}]},
    )
    write_json(tmp_path / "theory-2.jsonl", {"history": ["a2a4"], "picks": [{"move": "e7e5"}]})
    assert metrics._opening_screen(tmp_path, roots) == {
        "available": 2,
        "screened": 1,
        "retained_parents": 1,
        "retained_moves": 1,
    }
