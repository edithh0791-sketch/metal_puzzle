import contextlib
import struct
from dataclasses import FrozenInstanceError

import chess
import chess.engine
import pytest

from metal_puzzle import analysis, provider, similarity
from metal_puzzle.analysis import full_board
from metal_puzzle.proof import Incomplete, verify_tree
from metal_puzzle.qualify import deceptive
from metal_puzzle.review import Research


def test_provider_inert_and_immutable(monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", "anything-else")
    req = provider.DraftRequest("suggest", chess.STARTING_FEN, ("e2e4",))
    with pytest.raises(FrozenInstanceError):
        req.model = "test"
    with pytest.raises(NotImplementedError):
        provider.CodexCLI().generate(req)
    assert provider.status() == {
        "model": "Astra 6.3",
        "enabled": False,
        "transport": "Codex CLI",
        "fallback": None,
    }


@pytest.mark.parametrize("model", ["astra 6.3", "Astra 6.3 ", "auto", "Astra 6.2", "", "other"])
def test_disallow_model_overrides(model):
    with pytest.raises(ValueError, match="Only Astra"):
        provider.DraftRequest("explain", chess.STARTING_FEN, ("d2d4",), model=model)


@pytest.mark.parametrize("allowed", [(), ("a1a8",), ("e2e4", "e2e4"), ("0000",)])
def test_provider_move_validation(allowed):
    with pytest.raises(ValueError):
        provider.DraftRequest("critique", chess.STARTING_FEN, allowed)


def test_dual_reversal_windows():
    assert deceptive([-100, -100, 900] * 2, [0] * 6)
    assert not deceptive([-120] * 3 + [55, -150, 90], [0] * 6)
    assert not deceptive([-300] * 6, [0] * 3 + [-255] * 3)
    assert not deceptive([-200] * 5, [0] * 5)


def test_proof_visits_every_legal_defense():
    # f3 e5 g4 yields a legal mate in one for Black.
    b = full_board(["f2f3", "e7e5", "g2g4"])
    assert verify_tree(b, 1, {"d8h4": {}}, "d8h4") == 1
    with pytest.raises(Incomplete, match="mate leaf"):
        verify_tree(b, 1, {"d8e7": {}}, "d8e7")
    with pytest.raises(Incomplete, match="defense"):
        verify_tree(chess.Board(), 2, {"e2e4": {"e7e5": {"d1h5": {}}}}, "e2e4")
    with pytest.raises(Incomplete, match="first|start"):
        verify_tree(b, 1, {"d8h4": {}}, "d8e7")


def test_limit_and_not_a_win():
    assert analysis.expected({"wdl": [100, 700, 200]}) == pytest.approx(0.45)
    assert analysis.winning({"cp": 200, "mate": None, "wdl": [900, 100, 0]})
    assert not analysis.winning({"cp": 199, "mate": None, "wdl": [999, 1, 0]})
    assert not analysis.winning({"cp": None, "mate": -2, "wdl": [0, 0, 1000]})


def info(d, n, uci="e2e4", rank=1, **flags):
    return dict(
        depth=d,
        seldepth=d + 2,
        nodes=n,
        score=chess.engine.PovScore(chess.engine.Cp(180), False),
        wdl=chess.engine.PovWdl(chess.engine.Wdl(980, 20, 0), False),
        pv=[chess.Move.from_uci(uci)],
        multipv=rank,
        **flags,
    )


class Engine:
    def __init__(self, events):
        self.events = events
        self.calls = []

    @contextlib.contextmanager
    def analysis(self, *args, **opts):
        self.calls.append(opts)
        yield iter(self.events)


def test_complete_iterations_only():
    engine = Engine(
        [info(16, 1200000), info(17, 2000000, upperbound=True), info(18, 5500000, lowerbound=True)]
    )
    with pytest.raises(ValueError, match="Incomplete search"):
        analysis.trace(engine, chess.Board(), depth=18, min_nodes=5_000_000)
    with pytest.raises(ValueError, match="Incomplete node"):
        analysis.trace(engine, chess.Board(), depth=16, min_nodes=5_000_000)
    with pytest.raises(ValueError):
        analysis.trace(
            Engine([info(8, 1000), info(9, 2000, "d2d4", 2)]), chess.Board(), depth=8, multipv=2
        )


def test_cache_uses_history_and_base_fen(tmp_path):
    engine = Engine([info(16, 1200000), info(22, 4800000), info(23, 5500000)])
    research = Research(engine, tmp_path)
    b = full_board(["g1f3", "b8c6", "f3g1", "c6b8"])
    records = research.checkpoints(b, None, 22)
    assert [s["depth"] for s in records] == [16, 23]
    assert research.checkpoints(b, None, 22) == records and len(engine.calls) == 1
    research.checkpoints(chess.Board(b.fen()), None, 22)
    research.checkpoints(b, [b.parse_uci("e2e4")], 22)
    assert len(engine.calls) == 3
    assert len({row["game"] for row in engine.calls}) == 3


def test_normalized_solutions_and_mirror():
    b = chess.Board()
    first = similarity.features("test", b.fen(), "e2e4 e7e5 g1f3")
    other = similarity.features("copy", b.mirror().fen(), "e7e5 e2e4 g8f6")
    assert first[1:3] == other[1:3] and first[4:] == other[4:]
    assert first[4] == "e2e4 g8f6"
    assert int.from_bytes(first[5], "little").bit_count() == 32
    with pytest.raises(ValueError):
        similarity.features("bad", b.fen(), "e2e4 b7b3")


def test_extra_binary_pack_accounting():
    fen = chess.STARTING_FEN.encode()
    path = b"e2e4 e7e5"
    blob = struct.pack("<IHB", 1, 1600, len(fen)) + fen + bytes([len(path)]) + path
    assert list(similarity._records(blob)) == [(fen.decode(), path.decode())]
    with pytest.raises(ValueError):
        list(similarity._records(blob + b" "))
    with pytest.raises(ValueError):
        list(similarity._records(blob[:-1]))


def test_automatic_draw_stops_history():
    draw = ["g1f3", "g8f6", "f3g1", "f6g8"] * 4
    assert full_board(draw).is_fivefold_repetition()
    with pytest.raises(ValueError):
        full_board(draw + ["e2e4"])
