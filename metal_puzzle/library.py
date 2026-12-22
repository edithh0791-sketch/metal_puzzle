"""An offline opening atlas of named paths and observed replies by cohort."""

import csv
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

import chess

from . import sources
from .corpus import key
from .review import write_json

LABELS = {
    "2013-01": "Lichess 표준 · 2013.01",
    "elite-2025-05": "Lichess 엘리트 · 2025.05",
    "rapid": "고수 래피드·클래시컬 · 2026.02–08",
    "otb": "중계 대회 · 2020.01–2026.08",
}


def dictionary(directory):
    lines = []
    states = {}
    edges = defaultdict(dict)
    names = defaultdict(list)
    for file in sources.BOOKS:
        path = directory / file.name
        sources.check(path, file.sha256)
        with path.open(encoding="utf8") as data:
            for row in csv.DictReader(data, delimiter="\t"):
                b = chess.Board()
                states.setdefault(b.epd(), key(b))
                us = []
                for token in row["pgn"].split():
                    if token.endswith("."):
                        continue
                    parent = b.epd()
                    u = b.push_san(token).uci()
                    us.append(u)
                    after = b.epd()
                    states.setdefault(after, key(b))
                    edges[parent][u] = after
                names[b.epd()].append(len(lines))
                lines.append([row["eco"], row["name"], " ".join(us), row["pgn"]])
    return lines, states, edges, names


def frequencies(db, position):
    moves = defaultdict(dict)
    for source, move, w, d, b in db.execute(
        """
        SELECT source,uci,SUM(outcome='1-0'),SUM(outcome='1/2-1/2'),SUM(outcome='0-1')
        FROM visit JOIN games ON games.id=visit.game
        WHERE position=? AND uci IS NOT NULL AND outcome IS NOT NULL
        GROUP BY source,uci
    """,
        (position,),
    ):
        moves[source][move] = [w, d, b]
    return moves


def count_dictionary(directory, filename):
    if filename not in ("corpus", "reference"):
        raise ValueError("Invalid index")
    lab = directory / "lab"
    _, states, _, _ = dictionary(directory)
    uri = (lab / (filename + ".sqlite")).resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    try:
        db.execute("PRAGMA cache_size=-393216")
        files = dict(db.execute("SELECT name,digest FROM files ORDER BY name"))
        sums = {}
        for i, (fen, position) in enumerate(states.items(), 1):
            rows = frequencies(db, position)
            if rows:
                sums[fen] = rows
            if i % 1000 == 0:
                print(filename, i, "dictionary positions", flush=True)
        write_json(lab / (filename + "-counts.json"), {"files": files, "observed": sums})
        return len(sums)
    finally:
        db.close()


def assemble(directory, *, preview=False):
    lab = directory / "lab"
    lines, states, edges, names = dictionary(directory)
    indices = {pos: i for i, pos in enumerate(states)}
    folders = []
    extra = set()
    if not preview:
        for name in ("corpus", "reference"):
            data = json.loads((lab / (name + "-counts.json")).read_text(encoding="utf8"))
            db = sqlite3.connect(
                (lab / (name + ".sqlite")).resolve().as_uri() + "?mode=ro", uri=True
            )
            try:
                if data["files"] != dict(db.execute("SELECT name,digest FROM files")):
                    raise ValueError(f"Recount {name}: game inputs changed")
            finally:
                db.close()
            folders.append(data["observed"])
            extra.update(set(data["files"]) - set(LABELS) - {"puzzle-games"})
    pools = [*LABELS, *sorted(extra)]
    entries = {}
    coverage = defaultdict(lambda: defaultdict(lambda: dict(paths=0, observed=0, eligible=0)))
    for position in states:
        rows = {}
        for stats in folders:
            rows.update(stats.get(position, {}))
        next_moves = edges[position]
        moves = sorted(set(next_moves).union(*(v.keys() for k, v in rows.items() if k in pools)))
        packed = []
        for uci in moves:
            dest = next_moves.get(uci)
            packed.append(
                [
                    uci,
                    indices[dest] if dest else -1,
                    *(rows.get(label, {}).get(uci) for label in pools),
                ]
            )
        for line in names[position]:
            for label in pools:
                total = sum(sum(v) for v in rows.get(label, {}).values())
                counters = coverage[lines[line][0]][label]
                counters["paths"] += 1
                counters["observed"] += int(total > 0)
                counters["eligible"] += int(total >= 300)
        entries[position] = [names[position], packed]
    return {
        "lines": lines,
        "positions": entries,
        "pools": [LABELS.get(s, s) for s in pools],
    }, coverage


def export(directory, output, *, studies=()):
    # Also make positions reached beyond the named dictionary browsable.
    # Their statistics are re-checked against the current database at export.
    from .analysis import full_board

    atlas, coverage = assemble(directory)
    other = {}
    indices = {pos: i for i, pos in enumerate(atlas["positions"])}
    for code in studies:
        record = json.loads((directory / "lab" / "openings" / (code + ".json")).read_text())
        b = full_board(record["history"])
        if b.epd() in atlas["positions"]:
            continue
        by_move = {}
        for source in record["stats"]:
            slot = atlas["pools"].index(LABELS.get(source["source"], source["source"]))
            for r in source["lines"]:
                cells = by_move.setdefault(r["move"], [None] * len(atlas["pools"]))
                cells[slot] = [r["w"], r["d"], r["b"]]
        rows = []
        for move, cells in sorted(by_move.items()):
            b.push_uci(move)
            rows.append([move, indices.get(b.epd(), -1), *cells])
            b.pop()
        other[b.epd()] = [[], rows]
    atlas["studies"] = other
    write_json(output / "openings.json", atlas)
    write_json(output / "evidence" / "eco.json", coverage)
    return len(atlas["positions"])


def audited_name(atlas, board):
    """Return the most recently encountered name, including transpositions."""
    b = board.copy()
    while b.move_stack:
        row = atlas["positions"].get(b.epd())
        if row and row[0]:
            name = min(atlas["lines"][i][:2] for i in row[0])
            return *name, b.ply()
        b.pop()
    return "", "", 0


def check(atlas, counts, coverage):
    """Recover the five pinned TSV volumes and verify all published edges."""
    import hashlib

    from .proof import require

    volumes = {letter: ["eco\tname\tpgn\n"] for letter in "abcde"}
    pools = [*LABELS, *sorted(set(counts) - set(LABELS) - {"puzzle-games"})]
    require(atlas["pools"] == [LABELS.get(pool, pool) for pool in pools], "Invalid cohort order")
    keys = list(atlas["positions"])
    indices = {pos: i for i, pos in enumerate(keys)}
    names = defaultdict(list)
    edges = defaultdict(dict)
    seen = set()
    for idx, (eco, name, moves, notation) in enumerate(atlas["lines"]):
        volumes[eco[0].lower()].append(f"{eco}\t{name}\t{notation}\n")
        b = chess.Board()
        start = b.epd()
        seen.add(start)
        path = []
        for token in notation.split():
            if token.endswith("."):
                continue
            move = b.push_san(token).uci()
            path.append(move)
            end = b.epd()
            seen.add(end)
            edges[start][move] = indices.get(end, -1)
            start = end
        require(" ".join(path) == moves, "Inconsistent dictionary UCI path")
        names[start].append(idx)
    require(seen == indices.keys(), "Dictionary position mismatch")
    for src in sources.BOOKS:
        raw = "".join(volumes[Path(src.name).stem]).encode()
        require(
            hashlib.sha256(raw).hexdigest() == src.sha256,
            "Dictionary content differs from pinned source",
        )
    require(not set(atlas["studies"]).intersection(indices), "Duplicate study index")
    recomputed = defaultdict(lambda: defaultdict(lambda: dict(paths=0, observed=0, eligible=0)))
    for pos, (identifiers, rows) in [*atlas["positions"].items(), *atlas["studies"].items()]:
        require(identifiers == names[pos], "Name assigned to wrong board")
        b = chess.Board(pos + " 0 1")
        require(b.is_valid() and b.epd() == pos, "Invalid dictionary board")
        moves = [row[0] for row in rows]
        require(
            moves == sorted(set(moves)) and edges[pos].keys() <= set(moves),
            "Missing or repeated theory edge",
        )
        totals = Counter()
        for u, c, *groups in rows:
            m = b.parse_uci(u)
            require(m and m.uci() == u and len(groups) == len(pools), "Invalid dictionary move")
            child = edges[pos].get(u, -1)
            if pos in atlas["studies"]:
                b.push(m)
                child = indices.get(b.epd(), -1)
                b.pop()
            require(c == child and (c != -1 or any(groups)), "Missing dictionary destination")
            for pool, results in zip(pools, groups):
                if results is None:
                    continue
                require(
                    len(results) == 3
                    and all(type(v) is int and v >= 0 for v in results)
                    and sum(results) > 0,
                    "Invalid dictionary score",
                )
                totals[pool] += sum(results)
        for pool, n in totals.items():
            require(n <= counts[pool], "Position observed more than once per game")
        for i in identifiers:
            for pool in pools:
                group = recomputed[atlas["lines"][i][0]][pool]
                group["paths"] += 1
                group["observed"] += int(totals[pool] > 0)
                group["eligible"] += int(totals[pool] >= 300)
    require(recomputed == coverage, "Incorrect ECO coverage by cohort")
