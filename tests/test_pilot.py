from collections import Counter, defaultdict

import pytest

from metal_puzzle import controls, pilot
from metal_puzzle.proof import Incomplete


def keys():
    sample = {}
    for i in range(10):
        for k in ("target", "control"):
            sample[f"{k}{i}"] = {"kind": k, "pair": i}
    sample.update({f"bad{i}": {"kind": "catch", "pair": None} for i in range(2)})
    return sample


def test_booklets_are_balanced_and_reproducible():
    sample = keys()
    counts = defaultdict(Counter)
    for slot in range(1, 63):
        arm = pilot.arm(slot)
        order = pilot.allocation(sample, slot)
        assert order == pilot.allocation(sample, slot)
        assert len(order) == len(set(order))
        counts[arm].update(order)
        if arm in "AB":
            pairs = [sample[k]["pair"] for k in order if not k.startswith("bad")]
            assert sorted(pairs) == list(range(10))
            kinds = Counter(sample[k]["kind"] for k in order)
            assert kinds["control"] == kinds["target"] == 5
    for k in sample:
        if k.startswith("bad"):
            assert counts["A"][k] == 30 and counts["B"][k] == counts["C"][k] == 0
        else:
            assert counts["A"][k] == counts["B"][k] == 15 and counts["C"][k] == 2


@pytest.mark.parametrize("slot", [0, 63, -12, 3.5, True, "1"])
def test_anonymous_slot_is_an_allocated_integer(slot):
    with pytest.raises(ValueError):
        pilot.arm(slot)


def test_validate_move_times_and_recalculate_success():
    item = {"history": [], "line": ["e2e4", "c7c5", "g1f3"]}
    row = {
        "moves": [["d2d4", 300], ["e2e4", 490], ["g1f3", 1020]],
        "ms": 1020,
        "end": "solved",
        "known": False,
        "error": False,
        "natural": 3,
        "surprise": 5,
        "clarity": 4,
    }
    answer = pilot._measure("B", item, row)
    assert answer["solved"] and not answer["first"] and answer["wrong"] == ["d2d4"]
    for patch in (
        {"ms": 200},
        {"end": "skip"},
        {"moves": [["e2e6", 50]]},
        {"ms": 180001},
        {"moves": [["e2e4", 50], ["g1f3", 40]]},
        {"natural": 6},
    ):
        with pytest.raises(ValueError):
            pilot._measure("B", item, {**row, **patch})


def test_timeouts_are_separate_from_judgments():
    v = {"judgment": "timeout", "ms": 8000, "known": False, "confidence": None}
    late = pilot._measure("A", {}, v)
    response = pilot._measure("A", {}, dict(v, judgment="blunder", ms=3250, confidence=4))
    stats = pilot._summary("A", [late, response])
    assert stats == {"n": 2, "timeout": 1, "blunder_rate": 1, "median_confidence": 4}
    with pytest.raises(Incomplete):
        pilot._measure("A", {}, dict(v, ms=7300))


def test_bootstrap_is_crossed_and_skips_recognized_or_late():
    rows = [
        dict(slot=n, pair=i, kind=kind, judgment=choice, known=False)
        for n in range(12)
        for i in range(10)
        for kind, choice in [("target", "blunder"), ("control", "good")]
    ]
    junk = [dict(rows[0], judgment="timeout"), dict(rows[1], known=True, judgment="blunder")]
    assert pilot.bootstrap(rows + junk, rounds=25) == [100, 100]
    assert pilot.bootstrap(rows[:10]) is None


def test_control_matching_keeps_color_and_decision_count():
    from metal_puzzle.analysis import full_board

    p = controls.profile(full_board(["e2e4"]), ["c7c5", "g1f3", "d7d6"])
    assert controls.distance(p, p) == 0
    assert controls.distance(p, dict(p, color=1)) is None
    assert controls.distance(p, dict(p, decisions=3)) is None
    assert controls.distance(p, dict(p, ply=7)) == 1
    assert controls._shallow_positive([{"cp": 100, "mate": None}] * 6)
    assert not controls._shallow_positive([{"cp": -900, "mate": None}] * 6)
