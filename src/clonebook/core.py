"""Shared logic for the CLI, the web dashboard and the git hook."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Sequence

from clonebook import gitsafe
from clonebook.describe import describe, github_description
from clonebook.paths import data_dir, default_roots
from clonebook.scan import find_repos, repo_facts
from clonebook.store import Store, atomic_write_text, repo_id, normalize_remote

_URL_USERINFO = re.compile(r"^([a-z][a-z0-9+.-]*://)[^/@]*@", re.I)


def strip_credentials(url: str | None) -> str | None:
    """Drop any `user:pass@` from a scheme:// remote URL."""
    if not url:
        return url
    return _URL_USERINFO.sub(r"\1", url)


def store_path() -> Path:
    return data_dir() / "store.json"


def open_store() -> Store:
    s = Store(store_path())
    s.load()
    return s


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def _write_json(path: Path, data) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False))


class ConfigError(OSError):
    """config.json exists but can't be read; refuse to overwrite it."""


def load_config(strict: bool = False) -> dict:
    """The settings dict. strict: raise ConfigError if config.json is unreadable."""
    path = data_dir() / "config.json"
    if strict:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            return {}
        try:
            cfg = json.loads(text)
        except ValueError:
            cfg = None
        if not isinstance(cfg, dict):
            raise ConfigError(f"{path} is not valid JSON; fix or delete it, then try again")
        return cfg
    cfg = _read_json(path, {})
    return cfg if isinstance(cfg, dict) else {}


def save_config(cfg: dict) -> None:
    _write_json(data_dir() / "config.json", cfg)


def get_roots() -> list[Path]:
    roots = load_config().get("roots")
    if roots is None:
        return default_roots(Path.home())
    return [Path(r) for r in roots]


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def safe_to_delete(facts: dict) -> tuple[bool, str]:
    """(safe, reason). Safe only when every local commit and change also exists upstream.

    Git-ignored files (.env, local data, build output) are never checked.
    """
    if facts.get("kind") != "git":
        return False, "ZIP download — no tracked copy on GitHub"
    if not facts.get("remote"):
        return False, "no remote — this may be the only copy"
    if facts.get("gh_missing"):
        return False, "GitHub copy not found (deleted, renamed or private)"
    dirty = facts.get("dirty")
    if dirty is None:
        return False, "couldn't check git status"
    if dirty:
        return False, f"{dirty} uncommitted files"
    ahead = facts.get("ahead")
    if ahead:
        return False, f"{ahead} unpushed commits"
    branches = facts.get("unpushed_branches")
    if branches is None:
        return False, "couldn't check local branches"
    if branches:
        first = branches[0]
        more = f" (+{len(branches) - 1} more)" if len(branches) > 1 else ""
        return False, f"branch '{first.get('branch')}': {first.get('why')}{more}"
    stashes = facts.get("stashes")
    if stashes is None:
        return False, "couldn't check stashes"
    if stashes:
        return False, _plural(stashes, "stashed change")
    if facts.get("submodules"):
        return False, "has submodules — check them yourself"
    if not facts.get("has_upstream"):
        return False, "no upstream — local work may exist"
    return True, ""


def _gh_missing(remote: str | None, cache: dict) -> bool:
    entry = cache.get(normalize_remote(remote) or "")
    return isinstance(entry, dict) and entry.get("missing") is True


def _load_cache(path: Path) -> dict:
    cache = _read_json(path, {})
    return cache if isinstance(cache, dict) else {}


def _row(rid: str, entry: dict, facts: dict, gone: bool) -> dict:
    row = {**entry, **facts, "id": rid, "gone": gone,
           "name": Path(entry.get("path", "")).name}
    row["remote"] = strip_credentials(row.get("remote"))
    row["safe_to_delete"], row["unsafe_reason"] = safe_to_delete(row)
    return row


def same_folder(a, b) -> bool:
    """True if a and b name the same folder (case-insensitive disks, symlinks included)."""
    try:
        if os.path.exists(a) and os.path.exists(b):
            return os.path.samefile(a, b)
    except OSError:
        pass
    norm = lambda p: os.path.normcase(os.path.realpath(str(p)))
    try:
        return norm(a) == norm(b)
    except (OSError, ValueError):
        return False


def _tilde(p, home: Path) -> str:
    try:
        return "~" + os.sep + str(Path(p).relative_to(home)) if Path(p) != home else "~"
    except ValueError:
        return str(p)


def pick_id(store: Store, remote: str | None, path: Path) -> str:
    """Remote-based id, unless another existing folder already owns that id."""
    for eid, e in store.repos.items():
        if e.get("path") and same_folder(e["path"], path):
            return eid
    rid = repo_id(remote, path)
    owner = (store.repos.get(rid) or {}).get("path")
    if owner and Path(owner).exists() and not same_folder(owner, path):
        return repo_id(None, path)
    return rid


def entry_row(rid: str, entry: dict, cache: dict | None = None) -> dict:
    """Row for a store entry that was not seen by the current scan."""
    path = Path(entry.get("path", ""))
    if entry.get("path") and path.exists():
        if cache is None:
            cache = _load_cache(data_dir() / "gh-cache.json")
        facts = repo_facts(path, entry.get("kind") or "git")
        facts["gh_missing"] = _gh_missing(facts.get("remote") or entry.get("remote"), cache)
        return _row(rid, entry, facts, False)
    facts = {"remote": entry.get("remote"), "last_commit": None,
             "last_touched": None, "dirty": None, "ahead": None,
             "behind": None, "has_upstream": False, "size": None, "size_approx": False,
             "run": "", "status": "forgotten"}
    row = _row(rid, entry, facts, True)
    row["safe_to_delete"], row["unsafe_reason"] = False, "folder no longer exists"
    return row


def scan_all(store: Store, roots: list[Path], offline: bool, progress=None) -> list[dict]:
    """Scan roots, refresh the store and caches, return dashboard rows.

    progress, if given, receives short human-readable status lines.
    """
    cache_file = data_dir() / "gh-cache.json"
    cache = _load_cache(cache_file)
    store.load()
    seen: dict[str, dict] = {}
    home = Path.home()

    def found(root, n):
        if progress:
            progress(f"scanning {_tilde(root, home)}… {n} repos found")
    repos = find_repos(roots, home=home, progress=found)
    for i, (p, kind) in enumerate(repos, 1):
        if progress:
            progress(f"checking {i}/{len(repos)}: {p.name}")
        facts = repo_facts(p, kind)
        facts["remote"] = strip_credentials(facts.get("remote"))
        rid = pick_id(store, facts["remote"], p)
        existing = store.repos.get(rid)
        fields: dict = {"path": str(p), "remote": facts["remote"], "kind": kind}
        if existing is None:
            fields["added_via"] = "scan"
        norm = normalize_remote(facts["remote"])
        github_description(norm, cache, offline)  # refreshes the "missing on GitHub" check
        facts["gh_missing"] = _gh_missing(facts["remote"], cache)
        if not (existing or {}).get("summary"):
            summary, src = describe(p, norm, cache, offline)
            if summary:
                fields.update(summary=summary, summary_from=src)
        entry = store.upsert(rid, **fields)
        seen[rid] = _row(rid, entry, {**facts, "kind": kind}, False)
    rows = list(seen.values())
    for rid, entry in store.repos.items():
        if rid in seen:
            continue
        rows.append(entry_row(rid, entry, cache))
    rows.sort(key=lambda r: r["name"].lower())
    _write_json(cache_file, cache)
    _write_json(data_dir() / "last_scan.json", rows)
    return rows


def record(store: Store, path: Path, via: str, source_url: str = "", why: str = "",
           summary: str = "", source_label: str = "", tags: Sequence[str] = (),
           offline: bool = False) -> dict:
    path = Path(path).resolve()
    kind = "git" if (path / ".git").exists() else "zip"
    remote = None
    if kind == "git":
        remote = strip_credentials(gitsafe.output(path, "remote", "get-url", "origin")) or None
    store.load()
    rid = pick_id(store, remote, path)
    existing = store.repos.get(rid)
    fields: dict = {"path": str(path), "remote": remote, "kind": kind}
    if existing is None:
        fields["added_via"] = via
    for k, v in (("source_url", source_url), ("why", why), ("source_label", source_label)):
        if v:
            fields[k] = v
    if tags:
        merged = list((existing or {}).get("tags") or [])
        merged += [t for t in tags if t not in merged]
        fields["tags"] = merged
    if summary:
        fields.update(summary=summary, summary_from="assistant" if via == "assistant" else "user")
    elif not (existing or {}).get("summary"):
        cache_file = data_dir() / "gh-cache.json"
        cache = _load_cache(cache_file)
        text, src = describe(path, normalize_remote(remote), cache, offline)
        if text:
            fields.update(summary=text, summary_from=src)
            _write_json(cache_file, cache)
    return store.upsert(rid, **fields)


def last_rows(store: Store) -> list[dict] | None:
    """Rows from the last scan with later store edits overlaid; None if never scanned."""
    rows = _read_json(data_dir() / "last_scan.json", None)
    if not isinstance(rows, list):
        return None
    store.load()
    repos = store.repos
    rows = [{**r, **repos[r.get("id")]} for r in rows if r.get("id") in repos]
    have = {r.get("id") for r in rows}
    rows += [entry_row(rid, e) for rid, e in repos.items() if rid not in have]
    rows.sort(key=lambda r: r["name"].lower())
    return rows
