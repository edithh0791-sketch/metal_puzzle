import hashlib
import io

import pytest

from metal_puzzle import __main__ as cli
from metal_puzzle import sources


def test_download_is_atomic_and_cache_is_checked(tmp_path, monkeypatch):
    expected = hashlib.sha256(b"valid").hexdigest()
    source = sources.Source("nested/data.tsv", "https://example.org/data", expected)
    responses = iter([b"incomplete", b"valid"])
    monkeypatch.setattr(sources, "urlopen", lambda url, timeout: io.BytesIO(next(responses)))
    target = tmp_path / source.name
    with pytest.raises(ValueError, match="SHA-256"):
        sources.fetch(source, tmp_path)
    assert not target.exists()
    assert sources.fetch(source, tmp_path).read_bytes() == b"valid"
    assert sources.fetch(source, tmp_path) == target
    target.write_bytes(b"changed")
    with pytest.raises(ValueError, match="SHA-256"):
        sources.fetch(source, tmp_path)
    assert target.read_bytes() == b"changed"


def test_probe_rejects_html_and_checks_both_endpoints(monkeypatch, capsys):
    class Response(io.BytesIO):
        status = 206

    responses = iter([b"<html>", b"\x28\xb5\x2f\xfd"])

    def open_url(request, timeout):
        assert request.get_header("Range") == "bytes=0-3"
        return Response(next(responses))

    monkeypatch.setattr(cli, "urlopen", open_url)
    assert cli.probe() == 1
    output = capsys.readouterr()
    assert "FAILED" in output.err and "OK 206" in output.out
