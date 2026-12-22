"""Reproducible research and publishing commands. Long jobs have explicit stages."""

import argparse
import json
from pathlib import Path

import chess

from . import (
    audit,
    continuations,
    corpus,
    library,
    metrics,
    mining,
    monthly,
    pilot,
    precedents,
    provider,
    publication,
    qualify,
    recheck,
    references,
    resistance,
    review,
    selection,
    sensitivity,
    similarity,
    sources,
    theory,
)
from .analysis import full_board
from .proof import require

DEFAULT_OUTPUT = Path("studio")
PARTS = ("corpus", "reference", "exclusions", "similar", "precedents", "turns")
SEEDS_SHA = "2b862f0f3a534c4414f3eff3325a1f215c3283de8f9b1a1fae4318504fff5588"


def _positive(value):
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return n


def _partition(parser):
    parser.add_argument("--shard", type=int, default=0, help="zero-based worker index")
    parser.add_argument("--shards", type=_positive, default=1)


def commands(root):
    lab = root.add_parser("lab", help="research, publish and verify reproducible studies")
    sub = lab.add_subparsers(dest="stage", required=True)
    sub.add_parser("model", help="show the disabled Codex CLI model policy")
    check = sub.add_parser("check", help="replay a published edition offline")
    check.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    index = sub.add_parser("index", help="build the frozen local indexes after prepare")
    index.add_argument("--part", choices=("all", *PARTS), default="all")
    month = sub.add_parser("import-month", help="import an additional monthly Lichess dump")
    month.add_argument("month", help="YYYY-MM")
    month.add_argument("--sha256", required=True)
    month.add_argument("--local", type=Path, help="local .pgn or .pgn.zst with the given digest")
    stats = sub.add_parser("stats", help="first-visit statistics for one position")
    group = stats.add_mutually_exclusive_group()
    group.add_argument("--moves", nargs="+", help="a sequence of UCI moves")
    group.add_argument("--fen", help="standard chess FEN")
    stats.add_argument("--candidate", help="one UCI move to test for precedents")
    sub.add_parser("book", help="count every position in the opening dictionary")
    verify = sub.add_parser("audit", help="independent replay of each game with bulletchess")
    verify.add_argument(
        "--all-positions", action="store_true", help="also check the entire dictionary"
    )
    verify.add_argument("--output", type=Path, help="write the audit results as JSON")
    scout = sub.add_parser("scan", help="mine earlier decisions from real games")
    _partition(scout)
    scout.add_argument("--limit", type=_positive, help="take at most this many source games")
    scout.add_argument("--resume", action="store_true")
    grade = sub.add_parser("grade", help="re-check both shallow windows and leading alternatives")
    grade.add_argument("--limit", type=_positive)
    grade.add_argument(
        "--compose", action="store_true", help="also create and grade legal branches"
    )
    sub.add_parser("horizon", help="look for late reversals at a fixed 20,000-node probe")
    p = sub.add_parser("review", help="evaluate every legal solver move at two budgets")
    p.add_argument("--limit", type=_positive, default=10)
    p.add_argument("--ids", nargs="+", help="ordered full candidate keys, see candidates")
    c = sub.add_parser("candidates", help="list qualified puzzle ids before expensive checking")
    c.add_argument(
        "--describe", action="store_true", help="include provisional motif labels and SAN"
    )
    for task in (p, c):
        task.add_argument(
            "--missed-through",
            type=int,
            choices=sensitivity.DEPTHS,
            help="only when the best unrestricted line misses the answer at every depth from 8 through this depth",
        )
        task.add_argument("--origin", choices=("real", "branch"))
        task.add_argument("--side", choices=("white", "black"))
        task.add_argument(
            "--pattern",
            choices=("quiet", "sacrifice", "check", "capture", "promotion"),
            help="first-move cue in the preliminary principal variation",
        )
    propose = sub.add_parser(
        "propose", help="check a personal opening idea with all the publication gates"
    )
    propose.add_argument(
        "--moves",
        nargs="+",
        required=True,
        help="8 to 30 plies from the start in SAN or UCI, without move numbers",
    )
    propose.add_argument("--candidate", required=True, help="proposed continuation in SAN or UCI")
    sub.add_parser("defenses", help="check every legal defense with 5M nodes")
    sub.add_parser("confirm", help="independently check deep winners, lures, and mate trees")
    sub.add_parser("compare", help="check confirmed positions against the puzzle library")
    op = sub.add_parser("openings", help="generate and recheck opening proposals")
    op.add_argument("phase", choices=("inventory", "screen", "refine", "review"))
    _partition(op)
    op.add_argument("--limit", type=_positive, help="default 100 for refine or 10 for review")
    op.add_argument("--depth", type=_positive, default=17, help="refinement depth")
    measure = sub.add_parser("metrics", help="measure a sample or summarize a finished run")
    measure.add_argument("phase", choices=("benchmark", "census", "funnel"))
    measure.add_argument("--studio", type=Path, default=DEFAULT_OUTPUT)
    measure.add_argument("--output", type=Path)
    experiment = sub.add_parser(
        "pilot", help="build or check the blind study, or aggregate local responses"
    )
    experiment.add_argument("phase", choices=("build", "check", "report"))
    experiment.add_argument("--studio", type=Path, default=DEFAULT_OUTPUT)
    experiment.add_argument("--responses", nargs="+", type=Path)
    experiment.add_argument("--output", type=Path, help="save an aggregate report as JSON")
    for stage, desc in (
        ("publish", "export a selection after all checks"),
        ("reproduce", "re-run chosen hypotheses from a frozen selection"),
    ):
        task = sub.add_parser(stage, help=desc)
        task.add_argument("--selection", type=Path, default=DEFAULT_OUTPUT / "selection.json")
        task.add_argument(
            "--output",
            type=Path,
            default=DEFAULT_OUTPUT if stage == "publish" else Path("reproduced"),
        )


def index(directory: Path, part: str):
    lab = directory / "lab"
    lab.mkdir(parents=True, exist_ok=True)
    if part in ("all", "corpus", "similar", "turns"):
        if not (lab / "seeds.jsonl").exists():
            mining.extract(lab)
        sources.check(lab / "seeds.jsonl", SEEDS_SHA)
    if part == "turns" and not (lab / "similar.sqlite").exists():
        similarity.build(directory)
    if part == "exclusions":
        references.fetch_pack(lab, "rapid")
    builders = {
        "corpus": corpus.build,
        "reference": references.build_references,
        "similar": similarity.build,
        "exclusions": references.build_exclusions,
        "precedents": precedents.build,
        "turns": continuations.build,
    }
    report = {}
    for name in PARTS if part == "all" else (part,):
        path = lab / (name + ".sqlite")
        if not path.exists():
            builders[name](directory)
        report[name] = path.stat().st_size
    return report


def _stats(directory, args):
    b = chess.Board(args.fen) if args.fen else full_board(args.moves or [])
    require(b.is_valid(), "Invalid standard chess position")
    candidate = args.candidate
    if candidate:
        require(b.parse_uci(candidate), "Null moves are not allowed")
    with theory.connect(directory, exclusions=True) as db:
        result = {"position": b.epd(), "samples": theory.statistics(db, b, candidate)}
        if candidate:
            m = b.parse_uci(candidate)
            after = b.copy()
            after.push(m)
            result["direct"] = candidate in theory.known_moves(db, b)
            result["destination_seen"] = theory.is_seen(db, after)
        return result


def _opening_jobs(directory, args):
    if args.phase == "inventory":
        return {"positions": theory.inventory(directory)}
    if args.phase == "screen":
        n, kept = theory.shortlist(directory, shard=args.shard, shards=args.shards, n=2)
        return {"new_positions": n, "retained": kept}
    if args.phase == "refine":
        return {"new_checks": theory.refine(directory, depth=args.depth, limit=args.limit or 100)}
    path = directory / "lab" / f"refined-{args.depth}.jsonl"
    with path.open() as rows:
        ordered = selection.order_openings(map(json.loads, rows))
        return theory.publish_candidates(directory, ordered, limit=args.limit or 10)


def parse_proposal(moves, candidate):
    b = chess.Board()
    require(8 <= len(moves) <= 30, "Expected 8 to 30 plies before the proposed move")
    for text in moves:
        require(not b.is_game_over() and b.push_san(text), "Null move or move after game end")
    require(not b.can_claim_draw() and not b.is_game_over(), "Draw or finished position")
    m = b.parse_san(candidate)
    require(m, "A null move cannot be proposed")
    return b, m


def _propose(directory, args):
    b, m = parse_proposal(args.moves, args.candidate)
    history = [v.uci() for v in b.move_stack]
    uci = m.uci()
    code = theory.opening_code(history, uci)
    with theory.connect(directory, exclusions=True) as db:
        eco, name, _ = theory.name_at(db, b)
        after = b.copy()
        after.push(m)
        result = {
            "key": code,
            "name": name,
            "eco": eco,
            "move": b.san(m),
            "before": b.fen(),
            "direct": uci in theory.known_moves(db, b),
            "destination_seen": theory.is_seen(db, after),
            "precedent": theory.game_route(db, after),
            "groups": [
                {"source": s["source"], "n": s["n"], "count": s["count"]}
                for s in theory.statistics(db, b, uci)
            ],
        }
    if not eco:
        return {**result, "status": "hold", "reason": "No named opening reached"}
    proposal = {"history": history, "move": uci, "name": name, "eco": eco}
    accepted = theory.publish_candidates(directory, [proposal], limit=1)
    lab = directory / "lab"
    if not accepted:
        file = lab / "declined" / (code + ".json")
        if not file.exists():
            file = lab / "incomplete" / ("opening-" + code + ".json")
        return {**result, "status": "hold", "reason": json.loads(file.read_text())["reason"]}
    path = lab / "openings" / (code + ".json")
    raw = json.loads(path.read_text())
    return {
        **result,
        "status": "approved",
        "loss": raw["comparison"]["loss"],
        "fixed": raw["comparison"]["fixed"],
        "evidence": str(path),
    }


def run(args):
    directory = args.data_dir
    stage = args.stage
    if stage == "model":
        return provider.status()
    if stage == "check":
        return publication.check(args.output)
    if stage == "index":
        return index(directory, args.part)
    if stage == "import-month":
        return {"imported": monthly.import_month(directory, args.month, args.sha256, args.local)}
    if stage == "stats":
        return _stats(directory, args)
    if stage == "propose":
        return _propose(directory, args)
    if stage == "book":
        return {k: library.count_dictionary(directory, k) for k in ("corpus", "reference")}
    if stage == "audit":
        audit.run(directory)
        result = audit.check(directory)
        if args.all_positions:
            audit.audit_dictionary(directory)
            result["dictionary"] = audit.compare_dictionary(
                directory, library.assemble(directory)[0]
            )
        if args.output:
            review.write_json(args.output, result)
        return result
    if stage == "scan":
        return mining.screen(
            directory, args.shard, args.shards, limit=args.limit, resume=args.resume
        )
    if stage == "grade":
        n = qualify.grade_batch(directory, max_records=args.limit)
        counts = {"real": n}
        if args.compose:
            counts["branches"] = qualify.make_branches(directory, cap=80)
            counts["motifs"] = qualify.motif_branches(directory, cap=90)
            counts["composed"] = qualify.grade_batch(directory, branch=True)
        return counts
    if stage == "horizon":
        from . import horizon

        return horizon.scan(directory)
    if stage in ("candidates", "review"):
        pool = selection.puzzles(directory)
        require(pool, "No qualifying puzzles. Run scan and grade first.")
        pool = list(
            selection.matching(pool, origin=args.origin, side=args.side, pattern=args.pattern)
        )
        if args.missed_through is not None:
            pool = sensitivity.filter_misses(directory, pool, args.missed_through)
        if stage == "candidates":
            return [
                selection.describe(r) if args.describe else selection.puzzle_code(r) for r in pool
            ]
        if args.ids:
            available = {selection.puzzle_code(r): r for r in pool}
            require(
                set(args.ids) <= available.keys() and len(set(args.ids)) == len(args.ids),
                "Unknown or repeated id",
            )
            rows = [available[k] for k in args.ids]
        else:
            rows = selection.order_puzzles(pool)
        return review.review_rows(directory, rows, maximum=args.limit)
    if stage == "defenses":
        return resistance.audit(directory)
    if stage == "confirm":
        return recheck.recheck(directory)
    if stage == "compare":
        return {
            k: {
                "exact": v["exact"],
                "overlap": v["overlap"],
                "top": v["closest"][0]["shared"] if v["closest"] else None,
            }
            for k, v in similarity.compare(directory).items()
        }
    if stage == "metrics":
        if args.phase == "benchmark":
            report = metrics.benchmark(directory)
        elif args.phase == "census":
            report = metrics.census(directory)
        else:
            report = metrics.funnel(directory, args.studio)
        if args.output:
            review.write_json(args.output, report)
        return report
    if stage == "pilot":
        if args.phase == "build":
            publication.check(args.studio)
            return pilot.build(directory, args.studio)
        if args.phase == "check":
            return pilot.check(args.studio)
        report = pilot.summarize(args.studio, args.responses or [])
        if args.output:
            review.write_json(args.output, report)
        return report
    if stage == "openings":
        return _opening_jobs(directory, args)
    if stage in ("publish", "reproduce"):
        selection_data = json.loads(args.selection.read_text(encoding="utf8"))
        method = publication.publish if stage == "publish" else publication.reproduce
        return method(directory, selection_data, args.output)
    raise ValueError("Unknown lab stage")
