"""Windows / encoding robustness: odd consoles, BOMs, locked files, case-insensitive disks."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from clonebook import store as store_mod
from clonebook.cli import main
from clonebook.core import pick_id, record, scan_all
from clonebook.store import Store, atomic_write_text
from conftest import make_git_repo


def test_cp1252_console_does_not_crash_on_emoji(cb_home, tmp_path):
    s = Store(cb_home / "store.json")
    s.load()
    s.upsert("github.com/o/r", path=str(tmp_path / "r"), kind="git", why="rocket \U0001F680 ideas")
    (cb_home / "last_scan.json").write_text("[]")  # never scan from this test
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "CLONEBOOK_HOME": str(cb_home)}
    src = str(Path(__file__).resolve().parents[1] / "src")
    env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
    r = subprocess.run([sys.executable, "-m", "clonebook", "--offline", "list"],
                       capture_output=True, env=env, cwd=str(tmp_path))
    assert r.returncode == 0, r.stderr.decode("cp1252", "replace")
    out = r.stdout.decode("cp1252")
    assert "rocket ? ideas" in out


def test_store_reads_utf8_bom(tmp_path):
    f = tmp_path / "s.json"
    f.write_bytes(b"\xef\xbb\xbf" + json.dumps({"version": 1, "repos": {"x": {"why": "w"}}}).encode())
    s = Store(f)
    s.load()
    assert s.repos == {"x": {"why": "w"}}
    assert not list(tmp_path.glob("*.corrupt-*"))


def test_corrupt_backup_warns_on_every_command(cb_home, capsys):
    cb_home.mkdir(parents=True, exist_ok=True)
    (cb_home / "store.json.corrupt-20260101000000").write_text("{bad")
    assert main(["roots", "list"]) == 0
    err = capsys.readouterr().err
    assert err.count("store.json.corrupt-20260101000000") == 1


def test_atomic_write_retries_permission_error(tmp_path, monkeypatch):
    real, calls = os.replace, []

    def flaky(a, b):
        calls.append(1)
        if len(calls) <= 2:
            raise PermissionError(13, "in use")
        return real(a, b)
    monkeypatch.setattr(os, "replace", flaky)
    atomic_write_text(tmp_path / "f.json", "hello")
    assert (tmp_path / "f.json").read_text(encoding="utf-8") == "hello" and len(calls) == 3


def test_atomic_write_gives_up_after_a_while(tmp_path, monkeypatch):
    def locked(a, b):
        raise PermissionError(13, "in use")
    monkeypatch.setattr(os, "replace", locked)
    monkeypatch.setattr(store_mod, "_REPLACE_WAIT", 0.05)
    with pytest.raises(PermissionError):
        atomic_write_text(tmp_path / "f.json", "hello")
    assert not list(tmp_path.glob("*.tmp"))


def _case_insensitive(p: Path) -> bool:
    return Path(str(p).upper()).exists() and Path(str(p).lower()).exists()


def test_record_with_other_case_reuses_scanned_entry(cb_home, tmp_path):
    base = tmp_path / "w"
    make_git_repo(base / "Projects" / "foo")
    if not _case_insensitive(base / "Projects" / "foo"):
        pytest.skip("case-sensitive file system")
    s = Store(cb_home / "store.json")
    scan_all(s, [base], offline=True)
    record(s, base / "PROJECTS" / "FOO", via="manual", why="w", offline=True)
    s.load()
    assert len(s.repos) == 1 and next(iter(s.repos.values()))["why"] == "w"


def test_pick_id_uses_samefile(cb_home, tmp_path):
    a = make_git_repo(tmp_path / "Real")
    link = tmp_path / "link"
    try:
        link.symlink_to(a, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("no symlinks")
    s = Store(cb_home / "store.json")
    s.load()
    s.upsert("path:abc", path=str(a))
    assert pick_id(s, None, link) == "path:abc"
