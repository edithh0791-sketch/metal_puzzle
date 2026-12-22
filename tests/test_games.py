import pytest
import zstandard

from metal_puzzle.games import validate_games


def record(game_id="aBcD1234", moves="1. e4 e5 1-0", result="1-0", extra=""):
    return (
        '[Event "Rated Blitz game"]\n'
        f'[Site "https://lichess.org/{game_id}"]\n'
        f'[Result "{result}"]\n{extra}\n{moves}\n\n'
    )


def test_lichess_stream_and_exact_limit(tmp_path):
    pgn = tmp_path / "games.pgn.zst"
    first = record(moves="1.e4 { [%eval 0.2] } 1... e6?!\n2. d4 d5 1-0")
    second = record("zYXw0001", "1. f3 e5 2. g4 Qh4# 0-1", "0-1")
    invalid = record("zYXw0002", "1. e5 1-0")
    text = first + first + second + invalid
    pgn.write_bytes(zstandard.ZstdCompressor().compress(text.encode("utf-8-sig")))
    assert validate_games(pgn, 2) == {
        "count": 2,
        "plies": 8,
        "results": {"1-0": 1, "0-1": 1},
        "with_evaluation": 1,
        "excluded": {"duplicate": 1},
    }
    with pytest.raises(ValueError, match="games.pgn.zst:.*zYXw0002"):
        validate_games(pgn, 3)


def test_exclusions_and_short_read(tmp_path):
    pgn = tmp_path / "sample.pgn"
    contents = (
        record(extra='[BlackTitle "BOT"]\n')
        + record(extra='[Variant "Atomic"]\n')
        + record(extra='[FEN "8/8/8/8/8/8/8/k1K5 w - - 0 1"]\n')
        + record(result="*", moves="1. e4 *")
        + record()
    )
    pgn.write_text(contents.rstrip())
    assert validate_games(pgn, 1)["excluded"] == {
        "bot": 1,
        "variant": 1,
        "custom_position": 1,
        "unfinished": 1,
    }
    with pytest.raises(ValueError, match="expected 2 distinct games, found 1"):
        validate_games(pgn, 2)


@pytest.mark.parametrize(
    "text",
    [
        record(moves="1. e4 e5"),
        record(moves="1. e4 e5 0-1"),
        record(moves="1. e4 -- 1-0"),
        record(moves="1. e4 bad e5 1-0"),
        record(moves="1. e4 {unterminated e5 1-0"),
        record(moves="1. e4 e5 3. Nc3 1-0"),
        record(moves="1. e4 e5 2. 1-0"),
        record(moves="1-0"),
        record(game_id=""),
        record(extra='[Result "0-1"]\n'),
        record(moves=""),
    ],
)
def test_invalid_records_are_not_silently_skipped(tmp_path, text):
    pgn = tmp_path / "bad.pgn"
    pgn.write_text(text)
    with pytest.raises(ValueError):
        validate_games(pgn, 1)


@pytest.mark.parametrize(
    ("moves", "plies"),
    [
        ("1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 4. O-O 1-0", 7),
        ("1. e4 a6 2. e5 d5 3. exd6 1-0", 5),
        ("1. a4 h5 2. a5 h4 3. a6 h3 4. axb7 hxg2 5. bxa8=N 1-0", 9),
    ],
)
def test_special_moves_in_pgn(tmp_path, moves, plies):
    pgn = tmp_path / "moves.pgn"
    pgn.write_text(record(moves=moves))
    assert validate_games(pgn, 1)["plies"] == plies
