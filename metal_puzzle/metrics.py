"""Local study costs and selection counts. Nothing is sent to a service."""

import json
import random
import resource
import time
from collections import Counter
from pathlib import Path
from statistics import median

import zstandard

from . import mining, qualify, selection, sensitivity
from .analysis import full_board, stockfish, trace
from .review import Research, write_json


def _rows(path):
    with path.open() as lines:
        yield from map(json.loads, lines)


def _cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def benchmark(directory: Path):
    lab = directory / "lab"
    sequence = (s for path in sorted(lab.glob("scout-*.jsonl")) for s in _rows(path))
    pool = [s for s in sequence if not s["known"]]
    if len(pool) < 1000:
        raise ValueError("Need at least 1,000 previously screened moves")
    rng = random.Random("metal-puzzle-cost-v1")
    probes = rng.sample(sorted(pool, key=selection.puzzle_code), 1000)
    boards = [(full_board(row["history"]), row["move"]) for row in probes]
    cpu = _cpu()
    t0 = time.monotonic()
    nodes = payload = 0
    encoded = bytearray()
    with stockfish(directory, screening=True) as engine:
        for b, u in boards:
            samples = trace(engine, b, depth=10, roots=[b.parse_uci(u)])
            nodes += samples[10][0]["nodes"]
            data = (json.dumps(samples, separators=(",", ":")) + "\n").encode()
            payload += len(data)
            encoded.extend(data)
    wall = time.monotonic() - t0
    spent = _cpu() - cpu
    result = {
        "positions": len(probes),
        "forced_depth": 10,
        "hash_mib": 8,
        "nodes": nodes,
        "engine_cpu_seconds": round(spent, 3),
        "wall_seconds": round(wall, 3),
        "nodes_per_cpu_second": round(nodes / spent),
        "json_bytes": payload,
        "zstd3_bytes": len(zstandard.ZstdCompressor(level=3).compress(encoded)),
    }
    print("Throughput", result, flush=True)
    # Rescreen two different cuts. Do not treat passing an early cut as
    # passing the independent all-moves validation.
    tested = []
    rejects = [
        v
        for v in _rows(lab / "graded.jsonl")
        if not v["reversal"] or v["strong"] < 180 or v.get("second", 999) > 50
    ]
    pools = [
        ("shallow", [r for r in pool if max(qualify.pair(r["screen"])) > -100]),
        ("grade", rejects),
    ]
    with stockfish(directory) as engine:
        for label, sample in pools:
            for row in rng.sample(sorted(sample, key=selection.puzzle_code), min(16, len(sample))):
                new = qualify.grade(engine, row, depth=18)
                tested.append(
                    {
                        "stage": label,
                        "id": selection.puzzle_code(row),
                        "score": new["strong"],
                        "other": new.get("second"),
                        "eligible": bool(
                            new["reversal"]
                            and new["strong"] >= 180
                            and new.get("second", 999) <= 50
                        ),
                    }
                )
    result["rescreen"] = tested
    write_json(lab / "benchmark.json", result)
    return result


def census(directory):
    lab = directory / "lab"
    seeds = raw = screened = known = 0
    for row in _rows(lab / "seeds.jsonl"):
        seeds += 1
        raw += len(row["moments"])
        for _, _, _, original in mining._proposals(row):
            screened += 1
            known += original
    result = {"seeds": seeds, "turning_points": raw, "searchable": screened, "known": known}
    write_json(lab / "census.json", result)
    return result


def _grades(path):
    rows = list(_rows(path)) if path.is_file() else []
    reversed_pair = [r for r in rows if r["reversal"]]
    strong = [r for r in reversed_pair if r["strong"] >= 180]
    eligible = [
        r
        for r in strong
        if r.get("second", 999) <= 50
        and (not r.get("branch") or 2 <= r["ply"] - r["branch"]["ply"] <= 8)
    ]
    return {
        "graded": len(rows),
        "shallow_reversal": len(reversed_pair),
        "strong": len(strong),
        "preselected": len(eligible),
        "distinct_games": len({r["id"] for r in eligible}),
    }


def _span(values):
    if not values:
        return None
    return {"min": min(values), "median": median(values), "max": max(values)}


def _edition(output):
    items = json.loads((output / "collection.json").read_text())["items"]
    puzzles = [x for x in items if x["kind"] == "puzzle"]
    openings = [x for x in items if x["kind"] == "opening"]
    all_steps = [s for p in puzzles for s in p["decisions"]]
    checks = [r for s in all_steps for r in s["defenses"].values()]
    alternative_depths = []
    all_solver_nodes = 0
    for p in puzzles:
        record = json.loads((output / "evidence" / (p["id"] + ".json")).read_text())["record"]
        for step in record["steps"]:
            for move, pair in step["evaluations"].items():
                all_solver_nodes += pair[-1]["nodes"]
                if move != step["answer"]:
                    alternative_depths.append(pair[-1]["depth"])
    return {
        "puzzles": len(puzzles),
        "openings": len(openings),
        "composed": sum(bool(p["branch"]) for p in puzzles),
        "white": sum(p["side"] == "w" for p in puzzles),
        "white_openings": sum(p["side"] == "w" for p in openings),
        "legal_moves": sum(p["legalCount"] for p in puzzles),
        "choices": len(all_steps),
        "examined_defenses": len(checks),
        "screened_defenses": sum(d["screened"] for d in all_steps),
        "individual_solver_nodes": all_solver_nodes,
        "individual_defense_nodes": sum(r["nodes"] for r in checks),
        "root_depth": _span([p["depth"] for p in puzzles]),
        "alternative_depth": _span(alternative_depths),
        "defense_depth": _span([r["depth"] for r in checks]),
        "mate_certificates": sum(bool(p["mate"]) for p in puzzles),
        "mate_leaves": sum(p["mate"]["leaves"] for p in puzzles if p["mate"]),
        "first_move_check": sum(
            full_board(p["history"]).gives_check(
                full_board(p["history"]).parse_uci(p["decisions"][0]["move"])
            )
            for p in puzzles
        ),
        "free_missed_8_to_14": sum(p["sensitivity"]["missed"] for p in puzzles),
        "free_found_per_depth": {
            str(n): sum(
                p["sensitivity"]["path"][n - 8]["pv"][0] == p["decisions"][0]["move"]
                for p in puzzles
            )
            for n in range(8, 15)
        },
        "free_d10_found": sum(
            p["sensitivity"]["free"]["pv"][0] == p["decisions"][0]["move"] for p in puzzles
        ),
        "negative_by_nodes": {
            str(n): sum(
                (p["sensitivity"]["samples"][i]["correct"]["cp"] or 0) <= -100 for p in puzzles
            )
            for i, n in enumerate((20000, 200000))
        },
        "opening_replies": sum(len(x["replies"]) for x in openings),
        "opening_cautions": sum(bool(x["repeat"]["danger"]) for x in openings),
        "opening_depth": _span([x["comparison"]["fixed"]["depth"] for x in openings]),
        "opening_maximum_loss": max(
            max(*x["losses"], x["repeat"]["loss"], x["comparison"]["loss"]) for x in openings
        ),
        "largest_parent": _span([max(s["count"] for s in x["stats"]) for x in openings]),
        "nearest_score": _span([p["closest"][0]["shared"] for p in puzzles]),
    }


def volume(directory):
    tally = {"nodes": 0, "calls": 0, "bytes": 0}
    for cache in sorted((directory / "lab" / "searches").glob("*/*.json")):
        data = json.loads(cache.read_text())
        depth = max(map(int, data))
        tally["nodes"] += max(sample["nodes"] for sample in data[str(depth)])
        tally["calls"] += 1
        tally["bytes"] += cache.stat().st_size
    return tally


def _free_search(lab, candidates):
    """Count prior unrestricted checks only. Missing searches are not misses."""
    research = Research(None, lab)
    depths = sensitivity.DEPTHS
    missed = dict.fromkeys(depths, 0)
    checked = 0
    for seed in candidates:
        board = full_board(seed["history"])
        if not research.cache_path(board, max(depths)).is_file():
            continue
        path = sensitivity.unrestricted(research, board)
        checked += 1
        for d in depths:
            missed[d] += sensitivity.missed_through(path, seed["move"], d)
    return {"checked": checked, "unchecked": len(candidates) - checked, "missed_through": missed}


def _opening_screen(lab, rows):
    """Repartitioning the same work must not inflate coverage or survivor counts."""
    parents = {tuple(r["history"]): set(r["candidates"]) for r in rows if r["candidates"]}
    seen = set()
    picks = set()
    for path in sorted(lab.glob("theory-*.jsonl")):
        for record in _rows(path):
            root = tuple(record["history"])
            if root in parents:
                seen.add(root)
                picks.update(
                    (root, p["move"]) for p in record["picks"] if p["move"] in parents[root]
                )
    return {
        "available": len(parents),
        "screened": len(seen),
        "retained_parents": len({root for root, _ in picks}),
        "retained_moves": len(picks),
    }


def funnel(directory, studio):
    lab = directory / "lab"
    result = {}
    for name in ("census", "benchmark"):
        result[name] = json.loads((lab / (name + ".json")).read_text())

    def count(pattern):
        return sum(1 for f in lab.glob(pattern) for _ in _rows(f))

    counts = {
        k: count(v)
        for k, v in (
            ("screened_retained", "scout-*.jsonl"),
            ("real_graded", "graded.jsonl"),
            ("composed_graded", "branch-graded.jsonl"),
            ("horizon_extra", "late-graded.jsonl"),
            ("preliminary", "verified/*.json"),
            ("confirmed", "confirmed/*.json"),
            ("quarantine", "quarantine/*.json"),
            ("rejected", "rejected/*.json"),
            ("approved_ideas", "openings/*.json"),
            ("declined_ideas", "declined/*.json"),
            ("defense_holds", "defense-hold/*.json"),
            ("interrupted", "incomplete/*.json"),
            ("refined_17", "refined-17.jsonl"),
            ("screened_parents", "theory-*.jsonl"),
        )
    }
    candidates = selection.puzzles(directory)
    counts["eligible"] = len(candidates)
    result["free_search"] = _free_search(lab, candidates)
    result["counts"] = counts
    result["grading"] = {
        name: _grades(lab / (name + ".jsonl"))
        for name in ("graded", "branch-graded", "late-graded")
    }
    if (lab / "horizon.json").exists():
        probes = json.loads((lab / "horizon.json").read_text())
        result["node_probes"] = len(probes)
        result["still_negative_at_20k"] = sum((r["cp"] or 0) <= -100 for r in probes.values())
    result["rejected"] = Counter(
        json.loads(p.read_text())["reason"] for p in (lab / "rejected").glob("*.json")
    )
    source = lab / "opening-roots.jsonl"
    if source.exists():
        rows = list(_rows(source))
        result["parents"] = {
            "count": len(rows),
            "screen": _opening_screen(lab, rows),
            "unseen": sum(len(r["candidates"]) for r in rows),
            "families": Counter(r["name"].split(":")[0] for r in rows),
        }
        result["parents"].update(
            {k: sum(row[k] for row in rows) for k in ("legal", "observed", "transpositions")}
        )
        result["parents"]["first_pair"] = Counter(" ".join(row["history"][:2]) for row in rows)
    result["completed_search_cache"] = volume(directory)
    result["published"] = _edition(studio)
    for folder in ("quarantine", "defense-hold", "declined", "weak-open", "unstable-open"):
        result[folder] = Counter(
            json.loads(path.read_text())["reason"] for path in (lab / folder).glob("*.json")
        )
    return result
