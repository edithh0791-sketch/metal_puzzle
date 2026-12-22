"""Download frozen inputs, run verification, and build chess studies."""

import argparse
import json
import sqlite3
import sys
from contextlib import redirect_stdout
from dataclasses import asdict
from pathlib import Path
from urllib.request import Request, urlopen

import chess
import zstandard

from . import lab, sources
from .engine import verify_engine
from .games import validate_games
from .openings import verify_openings
from .puzzles import validate_puzzles

EXAMPLES = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "examples.csv"
OFFICIAL = [
    f"https://database.lichess.org/standard/{sources.GAMES.name}",
    "https://database.lichess.org/lichess_db_puzzle.csv.zst",
]


def probe() -> int:
    """Check actual GET access without downloading entire monthly dumps."""
    failures = 0
    for url in OFFICIAL:
        try:
            request = Request(url, headers={"Range": "bytes=0-3"})
            with urlopen(request, timeout=20) as response:
                if response.status not in (200, 206) or response.read(4) != b"\x28\xb5\x2f\xfd":
                    raise ValueError("expected a Zstandard frame")
                print(f"OK {response.status} {url}")
        except (OSError, ValueError) as exc:
            failures += 1
            print(f"FAILED {url}: {exc}", file=sys.stderr)
    return int(bool(failures))


def prepare(directory: Path, core_only: bool) -> None:
    print(sources.prepare_engine(directory))
    for source in sources.BOOKS:
        print(sources.fetch(source, directory))
    if not core_only:
        for source in [sources.GAMES, *sources.PUZZLES]:
            print(sources.fetch(source, directory))


def verify(args: argparse.Namespace) -> dict:
    directory = args.data_dir
    pinned = list(sources.BOOKS)
    if args.pgn is None:
        pinned.append(sources.GAMES)
    if args.puzzles is None:
        pinned.extend(sources.PUZZLES)
    for source in pinned:
        sources.check(directory / source.name, source.sha256)
    binary = directory / sources.ENGINE
    sources.check(binary, sources.ENGINE_SHA)
    sources.check(EXAMPLES, sources.EXAMPLES_SHA)

    games = args.pgn or directory / sources.GAMES.name
    puzzles = args.puzzles or [directory / item.name for item in sources.PUZZLES]
    local = ([args.pgn] if args.pgn else []) + (args.puzzles or [])
    report = {
        "chess_version": chess.__version__,
        "sources": [asdict(item) for item in pinned],
        "local_files": [{"name": str(path), "sha256": sources.digest(path)} for path in local],
        "engine_release": asdict(sources.ARCHIVE),
        "binary_sha256": sources.ENGINE_SHA,
        "examples_sha256": sources.EXAMPLES_SHA,
    }
    print("Replaying all opening lines and control puzzles...", file=sys.stderr)
    report["openings"] = verify_openings(directory / "openings")
    report["controls"] = validate_puzzles([EXAMPLES], 4)["count"]
    print("Running independent Stockfish searches...", file=sys.stderr)
    report["engine"] = verify_engine(binary, EXAMPLES)
    print(f"Replaying {args.puzzle_count:,} puzzles...", file=sys.stderr)
    report["puzzles"] = validate_puzzles(puzzles, args.puzzle_count)
    print(f"Replaying {args.game_count:,} games...", file=sys.stderr)
    report["games"] = validate_games(games, args.game_count)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m metal_puzzle")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("probe", help="check direct access to the two official dumps")
    setup = commands.add_parser("prepare", help="fetch pinned files, checking SHA-256")
    setup.add_argument("--core-only", action="store_true", help="only engine and openings")
    run = commands.add_parser("verify", help="verify local inputs and print JSON on success")
    run.add_argument("--pgn", type=Path, help="local Lichess .pgn or .pgn.zst")
    run.add_argument("--puzzles", type=Path, nargs="+", help="local Lichess .csv or .csv.zst")
    run.add_argument("--game-count", type=int, default=100_000)
    run.add_argument("--puzzle-count", type=int, default=10_000)
    lab.commands(commands)
    args = parser.parse_args()
    try:
        if args.command == "probe":
            return probe()
        if args.command == "lab":
            # Long-running stages print progress. Preserve one parseable
            # result on stdout for shell pipes and downstream applications.
            with redirect_stdout(sys.stderr):
                result = lab.run(args)
            print(json.dumps(result, indent=2, ensure_ascii=False))
        elif args.command == "prepare":
            prepare(args.data_dir, args.core_only)
        else:
            if min(args.game_count, args.puzzle_count) < 1:
                parser.error("sample sizes must be positive")
            print(json.dumps(verify(args), indent=2, ensure_ascii=False))
    except (OSError, ValueError, sqlite3.Error, zstandard.ZstdError) as exc:
        parser.exit(1, f"Error: {exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
