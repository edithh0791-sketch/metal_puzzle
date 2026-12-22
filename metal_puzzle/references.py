"""Replay complete open game scores, not the provider's thresholded explorer.

The CC BY-SA attribution, licensed derivatives and source filters are listed
in docs/SOURCES.ko.md. Full games and player names are never shipped in the UI.
"""

import gzip
import hashlib
import json
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import chess

from . import sources
from .corpus import INDEXES, SCHEMA, add_games

COMMIT = "6463d3926c0a7881ebcbf80c755b28747673ec3f"
RAW = "https://raw.githubusercontent.com/mardakurt/kingfisher-data-packs/" + COMMIT
PROJECT = "https://github.com/mardakurt/kingfisher-data-packs/tree/" + COMMIT
PACKS = {
    "rapid": (
        "reference-rapid-v1",
        "97e198130fbb0c67caeefa38159e34d6928efa40df03eb8436c55bf7c2447fcd",
    ),
    "otb": (
        "reference-elite-v4",
        "5f0247a2892afc267fd4d4f873f4744b7d810b50ba064feafb4d50b287a8d49b",
    ),
}


def chunks(manifest):
    data = json.loads(manifest.read_text(encoding="utf8"))
    files = [f for f in data["chunks"] if f["kind"] == "game"]
    if sum(f["entries"] for f in files) != data["counts"]["openable"]:
        raise ValueError("Missing game files in reference manifest")
    if len(set(f["file"] for f in files)) != len(files):
        raise ValueError("Duplicate chunks")
    for f in files:
        if not re.fullmatch(r"game-\d{3}\.kfp\.gz", f["file"]):
            raise ValueError("Unexpected reference file name")
    return files


def fetch_pack(lab: Path, label):
    name, digest = PACKS[label]
    folder = lab / name
    manifest = sources.fetch(
        sources.Source("manifest.json", f"{RAW}/{name}/manifest.json", digest), folder
    )

    def get(row):
        item = sources.Source(row["file"], f"{RAW}/{name}/" + row["file"], row["sha256"])
        return sources.fetch(item, folder)

    with ThreadPoolExecutor(max_workers=3) as pool:
        for i, _ in enumerate(pool.map(get, chunks(manifest)), 1):
            if i % 10 == 0:
                print(label, i, "verified files", flush=True)
    return manifest


def records(manifest: Path):
    for f in chunks(manifest):
        path = manifest.parent / f["file"]
        sources.check(path, f["sha256"])
        count = 0
        with gzip.open(path, "rt", encoding="utf8") as raw:
            for line in raw:
                fields = line.rstrip("\r\n").split("\t")
                if len(fields) != 13 or not fields[-1]:
                    raise ValueError(f"Malformed game in {path}")
                yield fields
                count += 1
        if count != f["entries"]:
            raise ValueError(f"Wrong game count in {path}")


def _anon(name):
    # Within-source group ids for cluster summaries. Never export identifiers.
    return hashlib.sha256(name.casefold().strip().encode()).digest()[:16]


def games(manifest, label, db):
    meta = []
    for row in records(manifest):
        uid, white, black, result, year, date, event, _, _, w, b, link, moves = row
        if not re.fullmatch(r"https://lichess\.org/[-\w/]+", link):
            link = None
        ref = label + "-" + uid
        position = chess.Board()
        history = []
        for token in moves.split():
            move = position.push_san(token)
            if not move:
                raise ValueError("Null move in source game")
            history.append(move.uci())
        if not history or result not in ("1-0", "0-1", "1/2-1/2"):
            raise ValueError(f"Incomplete reference {ref}")
        group = year + " " + event if label == "otb" else date[:7]
        meta.append((ref, _anon(white), _anon(black), _anon(group), link))
        if len(meta) >= 500:
            db.executemany("INSERT INTO context VALUES(?,?,?,?,?)", meta)
            meta.clear()
        clock = ("rapid" if "Rapid" in event else "classical") if label == "rapid" else "otb"
        yield (
            ref,
            date or year,
            clock,
            int(w) if w else None,
            int(b) if b else None,
            result,
            history,
        )
    db.executemany("INSERT INTO context VALUES(?,?,?,?,?)", meta)


def build_references(directory: Path):
    lab = directory / "lab"
    target = lab / "reference.sqlite"
    tmp = lab / "reference.building"
    if tmp.exists():
        raise FileExistsError(f"Check unfinished index: {tmp}")
    manifests = {label: fetch_pack(lab, label) for label in PACKS}
    db = sqlite3.connect(tmp)
    try:
        db.executescript("PRAGMA cache_size=-196608; PRAGMA temp_store=FILE;" + SCHEMA)
        db.execute(
            "CREATE TABLE context(ref TEXT PRIMARY KEY, white BLOB, black BLOB, cluster BLOB, url TEXT)"
        )
        for label, path in manifests.items():
            count = add_games(db, path, label, stream=games(path, label, db))
            if count != json.loads(path.read_text())["counts"]["openable"]:
                raise ValueError(f"Unexpected duplicate in {label}")
        db.executescript(INDEXES)
        print(db.execute("SELECT * FROM files").fetchall(), flush=True)
    finally:
        db.close()
    tmp.replace(target)
    return target


def build_exclusions(directory: Path):
    """Use every retained 2200+ aggregate as evidence *against* newness.

    The explorer drops infrequent branches and is based on many of the same
    games as the full 2400+ sample. Its counts never inflate our denominator.
    """
    lab = directory / "lab"
    name, digest = PACKS["rapid"]
    manifest = lab / name / "manifest.json"
    sources.check(manifest, digest)
    data = json.loads(manifest.read_text())
    entries = [f for f in data["chunks"] if f["kind"] == "explorer"]
    if sum(f["entries"] for f in entries) != data["counts"]["positions"]:
        raise ValueError("Incomplete explorer")

    def download(row):
        if not re.fullmatch(r"explorer-\d{3}\.kfp\.gz", row["file"]):
            raise ValueError("Unexpected shard name")
        item = sources.Source(row["file"], f"{RAW}/{name}/" + row["file"], row["sha256"])
        return sources.fetch(item, manifest.parent)

    with ThreadPoolExecutor(max_workers=3) as pool:
        files = list(pool.map(download, entries))
    from .corpus import key

    target = lab / "exclusions.sqlite"
    tmp = lab / "exclusions.building"
    if tmp.exists():
        raise FileExistsError(f"Check unfinished exclusion index: {tmp}")
    db = sqlite3.connect(tmp)
    count = 0
    total = 0
    try:
        db.execute("PRAGMA cache_size=-131072")
        db.execute("CREATE TABLE seen(position BLOB, uci TEXT, child BLOB)")
        with db:
            for f, item in zip(files, entries):
                segment = 0
                batch = []
                with gzip.open(f, "rt", encoding="utf8") as raw:
                    for line in raw:
                        epd, moves, _ = line.rstrip("\n").split("|")
                        b = chess.Board(epd + " 0 1")
                        if not b.is_valid():
                            raise ValueError(f"Invalid explorer position {epd}")
                        parent = key(b)
                        for rec in moves.split(";"):
                            san, uci, n, *counts = rec.split(",")
                            if int(n) <= 0 or sum(map(int, counts[:3])) != int(n):
                                raise ValueError("Invalid outcome counts")
                            move = b.parse_uci(uci)
                            if not move:
                                raise ValueError("Null move")
                            b.push(move)
                            batch.append((parent, move.uci(), key(b)))
                            b.pop()
                        segment += 1
                if segment != item["entries"]:
                    raise ValueError("Incomplete explorer shard")
                count += segment
                total += len(batch)
                db.executemany("INSERT INTO seen VALUES(?,?,?)", batch)
                if len(files) and item["shard"] % 16 == 15:
                    print("Explored", count, total, flush=True)
        db.executescript(
            "CREATE INDEX by_parent ON seen(position); CREATE INDEX by_child ON seen(child);"
        )
    finally:
        db.close()
    tmp.replace(target)
    return count, total
