"""Korean templates grounded in chess rules and recorded variations.

This module has no model client. Claims about attacks or captures are computed
on replayed boards. Sample lines are marked as examples, never forced outcomes.
"""

import chess

PIECES = {1: "폰", 2: "나이트", 3: "비숍", 4: "룩", 5: "퀸", 6: "킹"}
VALUE = {None: 0, 1: 1, 2: 3, 3: 3, 4: 5, 5: 9, 6: 100}
FAMILIES = {
    "Four Knights": "포 나이츠",
    "Bogo-Indian": "보고 인디언",
    "Anti-Nimzo-Indian": "안티 님조 인디언",
    "Neo-Grünfeld": "네오 그륀펠트",
    "Petrov": "페트로프",
    "Caro-Kann": "카로칸",
    "Sicilian": "시실리안",
    "Queen's Gambit": "퀸스 갬빗",
    "King's Gambit": "킹스 갬빗",
    "King's Indian Attack": "킹스 인디언 어택",
    "King's Indian": "킹스 인디언",
    "Queen's Indian": "퀸스 인디언",
    "Nimzo-Indian": "님조 인디언",
    "Ruy Lopez": "루이 로페즈",
    "Italian": "이탈리안",
    "French": "프렌치",
    "Scandinavian": "스칸디나비안",
    "English Defense": "잉글리시 디펜스",
    "English Opening": "잉글리시",
    "Semi-Slav": "세미 슬라브",
    "Slav": "슬라브",
    "London System": "런던 시스템",
    "Zukertort": "주커토트",
    "Indian Defense": "인디언 디펜스",
    "Bishop's Opening": "비숍 오프닝",
    "Horwitz": "호르비츠",
    "Pirc": "피르츠",
    "Grünfeld": "그륀펠트",
    "Vienna": "비엔나",
    "Scotch": "스카치",
    "Philidor": "필리도르",
    "Catalan": "카탈란",
    "Alekhine": "알레킨",
    "Three Knights": "스리 나이츠",
    "Benoni": "베노니",
    "Réti": "레티",
    "Dutch": "더치",
    "Benko": "벤코",
    "Modern Defense": "모던 디펜스",
    "Danish Gambit": "데니시 갬빗",
    "King's Pawn": "킹스 폰",
    "Queen's Pawn": "퀸스 폰",
}


def side(color):
    return "백" if color == chess.WHITE else "흑"


def family(name, eco):
    return next((ko for en, ko in FAMILIES.items() if en in name), eco or "중반")


def opening_name(name, eco):
    for key, tag in (
        ("Sicilian Defense: Najdorf", "시실리안 나이도프"),
        ("Ruy Lopez: Berlin", "루이 로페즈 베를린"),
        ("Sicilian Defense: Accelerated Dragon", "시실리안 액셀러레이티드 드래곤"),
        ("Italian Game: Classical", "이탈리안 클래시컬"),
        ("Four Knights Game: Scotch", "포 나이츠 스카치"),
        ("Queen's Gambit Declined", "퀸스 갬빗 디클라인드"),
        ("Queen's Gambit Accepted", "퀸스 갬빗 액셉티드"),
    ):
        if name.startswith(key):
            return tag
    return family(name, eco)


def san(b, uci, *, numbered=False):
    text = b.san(b.parse_uci(uci))
    if not numbered:
        return text
    dots = "." if b.turn else "..."
    return f"{b.fullmove_number}{dots} {text}"


def variation(b, moves):
    return b.variation_san([chess.Move.from_uci(m) for m in moves])


def _targets(board, dest):
    enemy = board.occupied_co[board.turn]
    return sorted(
        (
            s
            for s in chess.scan_forward(board.attacks_mask(dest) & enemy)
            if board.piece_type_at(s) != chess.KING
        ),
        key=lambda sq: (-VALUE[board.piece_type_at(sq)], sq),
    )


def _caught(b, move):
    return chess.PAWN if b.is_en_passant(move) else b.piece_type_at(move.to_square)


def _cost(b, move, reply):
    if not reply:
        return 0
    c = b.copy(stack=False)
    c.push(move)
    response = c.parse_uci(reply)
    if c.is_capture(response) and (
        response.to_square == move.to_square or c.is_en_passant(response)
    ):
        return VALUE[b.piece_type_at(move.from_square)] - VALUE[_caught(b, move)]
    return 0


def _first(b, move):
    after = b.copy(stack=False)
    after.push(move)
    to = chess.square_name(move.to_square)
    src = chess.square_name(move.from_square)
    piece = b.piece_type_at(move.from_square)
    who = PIECES[piece]
    actor = to + "의 " + who
    target = _caught(b, move)
    check = after.is_check()
    attacks = _targets(after, move.to_square)
    rich = [t for t in attacks if VALUE[after.piece_type_at(t)] >= 3]
    if after.is_checkmate():
        return f"{actor}이 체크메이트를 완성합니다."
    if b.is_castling(move):
        return f"캐슬링으로 킹을 {to}에 옮기고 룩을 중앙 쪽에 배치합니다."
    if move.promotion:
        return f"{to}에서 {PIECES[move.promotion]} 승격을 선택합니다."
    if b.is_en_passant(move):
        return f"앙파상으로 {src}의 폰이 {to}까지 전진합니다."
    if len(after.checkers()) > 1:
        return "더블 체크라서 상대는 킹을 움직여야 합니다."
    if check and move.to_square not in after.checkers():
        sq = next(iter(after.checkers()))
        return f"{src} 칸을 비워 {chess.square_name(sq)}의 {PIECES[after.piece_type_at(sq)]}이 체크를 겁니다."
    if check:
        if target:
            return f"{to}에서 {PIECES[target]}을 잡으며 체크를 겁니다."
        if rich:
            sq = rich[0]
            return f"체크와 동시에 {chess.square_name(sq)}의 {PIECES[after.piece_type_at(sq)]}을 공격합니다."
        if after.legal_moves.count() == 1:
            return "체크를 걸어 상대의 응수를 한 수로 제한합니다."
        return f"{who}을 {to}까지 옮겨 체크를 겁니다."
    if b.is_check():
        if piece == chess.KING:
            return f"킹이 {to}로 피하면서 체크를 벗어납니다."
        if move.to_square in b.checkers():
            return f"체크를 건 {to}의 {PIECES[target]}을 제거합니다."
        return f"{to}에서 체크를 차단합니다."
    if len(rich) >= 2:
        a, c = (chess.square_name(s) for s in rich[:2])
        return f"{actor}이 {a}와 {c}의 기물을 동시에 공격합니다."
    if rich:
        sq = rich[0]
        return (
            f"{actor}이 {chess.square_name(sq)}의 {PIECES[after.piece_type_at(sq)]}을 공격합니다."
        )
    if target:
        return f"{src}의 {who}으로 {to}의 {PIECES[target]}을 잡습니다."
    if piece == chess.PAWN:
        spots = [
            chess.square_name(s) for s in chess.scan_forward(after.attacks_mask(move.to_square))
        ]
        return f"{actor}이 {'·'.join(spots)} 칸을 통제합니다."
    if piece == chess.KING:
        return f"킹을 {src}에서 {to}로 옮깁니다."
    centre = [
        s
        for s in chess.scan_forward(after.attacks_mask(move.to_square))
        if s in [chess.D4, chess.D5, chess.E4, chess.E5]
    ]
    if centre:
        squares = "·".join(map(chess.square_name, centre))
        return f"{actor}이 중앙 {squares} 칸을 지킵니다."
    if attacks:
        return f"{actor}이 {chess.square_name(attacks[0])}의 폰을 공격합니다."
    return f"{src}의 {who}을 {to}에 배치합니다."


def describe(b, move):
    text = _first(b, move)
    # Every other Korean piece name here has a final consonant.
    return (
        text.replace("나이트이 ", "나이트가 ")
        .replace("나이트을 ", "나이트를 ")
        .replace("나이트으로 ", "나이트로 ")
    )


def tags(b, uci, reply):
    move = b.parse_uci(uci)
    after = b.copy(stack=False)
    after.push(move)
    side = b.piece_type_at(move.from_square)
    themes = []
    if _cost(b, move, reply) >= 2:
        themes.append(PIECES[side] + " 희생")
    if b.is_en_passant(move):
        themes.append("앙파상")
    if move.promotion:
        themes.append("승격" if move.promotion == chess.QUEEN else "언더프로모션")
    if len(after.checkers()) > 1:
        themes.append("더블 체크")
    elif after.is_check() and move.to_square not in after.checkers():
        themes.append("발견 체크")
    if not after.is_check() and not b.is_capture(move) and not move.promotion and not b.is_check():
        themes.append("조용한 수")
    if side == chess.KING:
        themes.append("킹 이동")
    if b.is_check():
        themes.append("체크 회피")
    if after.is_checkmate():
        themes.append("체크메이트")
    if side == chess.PAWN and not b.is_capture(move):
        themes.append("폰 전진")
    if after.is_check() and after.legal_moves.count() == 1:
        themes.append("강제 응수")
    return themes


def hint(board, step, motif=None):
    clues = {
        "길 열기": "우리 기물이 다른 기물의 공격선을 가로막고 있는지 살펴보세요.",
        "수비 기물 유인": "노리는 목표를 지키는 상대 기물을 다른 곳으로 유인할 수 있을까요?",
        "메이트 유인": "상대가 내 기물을 잡으면서 오히려 킹의 길이 막히는지 확인하세요.",
        "유인과 중간수": "상대가 내 희생을 받아들이면 그 기물의 새 위치가 약점이 될 수 있습니다.",
        "킹 유인": "기물을 내준 뒤 상대 킹을 어느 칸으로 끌어낼 수 있는지 계산해 보세요.",
    }
    if motif in clues:
        return clues[motif]
    move = board.parse_uci(step["answer"])
    if board.is_check():
        if board.piece_type_at(move.from_square) == chess.KING:
            return "체크한 기물을 잡는 수와 킹의 피신처를 비교하세요."
        return "체크를 막거나 공격 기물을 잡는 방법을 살펴보세요."
    if move.promotion:
        return "승격할 기물에 따라 상대가 둘 수 있는 수가 달라집니다."
    if board.gives_check(move):
        return "체크를 걸었을 때 상대 킹이 갈 수 있는 칸을 세어 보세요."
    if board.is_capture(move):
        return "교환이 끝난 직후 누구의 차례가 되는지 확인하세요."
    return "지금 체크를 걸지 않고도 다음 수에 위협을 만들 수 있습니다."


def reason(board, steps, index):
    step = steps[index]
    answer = step["answer"]
    d = step.get("defense")
    first = describe(board, board.parse_uci(answer))
    motif = link(board, steps, index)
    if motif:
        return motif[1].replace("나이트을", "나이트를")
    if not d:
        return first
    after = board.copy()
    after.push_uci(answer)
    reply = d["move"]
    counter = san(after, reply)
    after.push_uci(reply)
    if index + 1 < len(steps):
        next_move = steps[index + 1]["answer"]
    else:
        pv = d["examined"][reply]["pv"]
        next_move = pv[1] if len(pv) > 1 else None
    if not next_move:
        return first
    follow = san(after, next_move)
    if _cost(board, board.parse_uci(answer), reply) >= 2:
        return f"{first} 상대가 {counter}로 받아도 {follow} 수가 남습니다."
    return f"{first} {counter} 뒤에는 {follow} 수가 이어집니다."


def opening_effect(board, move):
    """Only describe squares controlled on the replayed board."""
    after = board.copy(stack=False)
    after.push(move)
    label = describe(board, move)
    if (
        board.is_capture(move)
        or after.is_check()
        or board.is_castling(move)
        or board.piece_type_at(move.from_square)
        not in (chess.BISHOP, chess.KNIGHT, chess.QUEEN, chess.ROOK)
        or board.is_check()
        or after.is_pinned(board.turn, move.to_square)
    ):
        return label
    old = board.attacks_mask(move.from_square)
    gained = after.attacks_mask(move.to_square) & ~old
    # Prefer new, visible relationships over restating SAN. A bishop that
    # moves along its existing diagonal may now be protecting a knight behind it.
    if _targets(after, move.to_square):
        return label
    to = chess.square_name(move.to_square)
    who = PIECES[board.piece_type_at(move.from_square)]
    subject = who + ("가" if who == "나이트" else "이")
    own = gained & after.occupied_co[board.turn] & ~after.kings
    center = chess.BB_CENTER
    useful = [
        s
        for s in chess.scan_forward(own)
        if after.is_attacked_by(after.turn, s) or chess.square_rank(s) not in (0, 1, 6, 7)
    ]
    if useful:
        dest = max(
            useful,
            key=lambda s: (
                after.is_attacked_by(after.turn, s),
                bool(center & chess.BB_SQUARES[s]),
                VALUE[after.piece_type_at(s)],
                -s,
            ),
        )
        name = PIECES[after.piece_type_at(dest)]
        obj = name + ("를" if name == "나이트" else "을")
        return f"{to}의 {subject} {chess.square_name(dest)}의 {obj} 새로 지킵니다."
    points = [
        s
        for s in (
            chess.D4,
            chess.E4,
            chess.D5,
            chess.E5,
            chess.C4,
            chess.C5,
            chess.F4,
            chess.F5,
            chess.B4,
            chess.B5,
            chess.G4,
            chess.G5,
        )
        if gained & chess.BB_SQUARES[s]
    ]
    if not points:
        return label
    targets = "·".join(chess.square_name(s) for s in points[:3])
    return f"{to}로 옮긴 {subject} 새로 {targets} 칸을 통제합니다."


def opening_summary(board, move, stats):
    cohort = max(stats, key=lambda s: s["count"])
    most = cohort["lines"][0]
    ratio = sum(most[v] for v in "wdb") / cohort["count"]
    effect = opening_effect(board, board.parse_uci(move))
    return effect + f" 최대 표본의 최다 선택은 {san(board, most['move'])}({ratio:.1%})입니다."


def reply_note(after, line):
    b = after.copy()
    enemy = san(b, line[0])
    b.push_uci(line[0])
    if len(line) < 2:
        return f"상대가 {enemy} 수를 선택합니다."
    return f"{enemy} 뒤에는 {san(b, line[1])} 수를 검토하세요. " + describe(b, b.parse_uci(line[1]))


def plan(board, move, replies, popular=None):
    """Report plans that recur in tactically independent reply searches."""
    from collections import Counter

    b = board.copy()
    b.push_uci(move)
    first = b.parse_uci(replies[0]["line"][0])
    if b.is_capture(first) and b.piece_type_at(first.from_square) == chess.PAWN:
        after = b.copy()
        after.push(first)
        file = chess.BB_FILES[chess.square_file(first.to_square)]
        same_file = after.pawns & after.occupied_co[b.turn] & file
        if same_file.bit_count() > 1:
            squares = "·".join(chess.square_name(s) for s in chess.scan_forward(same_file))
            return (
                f"주 방어 {san(b, first.uci(), numbered=True)} 뒤에는 {side(b.turn)}의 폰이 {squares}에 겹칩니다. "
                f"이어지는 {variation(after, replies[0]['line'][1:4])} 수순을 살펴보세요."
            )
    frequency = Counter()
    examples = {}
    for i, entry in enumerate(replies):
        position = b.copy()
        seen = set()
        for j, uci in enumerate(entry["line"][:8]):
            m = position.parse_uci(uci)
            if j % 2 and not position.is_capture(m) and not m.promotion:
                k = (m.from_square, m.to_square, position.piece_type_at(m.from_square))
                if k not in seen:
                    frequency[k] += 1
                    seen.add(k)
                    examples.setdefault(k, (position.san(m).rstrip("+#"), j, i))
            position.push(m)
    candidates = sorted(
        (k for k, n in frequency.items() if n >= 2),
        key=lambda k: (-frequency[k], examples[k][1:], k),
    )
    if candidates:
        common = candidates[0]
        label = examples[common][0]
        also = next(
            (
                k
                for k in candidates[1:]
                if frequency[k] == frequency[common] and examples[k][0] != label
            ),
            None,
        )
        n = len(replies)
        count = frequency[common]
        mover = side(board.turn)
        amount = f"{n}가지 모두" if count == n else f"{n}가지 중 {count}가지"
        if popular and chess.Move(*common[:2]).uci() == popular:
            return (
                f"검토한 응수 {amount}에서 {mover}이 네 차례 안에 주류 수 {label}도 둡니다. "
                "이 수를 두는 시점을 비교해 보세요."
            )
        if also:
            # Equal counts alone do not show co-occurrence. State each
            # frequency separately instead of implying a forced sequence.
            other = examples[also][0]
            if count == n:
                return f"응수 {n}가지 모두에서 {mover}이 네 차례 안에 {label} 수와 {other} 수를 둡니다."
            return (
                f"{mover}의 다음 네 차례에 주목하세요. {label} 수와 {other} 수가 "
                f"검토한 {n}가지 변화 중 각각 {count}가지에 나옵니다."
            )
        return f"검토한 응수 {amount}에서 {mover}이 네 차례 안에 {label} 수를 둡니다."
    path = replies[0]["line"][:4]
    return f"주 방어에서 먼저 연습할 수순은 {variation(b, path)}입니다."


def conversion(board, line):
    """Explain where a short, legal demonstration actually recovers material."""
    b = board.copy()
    mover = b.turn
    sacrifices = []
    message = None
    for i, uci in enumerate(line):
        move = b.parse_uci(uci)
        label = san(b, uci, numbered=True)
        captured = _caught(b, move)
        if b.turn != mover and captured and VALUE[captured] >= 3:
            sacrifices.append(PIECES[captured])
        if b.turn == mover and sacrifices and captured and VALUE[captured] >= 5:
            noun = "·".join(sacrifices)
            message = (
                f"예시 수순에서 {side(mover)}은 {noun}을 내준 뒤 "
                f"{label} 수로 상대 {PIECES[captured]}을 잡습니다."
            ).replace("나이트을", "나이트를")
            if captured == chess.QUEEN:
                return message
        b.push(move)
        if b.is_checkmate():
            king = b.king(b.turn)
            for square in chess.scan_forward(chess.BB_KING_ATTACKS[king]):
                if b.color_at(square) == b.turn:
                    continue
                for protector in b.attackers(mover, square):
                    if protector == move.to_square:
                        continue
                    who = PIECES[b.piece_type_at(protector)]
                    phrase = (
                        f"마지막 {label} 뒤에는 {chess.square_name(protector)}의 {who}이 "
                        f"{chess.square_name(square)} 칸을 지켜 킹이 탈출할 수 없습니다."
                    )
                    return phrase.replace("나이트이", "나이트가")
    return message


def decision_path(steps, index):
    result = []
    for item in steps[index:]:
        result.append(item["answer"])
        defense = item.get("defense")
        if defense:
            result.append(defense["move"])
    return result


def link(board, steps, index):
    """Find an actual connection between the move, reply and later decision.

    Use only the played decision path. A geometric defender need not have a
    legal recapture if pinned, so the deflection test replays the counterfactual.
    """
    line = decision_path(steps, index)
    if len(line) < 3:
        return None
    b = board.copy(stack=False)
    moves = []
    positions = [b.copy(stack=False)]
    for u in line[:5]:
        m = b.parse_uci(u)
        moves.append(m)
        b.push(m)
        positions.append(b.copy(stack=False))
    m, reply, nxt = moves[:3]
    after, second = positions[1:3]
    source = chess.square_name(m.from_square)
    dest = chess.square_name(m.to_square)
    who = PIECES[board.piece_type_at(m.from_square)]
    response = after.san(reply)
    future = second.san(nxt)
    # A piece vacates the *only* blocked square in a later slider's ray.
    ray = chess.between(nxt.from_square, nxt.to_square)
    if (
        ray
        and (ray & board.occupied) == chess.BB_SQUARES[m.from_square]
        and board.piece_at(nxt.from_square) == second.piece_at(nxt.from_square)
        and second.piece_type_at(nxt.from_square) in (chess.QUEEN, chess.BISHOP, chess.ROOK)
        and not ray & second.occupied
    ):
        a, c = chess.square_name(nxt.from_square), chess.square_name(nxt.to_square)
        return (
            "길 열기",
            f"{source} 칸을 비워 {a}에서 {c}까지 길을 엽니다. "
            f"{response} 뒤에 {future} 수가 가능한 이유입니다.",
        )
    if (
        second.is_capture(nxt)
        and not second.is_en_passant(nxt)
        and VALUE[_caught(second, nxt)] >= 3
        and reply.to_square != nxt.to_square
        and after.piece_at(nxt.to_square) == second.piece_at(nxt.to_square)
        and reply.from_square in after.attackers(after.turn, nxt.to_square)
        and reply.to_square not in second.attackers(after.turn, nxt.to_square)
    ):
        # Would the piece still have been able to defend, if it had stayed?
        stayed = board.copy(stack=False)
        if nxt in stayed.legal_moves:
            stayed.push(nxt)
            recapture = chess.Move(reply.from_square, nxt.to_square)
            if recapture in stayed.legal_moves:
                a = chess.square_name(reply.from_square)
                t = chess.square_name(nxt.to_square)
                guard = PIECES[after.piece_type_at(reply.from_square)]
                subject = guard + ("가" if guard == "나이트" else "이")
                return (
                    "수비 기물 유인",
                    f"{response}로 {subject} {a} 칸을 떠나면 {t} 칸의 수비가 약해집니다. "
                    f"이제 {future} 수를 두어도 그 기물로 되잡을 수 없습니다.",
                )
    if after.is_capture(reply) and reply.to_square == m.to_square:
        for j in range(2, len(moves), 2):
            follow = moves[j]
            before = positions[j]
            if (
                follow.to_square == reply.to_square
                and before.is_capture(follow)
                and not any(
                    t.from_square == reply.to_square or t.to_square == reply.to_square
                    for t in moves[2:j]
                )
            ):
                victim = PIECES[after.piece_type_at(reply.from_square)]
                target = victim + ("를" if victim == "나이트" else "을")
                label = before.san(follow)
                if positions[j + 1].is_checkmate():
                    return (
                        "메이트 유인",
                        f"{response}로 상대 {target} {dest}에 끌어들인 뒤 "
                        f"{label}로 메이트를 만듭니다.",
                    )
                if j == 4 and VALUE[after.piece_type_at(reply.from_square)] >= 5:
                    return (
                        "유인과 중간수",
                        f"{response}로 상대 {target} {dest}에 끌어들입니다. "
                        f"그다음 {future} 수를 먼저 두고 {label}로 잡습니다.",
                    )
        if after.piece_type_at(reply.from_square) == chess.KING and second.gives_check(nxt):
            target = who + ("를" if who == "나이트" else "을")
            return (
                "킹 유인",
                f"상대 킹이 {response}로 {target} 잡으면 {dest}까지 나옵니다. "
                f"이때 {future} 수로 다시 체크를 겁니다.",
            )
    return None


def refutation(board, path, alternative):
    """Explain a tested move-order switch or a concrete defensive resource."""
    if len(alternative) < 2:
        return None
    alt = board.copy(stack=False)
    attempt = alt.parse_uci(alternative[0])
    name = alt.san(attempt)
    alt.push(attempt)
    reply = alt.parse_uci(alternative[1])
    move = alt.san(reply)
    if (
        len(path) >= 3
        and len(alternative) >= 4
        and path[2] == alternative[0]
        and path[0] == alternative[2]
        and alternative[3] != path[1]
    ):
        other = alt.copy()
        other.push(reply)
        switched = other.san(other.parse_uci(alternative[2]))
        other.push_uci(alternative[2])
        new = san(other, alternative[3])
        return f"순서를 바꿔 {name}부터 두면 {move} 뒤에 {switched} 수를 두어도 상대에게 {new} 수가 있습니다."
    action = describe(alt, reply)
    return f"{name} 수에 대한 대응은 {move}입니다. {action}"
