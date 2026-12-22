"""Find tactical turning points in real games, retaining their legal paths.

The old Lichess analysis is only a search hint. It is never used to grade
a solution. The source puzzle of each game is recorded for exclusion.
"""

import bz2
import json
from pathlib import Path

import chess

from .sources import Source, fetch

COMBINED = Source(
    "combined.ndjson.bz2",
    "https://raw.githubusercontent.com/mcognetta/lichess-combined-puzzle-game-db/"
    "a0a8c3c2ce3cf56923072a44fa2f2e0a8d8f2935/combined_puzzle_db_first_50k.ndjson.bz2",
    "21c7ec0d68bbccebccd6c85b2e307cac8eec1d7dec0c72043fd26266b816ad6c",
)


def _value(entry: dict, sign: int) -> int:
    # Only used to select candidates from the historic white-relative annotations.
    if entry.get("mate"):
        return sign * (10000 if entry["mate"] > 0 else -10000)
    return sign * entry.get("eval", 0)


def turning_points(game: dict) -> dict:
    board = chess.Board()
    history = []
    moments = []
    analysis = game.get("analysis", [])
    for ply, san in enumerate(game["moves"].split()):
        move = board.parse_san(san)
        if not move:
            raise ValueError(f"Null move in {game['id']}")
        if 10 <= ply < len(analysis):
            sign = 1 if board.turn else -1
            win = _value(analysis[ply - 1], sign)
            before = _value(analysis[ply - 2], sign)
            after = _value(analysis[ply], sign)
            missed = after <= 45 and "best" in analysis[ply]
            if win >= 115 and (missed or (before <= 60 and after >= 115)):
                hint = move
                if analysis[ply].get("best"):
                    # Lichess analysis can encode castling as king-to-rook.
                    try:
                        hint = board.parse_uci(analysis[ply]["best"])
                    except ValueError:
                        # Older best fields omitted promotion letters. Only use
                        # the annotated variation if it supplies a legal move.
                        variation = analysis[ply].get("variation", "").split()
                        hint = board.parse_san(variation[0]) if variation else None
                if hint and len(board.piece_map()) > 7:
                    moments.append([ply, hint.uci(), missed])
        history.append(move.uci())
        board.push(move)
    return {"id": game["id"], "history": history, "moments": moments}


def extract(lab: Path) -> dict:
    source = fetch(COMBINED, lab)
    target = lab / "seeds.jsonl"
    tmp = target.with_suffix(".part")
    count = points = 0
    with bz2.open(source, "rt", encoding="utf8") as stream, tmp.open("w") as output:
        for i, line in enumerate(stream, 1):
            pair = json.loads(line)
            game = pair["game"]
            if game["variant"] != "standard" or game.get("initialFen"):
                continue
            row = turning_points(game)
            puzzle = pair["puzzle"]
            row["puzzle"] = [puzzle["PuzzleId"], puzzle["FEN"], puzzle["Moves"]]
            output.write(json.dumps(row, separators=(",", ":")) + "\n")
            count += 1
            points += len(row["moments"])
            if i % 5000 == 0:
                print(f"{i:,} pairs · {points:,} candidate plies", flush=True)
    tmp.replace(target)
    return {"games": count, "points": points}


def _centipawns(sample):
    if sample["cp"] is not None:
        return sample["cp"]
    return 10000 if sample["mate"] > 0 else -10000


def _proposals(seed: dict):
    """Return historical alternatives. Re-use of the original puzzle is forbidden."""
    book = chess.Board(seed["puzzle"][1])
    book.push_uci(seed["puzzle"][2].split()[0])
    board = chess.Board()
    by_ply = {ply: (hint, missed) for ply, hint, missed in seed["moments"]}
    for ply, uci in enumerate(seed["history"]):
        # Some old Lichess games continued beyond an automatic draw.
        if board.halfmove_clock >= 16 and board.is_game_over():
            return
        if ply in by_ply and not board.is_repetition(3):
            hint, missed = by_ply[ply]
            move = chess.Move.from_uci(hint)
            # Capturing the enemy queen or a bare rook is rarely counter-intuitive.
            if board.piece_type_at(move.to_square) not in (chess.QUEEN, chess.ROOK):
                original = board.board_fen() == book.board_fen() and board.turn == book.turn
                yield board, move, missed, original
        # All history moves were validated during extraction.
        board.push(chess.Move.from_uci(uci))


def screen(directory: Path, shard: int, shards: int, *, limit=None, resume=False):
    """Rank potentially surprising moves. This inexpensive pass cannot approve a puzzle."""
    from statistics import median

    from .analysis import stockfish, trace

    lab = directory / "lab"
    if not 0 <= shard < shards:
        raise ValueError("Invalid shard")
    checked = kept = 0
    output = lab / f"scout-{shard}.jsonl"
    restart = 0
    if resume and output.exists():
        rows = output.read_text().splitlines()
        if rows:
            old = json.loads(rows[-1])
            with (lab / "seeds.jsonl").open() as seeds:
                restart = next(
                    i
                    for i, line in enumerate(seeds)
                    if i % shards == shard and json.loads(line)["id"] == old["id"]
                )
            while rows and json.loads(rows[-1])["id"] == old["id"]:
                rows.pop()
            output.write_text("".join(row + "\n" for row in rows))
            kept = len(rows)
    with (
        stockfish(directory, screening=True) as engine,
        (lab / "seeds.jsonl").open() as source,
        (output).open("a" if resume else "w") as out,
    ):
        for i, line in enumerate(source):
            if limit is not None and i >= limit:
                break
            if i < restart or i % shards != shard:
                continue
            seed = json.loads(line)
            for board, move, missed, original in _proposals(seed):
                result = trace(engine, board, depth=7, roots=[move], warm=True)
                scores = [_centipawns(result[d][0]) for d in (5, 6, 7)]
                checked += 1
                if median(scores) > 45 and min(scores) > -50:
                    continue
                # Reset for the second pass. Do not mix one warm and one cold
                # depth in the same median.
                result = trace(engine, board, depth=10, roots=[move])
                scores = [_centipawns(result[d][0]) for d in range(5, 11)]
                low, high = median(scores[:3]), median(scores[3:])
                if low > 40 or (high > 50 and low > -80):
                    continue
                row = {
                    "id": seed["id"],
                    "ply": board.ply(),
                    "move": move.uci(),
                    "played": seed["history"][board.ply()],
                    "known": original,
                    "missed": missed,
                    "screen": scores,
                    "history": seed["history"][: board.ply()],
                }
                out.write(json.dumps(row, separators=(",", ":")) + "\n")
                kept += 1
            if i // shards % 500 == 499:
                out.flush()
                print(f"Shard {shard}: {checked:,} checked, {kept:,} retained", flush=True)
    return {"checked": checked, "kept": kept}
