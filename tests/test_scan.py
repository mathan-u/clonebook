import os
import time
from pathlib import Path

from clonebook.paths import venv_python
from clonebook.scan import detect_run, find_repos, looks_like_zip, repo_facts, status_for


def test_find(tree):
    got = {(p.name, k) for p, k in find_repos([tree], system="Linux", home=tree)}
    assert got == {("a", "git"), ("empty", "git"), ("wt", "git"), ("tool-main", "zip")}


def test_facts_on_empty_repo(tree):
    f = repo_facts(tree / "proj/empty", "git")
    assert f["last_commit"] is None and f["has_upstream"] is False
    assert f["status"] in {"active", "idle", "forgotten"}


def test_facts_on_real_repo(tree):
    p = tree / "proj/a"
    (p / "new.txt").write_text("dirty")
    f = repo_facts(p, "git")
    assert f["remote"] == "git@github.com:o/a.git"
    assert abs(f["last_commit"] - time.time()) < 120
    assert f["dirty"] == 2  # new.txt plus the untracked nested vendor/ repo
    assert f["ahead"] is None and f["behind"] is None and f["has_upstream"] is False
    assert f["size"] > 0
    assert f["status"] == "active"


def test_facts_zip(tree):
    f = repo_facts(tree / "Downloads/tool-main", "zip")
    assert f["remote"] is None and f["dirty"] is None and f["last_commit"] is None
    assert f["last_touched"] is not None and f["size"] == 2


def test_facts_never_raise(tmp_path):
    f = repo_facts(tmp_path / "missing", "git")
    assert f["remote"] is None and f["status"] == "forgotten"


def test_status_thresholds():
    d = 86400
    assert [status_for(1000 * d - x * d, 1000 * d) for x in (5, 100, 400)] == [
        "active", "idle", "forgotten"]
    assert status_for(None, 1000 * d) == "forgotten"


def test_looks_like_zip(tmp_path):
    for name, expect in [("x-main", True), ("x-v1.2.3", True), ("x-3", False), ("plain", False),
                         ("x-master", True), ("x-1.2", True), ("x-v2.0.1", True),
                         ("taxes-2023", False), ("photos-v2", False)]:
        d = tmp_path / name
        d.mkdir()
        assert looks_like_zip(d) is expect
    d = tmp_path / "proj"
    d.mkdir()
    (d / "README.txt").write_text("")
    assert not looks_like_zip(d)
    (d / "go.mod").write_text("")
    assert looks_like_zip(d)


def test_detect_run(tmp_path):
    (tmp_path / "package.json").write_text('{"scripts":{"dev":"vite"}}')
    (tmp_path / "pnpm-lock.yaml").touch()
    assert detect_run(tmp_path) == "pnpm install && pnpm run dev"


def test_detect_run_cargo_go_and_priority(tmp_path):
    assert detect_run(tmp_path) == ""
    (tmp_path / "main.py").write_text("print(1)")
    assert detect_run(tmp_path).endswith("main.py")
    (tmp_path / "go.mod").write_text("")
    assert detect_run(tmp_path) == "go run ."
    (tmp_path / "Cargo.toml").write_text("")
    assert detect_run(tmp_path) == "cargo run"
    (tmp_path / "Makefile").write_text("run:\n\techo\n")
    assert detect_run(tmp_path) == "make run"


def test_detect_run_uses_relative_venv(tmp_path):
    repo = tmp_path / "My Repo"
    rel = str(venv_python(Path(".venv")))
    (repo / rel).parent.mkdir(parents=True)
    (repo / rel).write_text("")
    (repo / "server.py").write_text("print(1)")
    got = detect_run(repo)
    assert got == f"{rel} server.py"
    assert "My Repo" not in got and str(tmp_path) not in got


def test_detect_run_python_fallback_per_platform(tmp_path):
    (tmp_path / "app.py").write_text("print(1)")
    assert detect_run(tmp_path, system="Windows") == "python app.py"
    assert detect_run(tmp_path, system="Linux") == "python3 app.py"
    assert detect_run(tmp_path, system="Darwin") == "python3 app.py"


def test_dot_dirs_skipped_unless_root(tmp_path):
    from conftest import make_git_repo
    home = tmp_path / "home"
    make_git_repo(home / ".hidden" / "secret")
    make_git_repo(home / "visible")
    got = {p.name for p, _ in find_repos([home], system="Linux", home=home)}
    assert got == {"visible"}
    got = {p.name for p, _ in find_repos([home / ".hidden"], system="Linux", home=home)}
    assert got == {"secret"}


def test_dir_size_skips_heavy_dirs_and_caps_work(tmp_path):
    from clonebook.scan import _dir_size
    (tmp_path / "a.txt").write_text("12345")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "big").write_text("x" * 1000)
    size, approx = _dir_size(tmp_path, frozenset({"node_modules"}))
    assert size == 5 and approx is True
    (tmp_path / "node_modules" / "big").unlink()
    (tmp_path / "node_modules").rmdir()
    size, approx = _dir_size(tmp_path, frozenset({"node_modules"}))
    assert size == 5 and approx is False
    for i in range(20):
        (tmp_path / f"f{i}").write_text("x")
    size, approx = _dir_size(tmp_path, frozenset(), max_entries=10)
    assert approx is True and size <= 15


def test_facts_have_size_approx(tree):
    f = repo_facts(tree / "proj/a", "git")
    assert isinstance(f["size"], int) and f["size_approx"] in (True, False)


def test_index_html_run_command_per_os(tmp_path):
    (tmp_path / "index.html").write_text("<p>")
    assert detect_run(tmp_path, system="Darwin") == "open index.html"
    assert detect_run(tmp_path, system="Windows") == 'start "" index.html'
    assert detect_run(tmp_path, system="Linux") == "xdg-open index.html"


def test_scan_reports_progress(cb_home, tmp_path):
    from conftest import make_git_repo
    from clonebook.core import scan_all
    from clonebook.store import Store
    make_git_repo(tmp_path / "w" / "one")
    make_git_repo(tmp_path / "w" / "two")
    seen = []
    scan_all(Store(cb_home / "store.json"), [tmp_path / "w"], offline=True, progress=seen.append)
    assert any("2 repos found" in m for m in seen)
