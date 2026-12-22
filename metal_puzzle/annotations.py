"""Export study lines with the original lead-in, decisions and alternatives."""

import io

import chess
import chess.pgn


def _variation(parent, moves, comment="", main=False):
    board = parent.board()
    node = parent
    for i, uci in enumerate(moves):
        move = board.parse_uci(uci)
        if move in node:
            node = node[move]
        else:
            node = node.add_variation(move)
        if main:
            node.parent.promote_to_main(node)
        board.push(move)
        if not i and comment:
            node.comment = (node.comment + " " + comment).strip()
    return node


def render(item, date):
    game = chess.pgn.Game()
    puzzle = item["kind"] == "puzzle"
    game.headers.update(
        {
            "Event": "Metal Puzzle · " + item["title"],
            "Site": "https://lichess.org/" + item["game"] if puzzle else "Metal Puzzle",
            "Date": date.replace("-", "."),
            "Round": str(item["number"]),
            "White": "White",
            "Black": "Black",
            "Result": "*",
            "ECO": item["eco"],
            "Opening": item["opening"],
            "MPId": item["id"],
            "StartPly": str(len(item["history"])),
            "Annotator": "Metal Puzzle / Stockfish 19",
        }
    )
    node = game
    fork = item.get("branch")
    for i, move in enumerate(item["history"]):
        previous = node
        node = _variation(node, [move], main=True)
        if fork and fork["ply"] == i:
            node.comment = "창작 분기 시작"
            branch = item.get("sensitivity", {}).get("fork")
            if not branch:
                _variation(previous, [fork["original"]], "원 대국의 수")
            else:
                before = [fork["original"], *item["history"][i + 1 :]]
                other = _variation(previous, before, "원 대국의 수")
                other.comment = "같은 시점의 실전 국면"
                node.comment += f". 깊이 {branch['changed']['depth']}까지 확인한 기대 득점 손실 {100 * branch['loss']:.2f}%p."
    if puzzle:
        start = node
        if item.get("lead", {}).get("instead"):
            _variation(node.parent, item["lead"]["instead"]["pv"], "문제 직전 수를 제외한 변화")
        node.comment = "문제 시작 · " + ("백" if item["side"] == "w" else "흑") + " 차례"
        if item.get("conversion"):
            node.comment += ". " + item["conversion"]
        for i, step in enumerate(item["decisions"]):
            parent = node
            node = _variation(parent, [step["move"]], step["reason"], main=True)
            node.nags.add(chess.pgn.NAG_GOOD_MOVE)
            lure = step["alternatives"][step["bait"]]
            _variation(
                parent, lure["pv"][:7], step.get("refutation") or "승기를 놓치는 대안과 대응 예시"
            )
            for alt, score in step["defenses"].items():
                if alt != step["reply"]:
                    _variation(node, score["pv"][:6], "다른 방어")
            if i + 1 < len(item["decisions"]):
                node = _variation(node, [step["reply"]], "풀이에서 선택한 방어", main=True)
        if item["finish"]:
            _variation(node, item["finish"], "이후의 예시 수순 · 채점 범위 밖", main=True)
        if item.get("split"):
            comparison = item["split"]
            at = _variation(start, comparison["path"])
            for depth, sample in zip((comparison["shallow"], 30), comparison["checks"]):
                # Keep the score local to the player about to move here.
                value = (
                    f"{sample['cp'] / 100:+.2f}"
                    if sample["cp"] is not None
                    else f"M{sample['mate']}"
                )
                _variation(
                    at,
                    sample["pv"],
                    f"깊이 {depth} 수순에서 갈라진 수. 이 수를 둔 쪽 기준 재검사 깊이 {sample['depth']}, {value}.",
                )
        if item.get("mate"):

            def add_strategy(position, children):
                for move, child in children.items():
                    entry = _variation(position, [move])
                    if child:
                        add_strategy(entry, child)

            add_strategy(start, item["mate"]["tree"])
    else:
        parent = node
        node = _variation(node, [item["move"]], item["summary"], main=True)
        for i, reply in enumerate(item["replies"]):
            _variation(node, reply["line"], reply["note"], main=i == 0)
        _variation(parent, item["main"]["pv"][:10], "자유 탐색 변형")
        if item.get("comparison"):
            pair = item["comparison"]
            _variation(
                parent, pair["popular"]["pv"], "가장 큰 표본의 최다 선택 · " + pair["source"]
            )
            _variation(parent, pair["fixed"]["pv"], "제안 수 고정 · 2,000만 노드 이상")
            _variation(node, pair["defense"]["pv"], "깊이 30 이상 방어 재검증")
        repeat = item.get("repeat")
        if repeat:
            _variation(node, repeat["defense"]["pv"][:8], "추가 방어 탐색")
            for sample in repeat["natural"]:
                _variation(node, sample["score"]["pv"][:8], sample["cue"] + " 응수 예시")
            if repeat["danger"]:
                mistake = repeat["danger"]
                after = _variation(node, [item["replies"][0]["uci"]])
                _variation(
                    after,
                    [mistake["move"], *mistake["score"]["pv"][:6]],
                    "주의할 수와 반박 ・ " + mistake["cue"],
                )
    text = game.accept(
        chess.pgn.StringExporter(headers=True, comments=True, variations=True, columns=96)
    )
    validate(text, item)
    return text


def validate(text, item):
    stream = io.StringIO(text)
    root = chess.pgn.read_game(stream)
    if root is None or root.errors or chess.pgn.read_game(stream) is not None:
        raise ValueError("Unparseable study record")
    expected = item["history"].copy()
    if item["kind"] == "puzzle":
        for i, step in enumerate(item["decisions"]):
            expected.append(step["move"])
            if i + 1 < len(item["decisions"]):
                expected.append(step["reply"])
        expected += item["finish"]
    else:
        expected += [item["move"], *item["replies"][0]["line"]]
    if [move.uci() for move in root.mainline_moves()] != expected:
        raise ValueError("Wrong main study line")
    if root.headers["MPId"] != item["id"]:
        raise ValueError("Mismatched study id")

    def walk(node, b):
        for child in node.variations:
            if b.is_game_over() or child.move not in b.legal_moves:
                raise ValueError("Illegal side variation")
            b.push(child.move)
            walk(child, b)
            b.pop()

    walk(root, chess.Board())
