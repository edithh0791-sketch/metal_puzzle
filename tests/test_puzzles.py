import csv
import json
from pathlib import Path

import pytest
import zstandard

from metal_puzzle.puzzles import validate_puzzles

EXAMPLES = Path(__file__).parent / "fixtures" / "examples.csv"


@pytest.fixture
def rows():
    with EXAMPLES.open(encoding="utf-8", newline="") as stream:
        return list(csv.reader(stream))


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows(rows)
    return path


def test_solver_is_to_move_after_setup_and_date_is_optional(tmp_path):
    path = tmp_path / "examples.csv.zst"
    path.write_bytes(zstandard.ZstdCompressor().compress(EXAMPLES.read_bytes()))
    assert validate_puzzles([path], 1)["solvers"] == {"white": 1}
    report = validate_puzzles([path], 4)
    assert json.loads(json.dumps(report)) == report
    assert report["solvers"] == {"white": 2, "black": 2}
    assert report["daily_dates"] == 1
    assert report["themes"]["fork"] == 2


def test_round_robin_deduplicates_then_uses_remaining_file(tmp_path, rows):
    a = write_csv(tmp_path / "a.csv", [r[:-1] for r in rows[:2]])
    b = write_csv(tmp_path / "b.csv", [rows[0], rows[2], rows[1], rows[3], rows[4]])
    report = validate_puzzles([a, b], 4)
    assert report["count"] == 4
    assert report["duplicates"] == 1
    assert [s["count"] for s in report["sources"]] == [1, 3]
    assert [s["daily_date_column"] for s in report["sources"]] == [False, True]
    assert report["themes"]["mate"] == 1
    with pytest.raises(ValueError, match="a.csv.*b.csv.*expected 5.*found 4"):
        validate_puzzles([a, b], 5)


def test_stops_exactly_at_limit_and_visits_files_in_order(tmp_path, rows):
    a = write_csv(tmp_path / "a.csv", [rows[0], rows[1], rows[3]])
    b = write_csv(tmp_path / "b.csv", [rows[0], rows[2], ["truncated"]])
    result = validate_puzzles([a, b], 3)
    assert [s["count"] for s in result["sources"]] == [2, 1]
    with pytest.raises(ValueError, match="b.csv:3:"):
        validate_puzzles([a, b], 4)


@pytest.mark.parametrize(
    ("field", "invalid"),
    [
        ("PuzzleId", ""),
        ("FEN", "8/8/8/8/8/8/8/8 w - - 0 1"),
        ("Moves", "e8d7"),
        ("Moves", "0000 a2e6"),
        ("Moves", "e8d7 0000"),
        ("Moves", "e8d7 a2e6 d7d8 a2e6"),  # Illegal final ply
        ("Rating", "foo"),
        ("RatingDeviation", "-1"),
        ("Popularity", "101"),
        ("NbPlays", "-1"),
        ("Themes", ""),
        ("GameUrl", "https://example.org/yyznGmXs"),
        ("DailyDate", "2025-01-01"),
    ],
)
def test_invalid_data_identifies_file_and_row(tmp_path, rows, field, invalid):
    rows[1][rows[0].index(field)] = invalid
    path = write_csv(tmp_path / "bad.csv", rows[:2])
    with pytest.raises(ValueError, match="bad.csv:2:"):
        validate_puzzles([path], 1)


def test_reject_missing_header_and_empty_requests(tmp_path, rows):
    path = write_csv(tmp_path / "bad.csv", rows[1:])
    with pytest.raises(ValueError, match="bad.csv:1:"):
        validate_puzzles([path], 1)
    with pytest.raises(ValueError):
        validate_puzzles([], 1)
    with pytest.raises(ValueError):
        validate_puzzles([EXAMPLES], 0)
