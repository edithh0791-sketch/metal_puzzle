"""Stockfish search primitives shared by discovery and publication checks.

Every reported score is relative to the player to move at the search root.
Warm hash tables are only used for inexpensive, disposable discovery filters.
"""

import os
import sys
from contextlib import contextmanager
from pathlib import Path

import chess
import chess.engine

from . import sources
from .engine import _NAME, _NNUE, _OPTIONS


class IncompleteSearch(ValueError):
    """The requested search budget was not met. It is safe to retry later."""


def expected(sample: dict) -> float:
    win, draw, _ = sample["wdl"]
    return (win + draw / 2) / 1000


def winning(sample: dict) -> bool:
    return (sample["mate"] or 0) > 0 or (
        sample["cp"] is not None and sample["cp"] >= 200 and sample["wdl"][0] >= 900
    )


def full_board(history: list[str]) -> chess.Board:
    board = chess.Board()
    for uci in history:
        if board.is_game_over() or not board.push_uci(uci):
            raise ValueError("Move after game over or null move")
    return board


@contextmanager
def stockfish(directory: Path, *, screening: bool = False):
    binary = directory / sources.ENGINE
    sources.check(binary, sources.ENGINE_SHA)
    engine = chess.engine.SimpleEngine.popen_uci(str(binary.resolve()), timeout=300)
    try:
        if engine.id["name"] != _NAME or engine.options["EvalFile"].default != _NNUE:
            raise ValueError("Unexpected engine or NNUE")
        engine.configure({**_OPTIONS, "Hash": 8 if screening else _OPTIONS["Hash"]})
        yield engine
    finally:
        engine.quit()


def _record(info: dict) -> dict:
    score = info["score"].relative
    wdl = list(info["wdl"].relative)
    if sum(wdl) != 1000 or min(wdl) < 0:
        raise ValueError("Invalid Stockfish WDL")
    return {
        "depth": info["depth"],
        "seldepth": info["seldepth"],
        "nodes": info["nodes"],
        "cp": score.score(),
        "mate": score.mate(),
        "wdl": wdl,
        "pv": [m.uci() for m in info["pv"]],
    }


def trace(
    engine, board: chess.Board, *, depth: int, roots=None, warm=False, min_nodes=0, multipv=1
) -> dict[int, list[dict]]:
    """Keep complete iterations only. For two floors, stop after both are met.

    A proved terminal mate may finish with very few nodes even at depth 245.
    Retain its actual search effort instead of claiming a larger budget.
    """
    if board.is_game_over() or depth < 1 or min_nodes < 0 or multipv < 1:
        raise ValueError("Invalid search request")
    if roots is not None and (not roots or any(m not in board.legal_moves for m in roots)):
        raise ValueError("Invalid search moves")
    n = min(multipv, len(roots) if roots is not None else board.legal_moves.count())
    results = {}
    last = []
    diagnostic = os.environ.get("METAL_TRACE") == "1"
    target = 245 if min_nodes else depth
    with engine.analysis(
        # A quiet alternative can take longer than a forced win at equal
        # depth. Keep CPU contention out of the acceptance rule. The time
        # limit is a safety stop, never a substitute for a completed depth.
        board,
        chess.engine.Limit(depth=target, time=7200 if min_nodes or depth >= 20 else 600),
        multipv=n,
        root_moves=roots,
        game=None if warm else object(),
    ) as stream:
        for info in stream:
            if not info.get("pv") or "score" not in info:
                continue
            if info.get("upperbound") or info.get("lowerbound"):
                continue
            rank = info.get("multipv", 1)
            d = info["depth"]
            if rank == 1:
                last = []
            if rank == len(last) + 1 and (not last or last[0]["depth"] == d):
                last.append(_record(info))
            if len(last) != n:
                continue
            results[d] = last
            best = last[0]
            if diagnostic and d >= 20:
                print(
                    f"depth {d}/{depth}, {best['nodes']:,} nodes, {best['pv'][0]}, "
                    f"{info.get('nps', 0):,} nps",
                    file=sys.stderr,
                    flush=True,
                )
            if d >= depth and (best["nodes"] >= min_nodes or best["mate"] is not None):
                break
    if not results or max(results) < depth:
        raise IncompleteSearch(f"Incomplete search at {board.fen()} (requested depth {depth})")
    final = results[max(results)][0]
    if final["nodes"] < min_nodes and final["mate"] is None:
        raise IncompleteSearch(
            f"Incomplete node budget at {board.fen()} for {final['pv'][0]}: "
            f"depth {final['depth']}, {final['nodes']} of {min_nodes} nodes"
        )
    return results


def evaluate(engine, board, *, depth, roots=None, min_nodes=0, multipv=1):
    results = trace(engine, board, depth=depth, roots=roots, min_nodes=min_nodes, multipv=multipv)
    return results[max(results)]
