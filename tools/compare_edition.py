"""Check all research files after 'lab reproduce', including raw search records."""

import argparse
import hashlib
import json
from pathlib import Path

from metal_puzzle.proof import require
from tools.package_edition import research_files


def compare(original: Path, replay: Path, *, pilot=False):
    """Do not discard different node counts, search lines or PGN formatting."""
    require(not original.samefile(replay), "Expected two editions")
    content = json.loads((original / "collection.json").read_text(encoding="utf8"))
    names = research_files(content)
    if pilot:
        names.extend(["trial.json", "evidence/pilot.json"])
    hashes = {}
    mismatches = []
    for name in names:
        source = original / name
        other = replay / name
        if not other.is_file():
            mismatches.append(name + " (missing)")
            continue
        require(not source.samefile(other), "Reused original file " + name)
        expected = source.read_bytes()
        if expected != other.read_bytes():
            mismatches.append(name)
        hashes[name] = hashlib.sha256(expected).hexdigest()
    require(not mismatches, "Reproduction differs in " + ", ".join(mismatches))
    return {
        "edition": content["version"],
        "date": content["date"],
        "pilot": pilot,
        "identical_files": len(hashes),
        "sha256": hashes,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay", type=Path)
    parser.add_argument("--original", type=Path, default=Path("studio"))
    parser.add_argument(
        "--pilot", action="store_true", help="also compare 'lab pilot build' outputs"
    )
    args = parser.parse_args()
    result = compare(args.original, args.replay, pilot=args.pilot)
    print(json.dumps(result, indent=2, ensure_ascii=False))
