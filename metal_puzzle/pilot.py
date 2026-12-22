"""Build a local blind pilot and analyse voluntarily exported response files."""

import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from . import controls, explain
from .analysis import expected, full_board
from .proof import require
from .review import write_json

VERSION = "mp-pilot-1"
N_PAIRS = 10
TIME = {"A": 8_000, "B": 180_000, "C": None}


def _token(payload):
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()[:16]


def arm(slot):
    if type(slot) is not int or not 1 <= slot <= 62:
        raise ValueError("Invalid participant number")
    return "C" if slot > 60 else "A" if slot % 2 else "B"


def allocation(keys, slot):
    """Complementary booklets, 15 exposures per item in each A/B group."""
    group = arm(slot)
    items = [k for k, v in keys.items() if v["kind"] != "catch"]
    pairs = sorted({keys[x]["pair"] for x in items})
    require(len(pairs) == N_PAIRS and len(items) == 2 * N_PAIRS, "Need 10 matched pairs")
    if group != "C":
        variant = ((slot - 1) // 2) % 2
        items = [
            item
            for item in items
            if (keys[item]["pair"] + variant) % 2 == (keys[item]["kind"] == "control")
        ]
        require(len(items) == N_PAIRS, "Unbalanced allocation")
    if group == "A":
        items.extend(k for k, v in keys.items() if v["kind"] == "catch")
    random.Random(f"{VERSION}/{slot}").shuffle(items)
    return items


def _explanation(b, line):
    notes = []
    b = b.copy()
    for i, uci in enumerate(line):
        move = b.parse_uci(uci)
        if i % 2 == 0:
            notes.append(explain.describe(b, move))
        b.push(move)
    return notes


def build(directory: Path, studio: Path):
    collection = json.loads((studio / "collection.json").read_text(encoding="utf8"))
    targets = [r for r in collection["items"] if r["kind"] == "puzzle"][:N_PAIRS]
    require(len(targets) == N_PAIRS, "Need 10 verified puzzles")
    matches = controls.match(directory, targets)
    items = {}
    key = {}
    records = {}
    for i, p in enumerate(targets):
        seq = controls._solution(p)
        root = full_board(p["history"])
        code = _token(["trial", root.epd()])
        items[code] = {
            "history": p["history"],
            "line": seq,
            "example": seq[0],
            "comments": [s["reason"] for s in p["decisions"]],
        }
        key[code] = {
            "kind": "target",
            "pair": i,
            "source": p["id"],
            "profile": controls.profile(root, seq),
        }
    for i, c in enumerate(matches):
        catch = i >= N_PAIRS
        root = full_board(c["history"])
        code = _token(["trial", root.epd()])
        require(code not in items, "Repeated trial position")
        sample = c["checks"][0]["excluded"]
        require(not catch or expected(sample) <= 0.10, "Unconvincing catch trial")
        show = sample["pv"][0] if catch else c["line"][0]
        items[code] = {
            "history": c["history"],
            "line": c["line"],
            "example": show,
            "comments": _explanation(root, c["line"]),
        }
        key[code] = {
            "kind": "catch" if catch else "control",
            "pair": None if catch else i,
            "source": c["source"],
            "profile": c["profile"],
            "rating": c["rating"],
        }
        records[code] = c
    form = {
        "version": VERSION,
        "times": TIME,
        "items": dict(sorted(items.items())),
        "booklets": {str(n): {"group": arm(n), "order": allocation(key, n)} for n in range(1, 63)},
    }
    trial = _token(form)
    form["trial"] = trial
    write_json(studio / "trial.json", form)
    write_json(
        studio / "evidence" / "pilot.json", {"trial": trial, "key": key, "controls": records}
    )
    return check(studio)


def _read(studio):
    payload = json.loads((studio / "trial.json").read_text(encoding="utf8"))
    trial = payload.pop("trial")
    evidence = json.loads((studio / "evidence" / "pilot.json").read_text(encoding="utf8"))
    require(_token(payload) == evidence["trial"] == trial, "Pilot input mismatch")
    return dict(payload, trial=trial), evidence


def check(studio):
    form, evidence = _read(studio)
    keys = evidence["key"]
    require(form["times"] == TIME and form["version"] == VERSION, "Pilot protocol changed")
    require(
        Counter(x["kind"] for x in keys.values()) == Counter(target=10, control=10, catch=2),
        "Wrong item set",
    )
    require(set(form["items"]) == set(keys), "Wrong form keys")
    require(set(form["booklets"]) == {str(i) for i in range(1, 63)}, "Incomplete allocation")
    require(
        set(evidence["controls"]) == {k for k, v in keys.items() if v["kind"] != "target"},
        "Unexpected control evidence",
    )
    totals = defaultdict(Counter)
    sources = set()
    profiles = defaultdict(dict)
    source = json.loads((studio / "collection.json").read_text(encoding="utf8"))
    collection = {r["id"]: r for r in source["items"] if r["kind"] == "puzzle"}
    for code, meta in keys.items():
        row = form["items"][code]
        root = full_board(row["history"])
        require(code == _token(["trial", root.epd()]), "Mismatched trial position")
        require(
            meta["profile"] == controls.profile(root, row["line"]), "Inconsistent matching features"
        )
        if meta["pair"] is not None:
            require(meta["kind"] not in profiles[meta["pair"]], "Repeated matching pair")
            profiles[meta["pair"]][meta["kind"]] = meta["profile"]
        if meta["kind"] == "target":
            item = collection[meta["source"]]
            game = item["game"]
            require(
                row["comments"] == [s["reason"] for s in item["decisions"]],
                "Unverified trial comments",
            )
            require(
                row["history"] == item["history"]
                and row["line"] == controls._solution(item)
                and row["example"] == row["line"][0],
                "Altered target",
            )
        else:
            packet = evidence["controls"][code]
            controls.validate(packet)
            game = packet["game"]
            require(
                meta["source"] == packet["source"]
                and meta["rating"] == packet["rating"]
                and 1600 <= meta["rating"] <= 2199,
                "Control reference changed",
            )
            require(
                row["comments"] == _explanation(root, row["line"]), "Unverified control comments"
            )
            require(
                row["history"] == packet["history"] and row["line"] == packet["line"],
                "Altered control",
            )
            if meta["kind"] == "catch":
                p = packet["checks"][0]["excluded"]
                require(p["pv"][0] == row["example"] and expected(p) <= 0.10, "Bad catch trial")
            else:
                require(row["example"] == row["line"][0], "Bad comparison move")
        require(game not in sources, "Reused pilot game")
        sources.add(game)
    require(set(profiles) == set(range(N_PAIRS)), "Bad pair indices")
    distances = []
    for _, pair in sorted(profiles.items()):
        require(set(pair) == {"target", "control"}, "Incomplete pair")
        gap = controls.distance(pair["target"], pair["control"])
        require(gap is not None, "Different side or length")
        distances.append(round(gap, 2))
    for slot in range(1, 63):
        book = form["booklets"][str(slot)]
        require(book == {"group": arm(slot), "order": allocation(keys, slot)}, "Allocation changed")
        require(len(set(book["order"])) == len(book["order"]), "Duplicate position")
        totals[arm(slot)].update(book["order"])
    for code, m in keys.items():
        catch = m["kind"] == "catch"
        for group, n in [
            ("A", 30 if catch else 15),
            ("B", 0 if catch else 15),
            ("C", 0 if catch else 2),
        ]:
            require(totals[group][code] == n, "Unbalanced pilot")
    return {
        "trial": form["trial"],
        "targets": 10,
        "controls": 10,
        "catch": 2,
        "allocated": {"A": 30, "B": 30, "C": 2},
        "matching_distances": distances,
        "auto_upload": False,
    }


def _ratings(row):
    for field in ("natural", "clarity", "surprise"):
        require(type(row[field]) is int and 1 <= row[field] <= 5, "Out of range rating")
    require(type(row["error"]) is bool, "Missing editorial error check")


def _measure(group, item, row):
    require(type(row["known"]) is bool, "Missing recognition flag")
    require(
        isinstance(row.get("note", ""), str) and len(row.get("note", "")) <= 400,
        "Invalid free text",
    )
    if group == "C":
        _ratings(row)
        return dict(row)
    ms = row["ms"]
    limit = TIME[group]
    require(type(ms) is int and 0 <= ms <= limit, "Bad clock")
    if group == "A":
        opinion = row["judgment"]
        require(opinion in ("good", "unsure", "mistake", "blunder", "timeout"), "Bad judgment")
        if opinion == "timeout":
            require(ms == limit and row["confidence"] is None, "Inconsistent timeout")
        else:
            require(
                ms < limit and type(row["confidence"]) is int and 1 <= row["confidence"] <= 5,
                "Bad confidence",
            )
        return dict(row)
    _ratings(row)
    b = full_board(item["history"])
    expected_line = item["line"]
    ply = tick = 0
    errors = []
    for uci, elapsed in row["moves"]:
        require(
            type(elapsed) is int and tick <= elapsed <= ms and ply < len(expected_line),
            "Invalid move timing or move after completion",
        )
        tick = elapsed
        require(b.parse_uci(uci), "Empty move")
        if uci != expected_line[ply]:
            errors.append(uci)
            continue
        b.push_uci(uci)
        ply += 1
        if ply < len(expected_line):
            b.push_uci(expected_line[ply])
            ply += 1
    solved = ply == len(expected_line)
    require(
        row["end"] in ("solved", "skip", "timeout") and solved == (row["end"] == "solved"),
        "Inconsistent solution status",
    )
    require((row["end"] == "timeout") == (ms == limit), "Inconsistent timeout")
    require(not solved or tick == ms, "Finish time differs from final move")
    first = bool(row["moves"] and row["moves"][0][0] == expected_line[0])
    return dict(row, first=first, solved=solved, wrong=errors)


def _rate(flags):
    return round(sum(flags) / len(flags), 4) if flags else None


def _summary(group, rows):
    n = len(rows)
    if group == "A":
        responses = [r for r in rows if r["judgment"] != "timeout"]
        return {
            "n": n,
            "timeout": n - len(responses),
            "blunder_rate": _rate([r["judgment"] == "blunder" for r in responses]),
            "median_confidence": median(r["confidence"] for r in responses) if responses else None,
        }
    ratings = {
        f: median(r[f] for r in rows) if rows else None for f in ("natural", "clarity", "surprise")
    }
    result = {"n": n, "medians": ratings, "reported_errors": sum(r["error"] for r in rows)}
    if group == "B":
        solved = [r for r in rows if r["solved"]]
        mistakes = Counter(m for r in rows for m in r["wrong"])
        result.update(
            first_move_rate=_rate([r["first"] for r in rows]),
            completion_rate=_rate([r["solved"] for r in rows]),
            clean_rate=_rate([r["solved"] and not r["wrong"] for r in rows]),
            gave_up=_rate([r["end"] == "skip" for r in rows]),
            median_solved_ms=median(r["ms"] for r in solved) if solved else None,
            mistakes=mistakes.most_common(3),
        )
    return result


def bootstrap(rows, *, rounds=2000):
    """Crossed bootstrap over person and matched item pair for the main effect."""
    values = [
        (r["slot"], r["pair"], int(r["kind"] == "target"), int(r["judgment"] == "blunder"))
        for r in rows
        if r["kind"] != "catch" and r["judgment"] != "timeout" and not r["known"]
    ]
    people = sorted({r[0] for r in values})
    pairs = sorted({r[1] for r in values})
    if len(people) < 10 or len(pairs) < 5 or len({r[2] for r in values}) != 2:
        return None
    rng = random.Random(VERSION)
    effects = []
    for _ in range(rounds):
        p = Counter(rng.choices(people, k=len(people)))
        q = Counter(rng.choices(pairs, k=len(pairs)))
        numerator = [0, 0]
        n = [0, 0]
        for slot, pair, kind, flag in values:
            w = p[slot] * q[pair]
            numerator[kind] += w * flag
            n[kind] += w
        if min(n) > 0:
            effects.append(numerator[1] / n[1] - numerator[0] / n[0])
    if len(effects) < 0.95 * rounds:
        return None
    effects.sort()
    return [round(effects[int(len(effects) * f)] * 100, 2) for f in (0.025, 0.975)]


def summarize(studio: Path, paths):
    check(studio)
    form, evidence = _read(studio)
    slots = set()
    groups = defaultdict(list)
    for path in paths:
        r = json.loads(path.read_text(encoding="utf8"))
        require(r["trial"] == form["trial"], "Wrong edition")
        slot = r["slot"]
        group = arm(slot)
        require(slot not in slots and r["group"] == group, "Duplicate or wrong assignment")
        slots.add(slot)
        order = form["booklets"][str(slot)]["order"]
        require([entry["item"] for entry in r["rows"]] == order, "Incomplete or reordered response")
        for code, entry in zip(order, r["rows"]):
            meta = evidence["key"][code]
            measured = _measure(group, form["items"][code], entry)
            groups[group].append(
                {**measured, "slot": slot, "pair": meta["pair"], "kind": meta["kind"]}
            )
    result = {"trial": form["trial"], "participants": dict(Counter(arm(n) for n in slots))}
    result["complete"] = len(slots) == 62
    for group in ("A", "B", "C"):
        rows = groups[group]
        if not rows:
            continue

        def describe(subset):
            return {
                kind: _summary(group, [r for r in subset if r["kind"] == kind])
                for kind in ("target", "control", "catch")
                if kind != "catch" or group == "A"
            }

        section = {
            "unrecognized": describe([r for r in rows if not r["known"]]),
            "recognized": describe([r for r in rows if r["known"]]),
        }
        section["items"] = {
            meta["source"]: _summary(group, [r for r in rows if r["item"] == k and not r["known"]])
            for k, meta in evidence["key"].items()
            if meta["kind"] != "catch" or group == "A"
        }
        if group == "A":
            a, b = (section["unrecognized"][k]["blunder_rate"] for k in ("target", "control"))
            section["blunder_difference_pp"] = (
                None if a is None or b is None else round((a - b) * 100, 2)
            )
            section["person_pair_95_pp"] = bootstrap(rows)
        if group == "C":
            pairs = defaultdict(list)
            for r in rows:
                pairs[r["item"]].append(r)
            section["exact_agreement"] = {
                field: _rate([a[0][field] == a[1][field] for a in pairs.values() if len(a) == 2])
                for field in ("natural", "surprise", "clarity", "error")
            }
        result[group] = section
    return result
