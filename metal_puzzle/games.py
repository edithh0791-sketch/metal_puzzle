"""Validate the main-line PGN dialect exported by the Lichess database."""

import re
from collections import Counter
from pathlib import Path
from typing import Iterator, TextIO

import chess
import chess.pgn

from .files import open_text

_RESULTS = {"1-0", "0-1", "1/2-1/2"}
_COMMENT = re.compile(r"\{[^{}]*\}")
_NUMBER = re.compile(r"(\d+)(\.{3}|\.)")


def _records(stream: TextIO) -> Iterator[tuple[int, dict[str, str], str]]:
    """Read tag pairs and wrapped movetext without materializing the whole dump."""
    headers = {}
    lines = []
    start = 0
    for number, raw in enumerate(stream, 1):
        line = raw.strip()
        if not line:
            if lines:
                yield start, headers, " ".join(lines)
                headers, lines = {}, []
            continue
        if line.startswith("["):
            if lines:
                raise ValueError(f"line {number}: missing separator between games")
            if not headers:
                start = number
            match = chess.pgn.TAG_REGEX.fullmatch(line)
            if not match or match[1] in headers:
                raise ValueError(f"line {number}: invalid or duplicate header")
            headers[match[1]] = match[2]
        elif headers:
            lines.append(line)
        else:
            raise ValueError(f"line {number}: missing PGN headers")
    if lines:
        yield start, headers, " ".join(lines)
    elif headers:
        raise ValueError(f"line {start}: missing movetext")


def replay(text: str, result: str) -> chess.Board:
    # Lichess dumps contain comments and annotations, but no side variations.
    # Account for every token: a forgiving PGN reader can silently skip garbage.
    tokens = _COMMENT.sub(" ", text).split()
    if not tokens or tokens.pop() != result:
        raise ValueError("movetext result is missing or conflicts with Result")
    board = chess.Board()
    numbered = False
    for token in tokens:
        match = _NUMBER.match(token)
        if match:
            if (
                numbered
                or int(match[1]) != board.fullmove_number
                or (match[2] == ".") != board.turn
            ):
                raise ValueError(f"incorrect move number {token}")
            numbered = True
            token = token[match.end() :]
            if not token:
                continue
        if token.startswith("$") and token[1:].isdigit():
            continue
        move = board.parse_san(token.rstrip("!?"))
        if not move:
            raise ValueError("null move in a rated game")
        board.push(move)
        numbered = False
    if numbered or not board.move_stack:
        raise ValueError("missing move")
    return board


def iter_games(path: Path, excluded: Counter):
    """Stream validated headers, played boards with full history and annotation flags."""
    seen = set()
    with open_text(path) as stream:
        for line, headers, moves in _records(stream):
            if headers.get("Variant", "Standard") != "Standard":
                excluded["variant"] += 1
                continue
            if headers.get("FEN", chess.STARTING_FEN) != chess.STARTING_FEN:
                excluded["custom_position"] += 1
                continue
            if "BOT" in (headers.get("WhiteTitle"), headers.get("BlackTitle")):
                excluded["bot"] += 1
                continue
            result = headers.get("Result")
            if result == "*":
                excluded["unfinished"] += 1
                continue
            site = headers.get("Site", "")
            if not re.fullmatch(r"https?://(?:www\.)?lichess\.org/[A-Za-z0-9]{8}", site):
                raise ValueError(f"{path}:{line}: invalid Lichess Site")
            game_id = site.rsplit("/", 1)[1]
            if result not in _RESULTS:
                raise ValueError(f"{path}:{line}: invalid Result")
            if game_id in seen:
                excluded["duplicate"] += 1
                continue
            try:
                board = replay(moves, result)
            except ValueError as exc:
                raise ValueError(f"{path}:{line}: game {game_id}: {exc}") from exc
            seen.add(game_id)
            yield game_id, headers, board, "[%eval " in moves


def validate_games(path: Path, limit: int) -> dict:
    """Stop at exactly limit distinct standard games. Report excluded records."""
    if limit < 1:
        raise ValueError("game limit must be positive")
    results = Counter()
    excluded = Counter()
    plies = annotated = count = 0
    for game_id, headers, board, evaluated in iter_games(path, excluded):
        count += 1
        plies += board.ply()
        results[headers["Result"]] += 1
        annotated += evaluated
        if count == limit:
            return {
                "count": count,
                "plies": plies,
                "results": dict(results),
                "with_evaluation": annotated,
                "excluded": dict(excluded),
            }
    raise ValueError(f"{path}: expected {limit} distinct games, found {count}")
