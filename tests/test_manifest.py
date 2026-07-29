from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from steam_profile_workshop.manifest import sha256_file, write_manifest


def test_sha256_file_matches_hashlib(tmp_path: Path) -> None:
    path = tmp_path / "素材 with spaces.bin"
    content = b"steam-profile-workshop\x00\xff"
    path.write_bytes(content)

    assert sha256_file(path) == hashlib.sha256(content).hexdigest()


def test_write_manifest_is_deterministic_utf8_json(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "manifest.json"
    payload = {"status": "ok", "title": "测试", "files": ["2.gif", "1.gif"]}

    returned = write_manifest(path, payload)

    assert Path(returned) == path
    raw = path.read_bytes()
    assert raw.endswith(b"\n")
    assert json.loads(raw.decode("utf-8")) == payload
    assert raw == (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")


def test_manifest_write_failure_does_not_corrupt_existing_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import steam_profile_workshop.manifest as manifest_module

    path = tmp_path / "manifest.json"
    original = b'{"old": true}\n'
    path.write_bytes(original)

    def fail_replace(*_args, **_kwargs):
        raise OSError("injected replace failure")

    monkeypatch.setattr(manifest_module.os, "replace", fail_replace)
    with pytest.raises(OSError, match="injected"):
        write_manifest(path, {"new": True})

    assert path.read_bytes() == original

