from pathlib import Path

import chess
import pytest

from metal_puzzle.openings import analyze_openings, position_key, verify_openings


@pytest.fixture
def dictionary(tmp_path: Path) -> Path:
    for volume in "abcde":
        (tmp_path / f"{volume}.tsv").write_text("eco\tname\tpgn\n", encoding="utf-8")
    return tmp_path


def add_line(directory: Path, eco: str, moves: str) -> None:
    path = directory / f"{eco[0].lower()}.tsv"
    with path.open("a", encoding="utf-8") as stream:
        stream.write(f"{eco}\tTest {eco}\t{moves}\n")


def test_nxe4_known_via_other_move_order(dictionary):
    add_line(dictionary, "A00", "1.Nc3 d5 2.e4 dxe4 3.f3")
    assert not analyze_openings(dictionary)["nxe4_known"]
    add_line(dictionary, "B01", "1. e4 d5 2. Nc3 dxe4 3. Nxe4")
    # Both routes merge after three plies and share the dxe4 edge.
    assert analyze_openings(dictionary) == {
        "rows_by_volume": {"A": 1, "B": 1, "C": 0, "D": 0, "E": 0},
        "rows": 2,
        "eco_codes": 2,
        "names": 2,
        "positions": 8,
        "position_moves": 9,
        "transposed_positions": 2,
        "nxe4_known": True,
    }
    with pytest.raises(ValueError, match="rows_by_volume"):
        verify_openings(dictionary)


def test_castling_rights_and_turn_affect_key_even_if_castling_blocked():
    board = chess.Board()
    initial = position_key(board)
    board.turn = chess.BLACK
    assert position_key(board) != initial
    board.turn = chess.WHITE
    board.castling_rights &= ~chess.BB_H1
    assert position_key(board) != initial


@pytest.mark.parametrize(
    ("placement", "ep_key"),
    [
        ("k7/8/8/3pP3/8/8/8/4K3", "d6"),
        ("k3r3/8/8/3pP3/8/8/8/4K3", "-"),  # Pinned e5 pawn
        ("k7/8/8/3p4/8/8/8/4K3", "-"),
    ],
)
def test_only_legal_en_passant_affects_key(placement, ep_key):
    board = chess.Board(f"{placement} w - d6 0 20")
    assert position_key(board) == f"{placement} w - {ep_key}"


def test_repetition_shares_key_but_preserves_draw_history(dictionary):
    board = chess.Board()
    initial = position_key(board)
    for san in ("Nf3", "Nf6", "Ng1", "Ng8") * 2:
        board.push_san(san)
    assert board.halfmove_clock == 8
    assert position_key(board) == initial
    assert board.is_repetition(3)
    add_line(dictionary, "A00", "1.Nf3 Nf6 2.Ng1 Ng8")
    assert analyze_openings(dictionary)["positions"] == 3


def test_underpromotion_is_a_distinct_edge_and_shared_prefix_is_one_path(dictionary):
    start = "1.a4 h5 2.a5 h4 3.a6 h3 4.axb7 hxg2 5.bxa8="
    add_line(dictionary, "A00", start + "N")
    add_line(dictionary, "A00", start + "Q")
    summary = analyze_openings(dictionary)
    assert summary["position_moves"] == summary["positions"] == 10
    assert summary["transposed_positions"] == 0
    assert summary["names"] == 1


@pytest.mark.parametrize("moves", ["1. e5", "1. e4 --", "1.e4 e5 2.", ""])
def test_bad_line_fails_with_source_location(dictionary, moves):
    add_line(dictionary, "C20", moves)
    with pytest.raises(ValueError, match=r"c\.tsv:2:"):
        analyze_openings(dictionary)
