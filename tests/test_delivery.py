import hashlib
import zipfile
from datetime import date

import pytest

from metal_puzzle.proof import Incomplete
from tools import package_edition


def test_reader_has_exactly_the_built_content():
    page = """<html lang="ko"><script type="application/json" id="collection">{"n":4}</script>
        <script type="text/plain" id="licenses"></script></html>"""
    package_edition.verify_html(page, collection={"n": 4})
    with pytest.raises(Incomplete, match="Outdated"):
        package_edition.verify_html(page, collection={"n": 5})
    with pytest.raises(Incomplete, match="dataset"):
        package_edition.verify_html(page + page, collection={"n": 4})
    with pytest.raises(Incomplete, match="external"):
        package_edition.verify_html(page + '<script src="remote.js"></script>', collection={"n": 4})


def test_archive_is_reproducible_and_only_includes_selected_files(monkeypatch, tmp_path):
    files = {"index.html": b"reader", "evidence/eco.json": b"{}"}
    monkeypatch.setattr(
        package_edition, "reader_files", lambda path: (date(2026, 12, 22), dict(files))
    )
    (tmp_path / "answers.json").write_text("{}")
    path = tmp_path / "reader.zip"
    facts = package_edition.bundle(tmp_path, path)
    assert package_edition.bundle(tmp_path, path) == facts
    with zipfile.ZipFile(path) as z:
        assert z.namelist() == [*files, "SHA256SUMS"]
        for line in z.read("SHA256SUMS").decode("ascii").splitlines():
            digest, name = line.split("  ")
            assert hashlib.sha256(z.read(name)).hexdigest() == digest
    with pytest.raises(Incomplete):
        package_edition.bundle(tmp_path, tmp_path / "answers.json")


def test_reproduction_compares_each_record_and_checks_pilot_separately(tmp_path):
    import json
    import shutil

    from tools.compare_edition import compare

    src, replay = tmp_path / "a", tmp_path / "b"
    (src / "evidence").mkdir(parents=True)
    collection = {"version": "v1", "date": "2026-12-22", "items": [{"id": "p-example"}]}
    files = package_edition.research_files(collection)
    for name in files:
        (src / name).write_text(json.dumps(collection))
    shutil.copytree(src, replay)
    assert compare(src, replay)["identical_files"] == len(files)
    with pytest.raises(Incomplete, match="trial.json"):
        compare(src, replay, pilot=True)
    with pytest.raises(Incomplete, match="two editions"):
        compare(src, src)
    record = replay / "evidence/p-example.json"
    record.write_bytes(record.read_bytes() + b"\n")
    with pytest.raises(Incomplete, match="p-example"):
        compare(src, replay)
    record.unlink()
    record.symlink_to(src / "evidence/p-example.json")
    with pytest.raises(Incomplete, match="Reused original"):
        compare(src, replay)


def test_research_files_only_export_selected_safe_stems():
    for ids in [["../request"], ["foo", "foo"], ["index"]]:
        with pytest.raises(Incomplete):
            package_edition.research_files({"items": [{"id": i} for i in ids]})
