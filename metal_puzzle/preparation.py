"""Additional independent checks and concrete practice lines for opening cards."""

import chess

from .analysis import expected, full_board
from .proof import require, score_invariants
from .review import Reject

REPEAT_NODES = 10_000_000


def _natural(b, m):
    """Rank geometric cues, never claimed to be human action frequencies."""
    if b.is_castling(m):
        return "캐슬링"
    if b.gives_check(m):
        return "체크"
    if b.is_capture(m):
        return "기물 교환" if b.piece_type_at(m.to_square) != chess.PAWN else "폰 잡기"
    if m.to_square in (chess.D4, chess.D5, chess.E4, chess.E5):
        return "중앙 진출"
    if b.piece_type_at(m.from_square) in (chess.KNIGHT, chess.BISHOP) and chess.square_rank(
        m.from_square
    ) == (0 if b.turn else 7):
        return "기물 전개"
    return None


def _replies(research, b):
    screen = research.run(b, 8, n=b.legal_moves.count())[8]
    for s in screen:
        m = b.parse_uci(s["pv"][0])
        cue = _natural(b, m)
        if cue:
            yield m, cue, s


def _danger(research, b, main):
    """Find a plausible continuation that is actually refuted at depth 21+."""
    candidates = []
    for i, (move, cue, _) in enumerate(_replies(research, b)):
        if move.uci() == main or i >= 8:
            continue
        rough = research.best(b, 13, [move])
        if expected(rough) < 0.39:
            candidates.append((i - 2 * expected(rough), move, cue))
    for _, move, cue in sorted(candidates, key=lambda r: r[0])[:2]:
        tested = research.best(b, 21, [move], nodes=1_000_000)
        if expected(tested) > 0.35:
            continue
        after = b.copy()
        after.push(move)
        if after.is_game_over():
            continue
        punish = research.best(after, 21, nodes=1_000_000)
        if expected(punish) >= 0.65:
            return {"tested": tested, "punish": punish, "cue": cue}
    return None


def deepen(research, record):
    from .theory import MAX_LOSS, MIN_EXPECTED

    b = full_board(record["history"])
    m = b.parse_uci(record["move"])
    best = research.best(b, 26, nodes=REPEAT_NODES)
    fixed = research.best(b, 26, [m], nodes=REPEAT_NODES)
    control = research.best(b, 26, [b.parse_uci(best["pv"][0])], nodes=REPEAT_NODES)
    loss = max(0, max(expected(best), expected(control)) - expected(fixed))
    if loss > MAX_LOSS + 1e-9 or expected(fixed) < MIN_EXPECTED:
        raise Reject("Opening below threshold at 10M nodes")
    b.push(m)
    defense = research.best(b, 24, nodes=5_000_000)
    if expected(defense) > 1 - MIN_EXPECTED:
        raise Reject("Opening challenged by deeper defense")
    natural = []
    for move, cue, shallow in _replies(research, b):
        deep = research.best(b, 21, [move], nodes=1_000_000)
        if expected(deep) > 1 - MIN_EXPECTED:
            raise Reject("Opening challenged by a natural reply")
        natural.append({"score": deep, "cue": cue, "shallow": shallow})
        if len(natural) == 2:
            break
    line = record["replies"]["free"]["pv"]
    b.push_uci(line[0])
    danger = _danger(research, b, line[1]) if len(line) > 1 else None
    return {
        "best": best,
        "fixed": fixed,
        "control": control,
        "loss": loss,
        "defense": defense,
        "natural": natural,
        "danger": danger,
    }


def validate(record):
    from .theory import MAX_LOSS, MIN_EXPECTED

    b = full_board(record["history"])
    repeat = record["repeat"]
    for sample, root in (
        ("best", None),
        ("control", repeat["best"]["pv"][0]),
        ("fixed", record["move"]),
    ):
        score_invariants(b, repeat[sample], root=root, depth=26, nodes=REPEAT_NODES)
    loss = max(0, max(expected(repeat[k]) for k in ("best", "control")) - expected(repeat["fixed"]))
    require(
        loss <= MAX_LOSS + 1e-9
        and abs(repeat["loss"] - loss) < 1e-9
        and expected(repeat["fixed"]) >= MIN_EXPECTED,
        "Deep opening score changed",
    )
    b.push_uci(record["move"])
    score_invariants(b, repeat["defense"], depth=24, nodes=5_000_000)
    require(expected(repeat["defense"]) <= 1 - MIN_EXPECTED, "Deep defense refutes proposal")
    moves = set()
    for entry in repeat["natural"]:
        u = entry["score"]["pv"][0]
        score_invariants(b, entry["shallow"], root=u, depth=8)
        score_invariants(b, entry["score"], root=u, depth=21, nodes=1_000_000)
        require(
            entry["cue"] == _natural(b, b.parse_uci(u))
            and expected(entry["score"]) <= 1 - MIN_EXPECTED,
            "Invalid practice defense",
        )
        moves.add(u)
    require(
        len(moves)
        == len(repeat["natural"])
        == min(2, sum(bool(_natural(b, m)) for m in b.legal_moves)),
        "Missing practical replies",
    )
    error = repeat["danger"]
    if error:
        b.push_uci(record["replies"]["free"]["pv"][0])
        u = error["tested"]["pv"][0]
        require(error["cue"] == _natural(b, b.parse_uci(u)), "Invalid caution label")
        score_invariants(b, error["tested"], depth=21, nodes=1_000_000)
        b.push_uci(u)
        score_invariants(b, error["punish"], depth=21, nodes=1_000_000)
        require(
            expected(error["tested"]) <= 0.35 and expected(error["punish"]) >= 0.65,
            "Weak refutation of the practice mistake",
        )


COMPARISON_NODES = 20_000_000


def _mainstream(record):
    cohort = max(record["stats"], key=lambda s: s["count"])
    first = cohort["lines"][0]
    return cohort["source"], first["move"]


def comparison(research, record):
    """One further gate with the most played move and the engine's choice.

    Absolute engine values are retained separately from historical results.
    """
    from .theory import MAX_LOSS, MIN_EXPECTED

    board = full_board(record["history"])
    cohort, frequent = _mainstream(record)

    def fixed(uci):
        return research.best(board, 30, [board.parse_uci(uci)], nodes=COMPARISON_NODES)

    free = research.best(board, 30, nodes=COMPARISON_NODES)
    tested = fixed(record["move"])
    control = fixed(free["pv"][0])
    popular = fixed(frequent)
    loss = max(0, max(expected(sample) for sample in (free, control, popular)) - expected(tested))
    if loss > MAX_LOSS + 1e-9 or expected(tested) < MIN_EXPECTED:
        raise Reject("Opening unstable at 20M nodes")
    board.push_uci(record["move"])
    defense = research.best(board, 30, nodes=REPEAT_NODES)
    if expected(defense) > 1 - MIN_EXPECTED:
        raise Reject("Defense refutes the opening at 10M nodes")
    return {
        "source": cohort,
        "free": free,
        "control": control,
        "popular": popular,
        "fixed": tested,
        "defense": defense,
        "loss": loss,
    }


def validate_comparison(record):
    from .theory import MAX_LOSS, MIN_EXPECTED

    b = full_board(record["history"])
    group, move = _mainstream(record)
    pair = record["comparison"]
    require(group == pair["source"] and move != record["move"], "Inconsistent baseline move")
    for k, root in (
        ("free", None),
        ("popular", move),
        ("control", pair["free"]["pv"][0]),
        ("fixed", record["move"]),
    ):
        score_invariants(b, pair[k], root=root, depth=30, nodes=COMPARISON_NODES)
    value = expected(pair["fixed"])
    loss = max(0, max(expected(pair[k]) for k in ("free", "control", "popular")) - value)
    require(
        abs(loss - pair["loss"]) < 1e-9 and loss <= MAX_LOSS + 1e-9 and value >= MIN_EXPECTED,
        "Invalid final opening comparison",
    )
    b.push_uci(record["move"])
    score_invariants(b, pair["defense"], depth=30, nodes=REPEAT_NODES)
    require(expected(pair["defense"]) <= 1 - MIN_EXPECTED, "Unexpected deeper refutation")
