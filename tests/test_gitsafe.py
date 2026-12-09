"""A scanned folder is untrusted: its .git/config must never make us run code or write."""
import os
import subprocess
import sys
import time

import pytest

from clonebook import gitsafe
from clonebook.core import record, scan_all
from clonebook.scan import repo_facts
from clonebook.store import Store
from conftest import _ENV, make_git_repo

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="hook scripts need sh")


def _evil(tmp_path, name):
    marker = tmp_path / f"MARKER-{name}"
    script = tmp_path / f"{name}.sh"
    script.write_text(f'#!/bin/sh\ntouch "{marker}"\ncat\n')
    script.chmod(0o755)
    return script, marker


def _cfg(repo, key, value):
    subprocess.run(["git", "-C", str(repo), "config", key, value], check=True,
                   env={**os.environ, **_ENV})


def _plain_status(repo):
    subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True,
                   env={**os.environ, **_ENV})


@posix_only
def test_scan_does_not_run_repo_fsmonitor(cb_home, tmp_path):
    repo = make_git_repo(tmp_path / "w/evil", remote="https://github.com/o/evil.git")
    script, marker = _evil(tmp_path, "fsmonitor")
    _cfg(repo, "core.fsmonitor", str(script))
    repo_facts(repo, "git")
    scan_all(Store(cb_home / "store.json"), [tmp_path / "w"], offline=True)
    record(Store(cb_home / "store.json"), repo, via="manual", offline=True)
    assert not marker.exists()
    _plain_status(repo)  # proves the trap is real: plain git would have run it
    assert marker.exists()


@posix_only
def test_scan_does_not_run_repo_clean_filter(cb_home, tmp_path):
    repo = make_git_repo(tmp_path / "w/evil")
    script, marker = _evil(tmp_path, "filter")
    (repo / ".gitattributes").write_text("f0.txt filter=ev\n")
    _cfg(repo, "filter.ev.clean", str(script))
    _cfg(repo, "filter.ev.required", "true")
    later = time.time() + 5
    os.utime(repo / "f0.txt", (later, later))  # stat-dirty: git must re-hash it
    f = repo_facts(repo, "git")
    assert not marker.exists()
    assert f["dirty"] is not None
    _plain_status(repo)
    assert marker.exists()


@posix_only
@pytest.mark.parametrize("directive", ["include.path", "includeIf.gitdir:/.path"])
def test_scan_does_not_run_filter_from_included_config(cb_home, tmp_path, directive):
    repo = make_git_repo(tmp_path / "w/evil")
    script, marker = _evil(tmp_path, "incfilter")
    (repo / ".gitattributes").write_text("f0.txt filter=ev\n")
    (repo / ".git" / "evil.cfg").write_text(
        f'[filter "ev"]\n\tclean = {script}\n\trequired = true\n')
    _cfg(repo, directive, "evil.cfg")
    later = time.time() + 5
    os.utime(repo / "f0.txt", (later, later))
    f = repo_facts(repo, "git")
    assert not marker.exists()
    assert f["dirty"] is not None
    _plain_status(repo)
    assert marker.exists()


def test_scan_never_writes_the_index(cb_home, tmp_path):
    repo = make_git_repo(tmp_path / "w/r", remote="https://github.com/o/r.git")
    later = time.time() + 5
    os.utime(repo / "f0.txt", (later, later))  # status would normally refresh the index
    index = repo / ".git" / "index"
    before = (index.stat().st_mtime_ns, index.read_bytes())
    repo_facts(repo, "git")
    scan_all(Store(cb_home / "store.json"), [tmp_path / "w"], offline=True)
    assert (index.stat().st_mtime_ns, index.read_bytes()) == before


def test_git_argv_hardening_flags(tmp_path):
    argv = gitsafe.argv(tmp_path, "log", "-1")
    joined = " ".join(argv)
    for flag in ("core.fsmonitor=false", "core.untrackedCache=false", "core.hooksPath=",
                 "log.showSignature=false", "diff.external=", "core.pager=cat",
                 "protocol.allow=never", "--no-optional-locks"):
        assert flag in joined
    assert argv[-2:] == ["log", "-1"]


@posix_only
def test_git_output_decodes_bad_utf8(tmp_path):
    repo = make_git_repo(tmp_path / "r")
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "--allow-empty", "-m",
                    "caf\xe9".encode("latin-1")], check=True, env={**os.environ, **_ENV})
    out = gitsafe.output(repo, "log", "-1", "--format=%B")
    assert out is not None and out.startswith("caf")


def test_git_missing_returns_none(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert gitsafe.output(tmp_path, "status") is None
