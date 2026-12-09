# clonebook Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A cross-platform CLI + local dashboard that finds every GitHub repo you've downloaded, explains each in plain words, remembers why/where you got it, and lets you launch or safely clean them up.

**Architecture:** Python package `clonebook` (src layout). Pure modules (`paths`, `store`, `scan`, `describe`, `launch`, `hook`) are unit-tested; `cli` wires them; `server` serves a single self-contained `ui.html` on 127.0.0.1. Per-OS behaviour lives only in `paths.py` and `launch.py`, and both take an explicit `system` argument so all three OSes are testable on any machine.

**Tech Stack:** Python ≥ 3.9 standard library only at runtime; pytest for tests (dev only); GitHub Actions; PyPI.

**Spec:** `docs/superpowers/specs/2026-12-08-clonebook-design.md` (moved into the new repo in Task 1).

## Global Constraints

- Runtime: Python ≥ 3.9, standard library only. `pyproject.toml` `dependencies = []`.
- Must work on Windows 10+, macOS 12+, mainstream Linux; per-OS code only in `paths.py` / `launch.py`.
- No network except the public GitHub API for descriptions; `--offline` disables it.
- Never delete, move or modify the user's repos. Never edit shell profiles. Only git config touched: global `init.templateDir`, via `clonebook hook install|uninstall`.
- Dashboard binds 127.0.0.1 only; POSTs require `X-Token`; Host must be `127.0.0.1`/`localhost`; actions accept only ids present in the store; run command comes from the scan, never the request.
- Store writes are atomic (temp file + `os.replace`).
- Status thresholds: Active ≤ 30 days, Idle ≤ 180 days, Forgotten older.
- Scan default: home dir, depth 6, never follow symlinks.
- Repo location: `~/Projects/clonebook`, git repo, MIT licence. Nothing pushed/published without the user's confirmation.

## Review Focus

1. **Paths with spaces, quotes, unicode** (`My Repos/it's-ñ`) — launch commands must still open the right folder on all three OSes. → test in Task 7.
2. **Store written by the git hook while the dashboard is open, or a corrupt store file** — notes must never be lost; corrupt JSON is backed up to `store.json.corrupt-<ts>` and a fresh store starts with a warning, no crash. → tests in Task 3.
3. **Odd repos**: no commits, detached HEAD, no upstream, non-GitHub or SSH remotes, `.git` as a file (worktree/submodule) — scan must not crash and must still list them. → tests in Task 4.
4. **Hostile home dirs**: permission-denied folders and symlink loops — scan completes. → test in Task 4.
5. **GitHub API offline / rate-limited (403)** — summary silently falls back to README; no stack trace. → test in Task 5.

---

### Task 1: Project scaffold + CLI entry point

**Files:**
- Create in `~/Projects/clonebook/`: `pyproject.toml`, `src/clonebook/__init__.py`, `src/clonebook/__main__.py`, `src/clonebook/cli.py`, `tests/test_cli.py`, `.gitignore`, `LICENSE` (MIT)
- Move: the spec and this plan into `docs/superpowers/{specs,plans}/`

**Interfaces:**
- Produces: `clonebook.__version__ = "0.1.0"`; `cli.main(argv: list[str] | None = None) -> int`; console script `clonebook = clonebook.cli:main`; `cli.build_parser() -> argparse.ArgumentParser` (later tasks add subcommands here).

- [ ] **Step 1:** `mkdir ~/Projects/clonebook && cd ~/Projects/clonebook && git init`; move spec + plan in; `python3 -m venv .venv && .venv/bin/pip install -e . pytest` (after Step 4 files exist).
- [ ] **Step 2: Write the failing test**

```python
def test_version(capsys):
    from clonebook.cli import main
    assert main(["--version"]) == 0
    assert "0.1.0" in capsys.readouterr().out
```

- [ ] **Step 3:** Run `pytest tests/test_cli.py -v` → FAIL (module not found).
- [ ] **Step 4:** Implement `pyproject.toml` (setuptools, `requires-python = ">=3.9"`, `dependencies = []`, package-data includes `ui.html` and `hook_template/*`), `cli.main` with argparse `--version` (catch the `SystemExit` argparse raises and return its code).
- [ ] **Step 5:** `pytest -v` → PASS; `python -m clonebook --version` prints `clonebook 0.1.0`.
- [ ] **Step 6:** Commit `chore: scaffold clonebook package`.

### Task 2: Per-OS paths and skip rules

**Files:** Create `src/clonebook/paths.py`, `tests/test_paths.py`

**Interfaces:**
- Produces:
  - `data_dir(system: str | None = None, env: Mapping | None = None, home: Path | None = None) -> Path` — `system` is a `platform.system()` value (`"Darwin"|"Windows"|"Linux"`); env `CLONEBOOK_HOME` overrides everything.
  - `default_roots(home: Path) -> list[Path]` → `[home]`.
  - `skip_names(system: str) -> frozenset[str]` — directory names never descended.
  - `skip_paths(home: Path, system: str) -> list[Path]` — absolute subtrees never descended.

- [ ] **Step 1: Failing tests**

```python
def test_data_dir_per_os(tmp_path):
    assert data_dir("Darwin", {}, tmp_path) == tmp_path/"Library/Application Support/clonebook"
    assert data_dir("Linux", {}, tmp_path) == tmp_path/".local/share/clonebook"
    assert data_dir("Linux", {"XDG_DATA_HOME": "/x"}, tmp_path) == Path("/x/clonebook")
    assert data_dir("Windows", {"APPDATA": "C:/U/AppData/Roaming"}, tmp_path) == Path("C:/U/AppData/Roaming/clonebook")
    assert data_dir("Linux", {"CLONEBOOK_HOME": "/cb"}, tmp_path) == Path("/cb")

def test_skips():
    assert {"node_modules", ".venv", "venv", ".cache", "__pycache__", "site-packages"} <= skip_names("Linux")
    assert "Library" in skip_names("Darwin") and "AppData" in skip_names("Windows")
    sp = skip_paths(Path("/h"), "Darwin")
    assert Path("/h/.claude/plugins") in sp and Path("/h/.vscode/extensions") in sp
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement; also skip `.Trash`, `$RECYCLE.BIN`, `.npm`, `.cargo`, `.rustup`, `.gradle`, `.m2`, `.pyenv`, `.nvm`, `Pictures`, `Movies`, `Music`, and `~/go/pkg`. **Step 4:** Run → PASS. **Step 5:** Commit `feat: per-OS data dir and skip rules`.

### Task 3: Store

**Files:** Create `src/clonebook/store.py`, `tests/test_store.py`

**Interfaces:**
- Produces:
  - `normalize_remote(url: str | None) -> str | None` — `git@github.com:Foo/Bar.git`, `https://github.com/Foo/Bar`, `ssh://git@github.com/Foo/Bar.git`, `https://github.com/foo/bar/` → `"github.com/foo/bar"`; empty/unparseable → `None`.
  - `repo_id(remote: str | None, path: Path) -> str` → `normalize_remote(remote)` or `"path:" + sha1(str(path.resolve()))[:12]`.
  - `class Store`: `Store(file: Path)`; `.load() -> None`; `.save() -> None` (atomic); `.repos: dict[str, dict]`; `.upsert(rid: str, **fields) -> dict`; `.find(query: str) -> tuple[str, dict] | None` (by id, exact path, or unique case-insensitive folder name).
  - `upsert` rules: sets `added` (ISO-8601 UTC ending `Z`) on first insert; never overwrites non-empty `why`/`source_url`/`source_label`/`tags` with empty values; `summary` overwritten only when the new `summary_from` ranks ≥ old (`user > assistant > github > readme`); reloads from disk before applying and saves after.
  - Entry fields exactly as the spec's JSON.

- [ ] **Step 1: Failing tests**

```python
def test_normalize():
    for u in ["git@github.com:Foo/Bar.git", "https://github.com/Foo/Bar", "ssh://git@github.com/Foo/Bar.git", "https://github.com/foo/bar/"]:
        assert normalize_remote(u) == "github.com/foo/bar"
    assert normalize_remote("https://gitlab.com/a/b.git") == "gitlab.com/a/b"
    assert normalize_remote("") is None

def test_upsert_keeps_notes(tmp_path):
    s = Store(tmp_path/"s.json"); s.load()
    s.upsert("github.com/a/b", path="/x", why="try it", summary="from readme", summary_from="readme")
    s.upsert("github.com/a/b", path="/y", why="", summary="gh desc", summary_from="github")
    r = Store(tmp_path/"s.json"); r.load(); e = r.repos["github.com/a/b"]
    assert (e["why"], e["path"], e["summary"]) == ("try it", "/y", "gh desc") and e["added"].endswith("Z")

def test_two_writers_do_not_clobber(tmp_path):
    a, b = Store(tmp_path/"s.json"), Store(tmp_path/"s.json"); a.load(); b.load()
    a.upsert("x", why="A"); b.upsert("y", why="B")
    c = Store(tmp_path/"s.json"); c.load(); assert set(c.repos) == {"x", "y"}

def test_corrupt_store_is_backed_up(tmp_path):
    f = tmp_path/"s.json"; f.write_text("{not json")
    s = Store(f); s.load()
    assert s.repos == {} and list(tmp_path.glob("s.json.corrupt-*"))
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS. **Step 5:** Commit `feat: atomic JSON store with stable repo ids`.

### Task 4: Scanner

**Files:** Create `src/clonebook/scan.py`, `tests/conftest.py` (fixtures `make_git_repo(path, remote=None, commits=1)` using real `git`, and `tree` building the layout below), `tests/test_scan.py`. Port `detect_run` from `mac-inventory/inventory.py`.

**Interfaces:**
- Consumes: `paths.skip_names`, `paths.skip_paths`.
- Produces:
  - `find_repos(roots: list[Path], max_depth: int = 6, system: str | None = None, home: Path | None = None) -> list[tuple[Path, str]]` — `(path, "git"|"zip")`; never follows symlinks; ignores `PermissionError`; doesn't descend into a found repo; `.git` may be a dir **or** a file.
  - `looks_like_zip(p: Path) -> bool` — name matches `^.+-(main|master|v?\d+(\.\d+)*)$` **or** (a `README*` present and any of `package.json, pyproject.toml, requirements.txt, setup.py, Cargo.toml, go.mod, Makefile, *.sln`). Applied only under `home/Downloads`, `home/Desktop`, `home/Documents` and configured roots other than `home`.
  - `repo_facts(p: Path, kind: str, now: float | None = None) -> dict` with keys `remote, last_commit, last_touched, dirty, ahead, behind, has_upstream, size, run, status`; every git call tolerates failure (no commits / detached HEAD / no upstream → `None`/`False`).
  - `detect_run(p: Path) -> str` — mac-inventory rules plus `Cargo.toml` → `cargo run`, `go.mod` → `go run .`.
  - `status_for(ts: float | None, now: float) -> str` → `active|idle|forgotten`.

- [ ] **Step 1: Failing tests** — `tree` fixture (as `home`): `proj/a` (git, remote `git@github.com:o/a.git`), `proj/a/vendor/b` (git, NOT listed), `Downloads/tool-main/README.md`, `Downloads/notes/` (no manifest, not listed), `proj/node_modules/c` (git, skipped), `proj/empty` (`git init`, no commits), `proj/wt` (`.git` is a file), symlink `proj/loop -> ..`, and `proj/locked` (chmod 000; skip that part on Windows).

```python
def test_find(tree):
    got = {(p.name, k) for p, k in find_repos([tree], system="Linux", home=tree)}
    assert got == {("a", "git"), ("empty", "git"), ("wt", "git"), ("tool-main", "zip")}

def test_facts_on_empty_repo(tree):
    f = repo_facts(tree/"proj/empty", "git")
    assert f["last_commit"] is None and f["has_upstream"] is False and f["status"] in {"active", "idle", "forgotten"}

def test_status_thresholds():
    d = 86400
    assert [status_for(1000*d - x*d, 1000*d) for x in (5, 100, 400)] == ["active", "idle", "forgotten"]

def test_detect_run(tmp_path):
    (tmp_path/"package.json").write_text('{"scripts":{"dev":"vite"}}'); (tmp_path/"pnpm-lock.yaml").touch()
    assert detect_run(tmp_path) == "pnpm install && pnpm run dev"
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement (size via an `os.scandir` walk with `follow_symlinks=False`, not `du`, so Windows works). **Step 4:** Run → PASS; time `find_repos([Path.home()])` on this Mac and note it (target < 30 s). **Step 5:** Commit `feat: cross-platform repo scanner`.

### Task 5: Plain-words descriptions

**Files:** Create `src/clonebook/describe.py`, `tests/test_describe.py`

**Interfaces:**
- Produces:
  - `readme_summary(p: Path, max_chars: int = 200) -> str` — first paragraph of `README(.md|.rst|.txt)` that isn't a heading, badge/image line, HTML block or table; markdown links/emphasis reduced to text; truncated on a word boundary with `…`.
  - `github_description(norm_remote: str, cache: dict, offline: bool = False, fetch: Callable[[str], dict] = urllib_fetch) -> str | None` — only for `github.com/…`; GET `https://api.github.com/repos/{owner}/{name}` (5 s timeout, `User-Agent: clonebook`); returns `description` plus ` · topics: a, b` when present; caches hits and misses for 7 days in `cache`; any exception → `None`.
  - `describe(p: Path, norm_remote: str | None, cache: dict, offline: bool, fetch=urllib_fetch) -> tuple[str, str]` → `(summary, summary_from)`, GitHub before README; `("", "")` if neither.

- [ ] **Step 1: Failing tests**

```python
def test_readme_skips_noise(tmp_path):
    (tmp_path/"README.md").write_text('# Title\n\n[![ci](x)](y)\n<p align="center"><img src=x></p>\n\nA [fast](u) tool for **things**.\n')
    assert readme_summary(tmp_path) == "A fast tool for things."

def test_github_errors_fall_back_to_readme(tmp_path):
    def boom(url): raise OSError("HTTP 403 rate limited")
    (tmp_path/"README.md").write_text("Does stuff.")
    assert github_description("github.com/o/r", {}, fetch=boom) is None
    assert describe(tmp_path, "github.com/o/r", {}, offline=False, fetch=boom) == ("Does stuff.", "readme")
    assert describe(tmp_path, "github.com/o/r", {}, offline=True) == ("Does stuff.", "readme")

def test_github_used_when_available(tmp_path):
    fetch = lambda url: {"description": "Agent thing", "topics": ["ai"]}
    assert describe(tmp_path, "github.com/o/r", {}, False, fetch) == ("Agent thing · topics: ai", "github")
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement; the CLI persists the cache at `data_dir()/gh-cache.json`. **Step 4:** Run → PASS. **Step 5:** Commit `feat: plain-words summaries from GitHub or README`.

### Task 6: Core + CLI commands

**Files:** Create `src/clonebook/core.py`, `tests/test_core.py`; modify `src/clonebook/cli.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: Tasks 2–5.
- Produces (`core.py`, shared by CLI and server):
  - `load_config() -> dict` / `save_config(cfg: dict)` — `data_dir()/config.json`, shape `{"roots": [str], "editor": str|None, "terminal": str|None, "hook_previous_template": str|None}`.
  - `scan_all(store: Store, roots: list[Path], offline: bool) -> list[dict]` — upserts every found repo (`added_via="scan"` only on first sight), fills `summary` when empty, returns rows = store entry ∪ `repo_facts` ∪ `{"id", "gone", "safe_to_delete", "unsafe_reason"}`; store entries whose path is missing appear with `gone=True`; writes rows to `data_dir()/last_scan.json`.
  - `safe_to_delete(facts: dict) -> tuple[bool, str]` — `(True, "")` only if `kind == "git"`, `dirty == 0`, `ahead in (0, None)` and `has_upstream`; else first matching reason: `"N uncommitted files"`, `"N unpushed commits"`, `"no upstream — local work may exist"`, `"ZIP download — no tracked copy on GitHub"`.
  - `record(store: Store, path: Path, via: str, source_url: str = "", why: str = "", summary: str = "", source_label: str = "", tags: Sequence[str] = ()) -> dict`.
- CLI: `scan`, `list [--needs-why|--idle|--zip] [--json]` (`--json` prints exactly one JSON array), `record <path> [--via] [--from] [--why] [--summary] [--label]`, `note <name|path|id> [--why] [--from] [--label] [--tag ...]`, `clone <url> [dest] [--from] [--why]`, `roots list|add|remove`, global `--offline`.
- `clone` runs `git clone`, then `record(..., via="cli")`; if stdin is a TTY and no `--why`, prompts `Why are you grabbing this? (Enter to skip): `.

- [ ] **Step 1: Failing tests** (`cb_home` fixture sets `CLONEBOOK_HOME` to a tmp dir; `tree` from Task 4):

```python
def test_scan_note_list(tree, cb_home, capsys):
    assert main(["--offline", "roots", "add", str(tree)]) == 0
    assert main(["--offline", "scan"]) == 0
    assert main(["note", "a", "--why", "try later", "--from", "https://instagram.com/reel/x"]) == 0
    capsys.readouterr()
    assert main(["list", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    a = next(r for r in rows if Path(r["path"]).name == "a")
    assert a["why"] == "try later" and a["source_url"] == "https://instagram.com/reel/x"

def test_note_unknown_repo_fails(cb_home):
    assert main(["note", "does-not-exist", "--why", "x"]) == 1

def test_safe_to_delete():
    assert safe_to_delete({"kind": "git", "dirty": 0, "ahead": 0, "has_upstream": True}) == (True, "")
    assert safe_to_delete({"kind": "git", "dirty": 2, "ahead": 0, "has_upstream": True}) == (False, "2 uncommitted files")
    assert safe_to_delete({"kind": "git", "dirty": 0, "ahead": None, "has_upstream": False})[0] is False
    assert safe_to_delete({"kind": "zip", "dirty": None, "ahead": None, "has_upstream": False})[1].startswith("ZIP")
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS. **Step 5:** Commit `feat: scan/list/record/note/clone/roots commands`.

### Task 7: Launching (per OS)

**Files:** Create `src/clonebook/launch.py`, `tests/test_launch.py`

**Interfaces:**
- Produces:
  - `class LaunchError(Exception)`.
  - `build(action: str, path: Path, run_cmd: str = "", system: str | None = None, which: Callable = shutil.which, env: Mapping = os.environ, editor: str | None = None, terminal: str | None = None) -> list[str]` — argv for `folder|editor|terminal|run`; raises `LaunchError` when nothing suitable exists.
  - `launch(action: str, path: Path, run_cmd: str = "", **cfg) -> str` — runs `build(...)` via `subprocess.Popen` (Windows `folder` uses `os.startfile`); returns a human message.
- Rules: spec table. macOS terminal/run → `["osascript", "-e", 'tell application "Terminal" to do script "<S>"', "-e", 'tell application "Terminal" to activate']` where `S` = `"cd " + shlex.quote(path) + (" && " + run_cmd if run_cmd else "")` with `\` → `\\` and `"` → `\"`. Windows → `[wt, "-d", path, "cmd", "/k", run_cmd]` when `wt` on PATH, else `["cmd", "/c", "start", "", "/D", path, "cmd", "/k", run_cmd]` (omit `/k cmd` part for plain terminal). Linux → `terminal`/`$TERMINAL`, then `x-terminal-emulator`, `gnome-terminal --working-directory=<p> -- bash -lc "<cmd>; exec bash"`, `konsole --workdir <p> -e bash -lc …`, `xterm -e bash -lc "cd <q> && <cmd>; exec bash"`. Editor: `editor` setting, else first of `code, cursor, zed, subl` on PATH → `[that, path]`.

- [ ] **Step 1: Failing tests** (argv only, nothing executed):

```python
P = Path("/tmp/My Repos/it's-ñ")

def test_mac_run_roundtrips_quotes():
    argv = build("run", P, "npm run dev", system="Darwin", which=lambda x: None)
    lit = re.search(r'do script "(.*)"$', argv[2]).group(1).replace('\\"', '"').replace("\\\\", "\\")
    assert shlex.split(lit) == ["cd", str(P), "&&", "npm", "run", "dev"]

def test_linux_gnome():
    which = lambda x: "/usr/bin/gnome-terminal" if x == "gnome-terminal" else None
    argv = build("terminal", P, system="Linux", which=which, env={})
    assert argv[:2] == ["/usr/bin/gnome-terminal", f"--working-directory={P}"]

def test_windows_wt():
    argv = build("run", P, "npm run dev", system="Windows", which=lambda x: "wt.exe" if x == "wt" else None, env={})
    assert argv[:3] == ["wt.exe", "-d", str(P)] and argv[-1] == "npm run dev"

def test_no_editor_raises():
    with pytest.raises(LaunchError):
        build("editor", P, system="Linux", which=lambda x: None, env={})
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS. **Step 5:** Commit `feat: per-OS launch commands`.

### Task 8: git clone hook

**Files:** Create `src/clonebook/hook.py`, `src/clonebook/hook_template/post-checkout`, `tests/test_hook.py`; modify `cli.py` (`hook install|uninstall|status`)

**Interfaces:**
- Consumes: `core.load_config/save_config`, `paths.data_dir`.
- Produces: `install() -> str`, `uninstall() -> str`, `status() -> dict` (`{"installed": bool, "template_dir": str | None, "previous": str | None}`).
- Template dir: `data_dir()/git-template`. Install: read `git config --global init.templateDir`; if set and not ours, copy its contents into ours, rename any `hooks/post-checkout` to `hooks/post-checkout.chained`, store the old value in config `hook_previous_template`; then set `init.templateDir` to ours. Uninstall restores the old value or `--unset`s. Idempotent.
- Hook script behaviour: if `hooks/post-checkout.chained` exists, run it with the same args and remember its exit code; if `$1` is forty zeros (fresh clone), run `clonebook record --via git-hook "$(pwd)"` in the background with output discarded, only if `command -v clonebook` succeeds; exit with the chained hook's code, else 0. Written with LF endings, mode 0o755.

- [ ] **Step 1: Failing tests** (`tmp_env` fixture: tmp `HOME`, `GIT_CONFIG_GLOBAL` pointing to a tmp file, `CLONEBOOK_HOME` tmp, and a fake `clonebook` shim first on `PATH` that appends `"$@"` to `shim.log`; `wait_for` polls up to 5 s):

```python
def test_clone_records(tmp_env):
    hook.install()
    bare = tmp_env.make_bare("src.git")
    subprocess.run(["git", "clone", str(bare), str(tmp_env.root/"dst")], check=True, env=tmp_env.env)
    wait_for(lambda: "record --via git-hook" in tmp_env.log())
    assert "dst" in tmp_env.log()

def test_git_init_does_not_record(tmp_env):
    hook.install()
    r = tmp_env.root/"mine"; subprocess.run(["git", "init", str(r)], check=True, env=tmp_env.env)
    tmp_env.commit(r); subprocess.run(["git", "-C", str(r), "checkout", "-b", "x"], check=True, env=tmp_env.env)
    time.sleep(1); assert tmp_env.log() == ""

def test_uninstall_restores_previous(tmp_env):
    tmp_env.git_config("init.templateDir", "/old")
    hook.install(); hook.uninstall()
    assert tmp_env.git_config_get("init.templateDir") == "/old"
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS (Windows CI runs the hook via Git Bash). **Step 5:** Commit `feat: git clone hook via init.templateDir`.

### Task 9: Dashboard server + UI

**Files:** Create `src/clonebook/server.py`, `src/clonebook/ui.html`, `tests/test_server.py`; modify `cli.py` (`ui [--no-scan] [--port N] [--no-open]`, `html [-o file]`)

**Interfaces:**
- Consumes: `core.scan_all`, `core.record`, `Store`, `launch.launch`, `launch.LaunchError`.
- Produces:
  - `render(rows: list[dict], token: str | None) -> str` — fills `/*__DATA__*/null` and `/*__TOKEN__*/null` in `ui.html`; `</` escaped as `<\/`.
  - `make_server(store: Store, rows_provider: Callable[[], list[dict]], token: str, port: int = 0) -> ThreadingHTTPServer` — rows cached in memory; `/api/rescan` refreshes them.
- Routes: `GET /` → page; `GET /api/repos` → rows; `POST /api/note {id, why?, source_url?, source_label?, tags?}` (`summary_from` unchanged); `POST /api/launch {id, action}`; `POST /api/rescan`; `POST /api/dismiss {id, dismissed}`. Wrong token/host → 403; unknown id → 404; `LaunchError` → 400 with its message.
- UI (port and restyle `mac-inventory/template.html`): header with counts and total reclaimable size; filter chips `Needs a why` (default while any repo lacks one), `Forgotten`, `Large (>500 MB)`, `ZIP downloads`, `Gone`, `Safe to delete`; search (`/` focuses); per repo: name + summary; why + source link, inline-editable, saved on blur/Enter; status pill + last touched; size; ✅/⚠️ safe-to-delete with reason; buttons Run (label shows the command), Code, Terminal, Folder, GitHub. With `token == null` (static export) hide edit and launch controls.

- [ ] **Step 1: Failing tests** (`srv` fixture: store with one known repo `KNOWN` whose row has `run == "npm run dev"`, server on port 0 in a thread; helpers `get`/`post` via `http.client`, sending the token unless `token=None`):

```python
def test_post_requires_token(srv):   assert post(srv, "/api/note", {"id": KNOWN, "why": "x"}, token=None).status == 403
def test_bad_host_rejected(srv):     assert get(srv, "/", host="evil.example").status == 403
def test_unknown_id(srv):            assert post(srv, "/api/launch", {"id": "nope", "action": "folder"}).status == 404

def test_run_uses_scanned_command(srv, monkeypatch):
    calls = []
    monkeypatch.setattr("clonebook.server.launch", lambda a, p, run_cmd="", **k: calls.append(run_cmd) or "ok")
    post(srv, "/api/launch", {"id": KNOWN, "action": "run", "run_cmd": "rm -rf /"})
    assert calls == ["npm run dev"]

def test_note_persists(srv, store):
    post(srv, "/api/note", {"id": KNOWN, "why": "demo"}); store.load()
    assert store.repos[KNOWN]["why"] == "demo"

def test_render_escapes_script_close():
    assert "</script><script>" not in render([{"name": "</script><script>"}], "t")
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement server, then `ui.html`. **Step 4:** Run → PASS. **Step 5: Manual check:** `clonebook ui` on this Mac — tag a repo, use Folder/Code/Terminal on a path containing a space, check light and dark; take a screenshot for the README. **Step 6:** Commit `feat: local dashboard with notes and launch`.

### Task 10: Assistant capture path

**Files:** Create `skills/clonebook/SKILL.md`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `docs/AGENTS-snippet.md`

**Interfaces:** Consumes CLI `record` flags from Task 6.

- [ ] **Step 1:** Write `SKILL.md` (`name: clonebook`; description triggers when the user asks to clone, install or download a GitHub repo). Body: after cloning, run `clonebook record "<path>" --via assistant --from "<link the user shared, if any>" --label "<where, e.g. @creator reel>" --why "<the user's stated reason, in their words>" --summary "<one plain sentence>"`; omit flags you don't know, never invent a reason; if `clonebook` isn't on PATH, mention once how to install it and carry on.
- [ ] **Step 2:** Plugin + marketplace manifests (plugin `clonebook`, source `./`); `docs/AGENTS-snippet.md` with the same instruction for other assistants.
- [ ] **Step 3: Verify:** `claude plugin marketplace add ./` + `claude plugin details clonebook` shows 1 skill; in a scratch session ask Claude to clone a small public repo "I saw in this reel <url>", then `clonebook list --json` shows `added_via: "assistant"` and that `source_url`. Remove the local marketplace afterwards.
- [ ] **Step 4:** Commit `feat: Claude Code skill + AGENTS snippet for assistant capture`.

### Task 11: CI, README, dogfood, release prep

**Files:** Create `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `README.md`, `docs/screenshot.png`; modify `pyproject.toml` (urls, classifiers, readme)

- [ ] **Step 1:** CI matrix `ubuntu-latest, macos-latest, windows-latest` × Python `3.9, 3.13`: `pip install -e . pytest && pytest -v`. Release workflow on tag `v*`: build + PyPI trusted publishing.
- [ ] **Step 2: Dogfood** on this Mac: `clonebook scan`, then `clonebook note` each of the 9 reel repos with `--from <reel URL>`, `--label "@creator reel"` and a one-line why; check them in the dashboard; record scan time.
- [ ] **Step 3:** README: one-line pitch, screenshot, install (`pipx install clonebook` / `uv tool install clonebook`), 60-second quick start (`scan`, `ui`, `hook install`), the four capture paths, privacy section (what touches the network, what it changes on your machine, how to undo `hook install`), Claude plugin install, FAQ.
- [ ] **Step 4:** `python -m build`, then install the wheel with `pipx install dist/*.whl --force` → `clonebook --version` works; uninstall afterwards if it shadows the dev install.
- [ ] **Step 5:** Commit `docs: README, CI, release workflow`.
- [ ] **Step 6: STOP — ask the user** before installing `gh`, creating the public GitHub repo (account and name), pushing, and publishing to PyPI.
