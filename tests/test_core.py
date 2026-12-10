import json
from pathlib import Path

from clonebook.core import record, safe_to_delete, scan_all, strip_credentials
from clonebook.store import Store
from conftest import make_git_repo, rmtree_force


_SAFE = {"kind": "git", "remote": "https://github.com/o/r.git", "dirty": 0, "ahead": 0,
         "has_upstream": True, "unpushed_branches": [], "stashes": 0, "submodules": False,
         "gh_missing": False}


def _safe(**kw):
    return safe_to_delete({**_SAFE, **kw})


def test_safe_to_delete():
    assert _safe() == (True, "")
    assert _safe(dirty=2) == (False, "2 uncommitted files")
    assert _safe(ahead=3) == (False, "3 unpushed commits")
    assert _safe(ahead=None, has_upstream=False)[0] is False
    assert _safe(kind="zip", dirty=None, ahead=None, has_upstream=False)[1].startswith("ZIP")


def test_unsafe_when_status_unknown():
    assert _safe(dirty=None) == (False, "couldn't check git status")


def test_unsafe_when_any_branch_unpushed():
    ok, why = _safe(unpushed_branches=[{"branch": "feature", "why": "no upstream"}])
    assert ok is False and "feature" in why and "no upstream" in why
    ok, why = _safe(unpushed_branches=[{"branch": "a", "why": "2 unpushed commits"},
                                       {"branch": "b", "why": "no upstream"}])
    assert ok is False and "'a'" in why and "+1 more" in why
    assert _safe(unpushed_branches=None) == (False, "couldn't check local branches")


def test_unsafe_when_stash_or_submodules_or_no_remote():
    assert _safe(stashes=2) == (False, "2 stashed changes")
    assert _safe(stashes=None) == (False, "couldn't check stashes")
    assert _safe(submodules=True)[0] is False
    ok, why = _safe(remote=None)
    assert ok is False and "no remote" in why


def test_unsafe_when_github_copy_missing():
    ok, why = _safe(gh_missing=True)
    assert ok is False and why.startswith("GitHub copy not found")


def _clone_with_upstream(tmp_path):
    import os
    import subprocess
    from conftest import _ENV
    src = make_git_repo(tmp_path / "src")
    bare = tmp_path / "src.git"
    env = {**os.environ, **_ENV}
    subprocess.run(["git", "clone", "-q", "--bare", str(src), str(bare)], check=True, env=env)
    dst = tmp_path / "w" / "dst"
    subprocess.run(["git", "clone", "-q", str(bare), str(dst)], check=True, env=env)
    run = lambda *a: subprocess.run(["git", "-C", str(dst), *a], check=True, env=env,
                                    capture_output=True)
    return dst, run


def test_facts_find_unpushed_branch_and_stash(cb_home, tmp_path):
    from clonebook.scan import repo_facts
    dst, run = _clone_with_upstream(tmp_path)
    f = repo_facts(dst, "git")
    assert f["unpushed_branches"] == [] and f["stashes"] == 0 and f["dirty"] == 0
    assert safe_to_delete({**f, "kind": "git"}) == (True, "")
    run("branch", "side")
    f = repo_facts(dst, "git")
    assert f["unpushed_branches"] == [{"branch": "side", "why": "no upstream"}]
    run("branch", "-D", "side")
    (dst / "f0.txt").write_text("changed")
    run("stash", "-q")
    f = repo_facts(dst, "git")
    assert f["dirty"] == 0 and f["stashes"] == 1
    assert safe_to_delete({**f, "kind": "git"}) == (False, "1 stashed change")


def test_scan_marks_github_404_unsafe(cb_home, tmp_path, monkeypatch):
    import io
    import urllib.error
    from clonebook import describe as d
    make_git_repo(tmp_path / "w/r", remote="https://github.com/o/deleted.git")

    def fetch(url):
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b""))
    monkeypatch.setattr(d, "urllib_fetch", fetch)
    rows = scan_all(Store(cb_home / "store.json"), [tmp_path / "w"], offline=False)
    assert rows[0]["safe_to_delete"] is False
    assert rows[0]["unsafe_reason"].startswith("GitHub copy not found")
    cache = json.loads((cb_home / "gh-cache.json").read_text(encoding="utf-8"))
    assert cache["github.com/o/deleted"]["missing"] is True


def test_strip_credentials():
    assert strip_credentials("https://u:tok@github.com/o/r.git") == "https://github.com/o/r.git"
    assert strip_credentials("ssh://git@host/o/r") == "ssh://host/o/r"
    assert strip_credentials("git@github.com:o/r.git") == "git@github.com:o/r.git"
    assert strip_credentials(None) is None


def test_scan_never_stores_credentials(cb_home, tmp_path):
    make_git_repo(tmp_path / "w/secret", remote="https://user:tok3n@github.com/o/secret.git")
    store = Store(cb_home / "store.json")
    rows = scan_all(store, [tmp_path / "w"], offline=True)
    assert "tok3n" not in json.dumps(rows)
    assert "tok3n" not in (cb_home / "store.json").read_text(encoding="utf-8")
    assert "tok3n" not in (cb_home / "last_scan.json").read_text(encoding="utf-8")
    assert rows[0]["remote"] == "https://github.com/o/secret.git"


def test_scan_rows_gone_and_added_via(cb_home, tmp_path):
    make_git_repo(tmp_path / "w/keep")
    gone = make_git_repo(tmp_path / "w/gone")
    store = Store(cb_home / "store.json")
    scan_all(store, [tmp_path / "w"], offline=True)
    rmtree_force(gone)
    store.upsert(next(i for i, e in store.repos.items() if e["path"].endswith("keep")),
                 added_via="manual")
    rows = scan_all(store, [tmp_path / "w"], offline=True)
    assert [r["name"] for r in rows] == ["gone", "keep"]
    g = rows[0]
    assert g["gone"] and g["status"] == "forgotten" and g["safe_to_delete"] is False
    assert g["unsafe_reason"] == "folder no longer exists"
    assert rows[1]["added_via"] == "manual"  # not overwritten by a rescan
    assert json.loads((cb_home / "last_scan.json").read_text(encoding="utf-8")) == rows


def test_record_zip_and_summary(cb_home, tmp_path):
    d = tmp_path / "tool-main"
    d.mkdir()
    (d / "README.md").write_text("# Tool\n\nDoes useful things for people.\n")
    store = Store(cb_home / "store.json")
    e = record(store, d, via="assistant", why="w", tags=["a", "b"], offline=True)
    assert e["kind"] == "zip" and e["added_via"] == "assistant" and e["summary_from"] == "readme"
    e = record(store, d, via="cli", tags=["b", "c"], summary="mine", offline=True)
    assert e["added_via"] == "assistant" and e["tags"] == ["a", "b", "c"]
    assert e["summary"] == "mine" and e["summary_from"] == "user" and e["why"] == "w"


def test_atomic_write_keeps_old_config_on_failure(cb_home, monkeypatch):
    import os
    import pytest
    from clonebook.core import load_config, save_config
    save_config({"roots": ["a"]})

    def boom(*a, **k):
        raise OSError("disk full")
    with monkeypatch.context() as m:
        m.setattr(os, "replace", boom)
        with pytest.raises(OSError):
            save_config({"roots": ["b"]})
    assert load_config() == {"roots": ["a"]}
    assert [p.name for p in cb_home.iterdir() if p.name.endswith(".tmp")] == []


def test_same_remote_two_folders_and_move(cb_home, tmp_path):
    r = "https://github.com/o/dup.git"
    make_git_repo(tmp_path / "w/one", remote=r)
    make_git_repo(tmp_path / "w/two", remote=r)
    store = Store(cb_home / "store.json")
    rows = scan_all(store, [tmp_path / "w"], offline=True)
    assert [x["name"] for x in rows] == ["one", "two"]
    assert len({x["id"] for x in rows}) == 2
    assert all(x["remote"] == r for x in rows)
    store.upsert("github.com/o/dup", why="keep me")
    (tmp_path / "w/one").rename(tmp_path / "w/zz-moved")
    rows = scan_all(store, [tmp_path / "w"], offline=True)
    moved = next(x for x in rows if x["name"] == "zz-moved")
    assert moved["why"] == "keep me" and moved["id"] == "github.com/o/dup"
    assert not any(x["gone"] for x in rows)


def test_twin_survives_when_other_twin_disappears(cb_home, tmp_path):
    r = "https://github.com/o/dup.git"
    make_git_repo(tmp_path / "w/one", remote=r)
    make_git_repo(tmp_path / "w/two", remote=r)
    store = Store(cb_home / "store.json")
    rows = scan_all(store, [tmp_path / "w"], offline=True)
    two_id = next(x["id"] for x in rows if x["name"] == "two")
    store.upsert("github.com/o/dup", why="one's note")
    rmtree_force(tmp_path / "w/one")
    rows = scan_all(store, [tmp_path / "w"], offline=True)
    twos = [x for x in rows if x["name"] == "two"]
    assert len(twos) == 1 and twos[0]["id"] == two_id and twos[0]["why"] == ""
    one = next(x for x in rows if x["id"] == "github.com/o/dup")
    assert one["gone"] and one["why"] == "one's note"
