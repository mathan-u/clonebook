def test_version(capsys):
    from clonebook.cli import main
    assert main(["--version"]) == 0
    assert "0.1.0" in capsys.readouterr().out


import json
import subprocess
from pathlib import Path

from clonebook.cli import main
from conftest import _ENV, make_git_repo


def test_scan_note_list(tree, cb_home, capsys):
    assert main(["--offline", "roots", "add", str(tree)]) == 0
    assert main(["--offline", "scan"]) == 0
    assert main(["note", "a", "--why", "try later", "--from", "https://instagram.com/reel/x"]) == 0
    capsys.readouterr()
    assert main(["list", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    a = next(r for r in rows if Path(r["path"]).name == "a")
    assert a["why"] == "try later" and a["source_url"] == "https://instagram.com/reel/x"


def test_note_unknown_repo_fails(cb_home, capsys):
    assert main(["note", "does-not-exist", "--why", "x"]) == 1
    assert "does-not-exist" in capsys.readouterr().err


def test_list_filters_and_table(tree, cb_home, capsys):
    main(["--offline", "roots", "add", str(tree)])
    main(["--offline", "scan"])
    main(["note", "a", "--why", "w"])
    capsys.readouterr()
    main(["list", "--needs-why", "--json"])
    names = {Path(r["path"]).name for r in json.loads(capsys.readouterr().out)}
    assert "a" not in names and "tool-main" in names
    main(["list", "--zip", "--json"])
    assert all(r["kind"] == "zip" for r in json.loads(capsys.readouterr().out))
    main(["list"])
    out = capsys.readouterr().out
    assert "tool-main" in out and "w" in out


def test_roots_add_remove_list(cb_home, tmp_path, capsys):
    main(["roots", "list"])
    assert str(Path.home()) in capsys.readouterr().out
    d = tmp_path / "x"
    d.mkdir()
    main(["roots", "add", str(d)])
    main(["roots", "add", str(d)])
    main(["roots", "list"])
    lines = capsys.readouterr().out.split()
    assert lines.count(str(d.resolve())) == 1
    main(["roots", "remove", str(d)])
    main(["roots", "list"])
    assert str(d.resolve()) not in capsys.readouterr().out


def test_record_missing_path_fails(cb_home, tmp_path, capsys):
    assert main(["record", str(tmp_path / "nope")]) == 1
    assert "does not exist" in capsys.readouterr().err


def test_clone_local_bare_repo(cb_home, tmp_path, monkeypatch):
    import os
    src = make_git_repo(tmp_path / "src")
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(src), str(bare)], check=True,
                   env={**os.environ, **_ENV})
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    assert main(["--offline", "clone", str(bare), "--why", "testing", "--from", "http://s"]) == 0
    dest = work / "origin"
    assert (dest / ".git").exists()
    store = json.loads((cb_home / "store.json").read_text())["repos"]
    (entry,) = store.values()
    assert entry["path"] == str(dest.resolve()) and entry["added_via"] == "cli"
    assert entry["why"] == "testing" and entry["source_url"] == "http://s"
    assert main(["clone", str(tmp_path / "missing.git")]) != 0
