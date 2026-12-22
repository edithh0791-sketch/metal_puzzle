"""Audit first-visit counts against raw records with a second chess implementation.

Requires Python 3.13 and bulletchess. Kept separate from runtime dependencies.
The audit path never reads packed board keys or consults the index while counting.
"""

import csv
import gzip
import json
import re
from collections import Counter
from itertools import islice
from pathlib import Path

from . import corpus, references, sources
from .files import open_text
from .games import _records
from .review import write_json

POOLS = ("2013-01", "elite-2025-05", "rapid", "otb")


def raw(directory, pool):
    lab = directory / "lab"
    if pool == "2013-01":
        path = directory / sources.GAMES.name
        sources.check(path, sources.GAMES.sha256)
        seen = set()
        with open_text(path) as source:
            for _, h, notation in _records(source):
                if h["Site"] in seen or h["Result"] == "*":
                    continue
                seen.add(h["Site"])
                text = re.sub(r"\{[^}]*\}|\d+\.+|\$\d+", " ", notation)
                yield h["Result"], [s.rstrip("!?") for s in text.split()[:-1]]
    elif pool == "elite-2025-05":
        path = lab / corpus.ELITE.name
        sources.check(path, corpus.ELITE.sha256)
        with gzip.open(path, "rt", newline="", encoding="utf-8") as source:
            for row in csv.DictReader(source):
                yield row["result"], re.findall(r"'([^']+)'", row["moves"])
    else:
        name, sha = references.PACKS[pool]
        path = lab / name / "manifest.json"
        sources.check(path, sha)
        for row in references.records(path):
            yield row[3], row[-1].split()


def _position(board, fen, chess):
    # Bulletchess emits all en-passant targets. Test actual legal pawn moves,
    # including pins, rather than matching on raw FENs after a double push.
    ep = board.en_passant_square
    if ep and any(
        m.destination == ep and board[m.origin].piece_type == chess.PAWN
        for m in board.legal_moves()
    ):
        return fen + " " + str(ep).lower()
    return fen + " -"


def _decode(token, board, uci, chess):
    return chess.Move.from_uci(token) if uci else chess.Move.from_san(token, board)


def select(directory):
    import bulletchess as chess

    sample = {}
    for pool in POOLS:
        chosen = 0
        for i, (_, tokens) in enumerate(islice(raw(directory, pool), 500)):
            length = 4 + (i * 7) % 27
            if len(tokens) <= length:
                continue
            board = chess.Board()
            for token in tokens[:length]:
                board.apply(_decode(token, board, pool == "elite-2025-05", chess))
            name = _position(board, board.fen().rsplit(" ", 3)[0], chess)
            if name not in sample:
                sample[name] = pool
                chosen += 1
            if chosen == 25:
                break
        if chosen != 25:
            raise ValueError(f"Not enough audit positions from {pool}")
    return sample


def recount(directory, pool, sample):
    import bulletchess as chess

    patterns = {s.rsplit(" ", 1)[0] for s in sample}
    counts = {s: Counter() for s in sample}
    uci = pool == "elite-2025-05"
    games = excluded = 0
    for outcome, tokens in raw(directory, pool):
        if not tokens or outcome not in ("0-1", "1-0", "1/2-1/2"):
            excluded += 1
            continue
        b = chess.Board()
        found = {}
        try:
            for token in tokens:
                move = _decode(token, b, uci, chess)
                epd = b.fen().rsplit(" ", 3)[0]
                if epd in patterns:
                    k = _position(b, epd, chess)
                    if k in counts and k not in found:
                        found[k] = move.uci()
                b.apply(move)
        except ValueError as exc:
            raise ValueError(f"Failed {pool}, game {games + 1}, token {token}") from exc
        games += 1
        for pos, m in found.items():
            counts[pos][m + " " + outcome] += 1
        if games % 25000 == 0:
            print(pool, games, flush=True)
    return {"games": games, "excluded": excluded, "counts": counts}


def run(directory, sample=None, *, prefix="audit"):
    directory = Path(directory)
    if sample is None:
        sample = select(directory)
    lab = directory / "lab"
    for source in POOLS:
        output = lab / f"{prefix}-{source}.json"
        if output.exists() and list(json.loads(output.read_text())["counts"]) == list(sample):
            continue
        result = recount(directory, source, sample)
        write_json(output, result)
        print(source, result["games"], "audited", flush=True)


def check(directory, *, prefix="audit"):
    import chess

    from .theory import connect, from_all, statistics

    lab = directory / "lab"
    raw_counts = {pool: json.loads((lab / f"{prefix}-{pool}.json").read_text()) for pool in POOLS}
    sample = list(raw_counts[POOLS[0]]["counts"])
    if not sample or any(list(v["counts"]) != sample for v in raw_counts.values()):
        raise ValueError("Missing positions")
    with connect(directory) as db:
        results = {}
        totals = dict(from_all(db, "SELECT name,rows FROM {schema}.files"))
        for pool, values in raw_counts.items():
            if totals[pool] != values["games"]:
                raise ValueError(f"Game count differs for {pool}")
        for position in sample:
            board = chess.Board(position + " 0 1")
            results[position] = {}
            for cohort in statistics(db, board):
                source = cohort["source"]
                if source not in raw_counts:
                    continue
                baseline = raw_counts[source]["counts"][position]
                got = {
                    m["move"] + " " + r: m[c]
                    for m in cohort["lines"]
                    for c, r in zip("wdb", ("1-0", "1/2-1/2", "0-1"))
                    if m[c]
                }
                if got != baseline:
                    raise ValueError(
                        f"Independent counts differ at {position} in {source}: {got} vs {baseline}"
                    )
                results[position][source] = sum(got.values())
            if not sum(results[position].values()):
                raise ValueError("Unobserved sample position")
    return {
        "audit": "bulletchess 0.4.0",
        "positions": len(sample),
        "comparisons": len(sample) * len(POOLS),
        "games": {s: v["games"] for s, v in raw_counts.items()},
        "mismatches": 0,
        "result": results,
    }


def audit_dictionary(directory: Path):
    from .library import dictionary

    _, states, _, _ = dictionary(directory)
    run(directory, states, prefix="atlas-audit")


def compare_dictionary(directory: Path, atlas):
    from .library import LABELS

    lab = directory / "lab"
    result = {}
    for pool in POOLS:
        book = json.loads((lab / f"atlas-audit-{pool}.json").read_text())
        index = list(LABELS).index(pool) + 2
        if set(atlas["positions"]) != set(book["counts"]):
            raise ValueError("Dictionary coverage changed")
        matches = 0
        for epd, (_, edges) in atlas["positions"].items():
            observed = {}
            for edge in edges:
                if edge[index] is not None:
                    for label, n in zip(("1-0", "1/2-1/2", "0-1"), edge[index]):
                        if n:
                            observed[edge[0] + " " + label] = n
            if observed != book["counts"][epd]:
                raise ValueError(
                    f"Mismatch in {pool} at {epd}: {observed} vs {book['counts'][epd]}"
                )
            matches += 1
        result[pool] = {"games": book["games"], "positions": matches, "mismatches": 0}
    return result
