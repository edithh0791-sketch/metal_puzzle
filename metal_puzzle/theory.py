"""Find non-transposing candidates, then measure them against the normal game.

Opening frequency is a property of a *cohort*. We never pool months, sources
or games selected for a puzzle in order to pass the 300-game threshold.
"""

import json
import sqlite3
from collections import Counter, defaultdict, deque
from contextlib import contextmanager
from pathlib import Path

import chess

from .analysis import IncompleteSearch, evaluate, expected, full_board, stockfish
from .corpus import key
from .review import Reject, Research, defer, resolved, write_json

MIN_PARENT = 300
MIN_EXPECTED = 0.45
MAX_LOSS = 0.03
RESULTS = {"1-0": "w", "1/2-1/2": "d", "0-1": "b"}


@contextmanager
def connect(directory: Path, *, readonly=True, references=True, exclusions=False):
    path = (directory / "lab" / "corpus.sqlite").resolve()
    db = sqlite3.connect(path.as_uri() + ("?mode=ro" if readonly else "?mode=rw"), uri=True)
    try:
        db.execute("PRAGMA cache_size=-131072")
        if references:
            source = path.with_name("reference.sqlite")
            db.execute("ATTACH DATABASE ? AS reference", (source.as_uri() + "?mode=ro",))
            db.execute("PRAGMA reference.cache_size=-131072")
        if exclusions:
            from . import precedents

            for prefix, filename in [
                ("veto", "exclusions.sqlite"),
                ("archive", "similar.sqlite"),
                ("prefixes", "precedents.sqlite"),
            ]:
                source = path.with_name(filename)
                db.execute(f"ATTACH DATABASE ? AS {prefix}", (source.as_uri() + "?mode=ro",))
            coverage = db.execute(
                "SELECT games,skipped,maxply,digest FROM prefixes.coverage"
            ).fetchone()
            if coverage != (2_199_852, 0, precedents.MAX_PLY, precedents.ARCHIVE.sha256):
                raise ValueError("Missing or incomplete opening-prefix data")
        yield db
    finally:
        db.close()


def databases(db):
    return [
        name for _, name, _ in db.execute("PRAGMA database_list") if name in ("main", "reference")
    ]


def from_all(db, sql, params=()):
    """Run static position queries independently to preserve indexed query plans."""
    for schema in databases(db):
        yield from db.execute(sql.format(schema=schema), params)


def _cohorts(db):
    return [
        row[0]
        for row in from_all(
            db, "SELECT name FROM {schema}.files WHERE name != 'puzzle-games' ORDER BY name"
        )
    ]


def is_catalogued(db, board):
    position = key(board)
    return bool(
        db.execute("SELECT 1 FROM theory WHERE child=? LIMIT 1", (position,)).fetchone()
        or db.execute("SELECT 1 FROM theory WHERE position=? LIMIT 1", (position,)).fetchone()
    )


def auxiliary_match(db, board):
    # Positive evidence only. An omitted aggregate line is not proof of zero.
    attached = {n for _, n, _ in db.execute("PRAGMA database_list")}
    if "veto" not in attached:
        return False
    if (
        "prefixes" in attached
        and db.execute(
            "SELECT 1 FROM prefixes.observed WHERE epd=? LIMIT 1", (board.epd(),)
        ).fetchone()
    ):
        return True
    from .similarity import normalize

    k = key(board)
    return any(
        db.execute(sql, (pos,)).fetchone()
        for sql, pos in (
            ("SELECT 1 FROM veto.seen WHERE child=? LIMIT 1", k),
            ("SELECT 1 FROM veto.seen WHERE position=? LIMIT 1", k),
            ("SELECT 1 FROM archive.sample WHERE position=? LIMIT 1", key(normalize(board))),
        )
    )


def is_seen(db, board):
    position = key(board)
    return (
        bool(
            next(
                from_all(db, "SELECT 1 FROM {schema}.visit WHERE position=? LIMIT 1", (position,)),
                None,
            )
            or db.execute("SELECT 1 FROM puzzles WHERE position=? LIMIT 1", (position,)).fetchone()
        )
        or is_catalogued(db, board)
        or auxiliary_match(db, board)
    )


def name_at(db, board):
    """Use the last *reached* named position, even after a move-order change."""
    b = board.copy()
    while b.move_stack:
        row = db.execute(
            "SELECT eco,name FROM names WHERE position=? ORDER BY eco,name LIMIT 1", (key(b),)
        ).fetchone()
        if row:
            return row[0], row[1], b.ply()
        b.pop()
    return "", "", 0


def known_moves(db, board):
    position = key(board)
    observed = {
        u
        for (u,) in from_all(
            db,
            "SELECT DISTINCT uci FROM {schema}.visit WHERE position=? AND uci IS NOT NULL",
            (position,),
        )
    }
    observed.update(
        u for (u,) in db.execute("SELECT uci FROM theory WHERE position=?", (position,))
    )
    if any(n == "veto" for _, n, _ in db.execute("PRAGMA database_list")):
        observed.update(
            u for (u,) in db.execute("SELECT uci FROM veto.seen WHERE position=?", (position,))
        )
    return observed


def unseen_moves(db, board):
    """Direct precedents and transpositions both disqualify a candidate."""
    used = known_moves(db, board)
    moves = []
    for move in board.legal_moves:
        if move.uci() in used:
            continue
        after = board.copy(stack=False)
        after.push(move)
        if not is_seen(db, after):
            moves.append(move)
    return sorted(moves, key=lambda m: m.uci())


def _speed(clock):
    if clock in ("otb", "classical", "rapid"):
        return clock
    if not clock or "+" not in clock:
        return "unknown"
    base, extra = clock.split("+", 1)
    if not base.isdigit() or not extra.isdigit():
        return "unknown"
    seconds = int(base) + 40 * int(extra)
    for limit, name in ((29, "ultrabullet"), (179, "bullet"), (479, "blitz"), (1499, "rapid")):
        if seconds <= limit:
            return name
    return "classical"


def statistics(db, board, candidate=None):
    """First visit per game with a move. Omit terminal visits from the denominator."""
    rows = from_all(
        db,
        """
        SELECT source,uci,outcome,date,clock,white_elo,black_elo
        FROM {schema}.visit AS visit JOIN {schema}.games AS games ON games.id = visit.game
        WHERE position=? AND uci IS NOT NULL AND outcome IS NOT NULL
        ORDER BY source,visit.game
    """,
        (key(board),),
    )
    records = {s: defaultdict(Counter) for s in _cohorts(db)}
    groups = {s: defaultdict(Counter) for s in records}
    dates = {}
    for source, move, result, date, clock, w, b in rows:
        if source not in records:
            raise ValueError(f"Unregistered source: {source}")
        if date:
            dates[source] = max(dates.get(source, ""), date)
        records[source][move][RESULTS[result]] += 1
        elo = (w + b) // 2 if w and b else None
        band = (
            "unknown"
            if elo is None
            else ("<1600" if elo < 1600 else ("1600-1999" if elo < 2000 else "2000+"))
        )
        cohort = (date or "unknown")[:4] + "/" + _speed(clock) + "/" + band
        groups[source][cohort][move] += 1
    stats = []
    for source, moves in records.items():
        lines = [
            dict(move=uci, w=row["w"], d=row["d"], b=row["b"])
            for uci, row in sorted(moves.items(), key=lambda p: (-p[1].total(), p[0]))
        ]
        total = sum(c.total() for c in moves.values())
        count = moves.get(candidate, Counter()).total() if candidate else None
        stats.append(
            {
                "source": source,
                "lines": lines,
                "count": total,
                "n": count,
                "groups": groups[source],
                "last": dates.get(source),
                "upper95": 1 - 0.05 ** (1 / total) if total and count == 0 else None,
            }
        )
    return stats


def catalogued_paths(db):
    """Collect named and intermediate positions. Keep one short legal history."""
    lines = {}
    for (pgn,) in db.execute("SELECT moves FROM names ORDER BY moves"):
        board = chess.Board()
        history = []
        for token in pgn.split():
            if token.endswith("."):
                continue
            history.append(board.push_san(token).uci())
            pos = key(board)
            if pos not in lines or len(history) < len(lines[pos]):
                lines[pos] = history.copy()
    return lines


def _prefixes(db, frequency):
    # Add popular eight-ply move orders missing from the theory dictionary.
    # Lower cutoff here only affects *discovery*. Recount by position at review.
    counts = Counter()
    for (moves,) in from_all(db, "SELECT moves FROM {schema}.games WHERE outcome IS NOT NULL"):
        prefix = moves.split(" ", 8)
        if len(prefix) == 9:
            counts[tuple(prefix[:8])] += 1
    for path, n in counts.most_common():
        if n < frequency:
            break
        yield list(path)


def roots(db, *, minimum=MIN_PARENT, max_ply=30):
    """Traverse theory and popular game continuations, merging transpositions."""
    cutoff = max(minimum // 6, 1)
    paths = catalogued_paths(db)
    queue = deque(p for p in paths.values() if 8 <= len(p) <= max_ply)
    queue.extend(_prefixes(db, cutoff))
    seen = set()
    while queue:
        history = queue.popleft()
        b = full_board(history)
        pos = key(b)
        if pos in seen or b.is_game_over() or b.can_claim_draw():
            continue
        seen.add(pos)
        moves = Counter()
        for step, n in from_all(
            db,
            "SELECT uci,COUNT(*) FROM {schema}.visit WHERE position=? AND uci IS NOT NULL "
            "GROUP BY uci ORDER BY COUNT(*) DESC,uci",
            (pos,),
        ):
            moves[step] += n
        rows = moves.most_common()
        if len(history) < max_ply:
            for uci, count in rows:
                if count < cutoff:
                    break
                queue.append([*history, uci])
        if sum(n for _, n in rows) < minimum:
            continue
        totals = dict(
            from_all(
                db,
                "SELECT source,COUNT(*) FROM {schema}.visit AS visit JOIN {schema}.games AS games ON games.id=visit.game "
                "WHERE position=? AND uci IS NOT NULL AND outcome IS NOT NULL GROUP BY source",
                (pos,),
            )
        )
        if not totals or max(totals.values()) < minimum:
            continue
        eco, name, ply = name_at(db, b)
        if eco:
            choices = [m.uci() for m in unseen_moves(db, b)]
            direct = known_moves(db, b)
            legal = b.legal_moves.count()
            yield {
                "history": history,
                "eco": eco,
                "name": name,
                "ply": ply,
                "totals": totals,
                "known": len(rows),
                "legal": legal,
                "observed": len(direct),
                "transpositions": legal - len(direct) - len(choices),
                "candidates": choices,
            }


def inventory(directory, *, minimum=MIN_PARENT):
    lab = directory / "lab"
    target = lab / "opening-roots.jsonl"
    tmp = target.with_suffix(".part")
    with connect(directory, exclusions=True) as db, tmp.open("w") as out:
        count = 0
        for row in roots(db, minimum=minimum):
            print(json.dumps(row, separators=(",", ":")), file=out)
            count += 1
            if count % 100 == 0:
                print(count, "opening positions", flush=True)
        print(count, "total opening positions", flush=True)
    tmp.replace(target)
    return count


def _shortlist(engine, row, *, depth=12, n=1):
    b = full_board(row["history"])
    roots = [b.parse_uci(u) for u in row["candidates"]]
    tested = evaluate(engine, b, depth=depth, roots=roots, multipv=n)
    if expected(tested[0]) < 0.40:
        return []
    best = evaluate(engine, b, depth=depth)[0]
    return [
        dict(
            history=row["history"],
            eco=row["eco"],
            name=row["name"],
            totals=row["totals"],
            move=s["pv"][0],
            initial=s,
            reference=best,
        )
        for s in tested
        if expected(s) >= 0.40 and expected(best) - expected(s) <= 0.11
    ]


def shortlist(directory: Path, *, shard=0, shards=1, n=1, depth=12):
    """Search all unseen root moves as a group. Screening cannot publish."""
    if not 0 <= shard < shards or n < 1:
        raise ValueError("Invalid partition")
    lab = directory / "lab"
    output = lab / f"theory-{shard}-of-{shards}-pv{n}-d{depth}.jsonl"
    done = set()
    if output.exists():
        with output.open() as old:
            done = {tuple(json.loads(line)["history"]) for line in old}
    count = qualified = 0
    with (
        (lab / "opening-roots.jsonl").open() as entries,
        stockfish(directory) as engine,
        output.open("a") as out,
    ):
        for i, row in enumerate(map(json.loads, entries)):
            if i % shards != shard or not row["candidates"] or tuple(row["history"]) in done:
                continue
            picks = _shortlist(engine, row, depth=depth, n=n)
            print(
                json.dumps({"history": row["history"], "picks": picks}, separators=(",", ":")),
                file=out,
                flush=True,
            )
            count += 1
            qualified += len(picks)
            if count % 50 == 0:
                print(count, "screened", qualified, "retained", flush=True)
    return count, qualified


def _loss(reference, tested):
    return max(0, expected(reference) - expected(tested))


def refine(directory: Path, *, depth=16, limit=100, entries=None):
    from .selection import order_openings, screened

    lab = directory / "lab"
    output = lab / f"refined-{depth}.jsonl"
    done = set()
    if output.exists():
        with output.open() as old:
            done = {(tuple(r["history"]), r["move"]) for r in map(json.loads, old)}
    count = 0
    if entries is None:
        entries = screened(lab)
    with stockfish(directory) as engine, output.open("a") as out:
        research = Research(engine, lab)
        for entry in order_openings(entries):
            identity = (tuple(entry["history"]), entry["move"])
            if identity in done:
                continue
            b = full_board(entry["history"])
            tested = research.best(b, depth, [b.parse_uci(entry["move"])])
            best = research.best(b, depth)
            item = {**entry, "tested": tested, "best": best, "loss": _loss(best, tested)}
            print(json.dumps(item, separators=(",", ":")), file=out, flush=True)
            done.add(identity)
            count += 1
            print(
                item["eco"],
                item["move"],
                tested["cp"],
                best["cp"],
                round(item["loss"], 3),
                flush=True,
            )
            if limit and count >= limit:
                break
    return count


def _responses(research, after):
    """Try best play, two leading replies and the strongest immediate tactic."""
    reply = research.best(after, 23, nodes=1_000_000)
    root = reply["pv"][0]
    candidates = research.run(after, 15, n=4)[15]
    picks = list(dict.fromkeys([root, *(s["pv"][0] for s in candidates)]))[:3]
    if len(picks) < 3:
        raise Reject("Fewer than three representative replies")
    probes = [
        m for m in after.legal_moves if after.gives_check(m) or after.is_capture(m) or m.promotion
    ]
    tactic = None
    if probes:
        tactic = research.best(after, 18, probes)["pv"][0]
        if tactic not in picks:
            picks.append(tactic)
    checked = []
    for move in picks:
        forced = research.best(after, 21, [after.parse_uci(move)], nodes=1_000_000)
        if expected(forced) > 1 - MIN_EXPECTED:
            raise Reject(f"Reply {move} is too strong")
        checked.append({"move": move, "score": forced})
    if expected(reply) > 1 - MIN_EXPECTED:
        raise Reject("Defense overturns evaluation")
    return {"free": reply, "lines": checked, "tactical": tactic}


def verify_candidate(db, research, history, uci):
    board = full_board(history)
    if not 8 <= board.ply() <= 30 or board.can_claim_draw():
        raise Reject("Invalid parent")
    move = board.parse_uci(uci)
    if move not in unseen_moves(db, board):
        raise Reject("Observed move or known destination")
    stats = statistics(db, board, uci)
    if not stats or max(s["count"] for s in stats) < MIN_PARENT or any(s["n"] for s in stats):
        raise Reject("Insufficient cohort coverage or known move")
    checked = _test_move(research, board, move)
    after = board.copy()
    after.push(move)
    merges = None
    for i, step in enumerate(checked["replies"]["free"]["pv"][:6], 1):
        after.push_uci(step)
        if is_catalogued(db, after):
            merges = i
            break
    eco, name, ply = name_at(db, board)
    return {
        "history": history,
        "eco": eco,
        "name": name,
        "namedPly": ply,
        "move": uci,
        "stats": stats,
        "merges": merges,
        **checked,
    }


def _test_move(research, board, move):
    """Test playing strength. Position counts and precedents are separate gates."""
    trial = research.best(board, 19, [move], nodes=1_000_000)
    if expected(trial) < MIN_EXPECTED:
        raise Reject("Low candidate score at first checkpoint")
    first = research.best(board, 19, nodes=1_000_000)
    if _loss(first, trial) > MAX_LOSS + 1e-9:
        raise Reject("Too much expected loss at first checkpoint")
    free = research.checkpoints(board, None, 24)
    tested = research.checkpoints(board, [move], 24)
    controls = {}
    for sample in free:
        leader = sample["pv"][0]
        if leader not in controls:
            controls[leader] = research.checkpoints(board, [board.parse_uci(leader)], 24)
    losses = []
    for i, sample in enumerate(tested):
        loss = max(_loss(other[i], sample) for other in [free, *controls.values()])
        if expected(sample) < MIN_EXPECTED or loss > MAX_LOSS + 1e-9:
            raise Reject("Candidate or forced control below publication threshold")
        losses.append(loss)
    after = board.copy()
    after.push(move)
    responses = _responses(research, after)
    return {
        "free": free,
        "controls": controls,
        "tested": tested,
        "loss": losses,
        "replies": responses,
    }


def opening_code(history, move):
    import hashlib

    return hashlib.sha256(" ".join(history).encode()).hexdigest()[:10] + "-" + move


def publish_candidates(directory: Path, entries, *, limit=10, distinct=True):
    lab = directory / "lab"
    approved = []
    families = set()
    with connect(directory, exclusions=True) as db, stockfish(directory) as engine:
        research = Research(engine, lab)
        for row in entries:
            history = row["history"]
            move = row["move"]
            family = row.get("name", "").split(":")[0]
            label = opening_code(history, move)
            if distinct and family and family in families:
                continue
            output = lab / "openings" / (label + ".json")
            reject = lab / "declined" / (label + ".json")
            # A new import can expose a precedent OR raise the population
            # past MIN_PARENT. Repeat the database gates in both directions.
            # The expensive engine runs still use the immutable search cache.
            print("Checking", row.get("eco", ""), label, flush=True)
            try:
                from . import preparation

                result = verify_candidate(db, research, history, move)
                result["repeat"] = preparation.deepen(research, result)
                preparation.validate(result)
                result["comparison"] = preparation.comparison(research, result)
                preparation.validate_comparison(result)
                result["returns"] = reentries(db, result)
            except IncompleteSearch as exc:
                defer(lab, "opening", label, exc)
                reject.unlink(missing_ok=True)
                output.unlink(missing_ok=True)
                continue
            except Reject as exc:
                resolved(lab, "opening", label)
                write_json(reject, {"history": history, "move": move, "reason": str(exc)})
                output.unlink(missing_ok=True)
                print("Declined", label, exc, flush=True)
                continue
            resolved(lab, "opening", label)
            write_json(output, result)
            reject.unlink(missing_ok=True)
            print("Approved", label, result["loss"], flush=True)
            approved.append(label)
            families.add(family)
            if len(approved) >= limit:
                break
    return approved


def practice_lines(record):
    """The displayed practice lines, with the proposed move already played."""
    replies = record["replies"]
    return {
        entry["move"]: (entry["score"] if i else replies["free"])["pv"][:6]
        for i, entry in enumerate(replies["lines"])
    }


def game_route(db, board):
    """Return a real move order reaching this position without player identifiers.

    Keep only the necessary prefix. Exclude puzzle-selected games, which are
    veto evidence but never supply a frequency denominator.
    """
    row = next(
        from_all(
            db,
            """
        SELECT source, date, ply, moves FROM {schema}.visit AS visit
        JOIN {schema}.games AS games ON games.id=visit.game
        WHERE position=? AND outcome IS NOT NULL AND source!='puzzle-games'
        ORDER BY ply,game LIMIT 1""",
            (key(board),),
        ),
        None,
    )
    if row is None:
        return None
    pool, date, ply, moves = row
    path = moves.split()[:ply]
    if full_board(path).epd() != board.epd():
        raise ValueError("Invalid historical position")
    return {"source": pool, "date": date, "history": path}


def reentries(db, record):
    """Trace each practice line back into indexed positions for six plies.

    Counts remain separate by source. A historical visit is enough to mark a
    transposition even when the game ended at this position.
    """
    start = full_board(record["history"])
    start.push_uci(record["move"])
    result = {}
    for reply, moves in practice_lines(record).items():
        board = start.copy()
        path = []
        for u in moves:
            board.push_uci(u)
            history = dict(
                from_all(
                    db,
                    """SELECT source, COUNT(*) FROM {schema}.visit AS visit
                    JOIN {schema}.games AS games ON games.id=visit.game
                    WHERE position=? GROUP BY source ORDER BY source""",
                    (key(board),),
                )
            )
            path.append(
                {
                    "epd": board.epd(),
                    "theory": is_catalogued(db, board),
                    "games": history,
                    "route": game_route(db, board) if set(history) - {"puzzle-games"} else None,
                    "extra": auxiliary_match(db, board),
                }
            )
        result[reply] = path
    return result
