import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import chess
import chess.engine as uci
import pytest

from metal_puzzle.engine import verify_engine

EXAMPLES = Path(__file__).parent / "fixtures" / "examples.csv"
NETWORK = "nn-1a298aa575a0.nnue"


@pytest.fixture
def protocol(monkeypatch):
    engine = Mock(spec=uci.UciProtocol)
    engine.id = {"name": "Stockfish 19"}
    engine.options = {"EvalFile": Mock(default=NETWORK), "MultiPV": Mock()}
    engine.overrides = {}

    async def analysis(board, limit, *, root_moves, game):
        (move,) = root_moves
        assert not board.move_stack
        result = uci.AnalysisResult()
        result.post({"string": f"NNUE evaluation using {NETWORK} (test)"})
        # A temporary bound from the same search must not taint the final score.
        winning = move.uci() != "a5e1" or limit.depth in (7, 12, 22)
        score = uci.Mate(2) if move.uci() == "a2e6" else uci.Cp(240 if winning else -120)
        wdl = uci.Wdl(960, 40, 0) if winning else uci.Wdl(5, 95, 900)
        line = {
            "score": uci.PovScore(score, board.turn),
            "wdl": uci.PovWdl(wdl, board.turn),
            "pv": [move],
            "depth": limit.depth,
            "nodes": 100,
            "multipv": 1,
        }
        result.post({**line, "lowerbound": True})
        if move.uci() == "a5e1" and limit.depth == 7:
            line.update(engine.overrides)
        result.post(line)
        result.set_finished(uci.BestMove(move, None))
        return result

    engine.analysis.side_effect = analysis
    monkeypatch.setattr(uci, "popen_uci", AsyncMock(return_value=(Mock(), engine)))
    return engine


def test_independent_forced_searches_from_solver_perspective(protocol):
    report = verify_engine(Path("stockfish"), EXAMPLES)
    assert json.loads(json.dumps(report)) == report
    protocol.configure.assert_awaited_once_with(
        {"Threads": 1, "Hash": 64, "UCI_ShowWDL": True, "SyzygyProbeLimit": 0}
    )
    examples = report["examples"]
    assert len(examples) == 4
    mate = examples["00sHx"]["searches"][0]
    assert mate["mate"] == 2 and mate["cp"] is None
    control = examples["00sJb"]
    assert control["solver"] == "black" and control["move"] == "a5e1"
    scores = control["searches"]
    assert [s["depth"] for s in scores] == [5, 6, 7, 8, 9, 10, 12, 22]
    assert scores[0]["cp"] == -120 and scores[-1]["cp"] == 240
    assert scores[0]["wdl"] == {"wins": 5, "draws": 95, "losses": 900}
    calls = protocol.analysis.await_args_list
    assert len(calls) == len({call.kwargs["game"] for call in calls}) == 11


@pytest.mark.parametrize(
    "change",
    [
        {"lowerbound": True},
        {"upperbound": True},
        {"depth": 1},
        {"pv": []},
        {"wdl": uci.PovWdl(uci.Wdl(0, 0, 0), chess.WHITE)},
    ],
)
def test_incomplete_or_invalid_result_rejected(protocol, change):
    protocol.overrides = change
    with pytest.raises(ValueError):
        verify_engine(Path("stockfish"), EXAMPLES)


def test_wrong_sign_rejected(protocol):
    protocol.overrides = {"score": uci.PovScore(uci.Cp(-65), chess.BLACK)}
    with pytest.raises(ValueError, match="00sJb at depth 7"):
        verify_engine(Path("stockfish"), EXAMPLES)


def test_wrong_version_rejected(protocol):
    protocol.id["name"] = "Stockfish 18"
    with pytest.raises(ValueError, match="Stockfish 19"):
        verify_engine(Path("stockfish"), EXAMPLES)


def test_wrong_network_rejected(protocol):
    protocol.options["EvalFile"].default = "other.nnue"
    with pytest.raises(ValueError, match="NNUE"):
        verify_engine(Path("stockfish"), EXAMPLES)


def test_missing_example_rejected_before_start(protocol, tmp_path):
    csv = tmp_path / "incomplete.csv"
    csv.write_text("\n".join(EXAMPLES.read_text().splitlines()[:-1]))
    with pytest.raises(ValueError, match="all four"):
        verify_engine(Path("stockfish"), csv)
    protocol.analysis.assert_not_called()
