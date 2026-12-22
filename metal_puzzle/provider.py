"""Inactive boundary for future Codex CLI integration.

There is intentionally no process, network or credential handling here. The
display name is a product restriction, not a claim about an installed CLI id.
"""

from dataclasses import dataclass
from typing import Final, Literal

import chess

MODEL: Final = "Astra 6.3"
Task = Literal["suggest", "critique", "explain"]


@dataclass(frozen=True, slots=True)
class DraftRequest:
    task: Task
    fen: str
    legal_moves: tuple[str, ...]
    model: str = MODEL

    def __post_init__(self):
        if self.model != MODEL:
            raise ValueError(f"Only {MODEL} is allowed")
        if self.task not in ("suggest", "critique", "explain"):
            raise ValueError("Unknown task")
        board = chess.Board(self.fen)
        legal = {m.uci() for m in board.legal_moves}
        if (
            not board.is_valid()
            or board.is_game_over()
            or not self.legal_moves
            or (
                len(self.legal_moves) != len(set(self.legal_moves))
                or not set(self.legal_moves).issubset(legal)
            )
        ):
            raise ValueError("Invalid position or move list")


class CodexCLI:
    """This adapter always fails closed until a later, explicit integration."""

    __slots__ = ()

    def generate(self, request: DraftRequest) -> str:
        if not isinstance(request, DraftRequest) or request.model != MODEL:
            raise ValueError(f"Only {MODEL} is allowed")
        raise NotImplementedError("Codex CLI integration is disabled")


def status():
    return {"model": MODEL, "transport": "Codex CLI", "enabled": False, "fallback": None}
