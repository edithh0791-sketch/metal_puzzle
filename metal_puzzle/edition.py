"""Turn verified Stockfish records into offline, replayable Korean studies."""

import json
from pathlib import Path

import chess

from . import (
    annotations,
    continuations,
    explain,
    library,
    precedents,
    preparation,
    provider,
    realism,
    references,
    resistance,
    sensitivity,
    similarity,
    sources,
    uncertainty,
)
from .analysis import expected, full_board, stockfish
from .corpus import ELITE, key
from .mining import COMBINED
from .proof import require, verify_opening
from .recheck import confirm_record
from .review import Research, write_json
from .theory import connect, from_all, name_at, reentries, statistics, unseen_moves


def _score(s, length=10):
    return {k: s[k] for k in ("cp", "mate", "wdl", "depth", "nodes")} | {"pv": s["pv"][:length]}


def _finish(branch, step):
    defense = step.get("defense")
    if not defense:
        return []
    line = defense["examined"][defense["move"]]["pv"]
    if not branch:
        return line[:8]

    def longest(tree):
        return max(
            ([uci, *longest(child)] for uci, child in sorted(tree.items())), key=len, default=[]
        )

    tail = longest(branch[defense["move"]]) if defense["move"] in branch else None
    return [defense["move"], *tail] if tail is not None else line[:8]


def _decisions(b, item):
    steps = item["steps"]
    tags = []
    decisions = []
    branch = item["confirmation"].get("mate", {}).get("tree")
    for i, step in enumerate(steps):
        complete = item["resistance"][i]
        answer = step["answer"]
        reply = step.get("defense", {}).get("move")
        moves = step["evaluations"]
        alternatives = {uci: _score(pair[-1]) for uci, pair in moves.items() if uci != answer}
        bait = item["seed"]["bait"] if not i else step["excluded"][-1]["pv"][0]
        correct = moves[answer][-1]
        if not i:
            curves = item["confirmation"]["curves"]
            correct = item["confirmation"].get("fixed", curves[0][-1])
            alternatives[bait] = _score(curves[1][-1])
        reason = explain.reason(b, steps, i)
        tags.extend(explain.tags(b, answer, reply))
        motif = explain.link(b, steps, i)
        if motif:
            tags.append(motif[0])
        note = explain.refutation(b, explain.decision_path(steps, i), alternatives[bait]["pv"])
        decisions.append(
            {
                "move": answer,
                "reply": reply,
                "legal": step["legal"],
                "reason": reason,
                "hint": explain.hint(b, step, motif[0] if motif else None),
                "bait": bait,
                "refutation": note,
                "answer": _score(correct),
                "alternatives": alternatives,
                "defenses": {uci: _score(s) for uci, s in complete["forced"].items()}
                if complete
                else {},
                "freeDefense": _score(complete["free"]) if complete else None,
                "screened": len(step.get("defense", {}).get("screen", [])),
                "gap": min(expected(v) for v in moves[answer])
                - max(expected(s) for m, pair in moves.items() if m != answer for s in pair),
            }
        )
        b.push_uci(answer)
        if branch:
            branch = branch.get(answer)
        if i + 1 < len(steps):
            b.push_uci(reply)
            if branch:
                branch = branch.get(reply)
    finish = _finish(branch, steps[-1])
    if "mate" in item["confirmation"]:
        tags.append("메이트 공격")
    if not tags:
        tags.append("연속 전술")
    return decisions, list(dict.fromkeys(tags))[:4], finish


def puzzle(item, number, name, eco, comparisons, original, *, title=None):
    count = confirm_record(item)
    resistance.validate(item, item["resistance"])
    require(
        not comparisons["exact"] and comparisons["overlap"] == [], "Duplicate puzzle or solver turn"
    )
    similarity.check_shortlist(item, comparisons)
    seed = item["seed"]
    b = full_board(seed["history"])
    source = original["history"]
    require(
        seed["id"] == original["id"] and source[seed["ply"]] == seed["played"],
        "Source turn does not match",
    )
    expected_path = list(source[: seed["ply"]])
    branch = seed.get("branch")
    if branch:
        require(2 <= seed["ply"] - branch["ply"] <= 8, "Unsupported fork distance")
        require(
            expected_path[branch["ply"]] == branch["original"] != branch["move"], "Invalid fork"
        )
        expected_path[branch["ply"]] = branch["move"]
        require(
            key(b) != key(full_board(source[: seed["ply"]])), "Branch returns to original position"
        )
    require(expected_path == seed["history"], "Unverified provenance")
    source_id, fen, moves = original["puzzle"]
    comparison = chess.Board(fen)
    normalized = key(similarity.normalize(b))
    before = key(similarity.normalize(comparison)) == normalized
    for index, uci in enumerate(moves.split()):
        comparison.push_uci(uci)
        if index % 2 == 0:
            require(
                key(similarity.normalize(comparison)) != normalized,
                "Matches a solver turn of the source puzzle",
            )
    group = explain.family(name, eco)
    finish_name = ("갈림길", "승부처", "한 수", "공방")[(number - 1) % 4]
    title = title or group + "의 " + finish_name
    confirmation = item["confirmation"]
    final = confirmation.get("fixed", confirmation["curves"][0][-1])
    decisions, tags, finish = _decisions(b.copy(), item)
    sequence = [
        m
        for i, step in enumerate(decisions)
        for m in ([step["move"], step["reply"]] if i + 1 < len(decisions) else [step["move"]])
    ]
    conversion = explain.conversion(b, sequence + finish)
    return {
        "kind": "puzzle",
        "id": "p-" + seed["id"],
        "number": number,
        "title": title,
        "game": seed["id"],
        "history": seed["history"],
        "eco": eco,
        "opening": name,
        "originalPuzzle": source_id,
        "originalSetup": before,
        "originalMove": source[seed["ply"]],
        "side": "w" if b.turn else "b",
        "decisions": decisions,
        "themes": tags,
        "depth": final["depth"],
        "legalCount": count,
        "finish": finish,
        "conversion": conversion,
        "curve": [_score(s, 12) for s in confirmation["curves"][0]],
        "lure": [_score(s, 12) for s in confirmation["curves"][1]],
        "mate": confirmation.get("mate"),
        "closest": comparisons["closest"],
        "unrestricted": _score(confirmation["free"]),
        "excluded": _score(confirmation["excluded"]),
        "lead": sensitivity.describe_lead(seed, item["previous"]),
        "split": sensitivity.describe_split(item, item["split"]),
        "branch": branch,
        "branchLoss": confirmation["lead"].get("branch", {}).get("loss"),
        "otherSetup": comparisons["setup"],
        "comparedTurns": comparisons["turns"]["unique"],
    }


def opening(item, number):
    verify_opening(item)
    name = item["name"]
    eco = item["eco"]
    b = full_board(item["history"])
    move = item["move"]
    label = explain.opening_name(name, eco)
    title = label + " · " + explain.san(b, move, numbered=True)
    summary = explain.opening_summary(b, move, item["stats"])
    after = b.copy()
    after.push_uci(move)
    replies = []
    for i, entry in enumerate(item["replies"]["lines"]):
        score = entry["score"]
        line = (score["pv"] if i else item["replies"]["free"]["pv"])[:11]
        require(line[0] == entry["move"], "Primary reply mismatch")
        path = item.get("returns", {}).get(entry["move"], [])
        merge = next(
            (
                {
                    "ply": k,
                    "theory": v["theory"],
                    "extra": v["extra"],
                    "samples": [
                        [library.LABELS.get(name, name), n]
                        for name, n in v["games"].items()
                        if name != "puzzle-games"
                    ],
                }
                for k, v in enumerate(path, 1)
                if v["theory"] or v["extra"] or v["games"]
            ),
            None,
        )
        route = next(
            (
                {
                    "ply": k,
                    "history": v["route"]["history"],
                    "source": library.LABELS.get(v["route"]["source"], v["route"]["source"]),
                }
                for k, v in enumerate(path, 1)
                if v.get("route")
            ),
            None,
        )
        replies.append(
            {
                "uci": entry["move"],
                "route": route,
                "score": _score(score),
                "line": line,
                "reentry": merge,
                "inspected": len(path),
                "note": explain.reply_note(after, line),
                "tactical": entry["move"] == item["replies"]["tactical"],
            }
        )
    tested = item["tested"][-1]
    stress = None
    if "repeat" in item:
        preparation.validate(item)
        repeat = item["repeat"]
        danger = repeat["danger"]
        stress = {
            **{field: _score(repeat[field]) for field in ("best", "fixed", "defense")},
            "loss": repeat["loss"],
            "natural": [{"score": _score(x["score"]), "cue": x["cue"]} for x in repeat["natural"]],
            "danger": {
                "move": danger["tested"]["pv"][0],
                "cue": danger["cue"],
                "score": _score(danger["punish"]),
            }
            if danger
            else None,
        }
    comparison = None
    if "comparison" in item:
        preparation.validate_comparison(item)
        pair = item["comparison"]
        comparison = {
            "source": library.LABELS.get(pair["source"], pair["source"]),
            "loss": pair["loss"],
            **{k: _score(pair[k]) for k in ("fixed", "free", "popular", "control", "defense")},
        }
    stats = [
        {
            "source": library.LABELS.get(v["source"], v["source"]),
            "count": v["count"],
            "n": v["n"],
            "lines": v["lines"][:5],
            "upper": v["upper95"],
            "last": v["last"],
            "support": item.get("support", {}).get(v["source"]),
            "groups": [
                [group, sum(rows.values()), rows.get(v["lines"][0]["move"], 0)]
                for group, rows in sorted(v["groups"].items())
                if v["lines"]
            ],
        }
        for v in item["stats"]
    ]
    return {
        "kind": "opening",
        "number": number,
        "id": "o-" + eco + "-" + move + "-" + str(number),
        "history": item["history"],
        "eco": eco,
        "opening": name,
        "move": move,
        "depth": tested["depth"],
        "title": title,
        "summary": summary,
        "plan": explain.plan(b, move, replies, item["comparison"]["popular"]["pv"][0]),
        "comparison": comparison,
        "side": "w" if b.turn else "b",
        "main": _score(item["free"][-1]),
        "tested": _score(tested),
        "loss": item["loss"][-1],
        "repeat": stress,
        "losses": item["loss"],
        "replies": replies,
        "stats": stats,
        "merges": item["merges"],
    }


def _sources(counts, n_puzzles):
    project = references.PROJECT
    details = [
        {
            "label": library.LABELS["2013-01"],
            "count": counts["2013-01"],
            "url": sources.GAMES.url,
            "note": "Lichess 표준 대국 공개 미러 · CC0",
        },
        {
            "label": library.LABELS["elite-2025-05"],
            "count": counts["elite-2025-05"],
            "url": ELITE.url,
            "note": "Lichess 엘리트 대국 CSV의 완결 기록 · CC0",
        },
        {
            "label": library.LABELS["rapid"],
            "count": counts["rapid"],
            "url": project + "/reference-rapid-v1",
            "note": "Kingfisher Rapid v1에서 전체 수순이 있는 대국만 재생 · CC0",
        },
        {
            "label": library.LABELS["otb"],
            "count": counts["otb"],
            "url": project + "/reference-elite-v4",
            "note": "Lichess broadcast archive · 중계 기여자와 Lichess. Kingfisher Elite v4의 기보를 재집계한 대회 통계 · CC BY-SA 4.0",
        },
        {
            "label": "2026년 고수 온라인 집계 국면",
            "count": 735702,
            "url": project + "/reference-rapid-v1",
            "note": "2200 이상 집계본. 잘린 꼬리와 자료 중복 때문에 선례가 나타날 때만 사용 · CC0",
        },
        {
            "label": "마스터·고수 기보 앞부분",
            "count": 2_199_852,
            "url": precedents.PROJECT,
            "note": "Chess Mangrove · PGN Mentor와 Lichess Elite에서 가져온 기록의 처음 31반수까지 대조. 선례가 있을 때만 사용",
        },
        {
            "label": "실전 퍼즐 원 기보",
            "count": counts["puzzle-games"],
            "url": COMBINED.url,
            "note": "퍼즐 발굴과 오프닝 선례 확인에만 사용 · CC0",
        },
        {
            "label": "비교용 출제 국면",
            "count": n_puzzles,
            "url": f"https://github.com/devyash-cb/lichess-puzzle-extractor/tree/{similarity.COMMIT}",
            "note": "Lichess 테마별·실전 연결 표본을 합쳐 동일 국면과 상하 색 대칭을 제거한 수 · CC0",
        },
        {
            "label": "Lichess 오프닝 사전",
            "count": 3865,
            "url": "https://github.com/lichess-org/chess-openings/tree/48a8c0e733facfdc9a3723fe882e51ec28014074",
            "note": "ECO 500개 · a–e.tsv 전 수순 · CC0",
        },
    ]
    for month in sorted(set(counts) - set(library.LABELS) - {"puzzle-games"}):
        details.append(
            {
                "label": month,
                "count": counts[month],
                "url": "https://database.lichess.org/#standard_games",
                "note": "수동으로 추가한 Lichess 월별 기보 · 출처와 해시는 근거 파일 참조",
            }
        )
    return details


def _source_rows(lab, ids):
    found = {}
    with (lab / "seeds.jsonl").open() as raw:
        for line in raw:
            row = json.loads(line)
            if row["id"] in ids:
                found[row["id"]] = row
    require(set(found) == ids, "Missing provenance record")
    return found


def compile_edition(directory: Path, selection: dict, output: Path):
    lab = directory / "lab"
    records = []
    evidence = {}
    number_p = len(selection["puzzles"])
    number_o = len(selection["openings"])
    require(0 < number_p and 0 < number_o, "An edition needs both sections")
    plies = {int(tag.split("-")[1]) for tag in selection["puzzles"]}
    samples = realism.select(directory, plies)
    with (
        connect(directory, exclusions=True) as db,
        similarity.archive(directory) as library_db,
        continuations.archive(directory) as turn_db,
        stockfish(directory) as engine,
    ):
        research = Research(engine, lab)
        files = list(from_all(db, "SELECT * FROM {schema}.files ORDER BY name"))
        counts = {r[0]: r[2] for r in files}
        require(set(library.LABELS) | {"puzzle-games"} <= set(counts), "Missing game cohorts")
        n_puzzles = library_db.execute("SELECT COUNT(*) FROM sample").fetchone()[0]
        coverage = continuations.validate(turn_db, library_db)
        selected = [
            json.loads((lab / "confirmed" / (code + ".json")).read_text())
            for code in selection["puzzles"]
        ]
        identities = {s["seed"]["id"] for s in selected}
        require(len(identities) == number_p, "Repeated source game")
        originals = _source_rows(lab, identities)
        seen = set()
        for i, (label, item) in enumerate(zip(selection["puzzles"], selected), 1):
            comp = json.loads((lab / "compared" / (label + ".json")).read_text())
            seed = item["seed"]
            root = full_board(seed["history"])
            k = key(similarity.normalize(root))
            require(
                not library_db.execute("SELECT 1 FROM sample WHERE position=?", (k,)).fetchone()
                and k not in seen,
                "Duplicate root",
            )
            require(len(comp["closest"]) == 5, "Missing similarity shortlist")
            require(
                comp["turns"] == coverage and not continuations.investigate(turn_db, item),
                "Puzzle turn found in prior art or incomplete coverage",
            )
            for position in continuations.positions(item):
                require(position not in seen, "Repeated solver position in edition")
                seen.add(position)
            eco, name, _ = name_at(db, root)
            original = originals[seed["id"]]
            item = {
                **item,
                "resistance": resistance.measure(research, item),
                "previous": sensitivity.measure_lead(research, seed),
                "split": sensitivity.measure_split(research, item),
            }
            # Only frozen inputs are needed to rerun the checks. Discard
            # transient data from the preliminary warm-hash discovery pass.
            fixed = selection["inputs"][i - 1]
            require(all(seed.get(field) == v for field, v in fixed.items()), "Frozen input changed")
            item["seed"] = fixed
            entry = puzzle(item, i, name, eco, comp, original)
            entry["profile"] = realism.describe(root, samples)
            preview = selection["version"] == "미리보기"
            diagnostic = sensitivity.measure(research, seed, preview=preview)
            entry["sensitivity"] = sensitivity.describe(seed, diagnostic, preview=preview)
            records.append(entry)
            evidence[entry["id"]] = {
                "record": item,
                "comparison": comp,
                "original": original,
                "diagnostic": diagnostic,
            }
        for i, label in enumerate(selection["openings"], 1):
            raw = json.loads((lab / "openings" / (label + ".json")).read_text())
            b = full_board(raw["history"])
            require(b.parse_uci(raw["move"]) in unseen_moves(db, b), "Opening now has a precedent")
            require(statistics(db, b, raw["move"]) == raw["stats"], "Opening evidence is stale")
            require("repeat" in raw and "comparison" in raw, "Missing 10M or 20M opening check")
            require(raw["returns"] == reentries(db, raw), "Stale transposition evidence")
            raw["support"] = uncertainty.support(db, b, raw["stats"])
            b.push_uci(raw["move"])
            require(key(b) not in seen, "Repeated opening destination")
            require(
                not library_db.execute(
                    "SELECT 1 FROM sample WHERE position=?", (key(similarity.normalize(b)),)
                ).fetchone(),
                "Opening destination matches an existing puzzle",
            )
            seen.add(key(b))
            entry = opening(raw, i)
            records.append(entry)
            evidence[entry["id"]] = {"record": raw}
    for entry in records:
        entry["pgn"] = annotations.render(entry, selection["date"])
    manifest = {
        "engine": "Stockfish 19",
        "date": selection["date"],
        "version": selection["version"],
        "named": 3865,
        "games": sum(v for k, v in counts.items() if k != "puzzle-games"),
        "puzzles": n_puzzles,
        "sources": _sources(counts, n_puzzles),
        "provider": provider.status(),
        "items": records,
    }
    write_json(output / "evidence" / "profiles.json", samples)
    write_json(output / "collection.json", manifest)
    (output / "metal-puzzle.pgn").write_text(
        "\n\n".join(r["pgn"] for r in records) + "\n", encoding="utf8"
    )
    for label, data in evidence.items():
        write_json(output / "evidence" / (label + ".json"), data)
    write_json(
        output / "evidence" / "index.json",
        {
            "engine": manifest["engine"],
            "binary": sources.ENGINE_SHA,
            "nnue": "nn-1a298aa575a0.nnue",
            "threads": 1,
            "hashMiB": 64,
            "selection": selection,
            "files": files,
            "sources": manifest["sources"],
            "provider": provider.status(),
            "turns": coverage,
            "positions": n_puzzles,
        },
    )
    return manifest
