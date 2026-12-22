"""Reproduce the forced-move controls in docs/PLAN.ko.md, section 2."""

import asyncio
import csv
from pathlib import Path

import chess
import chess.engine

_NAME = "Stockfish 19"
_NNUE = "nn-1a298aa575a0.nnue"
_OPTIONS = {"Threads": 1, "Hash": 64, "UCI_ShowWDL": True, "SyzygyProbeLimit": 0}
_ANSWERS = {"00sHx": "a2e6", "00sJ9": "e8e1", "00sJb": "a5e1", "00sO1": "e1a5"}
# The control is deliberately non-monotonic. Exact cp may vary between builds.
_DIRECTIONS = {5: -1, 6: -1, 7: 1, 8: -1, 9: -1, 10: -1, 12: 1, 22: 1}


def _positions(path: Path) -> dict[str, tuple[chess.Board, chess.Move]]:
    positions = {}
    with path.open(encoding="utf-8-sig", newline="") as source:
        rows = csv.DictReader(source)
        if not {"PuzzleId", "FEN", "Moves"}.issubset(rows.fieldnames or []):
            raise ValueError("Missing Lichess puzzle columns")
        for row in rows:
            key = row["PuzzleId"]
            moves = (row["Moves"] or "").split()
            if key in positions or len(moves) < 2 or _ANSWERS.get(key) != moves[1]:
                raise ValueError(f"Unexpected or duplicate Lichess example: {key}")
            board = chess.Board(row["FEN"] or "")
            if not board.is_valid() or board.push_uci(moves[0]) == chess.Move.null():
                raise ValueError(f"{key}: invalid setup")
            board.clear_stack()  # Reproduce the post-setup FEN used in the study.
            positions[key] = board, board.parse_uci(moves[1])
    if positions.keys() != _ANSWERS.keys():
        raise ValueError("Expected all four Lichess examples")
    return positions


async def _search(
    engine: chess.engine.UciProtocol, board: chess.Board, move: chess.Move, depth: int
) -> dict:
    # Each new game token makes python-chess send ucinewgame and await readyok.
    stream = await engine.analysis(
        board, chess.engine.Limit(depth=depth), root_moves=[move], game=object()
    )
    final = {}
    network_seen = False
    # Individual info messages matter. Merging them can retain stale bound flags.
    async for info in stream:
        if info.get("string", "").startswith(f"NNUE evaluation using {_NNUE} "):
            network_seen = True
        if "score" in info:
            final = info
    best = await stream.wait()
    if not network_seen:
        raise ValueError(f"Missing NNUE confirmation for {_NNUE}")
    if final.get("depth") != depth or final.get("upperbound") or final.get("lowerbound"):
        raise ValueError(f"No exact score at depth {depth}")
    pv = final.get("pv", [])
    if best.move != move or pv[:1] != [move] or final.get("multipv") != 1:
        raise ValueError(f"Expected a single PV starting with {move}")
    if "wdl" not in final or final.get("nodes", 0) <= 0:
        raise ValueError("Missing WDL or node count")

    score = final["score"].pov(board.turn)
    wdl = final["wdl"].pov(board.turn)
    if min(wdl) < 0 or sum(wdl) != 1000:
        raise ValueError(f"Invalid WDL: {wdl}")
    return {
        "depth": depth,
        "cp": score.score(),
        "mate": score.mate(),
        "wdl": {"wins": wdl.wins, "draws": wdl.draws, "losses": wdl.losses},
        "nodes": final["nodes"],
        "pv": [m.uci() for m in pv],
    }


async def _run(binary: Path, positions: dict) -> dict:
    transport, engine = await chess.engine.popen_uci(str(binary.resolve()))
    try:
        if engine.id.get("name") != _NAME:
            raise ValueError(f"Expected {_NAME}, got {engine.id.get('name')}")
        if "EvalFile" not in engine.options or engine.options["EvalFile"].default != _NNUE:
            raise ValueError(f"Expected NNUE {_NNUE}")
        if "MultiPV" not in engine.options:
            raise ValueError("Missing MultiPV option")
        await engine.configure(_OPTIONS)  # python-chess manages MultiPV separately.
        results = {}
        for key, (board, move) in positions.items():
            searches = []
            for depth in _DIRECTIONS if key == "00sJb" else [12]:
                sample = await _search(engine, board, move, depth)
                if key == "00sHx":
                    passed = sample["mate"] == 2
                else:
                    sign = _DIRECTIONS[depth] if key == "00sJb" else 1
                    passed = sample["cp"] is not None and sample["cp"] * sign > 0
                if not passed:
                    raise ValueError(f"{key} at depth {depth}: unexpected score {sample}")
                searches.append(sample)
            results[key] = {
                "fen": board.fen(),
                "solver": chess.COLOR_NAMES[board.turn],
                "move": move.uci(),
                "searches": searches,
            }
        await engine.quit()
        return {
            "name": _NAME,
            "nnue": _NNUE,
            "options": {**_OPTIONS, "MultiPV": 1},
            "examples": results,
        }
    finally:
        transport.close()


def verify_engine(binary: Path, examples: Path) -> dict:
    """Run four public controls. Scores and WDL always use the solver's perspective."""
    try:
        positions = _positions(examples)
        return asyncio.run(asyncio.wait_for(_run(binary, positions), timeout=120))
    except TimeoutError as exc:
        raise ValueError("Stockfish verification timed out after 120 seconds") from exc
    except (OSError, csv.Error, chess.engine.EngineError) as exc:
        raise ValueError(f"Stockfish verification failed: {exc}") from exc
