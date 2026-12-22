"""Match ordinary, already published Lichess controls for the blind pilot.

No historical solver ratings are assigned to the generated problems. These
ratings are a loose filter on the comparison set only.
"""

import bz2
import json
from pathlib import Path

import chess

from . import explain, mining, sources
from .analysis import expected, full_board, stockfish, winning
from .proof import require, score_invariants
from .review import Reject, Research, write_json


def inventory(directory: Path):
    lab = directory / "lab"
    out = lab / "controls.jsonl"
    if out.exists():
        return out
    raw = sources.fetch(mining.COMBINED, lab)
    tmp = out.with_suffix(".part")
    with bz2.open(raw, "rt", encoding="utf8") as source, tmp.open("w") as target:
        for pair in map(json.loads, source):
            p = pair["puzzle"]
            game = pair["game"]
            moves = p["Moves"].split()
            if (
                game["variant"] != "standard"
                or game.get("initialFen")
                or not 1600 <= int(p["Rating"]) <= 2199
                or len(moves) not in (4, 6, 8, 10, 12)
            ):
                continue
            b = chess.Board(p["FEN"])
            before = b.ply()
            b.push_uci(moves[0])
            if len(b.piece_map()) < 10:
                continue
            entry = {
                "source": p["PuzzleId"],
                "game": game["id"],
                "fen": b.fen(),
                "setup": moves[0],
                "ply": before + 1,
                "rating": int(p["Rating"]),
                "line": moves[1:],
                "profile": profile(b, moves[1:]),
            }
            print(json.dumps(entry, separators=(",", ":")), file=target)
    tmp.replace(out)
    return out


def profile(board, line):
    m = board.parse_uci(line[0])
    return {
        "pieces": len(board.piece_map()),
        "ply": board.ply(),
        "color": int(board.turn),
        "decisions": (len(line) + 1) // 2,
        "capture": board.is_capture(m),
        "check": board.gives_check(m),
        "piece": board.piece_type_at(m.from_square),
        "queen": bool(board.queens),
        "mate": bool(explain.variation(board, line).endswith("#")),
    }


def distance(a, b):
    if a["color"] != b["color"] or a["decisions"] != b["decisions"]:
        return None
    loss = abs(a["pieces"] - b["pieces"]) * 2 + abs(a["ply"] - b["ply"]) / 6
    return loss + sum(
        weight * (a[k] != b[k])
        for k, weight in (("capture", 3), ("check", 4), ("queen", 4), ("mate", 3), ("piece", 1))
    )


def _shallow_positive(curve):
    # A score is clearly positive only if a majority in each group of three is
    # above +1, or is a winning mate. No artificial mate-to-cp conversion.
    return all(
        sum(
            s["cp"] is not None and s["cp"] >= 100 or (s["mate"] or 0) > 0 for s in curve[i : i + 3]
        )
        >= 2
        for i in (0, 3)
    )


def _lead(row, games):
    history = games[row["game"]][: row["ply"]]
    if not history or history[-1] != row["setup"]:
        raise Reject("Control cannot be linked to the source game")
    b = full_board(history)
    if b.fen() != row["fen"]:
        raise Reject("Different control history")
    return b, history


def verify(research, row, games):
    b, history = _lead(row, games)
    line = row["line"]
    trials = research.run(b, 10, [b.parse_uci(line[0])])
    curve = [trials[d][0] for d in range(5, 11)]
    if not _shallow_positive(curve):
        raise Reject("Also difficult at shallow search")
    checks = []
    for i, u in enumerate(line):
        m = b.parse_uci(u)
        if b.can_claim_draw():
            raise Reject("Control has a draw claim")
        if not i % 2:
            alternatives = [a for a in b.legal_moves if a != m]
            if len(b.piece_map()) <= 7 or not alternatives:
                raise Reject("Trivial or tablebase decision")
            top = research.best(b, 20, nodes=500_000)
            if top["pv"][0] != u or not winning(top):
                raise Reject("Control has a different best move")
            second = research.best(b, 20, alternatives, nodes=500_000)
            if expected(second) > 0.55:
                raise Reject("Multiple solutions in the control")
            fixed = research.best(b, 20, [m], nodes=500_000)
            if not winning(fixed):
                raise Reject("Unstable fixed control move")
            checks.append({"top": top, "excluded": second, "fixed": fixed})
        else:
            defense = research.best(b, 18, nodes=200_000)
            if expected(defense) > 0.10:
                raise Reject("A better defense exists")
            checks[-1]["defense"] = defense
        b.push(m)
    result = {**row, "history": history, "shallow": curve, "checks": checks}
    validate(result)
    return result


def validate(row):
    b = full_board(row["history"])
    seq = row["line"]
    require(
        b.fen() == row["fen"]
        and row["history"][-1] == row["setup"]
        and len(seq) % 2 == 1
        and len(row["checks"]) == (len(seq) + 1) // 2,
        "Wrong control history",
    )
    require(row["profile"] == profile(b, seq), "Different matching features")
    require(
        [s["depth"] for s in row["shallow"]] == list(range(5, 11))
        and _shallow_positive(row["shallow"]),
        "Missing ordinary control",
    )
    for s in row["shallow"]:
        score_invariants(b, s, root=seq[0])
    for i, move in enumerate(seq):
        require(not b.is_game_over() and not b.can_claim_draw(), "Invalid pilot line")
        d = row["checks"][i // 2]
        if i % 2:
            score_invariants(b, d["defense"], depth=18, nodes=200_000)
            require(expected(d["defense"]) <= 0.1, "Stronger defense")
        else:
            require(
                len(b.piece_map()) > 7 and b.legal_moves.count() >= 2,
                "Control requires a nontrivial decision",
            )
            for k in ("fixed", "top"):
                score_invariants(b, d[k], root=move, depth=20, nodes=500_000)
                require(winning(d[k]), "Invalid control winner")
            alt = d["excluded"]
            score_invariants(b, alt, depth=20, nodes=500_000)
            require(alt["pv"][0] != move and expected(alt) <= 0.55, "Control has an alternative")
        require(b.push_uci(move), "Null move in control")


def _solution(item):
    return [
        m
        for i, d in enumerate(item["decisions"])
        for m in ([d["move"], d["reply"]] if i + 1 < len(item["decisions"]) else [d["move"]])
    ]


def match(directory: Path, puzzles):
    """Choose one non-overlapping control per target and two genuine blunders."""
    folder = directory / "lab"
    with inventory(directory).open() as raw:
        candidates = list(map(json.loads, raw))
    with (folder / "seeds.jsonl").open() as f:
        games = {r["id"]: r["history"] for r in map(json.loads, f)}
    targets = [profile(full_board(p["history"]), _solution(p)) for p in puzzles]
    used = {p["game"] for p in puzzles}
    occupied = {full_board(p["history"]).epd() for p in puzzles}
    chosen = []
    with stockfish(directory) as engine:
        research = Research(engine, folder)
        for i, target in enumerate([*targets, *targets[:2]]):
            catch = i >= len(targets)
            ranked = []
            for r in candidates:
                if r["game"] in used:
                    continue
                rank = distance(target, r["profile"])
                if rank is not None:
                    ranked.append((rank, r["source"], r))
            for rank, key, r in sorted(ranked, key=lambda t: (t[0], t[1])):
                if " ".join(r["fen"].split()[:4]) in occupied:
                    continue
                path = folder / "ordinary" / (key + ".json")
                failed = folder / "ordinary-rejected" / (key + ".json")
                if failed.exists():
                    continue
                if path.exists():
                    result = json.loads(path.read_text())
                else:
                    try:
                        result = verify(research, r, games)
                    except Reject as exc:
                        write_json(failed, {"reason": str(exc)})
                        continue
                    write_json(path, result)
                validate(result)
                if catch and expected(result["checks"][0]["excluded"]) > 0.10:
                    continue
                chosen.append(result)
                used.add(r["game"])
                occupied.add(chess.Board(r["fen"]).epd())
                print("Control", i + 1, key, round(rank, 1), "catch" if catch else "", flush=True)
                break
            else:
                raise ValueError("No suitable control. Keep the pilot closed.")
    return chosen
