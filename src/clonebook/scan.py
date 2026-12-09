"""Find downloaded repositories (git clones and ZIP downloads) and gather facts."""
from __future__ import annotations

import json
import os
import platform
import re
import time
from pathlib import Path

from . import gitsafe
from .paths import skip_names, skip_paths, venv_python

# GitHub ZIP folders end in -main, -master or a dotted version (-1.2, -v2.0.1);
# "taxes-2023" is not one.
_ZIP_NAME = re.compile(r"^.+-(main|master|v?\d+(\.\d+)+)$")
_MANIFESTS = ("package.json", "pyproject.toml", "requirements.txt", "setup.py",
              "Cargo.toml", "go.mod", "Makefile")
_ZIP_DIRS = ("Downloads", "Desktop", "Documents")
_DAY = 86400
_MTIME_FILE_LIMIT = 4000
_SIZE_MAX_ENTRIES = 200_000
_SIZE_MAX_SECONDS = 5.0


def looks_like_zip(p: Path) -> bool:
    """Heuristic: does this directory look like an extracted GitHub ZIP download?"""
    if _ZIP_NAME.match(p.name):
        return True
    try:
        names = [e.name for e in os.scandir(p)]
    except OSError:
        return False
    if not any(n.upper().startswith("README") for n in names):
        return False
    return any(n in _MANIFESTS or n.endswith(".sln") for n in names)


def find_repos(
    roots: list[Path],
    max_depth: int = 6,
    system: str | None = None,
    home: Path | None = None,
    progress=None,
) -> list[tuple[Path, str]]:
    """Return (path, "git"|"zip") for every repo found under roots.

    Hidden (dot) folders are not searched unless they are themselves a root.
    progress, if given, is called as progress(root, repos_found_so_far).
    """
    system = system if system is not None else platform.system()
    home = home if home is not None else Path.home()
    skipped_names = skip_names(system)
    skipped_paths = set(skip_paths(home, system))
    zone_roots = {home / d for d in _ZIP_DIRS} | {Path(r) for r in roots if Path(r) != home}
    root_set = {Path(r) for r in roots}

    found: list[tuple[Path, str]] = []
    seen: set[Path] = set()
    for root in roots:
        root = Path(root)
        in_zone = any(root == z or z in root.parents for z in zone_roots)
        stack = [(root, 0, in_zone)]
        while stack:
            path, depth, zone = stack.pop()
            if path in seen:
                continue
            seen.add(path)
            try:
                entries = list(os.scandir(path))
            except OSError:
                continue
            if any(e.name == ".git" for e in entries):
                found.append((path, "git"))
                if progress:
                    progress(root, len(found))
                continue
            if zone and looks_like_zip(path):
                found.append((path, "zip"))
                if progress:
                    progress(root, len(found))
                continue
            if depth >= max_depth:
                continue
            for e in entries:
                try:
                    if not e.is_dir(follow_symlinks=False):
                        continue
                except OSError:
                    continue
                child = path / e.name
                if e.name in skipped_names or child in skipped_paths:
                    continue
                if e.name.startswith(".") and child not in root_set:
                    continue
                stack.append((child, depth + 1, zone or child in zone_roots))
    return sorted(found)


def status_for(ts: float | None, now: float) -> str:
    if ts is None:
        return "forgotten"
    age = now - ts
    if age <= 30 * _DAY:
        return "active"
    if age <= 180 * _DAY:
        return "idle"
    return "forgotten"


def detect_run(p: Path, system: str | None = None) -> str:
    """Best-effort guess at how to start a repo. Returns a shell command or ''."""
    pj = p / "package.json"
    if pj.exists():
        try:
            scripts = json.loads(pj.read_text(encoding="utf-8", errors="replace")).get("scripts", {})
        except Exception:
            scripts = {}
        target = next((s for s in ("dev", "start", "serve") if s in scripts), None)
        if target:
            pm = ("pnpm" if (p / "pnpm-lock.yaml").exists() else "yarn" if (p / "yarn.lock").exists()
                  else "bun" if (p / "bun.lockb").exists() or (p / "bun.lock").exists() else "npm")
            install = "" if (p / "node_modules").exists() else f"{pm} install && "
            return f"{install}{pm} run {target}"
    for c in ("compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml"):
        if (p / c).exists():
            return "docker compose up"
    mk = p / "Makefile"
    if mk.exists():
        m = re.search(r"^(run|dev|start|serve):", mk.read_text(encoding="utf-8", errors="replace"), re.M)
        if m:
            return f"make {m.group(1)}"
    if (p / "Cargo.toml").exists():
        return "cargo run"
    if (p / "go.mod").exists():
        return "go run ."
    for f in ("server.py", "app.py", "main.py"):
        if (p / f).exists():
            rels = (venv_python(Path(d), system) for d in ("venv", ".venv"))
            fallback = "python" if (system or platform.system()) == "Windows" else "python3"
            py = next((str(r) for r in rels if (p / r).exists()), fallback)
            if "streamlit" in (p / f).read_text(encoding="utf-8", errors="replace")[:4000]:
                return f"{py} -m streamlit run {f}"
            return f"{py} {f}"
    if (p / "index.html").exists():
        system = system or platform.system()
        if system == "Darwin":
            return "open index.html"
        if system == "Windows":
            return 'start "" index.html'
        return "xdg-open index.html"
    return ""


def _git(p: Path, *args: str) -> str | None:
    """Run git in p (hardened, read-only); stripped stdout, or None on failure."""
    return gitsafe.output(p, *args)


_AHEAD = re.compile(r"\bahead (\d+)")


def _unpushed_branches(p: Path) -> list[dict] | None:
    """Local branches whose commits may exist only here; None if git couldn't tell."""
    r = gitsafe.run(p, "for-each-ref",
                    "--format=%(refname:short)%09%(upstream)%09%(upstream:track)", "refs/heads")
    if r is None or r.returncode != 0:
        return None
    result = []
    for line in r.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) != 3 or not parts[0]:
            continue
        name, upstream, track = parts
        if not upstream:
            why = "no upstream"
        elif "gone" in track:
            why = "upstream branch is gone"
        else:
            m = _AHEAD.search(track)
            if not m:
                continue
            n = int(m.group(1))
            why = f"{n} unpushed commit" + ("s" if n != 1 else "")
        result.append({"branch": name, "why": why})
    return result


def _int(s: str | None) -> int | None:
    try:
        return int(s) if s else None
    except ValueError:
        return None


def _dir_size(p: Path, skipped: frozenset = frozenset(),
              max_entries: int = _SIZE_MAX_ENTRIES,
              max_seconds: float = _SIZE_MAX_SECONDS) -> tuple[int, bool]:
    """(bytes, approximate). Approximate means "at least": heavy dependency folders
    (node_modules, .venv, ...) were not counted, or the walk hit its time/entry cap."""
    total, count, approx = 0, 0, False
    deadline = time.monotonic() + max_seconds
    stack = [p]
    while stack:
        if count >= max_entries or time.monotonic() > deadline:
            return total, True
        try:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    count += 1
                    if count >= max_entries:
                        return total, True
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if e.name in skipped:
                                approx = True
                            else:
                                stack.append(Path(e.path))
                        else:
                            total += e.stat(follow_symlinks=False).st_size
                    except OSError:
                        pass
        except OSError:
            pass
    return total, approx


def _newest_mtime(p: Path, skipped: frozenset[str]) -> float | None:
    newest = None
    count = 0
    stack = [p]
    while stack and count < _MTIME_FILE_LIMIT:
        try:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if e.name != ".git" and e.name not in skipped:
                                stack.append(Path(e.path))
                            continue
                        m = e.stat(follow_symlinks=False).st_mtime
                    except OSError:
                        continue
                    count += 1
                    if newest is None or m > newest:
                        newest = m
                    if count >= _MTIME_FILE_LIMIT:
                        break
        except OSError:
            pass
    return newest


def repo_facts(p: Path, kind: str, now: float | None = None) -> dict:
    """Gather facts about one repo. Never raises; unknown values are None."""
    now = now if now is not None else time.time()
    p = Path(p)
    facts = {"remote": None, "last_commit": None, "last_touched": None, "dirty": None,
             "ahead": None, "behind": None, "has_upstream": False,
             "unpushed_branches": None, "stashes": None, "submodules": False,
             "size": 0, "size_approx": False, "run": "", "status": "forgotten"}
    try:
        skipped = skip_names(platform.system())
        mtime = _newest_mtime(p, skipped)
        mine = None
        if kind == "git":
            facts["remote"] = _git(p, "remote", "get-url", "origin") or None
            facts["last_commit"] = _int(_git(p, "log", "-1", "--format=%ct"))
            email = _git(p, "config", "user.email")
            if email:
                mine = _int(_git(p, "log", "-1", "--format=%ct", "--fixed-strings",
                                 f"--author={email}"))
            # Submodule status would run git (and its config) inside each submodule.
            facts["submodules"] = (p / ".gitmodules").exists()
            sub = ("--ignore-submodules=all",) if facts["submodules"] else ()
            porcelain = _git(p, "status", "--porcelain", *sub)
            if porcelain is not None:
                facts["dirty"] = len([ln for ln in porcelain.splitlines() if ln.strip()])
            counts = (_git(p, "rev-list", "--left-right", "--count", "HEAD...@{u}") or "").split()
            if len(counts) == 2 and _int(counts[0]) is not None and _int(counts[1]) is not None:
                facts["ahead"], facts["behind"] = int(counts[0]), int(counts[1])
                facts["has_upstream"] = True
            facts["unpushed_branches"] = _unpushed_branches(p)
            stash = _git(p, "stash", "list")
            if stash is not None:
                facts["stashes"] = len([ln for ln in stash.splitlines() if ln.strip()])
        touched = [t for t in (mine, mtime) if t is not None]
        facts["last_touched"] = max(touched) if touched else None
        facts["size"], facts["size_approx"] = _dir_size(p, skipped)
        facts["run"] = detect_run(p)
        facts["status"] = status_for(facts["last_touched"], now)
    except Exception:
        pass
    return facts
