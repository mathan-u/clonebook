def test_version(capsys):
    from clonebook.cli import main
    assert main(["--version"]) == 0
    assert "0.1.0" in capsys.readouterr().out


import json
import subprocess
from pathlib import Path

from clonebook.cli import main
from conftest import _ENV, make_git_repo, rmtree_force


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
    store = json.loads((cb_home / "store.json").read_text(encoding="utf-8"))["repos"]
    (entry,) = store.values()
    assert entry["path"] == str(dest.resolve()) and entry["added_via"] == "cli"
    assert entry["why"] == "testing" and entry["source_url"] == "http://s"
    assert main(["clone", str(tmp_path / "missing.git")]) != 0


def _bare(tmp_path):
    import os
    src = make_git_repo(tmp_path / "src")
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(src), str(bare)], check=True,
                   env={**os.environ, **_ENV})
    return bare


def test_list_includes_cloned_since_last_scan(cb_home, tmp_path, monkeypatch, capsys):
    bare = _bare(tmp_path)
    (tmp_path / "work").mkdir()
    monkeypatch.chdir(tmp_path / "work")
    main(["--offline", "roots", "add", str(tmp_path / "work")])
    main(["--offline", "scan"])
    assert main(["--offline", "clone", str(bare)]) == 0
    capsys.readouterr()
    main(["list", "--json"])
    assert "origin" in {r["name"] for r in json.loads(capsys.readouterr().out)}


def test_git_missing_is_clean_error(cb_home, monkeypatch, capsys):
    def nogit(*a, **k):
        raise FileNotFoundError(2, "No such file", "git")
    monkeypatch.setattr(subprocess, "run", nogit)
    assert main(["clone", "https://x/y.git"]) == 1
    err = capsys.readouterr().err
    assert "git is not installed" in err and "Traceback" not in err


def test_eof_at_prompt_skips_why(cb_home, tmp_path, monkeypatch):
    bare = _bare(tmp_path)
    (tmp_path / "work").mkdir()
    monkeypatch.chdir(tmp_path / "work")
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda *_: (_ for _ in ()).throw(EOFError()))
    assert main(["--offline", "clone", str(bare)]) == 0
    (entry,) = json.loads((cb_home / "store.json").read_text(encoding="utf-8"))["repos"].values()
    assert entry["why"] == ""


def test_record_failure_after_clone_warns(cb_home, tmp_path, monkeypatch, capsys):
    bare = _bare(tmp_path)
    (tmp_path / "work").mkdir()
    monkeypatch.chdir(tmp_path / "work")
    monkeypatch.setattr("clonebook.core.record",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("nope")))
    assert main(["clone", str(bare)]) == 0
    assert "recording failed" in capsys.readouterr().err


def test_keyboard_interrupt_exit_130(cb_home, monkeypatch):
    monkeypatch.setattr("clonebook.core.scan_all",
                        lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt()))
    assert main(["scan"]) == 130


def test_roots_add_dedupes_resolved(cb_home, tmp_path, capsys):
    d = tmp_path / "x"
    d.mkdir()
    main(["roots", "add", str(d / "..") + "/x"])
    main(["roots", "add", str(d)])
    main(["roots", "list"])
    assert capsys.readouterr().out.split().count(str(d.resolve())) == 1


def test_ui_port_in_use_is_clean_error(cb_home, capsys):
    import socket
    s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(1)
    try:
        port = s.getsockname()[1]
        assert main(["ui", "--no-scan", "--no-open", "--port", str(port)]) == 1
    finally:
        s.close()
    err = capsys.readouterr().err
    assert err.startswith("clonebook:") and len(err.strip().splitlines()) == 1


def test_assistant_record_flow(cb_home, tmp_path, capsys):
    repo = make_git_repo(tmp_path / "cool-repo", remote="https://github.com/o/cool-repo.git")
    assert main(["--offline", "record", str(repo), "--via", "assistant",
                 "--from", "https://www.instagram.com/reel/abc/", "--label", "@creator reel",
                 "--why", "want to try it for my notes", "--summary", "Turns notes into flashcards."]) == 0
    capsys.readouterr()
    assert main(["list", "--json"]) == 0
    row = json.loads(capsys.readouterr().out)[0]
    assert row["added_via"] == "assistant"
    assert row["source_url"] == "https://www.instagram.com/reel/abc/"
    assert row["source_label"] == "@creator reel"
    assert row["why"] == "want to try it for my notes"
    assert row["summary_from"] == "assistant"


def test_forget_removes_entry_only(cb_home, tmp_path, capsys):
    repo = make_git_repo(tmp_path / "w" / "old-thing")
    main(["--offline", "roots", "add", str(tmp_path / "w")])
    main(["--offline", "scan"])
    rmtree_force(repo)
    keep = make_git_repo(tmp_path / "keep" / "kept")
    main(["--offline", "record", str(keep)])
    capsys.readouterr()
    assert main(["forget", "old-thing"]) == 0
    assert "old-thing" in capsys.readouterr().out
    main(["list", "--json"])
    names = {r["name"] for r in json.loads(capsys.readouterr().out)}
    assert names == {"kept"}
    assert main(["forget", "kept"]) == 0
    assert keep.exists() and (keep / ".git").exists()  # files never touched


def test_forget_ambiguous_lists_candidates(cb_home, tmp_path, capsys):
    a = make_git_repo(tmp_path / "one" / "dup")
    b = make_git_repo(tmp_path / "two" / "dup")
    main(["--offline", "record", str(a)])
    main(["--offline", "record", str(b)])
    capsys.readouterr()
    assert main(["forget", "dup"]) == 1
    err = capsys.readouterr().err
    assert str(a.resolve()) in err and str(b.resolve()) in err
    assert main(["forget", "nothing-like-this"]) == 1


def test_note_unskip(cb_home, tmp_path, capsys):
    from clonebook.store import Store
    repo = make_git_repo(tmp_path / "r")
    main(["--offline", "record", str(repo)])
    s = Store(cb_home / "store.json"); s.load()
    rid = next(iter(s.repos))
    s.set_fields(rid, dismissed=True)
    assert main(["note", "r", "--unskip"]) == 0
    s.load()
    assert s.repos[rid]["dismissed"] is False


def test_list_needs_why_excludes_dismissed_and_idle_excludes_gone(cb_home, tmp_path, capsys):
    rows = [{"id": "a", "name": "a", "why": "", "dismissed": True, "gone": False,
             "status": "forgotten", "size": 1, "kind": "git"},
            {"id": "b", "name": "b", "why": "", "dismissed": False, "gone": True,
             "status": "forgotten", "size": 1, "kind": "git"},
            {"id": "c", "name": "c", "why": "", "dismissed": False, "gone": False,
             "status": "idle", "size": 1, "kind": "git"}]
    cb_home.mkdir(parents=True, exist_ok=True)
    (cb_home / "last_scan.json").write_text(json.dumps(rows))
    from clonebook.store import Store
    s = Store(cb_home / "store.json"); s.load()
    for r in rows:
        s.upsert(r["id"], path=f"/nowhere/{r['id']}", dismissed=r["dismissed"])
    main(["list", "--needs-why", "--json"])
    assert {r["id"] for r in json.loads(capsys.readouterr().out)} == {"c"}
    main(["list", "--idle", "--json"])
    assert {r["id"] for r in json.loads(capsys.readouterr().out)} == {"a", "c"}


def test_scan_progress_only_on_tty(cb_home, tmp_path, capsys, monkeypatch):
    import sys
    make_git_repo(tmp_path / "w" / "one")
    main(["roots", "add", str(tmp_path / "w")])
    capsys.readouterr()
    main(["--offline", "scan"])
    assert capsys.readouterr().err == ""
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True)
    main(["--offline", "scan"])
    assert "repos found" in capsys.readouterr().err


def test_ui_says_scanning_first(cb_home, tmp_path, capsys, monkeypatch):
    from clonebook import server
    main(["roots", "add", str(tmp_path)])

    def fake_make_server(store, provider, token, port):
        raise OSError("stop here")
    monkeypatch.setattr(server, "make_server", fake_make_server)
    main(["--offline", "ui", "--no-open"])
    assert "Scanning" in capsys.readouterr().out


def test_roots_add_refuses_corrupt_config(cb_home, tmp_path, capsys):
    cb_home.mkdir(parents=True, exist_ok=True)
    (cb_home / "config.json").write_text("{oops")
    assert main(["roots", "add", str(tmp_path)]) == 1
    assert "config.json" in capsys.readouterr().err
    assert (cb_home / "config.json").read_text(encoding="utf-8") == "{oops"


def test_clone_passes_double_dash(cb_home, tmp_path, monkeypatch):
    seen = []

    class R:
        returncode = 1
    monkeypatch.setattr(subprocess, "run", lambda cmd, *a, **k: seen.append(cmd) or R())
    main(["clone", "--", "-uhttps://x/y.git"])
    assert seen[0][:3] == ["git", "clone", "--"]


def test_version_matches_pyproject():
    import re
    from clonebook import __version__
    text = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    m = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
    assert m and m.group(1) == __version__


def test_release_workflow_gates_on_tests_and_version():
    wf = (Path(__file__).resolve().parents[1] / ".github/workflows/release.yml").read_text(encoding="utf-8")
    assert "needs: test" in wf and "GITHUB_REF_NAME" in wf and "__version__" in wf


def test_why_value_starting_with_dash_needs_equals_form(cb_home, tmp_path, capsys):
    repo = make_git_repo(tmp_path / "r")
    assert main(["--offline", "record", str(repo), "--why=-- try the -x flag",
                 "--from=https://x.example/p", "--label=-weird"]) == 0
    capsys.readouterr()
    main(["list", "--json"])
    row = json.loads(capsys.readouterr().out)[0]
    assert row["why"] == "-- try the -x flag" and row["source_label"] == "-weird"


def test_docs_recommend_equals_form():
    root = Path(__file__).resolve().parents[1]
    for f in ("skills/clonebook/SKILL.md", "docs/AGENTS-snippet.md"):
        text = (root / f).read_text(encoding="utf-8")
        assert "--why='" in text and "--from='" in text and "--why '" not in text
