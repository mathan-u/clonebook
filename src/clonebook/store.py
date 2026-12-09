from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

_VERSION = 1
_SUMMARY_RANK = {"readme": 0, "github": 1, "assistant": 2, "user": 3}
_KEEP_IF_EMPTY = ("why", "source_url", "source_label", "tags")
_LOCK_WAIT = 2.0
_LOCK_STALE = 10.0
_REPLACE_WAIT = 1.0


def _replace(src, dst) -> None:
    """os.replace, retried briefly: on Windows a reader or antivirus can hold the file."""
    deadline = time.monotonic() + _REPLACE_WAIT
    while True:
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.05)


def _new_entry(now: str) -> dict:
    return {
        "path": "", "remote": None, "kind": "", "added": now, "added_via": "",
        "source_url": "", "source_label": "", "why": "", "tags": [],
        "summary": "", "summary_from": "", "pinned": False, "dismissed": False,
    }


def normalize_remote(url: str | None) -> str | None:
    """Canonical `host/owner/repo` form of a git remote, or None."""
    if not url or not url.strip():
        return None
    u = url.strip()
    m = re.match(r"^[a-z][a-z0-9+.-]*://(?:[^@/]*@)?([^/:]+)(?::\d+)?/(.+)$", u, re.I)
    if not m:
        m = re.match(r"^(?:[^@/\s]+@)?([^/:\s]+):(?!//)(.+)$", u)
    if not m:
        return None
    host, path = m.group(1), m.group(2).strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    path = path.strip("/")
    if not host or not path:
        return None
    return f"{host}/{path}".lower()


def repo_id(remote: str | None, path: Path) -> str:
    rid = normalize_remote(remote)
    if rid:
        return rid
    return "path:" + hashlib.sha1(str(Path(path).resolve()).encode("utf-8")).hexdigest()[:12]


def _resolved(p: str) -> str:
    try:
        return str(Path(p).resolve())
    except (OSError, RuntimeError):
        return p


def atomic_write_text(file: Path, text: str) -> None:
    """Write text to file via a temp file in the same dir, fsync, os.replace."""
    file = Path(file)
    file.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=file.parent, prefix=file.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        _replace(tmp, file)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


class Store:
    def __init__(self, file: Path) -> None:
        self.file = Path(file)
        self.repos: dict[str, dict] = {}

    def load(self) -> None:
        self.repos = self._read()

    def _read(self) -> dict[str, dict]:
        try:
            text = self.file.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            return {}
        try:
            data = json.loads(text)
            repos = data["repos"]
            if not isinstance(repos, dict):
                raise ValueError("repos is not an object")
            return repos
        except (ValueError, KeyError, TypeError):
            stamp = datetime.now().strftime("%Y%m%d%H%M%S")
            backup = self.file.with_name(f"{self.file.name}.corrupt-{stamp}")
            _replace(self.file, backup)
            print(f"clonebook: store {self.file} was unreadable; moved to {backup}",
                  file=sys.stderr)
            return {}

    def save(self) -> None:
        payload = json.dumps({"version": _VERSION, "repos": self.repos},
                             indent=2, sort_keys=True, ensure_ascii=False)
        atomic_write_text(self.file, payload)

    @contextlib.contextmanager
    def _lock(self):
        """Best-effort cross-process lock; proceeds unlocked if it can't be taken."""
        self.file.parent.mkdir(parents=True, exist_ok=True)
        lock = self.file.with_name(self.file.name + ".lock")
        deadline = time.monotonic() + _LOCK_WAIT
        held = False
        while True:
            try:
                os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                held = True
                break
            except FileExistsError:
                try:
                    if time.time() - lock.stat().st_mtime > _LOCK_STALE:
                        lock.unlink()
                        continue
                except OSError:
                    continue
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.02)
            except OSError:
                break
        try:
            yield
        finally:
            if held:
                with contextlib.suppress(OSError):
                    lock.unlink()

    def upsert(self, rid: str, **fields) -> dict:
        unknown = set(fields) - set(_new_entry(""))
        if unknown:
            raise TypeError(f"unknown entry fields: {sorted(unknown)}")
        with self._lock():
            self.repos = self._read()
            entry = self.repos.get(rid)
            if entry is None:
                entry = _new_entry(datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
                self.repos[rid] = entry
            old_rank = _SUMMARY_RANK.get(entry.get("summary_from", ""), -1)
            for key, value in fields.items():
                if key in _KEEP_IF_EMPTY and not value and entry.get(key):
                    continue
                if key == "added" and entry.get("added"):
                    continue
                if key in ("summary", "summary_from"):
                    continue
                entry[key] = value
            if "summary" in fields and fields["summary"]:
                new_rank = _SUMMARY_RANK.get(fields.get("summary_from", ""), -1)
                if not entry.get("summary") or new_rank >= old_rank:
                    entry["summary"] = fields["summary"]
                    if "summary_from" in fields:
                        entry["summary_from"] = fields["summary_from"]
            elif "summary_from" in fields and not entry.get("summary"):
                entry["summary_from"] = fields["summary_from"]
            self.save()
            return entry

    def set_fields(self, rid: str, **fields) -> dict:
        """Like upsert, but assigns values verbatim (empty values included)."""
        unknown = set(fields) - set(_new_entry(""))
        if unknown:
            raise TypeError(f"unknown entry fields: {sorted(unknown)}")
        with self._lock():
            self.repos = self._read()
            entry = self.repos.get(rid)
            if entry is None:
                entry = _new_entry(datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
                self.repos[rid] = entry
            entry.update(fields)
            self.save()
            return entry

    def remove(self, rid: str) -> dict | None:
        """Drop one entry (clonebook's notes only; never touches files). Returns it."""
        with self._lock():
            self.repos = self._read()
            entry = self.repos.pop(rid, None)
            if entry is not None:
                self.save()
            return entry

    def matches(self, query: str) -> list[tuple[str, dict]]:
        """Entries matching an id, a path, or a folder name (case-insensitive)."""
        if query in self.repos:
            return [(query, self.repos[query])]
        target = _resolved(query)
        for rid, e in self.repos.items():
            if e.get("path") and _resolved(e["path"]) == target:
                return [(rid, e)]
        name = query.lower()
        return [(rid, e) for rid, e in self.repos.items()
                if e.get("path") and Path(e["path"]).name.lower() == name]

    def find(self, query: str) -> tuple[str, dict] | None:
        hits = self.matches(query)
        return hits[0] if len(hits) == 1 else None
