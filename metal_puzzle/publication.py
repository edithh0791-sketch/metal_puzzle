"""Frozen inputs and offline tests for complete, reproducible editions."""

import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

from . import (
    annotations,
    continuations,
    edition,
    library,
    provider,
    realism,
    sensitivity,
    similarity,
    sources,
    theory,
)
from .analysis import full_board
from .proof import require
from .recheck import recheck
from .review import review_rows, write_json
from .selection import puzzle_code

PUZZLE_FIELDS = ("id", "ply", "move", "played", "bait", "history", "known")
OPENING_FIELDS = ("history", "move", "eco", "name")


def _inputs(row):
    if "id" not in row:
        return {k: row[k] for k in OPENING_FIELDS}
    keys = PUZZLE_FIELDS + (("branch",) if "branch" in row else ())
    return {k: row[k] for k in keys}


def _labels(selection):
    for kind in ("puzzles", "openings"):
        keys = selection[kind]
        require(
            isinstance(keys, list)
            and keys
            and all(isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9-]+", code) for code in keys)
            and len(keys) == len(set(keys)),
            "Empty, duplicate or invalid selection key",
        )
    require(date.fromisoformat(selection["date"]).isoformat() == selection["date"], "Invalid date")
    require(
        isinstance(selection["version"], str) and selection["version"].strip(), "Missing version"
    )


def manifest(directory: Path, selection):
    _labels(selection)
    lab = directory / "lab"
    proposals = []
    for label in selection["puzzles"]:
        row = json.loads((lab / "confirmed" / (label + ".json")).read_text())["seed"]
        proposals.append(_inputs(row))
    for label in selection["openings"]:
        item = json.loads((lab / "openings" / (label + ".json")).read_text())
        proposals.append(_inputs(item))
    return dict(selection, inputs=proposals)


def _minimal_inputs(spec):
    _labels(spec)
    tags = []
    for row in spec["inputs"]:
        require(isinstance(row, dict), "Invalid input record")
        if "id" in row:
            require(
                set(row) in (set(PUZZLE_FIELDS), set(PUZZLE_FIELDS) | {"branch"}),
                "Incomplete puzzle hypothesis",
            )
        else:
            require(set(row) == set(OPENING_FIELDS), "Incomplete opening hypothesis")
        require(isinstance(row["history"], list) and row["history"], "Missing game history")
        b = full_board(row["history"])
        require(
            b.parse_uci(row["move"]) and not b.is_game_over() and not b.can_claim_draw(),
            "Invalid proposed move",
        )
        if "id" in row:
            require(
                row["known"] is False
                and b.ply() == row["ply"]
                and row["bait"] != row["move"]
                and b.parse_uci(row["bait"]),
                "Invalid puzzle hypothesis",
            )
            original = list(row["history"])
            if "branch" in row:
                fork = row["branch"]
                require(
                    isinstance(fork, dict)
                    and set(fork)
                    in ({"ply", "move", "original"}, {"ply", "move", "original", "engine_rank"})
                    and type(fork["ply"]) is int
                    and fork["ply"] >= 0
                    and 2 <= b.ply() - fork["ply"] <= 8
                    and original[fork["ply"]] == fork["move"] != fork["original"],
                    "Invalid puzzle branch",
                )
                if "engine_rank" in fork:
                    require(
                        type(fork["engine_rank"]) is int and 1 <= fork["engine_rank"] <= 5,
                        "Invalid candidate rank",
                    )
                original[fork["ply"]] = fork["original"]
            require(full_board(original).parse_uci(row["played"]), "Invalid original move")
            tag = puzzle_code(row)
        else:
            require(
                8 <= b.ply() <= 30
                and re.fullmatch(r"[A-E][0-9]{2}", row["eco"])
                and row["name"].strip(),
                "Invalid opening hypothesis",
            )
            tag = theory.opening_code(row["history"], row["move"])
        tags.append(tag)
    require(tags == spec["puzzles"] + spec["openings"], "Incomplete or reordered selection")


def reproduce(directory: Path, spec, output: Path):
    """Skip the noisy discovery pass. Re-run the exact chosen hypotheses only."""
    _minimal_inputs(spec)
    lab = directory / "lab"
    problems = [row for row in spec["inputs"] if "id" in row]
    ideas = [row for row in spec["inputs"] if "id" not in row]
    chosen = review_rows(directory, problems, maximum=len(problems))
    require(chosen == spec["puzzles"], "Puzzle gate changed")
    final = recheck(directory, [lab / "verified" / (t + ".json") for t in chosen])
    require(final == [t + ".json" for t in chosen], "Confirmation gate changed")
    similarity.compare(directory, [lab / "confirmed" / (t + ".json") for t in chosen])
    accepted = theory.publish_candidates(directory, ideas, limit=len(ideas), distinct=False)
    require(accepted == spec["openings"], "Opening gate changed")
    for name in ("corpus", "reference"):
        library.count_dictionary(directory, name)
    library.export(directory, output, studies=spec["openings"])
    edition.compile_edition(directory, spec, output)
    write_json(output / "selection.json", spec)
    return check(output)


def _opening_statistics(raw, atlas, counts):
    """Check the denominators and arithmetic of every number shown offline."""
    board = full_board(raw["history"])
    pos = board.epd()
    node = atlas["positions"].get(pos) or atlas.get("studies", {}).get(pos)
    require(node, "Missing opening position")
    require(
        {s["source"] for s in raw["stats"]} == set(counts) - {"puzzle-games"},
        "Incomplete coverage for opening",
    )
    for s in raw["stats"]:
        pool = s["source"]
        col = atlas["pools"].index(library.LABELS.get(pool, pool)) + 2
        observed = {row[0]: row[col] for row in node[1] if row[col]}
        expected = {r["move"]: [r["w"], r["d"], r["b"]] for r in s["lines"]}
        require(
            observed == expected and len(expected) == len(s["lines"]),
            "Inconsistent dictionary statistics",
        )
        require(
            all(
                board.parse_uci(u)
                and all(type(v) is int and v >= 0 for v in results)
                and sum(results) > 0
                for u, results in expected.items()
            ),
            "Invalid result",
        )
        totals = {u: sum(results) for u, results in expected.items()}
        require(
            list(totals) == sorted(totals, key=lambda u: (-totals[u], u)), "Invalid frequency order"
        )
        groups = Counter()
        for members in s["groups"].values():
            require(all(type(v) is int and v > 0 for v in members.values()), "Invalid group count")
            groups.update(members)
        require(dict(groups) == totals, "Cohort totals disagree")
        n = s["count"]
        require(
            n <= counts[pool] and s["upper95"] == (1 - 0.05 ** (1 / n) if n else None),
            "Invalid zero count bound",
        )
        if pool not in ("otb", "rapid") or not n:
            continue
        support = raw["support"][pool]
        top = s["lines"][0]
        games = totals[top["move"]]
        score = (top["d"] + 2 * top["w" if board.turn else "b"]) / (2 * games)
        require(
            support["games"] == games
            and support["score"] == score
            and support["move"] == top["move"],
            "Invalid support for main move",
        )
        for field in ("players", "events"):
            group = support[field]
            if field == "events" and pool != "otb":
                require(group is None, "Event metadata unavailable")
                continue
            lo = group["count"]
            missing = group["missing"]
            interval = group["interval"]
            require(
                0 <= lo <= games - missing <= games and bool(lo) == bool(games - missing),
                "Invalid group size",
            )
            if lo < 10 or missing:
                require(interval is None, "Insufficient group coverage")
            else:
                require(
                    len(interval) == 2 and 0 <= interval[0] <= interval[1] <= 1,
                    "Invalid resampled interval",
                )


def _check_reentries(raw, atlas, counts):
    b = full_board(raw["history"])
    b.push_uci(raw["move"])
    require(b.epd() not in atlas["positions"], "Known opening destination")
    lines = theory.practice_lines(raw)
    require(set(lines) == set(raw["returns"]), "Incomplete practice coverage")
    for key, line in lines.items():
        branch = b.copy()
        path = raw["returns"][key]
        require(len(path) == len(line), "Partial transposition evidence")
        for u, node in zip(line, path):
            branch.push_uci(u)
            require(
                node["epd"] == branch.epd()
                and type(node["extra"]) is bool
                and node["theory"] is (node["epd"] in atlas["positions"]),
                "Incorrect opening path",
            )
            require(
                all(
                    pool in counts and type(n) is int and 0 < n <= counts[pool]
                    for pool, n in node["games"].items()
                ),
                "Invalid transposition visits",
            )
            route = node.get("route")
            available = set(node["games"]) - {"puzzle-games"}
            require(bool(available) == (route is not None), "Missing game route")
            if route is not None:
                require(
                    isinstance(route, dict)
                    and set(route) == {"history", "source", "date"}
                    and route["source"] in available
                    and isinstance(route["history"], list)
                    and route["history"] != [m.uci() for m in branch.move_stack]
                    and full_board(route["history"]).epd() == branch.epd(),
                    "Historical route does not transpose",
                )
    first = raw["returns"][raw["replies"]["free"]["pv"][0]]
    require(
        raw["merges"] == next((i for i, node in enumerate(first, 1) if node["theory"]), None),
        "Wrong dictionary reentry",
    )


def check(output: Path):
    """No data download or engine needed. Recalculate all published UI fields."""
    data = json.loads((output / "collection.json").read_text(encoding="utf8"))
    index = json.loads((output / "evidence" / "index.json").read_text(encoding="utf8"))
    spec = index["selection"]
    _minimal_inputs(spec)
    require(
        json.loads((output / "selection.json").read_text(encoding="utf8")) == spec,
        "Selection manifest does not match",
    )
    counts = {row[0]: row[2] for row in index["files"]}
    require(
        set(library.LABELS) | {"puzzle-games"} <= set(counts)
        and data["games"] == sum(n for k, n in counts.items() if k != "puzzle-games"),
        "Game totals disagree",
    )
    require(
        data["date"] == spec["date"]
        and data["version"] == spec["version"]
        and data["engine"] == index["engine"] == "Stockfish 19"
        and data["named"] == 3865
        and data["sources"] == index["sources"]
        and data["sources"] == edition._sources(counts, data["puzzles"]),
        "Incorrect edition metadata",
    )
    require(
        index["threads"] == 1
        and index["hashMiB"] == 64
        and index["nnue"] == "nn-1a298aa575a0.nnue"
        and index["binary"] == sources.ENGINE_SHA
        and data["provider"] == provider.status()
        and index["provider"] == provider.status(),
        "Unexpected provider metadata",
    )
    profiles = json.loads((output / "evidence" / "profiles.json").read_text(encoding="utf8"))
    realism.check(
        profiles,
        {r[0]: r[1] for r in index["files"]},
        {x["ply"] for x in spec["inputs"] if "ply" in x},
    )
    coverage = index["turns"]
    require(
        all(type(coverage[q]) is int for q in ("visited", "unique", "lines"))
        and coverage["visited"] >= coverage["unique"] >= index["positions"] == data["puzzles"] > 0
        and coverage["visited"] >= coverage["lines"] >= data["puzzles"],
        "Invalid comparison totals",
    )
    ids = set()
    seen = set()
    n_p = n_o = choices = checked = proofs = 0
    atlas = json.loads((output / "openings.json").read_text(encoding="utf8"))
    require(
        len(atlas["lines"]) == 3865 and len(atlas["positions"]) == 7983, "Incomplete dictionary"
    )
    library.check(atlas, counts, json.loads((output / "evidence" / "eco.json").read_text()))
    study_positions = {
        full_board(seed["history"]).epd() for seed in spec["inputs"] if "id" not in seed
    }
    require(
        study_positions - atlas["positions"].keys() == set(atlas["studies"]),
        "Incorrect study index",
    )
    require(len(data["items"]) == len(spec["inputs"]), "Incomplete edition")
    for item, seed in zip(data["items"], spec["inputs"]):
        uid = item["id"]
        require(uid not in ids and uid.isascii() and uid.replace("-", "").isalnum(), "Invalid id")
        ids.add(uid)
        packet = json.loads((output / "evidence" / (uid + ".json")).read_text(encoding="utf8"))
        raw = packet["record"]
        require(seed == _inputs(raw.get("seed", raw)), "Hypothesis and evidence differ")
        code, name, ply = library.audited_name(atlas, full_board(seed["history"]))
        require(item["eco"] == code and item["opening"] == name, "Incorrect opening classification")
        if item["kind"] == "puzzle":
            require(puzzle_code(raw["seed"]) == spec["puzzles"][n_p], "Unregistered puzzle")
            n_p += 1
            require(packet["comparison"]["turns"] == coverage, "Incomplete similarity evidence")
            for position in continuations.positions(raw):
                require(position not in seen, "Repeated solver position in edition")
                seen.add(position)
            restored = edition.puzzle(
                raw, n_p, item["opening"], item["eco"], packet["comparison"], packet["original"]
            )
            restored["profile"] = realism.describe(full_board(seed["history"]), profiles)
            restored["sensitivity"] = sensitivity.describe(
                seed, packet["diagnostic"], preview=spec["version"] == "미리보기"
            )
            choices += len(item["decisions"])
            checked += item["legalCount"]
            proofs += bool(item.get("mate"))
        else:
            require(
                theory.opening_code(raw["history"], raw["move"]) == spec["openings"][n_o],
                "Unregistered opening",
            )
            n_o += 1
            require(raw["namedPly"] == ply, "Incorrect named position")
            require(raw.get("repeat") and raw.get("comparison"), "Missing a deeper opening check")
            restored = edition.opening(raw, n_o)
            _opening_statistics(raw, atlas, counts)
            _check_reentries(raw, atlas, counts)
        restored["pgn"] = annotations.render(restored, spec["date"])
        require(restored == item, f"Published fields disagree with evidence for {uid}")
    require(n_p == len(spec["puzzles"]) and n_o == len(spec["openings"]), "Missing items")
    combined = "\n\n".join(i["pgn"] for i in data["items"]) + "\n"
    require(
        combined == (output / "metal-puzzle.pgn").read_text(encoding="utf8"), "PGN export mismatch"
    )
    return {
        "puzzles": n_p,
        "openings": n_o,
        "decisions": choices,
        "legal_moves": checked,
        "mate_certificates": proofs,
        "games": data["games"],
        "comparisons": data["puzzles"],
    }


def publish(directory, selection, output):
    spec = manifest(directory, selection)
    _minimal_inputs(spec)
    library.export(directory, output, studies=spec["openings"])
    edition.compile_edition(directory, spec, output)
    write_json(output / "selection.json", spec)
    return check(output)
