"""Build and reopen a portable reader archive. Run as python -m tools.package_edition."""

import argparse
import hashlib
import json
import re
import tempfile
import zipfile
from datetime import date
from pathlib import Path

from metal_puzzle import publication
from metal_puzzle.proof import require


def embedded(html: str, name: str):
    start = f'<script type="application/json" id="{name}">'
    require(html.count(start) == 1, f"Missing or duplicate dataset {name}")
    return json.loads(html.partition(start)[2].partition("</script>")[0])


def verify_html(html: str, **datasets):
    require('<html lang="ko">' in html and 'id="licenses"' in html, "Missing language or license")
    require(not re.search(r"<script\b[^>]*\bsrc=", html, re.I), "Unexpected external script")
    for key, value in datasets.items():
        require(embedded(html, key) == value, f"Outdated HTML data for {key}. Rebuild the web app.")


def research_files(collection):
    """Deterministic output of 'lab reproduce', independent of the browser."""
    files = [
        "metal-puzzle.pgn",
        "selection.json",
        "collection.json",
        "openings.json",
        "evidence/index.json",
        "evidence/eco.json",
        "evidence/profiles.json",
    ]
    for item in collection["items"]:
        require(re.fullmatch(r"[a-zA-Z0-9-]+", item["id"]), "Invalid document name")
        files.append("evidence/" + item["id"] + ".json")
    require(len(files) == len(set(files)), "Repeated document name")
    return files


def reader_files(studio):
    """Only the reader and its reproducibility data. Never bundle response files."""
    publication.check(studio)

    def read(f):
        return json.loads((studio / f).read_text(encoding="utf8"))

    collection = read("collection.json")
    verify_html(
        (studio / "index.html").read_text(encoding="utf8"),
        collection=collection,
        atlas=read("openings.json"),
    )
    files = ["index.html", "metal-puzzle.ko.pdf", *research_files(collection)]
    result = {name: (studio / name).read_bytes() for name in files}
    pdf = result["metal-puzzle.ko.pdf"]
    require(
        pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF"), "Incorrect or unfinished PDF"
    )
    result["README.ko.txt"] = (
        f"Metal Puzzle  {collection['version']}  {collection['date']}\n\n"
        "압축을 풀고 index.html을 웹 브라우저로 여세요. 기물을 끌거나 출발 칸과 도착 칸을 차례로 선택하세요.\n"
        "인쇄용 metal-puzzle.ko.pdf에는 문제와 해설이 나뉘어 있습니다. 주석 기보는 metal-puzzle.pgn입니다.\n\n"
        "개별 JSON 파일과 evidence 폴더는 재현을 위해 포함했습니다. 체스판은 한 파일로 동작합니다.\n"
        "배포 파일의 저장 중 손상 여부는 SHA256SUMS로 확인할 수 있습니다.\n"
        "신수는 조사한 표본에서 관측되지 않은 후보입니다. 사람 대상 난이도는 아직 확인하지 않았습니다.\n\n"
        "기보·퍼즐·오프닝 사전은 Lichess 공개 자료를 사용했습니다. 자세한 출처와 라이선스는 체스판 아래 자료와 분석 방법을 참고하세요.\n"
        "Lichess broadcast archive, Lichess and broadcast contributors. https://database.lichess.org/#broadcasts\n"
        "대회 통계는 Kingfisher Elite v4의 중계 기보를 국면별로 재집계했습니다. 이 통계에 CC BY-SA 4.0이 적용됩니다.\n"
        "https://creativecommons.org/licenses/by-sa/4.0/\n"
    ).encode("utf8")
    return date.fromisoformat(collection["date"]), result


def bundle(studio: Path, output: Path):
    require(output.suffix.lower() == ".zip", "Expected .zip output")
    d, files = reader_files(studio)
    files["SHA256SUMS"] = "".join(
        f"{hashlib.sha256(files[k]).hexdigest()}  {k}\n" for k in sorted(files)
    ).encode("ascii")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        archive = Path(tmp) / "reader.zip"
        with zipfile.ZipFile(archive, "w") as z:
            for name, value in files.items():
                entry = zipfile.ZipInfo(name, (d.year, d.month, d.day, 0, 0, 0))
                entry.external_attr = 0o100644 << 16
                z.writestr(entry, value, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        with zipfile.ZipFile(archive) as z:
            require(z.namelist() == list(files), "Incorrect document list")
            for name, body in files.items():
                require(z.read(name) == body, "Readback failed for " + name)
        archive.replace(output)
    return {
        "files": len(files),
        "archive": str(output),
        "bytes": output.stat().st_size,
        "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--studio", type=Path, default=Path("studio"))
    parser.add_argument("--output", type=Path, required=True)
    opts = parser.parse_args()
    print(json.dumps(bundle(opts.studio, opts.output), indent=2))
