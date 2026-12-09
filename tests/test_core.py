import json
from pathlib import Path

from clonebook.core import record, safe_to_delete, scan_all, strip_credentials
from clonebook.store import Store
from conftest import make_git_repo


def test_safe_to_delete():
    assert safe_to_delete({"kind": "git", "dirty": 0, "ahead": 0, "has_upstream": True}) == (True, "")
    assert safe_to_delete({"kind": "git", "dirty": 2, "ahead": 0, "has_upstream": True}) == (False, "2 uncommitted files")
    assert safe_to_delete({"kind": "git", "dirty": 0, "ahead": 3, "has_upstream": True}) == (False, "3 unpushed commits")
    assert safe_to_delete({"kind": "git", "dirty": 0, "ahead": None, "has_upstream": False})[0] is False
    assert safe_to_delete({"kind": "zip", "dirty": None, "ahead": None, "has_upstream": False})[1].startswith("ZIP")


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
    assert "tok3n" not in (cb_home / "store.json").read_text()
    assert "tok3n" not in (cb_home / "last_scan.json").read_text()
    assert rows[0]["remote"] == "https://github.com/o/secret.git"


def test_scan_rows_gone_and_added_via(cb_home, tmp_path):
    make_git_repo(tmp_path / "w/keep")
    gone = make_git_repo(tmp_path / "w/gone")
    store = Store(cb_home / "store.json")
    scan_all(store, [tmp_path / "w"], offline=True)
    import shutil
    shutil.rmtree(gone)
    store.upsert(next(i for i, e in store.repos.items() if e["path"].endswith("keep")),
                 added_via="manual")
    rows = scan_all(store, [tmp_path / "w"], offline=True)
    assert [r["name"] for r in rows] == ["gone", "keep"]
    g = rows[0]
    assert g["gone"] and g["status"] == "forgotten" and g["safe_to_delete"] is False
    assert g["unsafe_reason"] == "folder no longer exists"
    assert rows[1]["added_via"] == "manual"  # not overwritten by a rescan
    assert json.loads((cb_home / "last_scan.json").read_text()) == rows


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
