"""Plain-words descriptions: GitHub metadata first, README as fallback."""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Optional, Tuple

CACHE_TTL = 7 * 24 * 3600
BACKOFF_SECONDS = 3600
_README_NAMES = ["readme.md", "readme.rst", "readme.txt", "readme"]
_UNDERLINE = re.compile(r"^[=\-~^*]{2,}$")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")


def urllib_fetch(url: str) -> dict:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "clonebook", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8", "ignore"))


def _clean(text: str) -> str:
    text = _LINK.sub(r"\1", text)
    text = text.replace("`", "")
    for mark in ("**", "__", "*", "_"):
        text = text.replace(mark, "")
    return " ".join(text.split())


def _find_readme(p: Path) -> Optional[Path]:
    try:
        by_name = {f.name.lower(): f for f in p.iterdir() if f.is_file()}
    except OSError:
        return None
    for name in _README_NAMES:
        if name in by_name:
            return by_name[name]
    return None


def readme_summary(p: Path, max_chars: int = 200) -> str:
    readme = _find_readme(p)
    if readme is None:
        return ""
    try:
        raw = readme.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""
    para: list = []
    in_fence = False
    for line in raw.splitlines() + [""]:
        s = line.strip()
        if s.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if not s:
            if para:
                break
            continue
        if _UNDERLINE.match(s):
            if para:
                para.pop()  # the line above was an rst heading
            continue
        if s.startswith(("#", "![", "[![", "<", "|")):
            continue
        para.append(s)
    text = _clean(" ".join(para))
    if len(text) <= max_chars:
        return text
    chunk = text[:max_chars]
    if text[max_chars] != " " and " " in chunk:
        chunk = chunk.rsplit(" ", 1)[0]
    return chunk.rstrip() + "…"


def github_description(
    norm_remote: Optional[str],
    cache: dict,
    offline: bool = False,
    fetch: Optional[Callable[[str], dict]] = None,
    now: Optional[float] = None,
) -> Optional[str]:
    """GitHub's one-line description, cached. A 404 is cached as {"missing": True}."""
    if offline or not norm_remote or not norm_remote.startswith("github.com/"):
        return None
    now = time.time() if now is None else now
    entry = cache.get(norm_remote)
    t = entry.get("t") if isinstance(entry, dict) else None
    valid = isinstance(t, (int, float)) and not isinstance(t, bool)
    stale = entry.get("v") if valid else None
    if valid and now - t < CACHE_TTL:
        return stale
    backoff = cache.get("_backoff_until", 0)
    if isinstance(backoff, (int, float)) and now < backoff:
        return stale
    fetch = fetch or urllib_fetch
    try:
        parts = norm_remote.split("/")
        data = fetch("https://api.github.com/repos/%s/%s" % (parts[1], parts[2]))
        desc = (data.get("description") or "").strip()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:  # deleted, renamed away, or private: never "safe to delete"
            cache[norm_remote] = {"t": now, "v": None, "missing": True}
            return None
        cache["_backoff_until"] = now + BACKOFF_SECONDS
        return stale
    except Exception:
        # transient failure: keep any old value, pause lookups for an hour
        cache["_backoff_until"] = now + BACKOFF_SECONDS
        return stale
    value = None
    if desc:
        topics = data.get("topics") or []
        value = desc + (" · topics: " + ", ".join(topics) if topics else "")
    cache[norm_remote] = {"t": now, "v": value}
    return value


def describe(
    p: Path,
    norm_remote: Optional[str],
    cache: dict,
    offline: bool,
    fetch: Optional[Callable[[str], dict]] = None,
) -> Tuple[str, str]:
    gh = github_description(norm_remote, cache, offline, fetch)
    if gh:
        return gh, "github"
    rd = readme_summary(p)
    if rd:
        return rd, "readme"
    return "", ""
