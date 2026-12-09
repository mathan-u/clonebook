from __future__ import annotations

from pathlib import Path

from clonebook.store import Store, normalize_remote, repo_id


def test_normalize():
    for u in ["git@github.com:Foo/Bar.git", "https://github.com/Foo/Bar", "ssh://git@github.com/Foo/Bar.git", "https://github.com/foo/bar/"]:
        assert normalize_remote(u) == "github.com/foo/bar"
    assert normalize_remote("https://gitlab.com/a/b.git") == "gitlab.com/a/b"
    assert normalize_remote("") is None
    assert normalize_remote(None) is None


def test_repo_id(tmp_path):
    assert repo_id("git@github.com:A/B.git", tmp_path) == "github.com/a/b"
    rid = repo_id(None, tmp_path)
    assert rid.startswith("path:") and len(rid) == len("path:") + 12


def test_upsert_keeps_notes(tmp_path):
    s = Store(tmp_path/"s.json"); s.load()
    s.upsert("github.com/a/b", path="/x", why="try it", summary="from readme", summary_from="readme")
    s.upsert("github.com/a/b", path="/y", why="", summary="gh desc", summary_from="github")
    r = Store(tmp_path/"s.json"); r.load(); e = r.repos["github.com/a/b"]
    assert (e["why"], e["path"], e["summary"]) == ("try it", "/y", "gh desc") and e["added"].endswith("Z")


def test_summary_not_downgraded(tmp_path):
    s = Store(tmp_path/"s.json"); s.load()
    s.upsert("x", summary="mine", summary_from="user")
    s.upsert("x", summary="auto", summary_from="readme")
    assert s.repos["x"]["summary"] == "mine"


def test_two_writers_do_not_clobber(tmp_path):
    a, b = Store(tmp_path/"s.json"), Store(tmp_path/"s.json"); a.load(); b.load()
    a.upsert("x", why="A"); b.upsert("y", why="B")
    c = Store(tmp_path/"s.json"); c.load(); assert set(c.repos) == {"x", "y"}


def test_corrupt_store_is_backed_up(tmp_path, capsys):
    f = tmp_path/"s.json"; f.write_text("{not json")
    s = Store(f); s.load()
    assert s.repos == {} and list(tmp_path.glob("s.json.corrupt-*"))
    assert "corrupt" in capsys.readouterr().err


def test_missing_file_is_silent_and_parent_created(tmp_path, capsys):
    f = tmp_path/"sub"/"s.json"
    s = Store(f); s.load()
    assert s.repos == {} and capsys.readouterr().err == ""
    s.upsert("x", why="w")
    assert f.exists() and not list(f.parent.glob("*.tmp")) and not (f.parent/"s.json.lock").exists()


def test_find(tmp_path):
    a = tmp_path/"Alpha"; a.mkdir()
    s = Store(tmp_path/"s.json"); s.load()
    s.upsert("github.com/o/alpha", path=str(a))
    s.upsert("github.com/o/dup1", path=str(tmp_path/"one"/"Dup"))
    s.upsert("github.com/o/dup2", path=str(tmp_path/"two"/"dup"))
    assert s.find("github.com/o/alpha")[0] == "github.com/o/alpha"
    assert s.find(str(a))[0] == "github.com/o/alpha"
    assert s.find("ALPHA")[0] == "github.com/o/alpha"
    assert s.find("dup") is None
    assert s.find("nope") is None


def test_set_fields_clears_values(tmp_path):
    s = Store(tmp_path/"s.json"); s.load()
    s.upsert("x", path="/p", why="old", source_url="https://a.b", tags=["t"])
    s.set_fields("x", why="", source_url="", tags=[])
    r = Store(tmp_path/"s.json"); r.load(); e = r.repos["x"]
    assert (e["why"], e["source_url"], e["tags"], e["path"]) == ("", "", [], "/p")
    import pytest
    with pytest.raises(TypeError):
        s.set_fields("x", bogus=1)


def test_remove(tmp_path):
    s = Store(tmp_path/"s.json"); s.load()
    s.upsert("x", path="/p", why="w"); s.upsert("y", path="/q")
    assert s.remove("x")["why"] == "w"
    assert s.remove("x") is None
    r = Store(tmp_path/"s.json"); r.load(); assert set(r.repos) == {"y"}


def test_matches_lists_ambiguous_candidates(tmp_path):
    s = Store(tmp_path/"s.json"); s.load()
    s.upsert("a", path=str(tmp_path/"one"/"dup")); s.upsert("b", path=str(tmp_path/"two"/"Dup"))
    assert {rid for rid, _ in s.matches("dup")} == {"a", "b"}
    assert s.find("dup") is None
