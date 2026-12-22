"""Immutable inputs for week 1. Nothing is executed from a data mirror."""

import hashlib
import os
import platform
import shutil
import tarfile
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.request import urlopen


@dataclass(frozen=True)
class Source:
    name: str
    url: str
    sha256: str


_RAW = "https://raw.githubusercontent.com"
_BOOK = f"{_RAW}/lichess-org/chess-openings/48a8c0e733facfdc9a3723fe882e51ec28014074"
_PACK = f"{_RAW}/kelvindo/lichess_puzzles/fe007dc16c8127b6ef46b13c535fea1ad2baaea9/puzzles"
_GAME = "lichess_db_standard_rated_2013-01.pgn.zst"
GAMES = Source(
    _GAME,
    f"{_RAW}/alberto93927/elo-predictor/bf87c993968c252e2add2d651c742a6728e059e9/{_GAME}",
    "aa40b3671fa3cf1072eb182892cd90b0e1e003a4a5943492f64b77e7f3fd1635",
)
PUZZLES = [
    Source(f"{phase}.csv", f"{_PACK}/{phase}.csv", checksum)
    for phase, checksum in {
        "opening": "771d219f8fe61fe47b8096a07140f747642b12831c141c476f00dfbce31eb852",
        "middlegame": "41fd11ae69463fdc7380fcb432a634fa8e69f3c21972e82ea37bde9dd91dff9c",
        "endgame": "a5a870ff18af1fefd9ca7ef66c3a4e61801fe302171f087833e05ca3e09bc565",
    }.items()
]
BOOKS = [
    Source(f"openings/{volume}.tsv", f"{_BOOK}/{volume}.tsv", checksum)
    for volume, checksum in {
        "a": "3282e4c9155289a29224f9a85fba0decb46efa35c2fa5e39662d2ac48fb0f793",
        "b": "2744a3890879bd9dce79093147fe5b6c3a9d9d42a3388af698e67b6829be1c48",
        "c": "447bbd4b15d68067b150faf12bf66aa14b18582cf80d736aaa7c0081131806ef",
        "d": "1cf4057a8aece94f27bb3f278ad410ee2844831a642364eeceaafa091dbcceda",
        "e": "48c6f6645b031a5937c8386839debab0e2e48837251687ba1afb6369677f8546",
    }.items()
]
ARCHIVE = Source(
    "stockfish-linux-x86-64-universal.tar.gz",
    "https://github.com/official-stockfish/Stockfish/releases/download/sf_19/"
    "stockfish-linux-x86-64-universal.tar.gz",
    "9defc0d4e55d49c65a6d042f3e571a39fcea499ade6dbe741b53b8c65e03611f",
)
ENGINE = "stockfish-19"
ENGINE_SHA = "0f83d24cc46d2c66c60f16001af5444873bc112b7d028594513426894c12da19"
EXAMPLES_SHA = "a412fba133261d29195c733bfad27eaff0e5afa5443782ea126e0d24a19d24b3"


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def check(path: Path, expected: str) -> None:
    if digest(path) != expected:
        raise ValueError(f"SHA-256 mismatch: {path}. Inspect or move the file before retrying.")


@contextmanager
def _staging(path: Path, sha256: str):
    """Only publish a complete, verified input in the cache."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as directory:
        temp = Path(directory) / path.name
        yield temp
        check(temp, sha256)
        os.replace(temp, path)


def fetch(source: Source, directory: Path) -> Path:
    target = directory / source.name
    if target.exists():
        check(target, source.sha256)
    else:
        with _staging(target, source.sha256) as temp:
            with urlopen(source.url, timeout=90) as response, temp.open("wb") as output:
                shutil.copyfileobj(response, output)
    return target


def prepare_engine(directory: Path) -> Path:
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise ValueError("The pinned Stockfish binary requires Linux x86-64")
    binary = directory / ENGINE
    if binary.exists():
        check(binary, ENGINE_SHA)
        return binary
    archive = fetch(ARCHIVE, directory)
    with _staging(binary, ENGINE_SHA) as temp, tarfile.open(archive, "r:gz") as tar:
        member = tar.getmember("stockfish/stockfish-linux-x86-64-universal")
        if not member.isfile():
            raise ValueError("Stockfish executable missing from archive")
        with tar.extractfile(member) as src, temp.open("wb") as dst:
            shutil.copyfileobj(src, dst)
        temp.chmod(0o700)
    return binary
