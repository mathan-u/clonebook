"""Run git inside folders we did not create, without trusting their .git/config.

A downloaded repo's .git/config can name programs for git to run (core.fsmonitor,
filter.<driver>.clean, gpg.program, ssh commands for lazy fetches, ...). Every git call
clonebook makes inside a scanned or recorded repo goes through this module, which turns
those off and never lets git write to the repo (no index refresh, no locks).
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

_SAFE_CONFIG = (
    ("core.fsmonitor", "false"),        # would run a program on status
    ("core.untrackedCache", "false"),   # would write to the index
    ("core.hooksPath", os.devnull),     # no hooks, ever
    ("log.showSignature", "false"),     # would run gpg.program
    ("diff.external", ""),              # would run a diff program
    ("core.pager", "cat"),
    ("protocol.allow", "never"),        # no network: no lazy fetch, no ssh command
    ("core.virtualFilesystem", ""),     # VFS-for-Git hook (microsoft/git)
)
_ENV = {"GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0", "GIT_PAGER": "cat",
        "GIT_NO_LAZY_FETCH": "1"}


def argv(path: Path, *args: str, extra: tuple = ()) -> list:
    """The hardened git command line for running `args` in `path`."""
    cmd = ["git", "-C", str(path), "--no-optional-locks"]
    for key, value in _SAFE_CONFIG:
        cmd += ["-c", f"{key}={value}"]
    for item in extra:
        cmd += ["-c", item]
    return cmd + list(args)


def _run(path: Path, args: tuple, extra: tuple = (), timeout: float = 20):
    try:
        return subprocess.run(argv(path, *args, extra=extra), capture_output=True,
                              stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                              env={**os.environ, **_ENV}, timeout=timeout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _filter_overrides(path: Path) -> tuple | None:
    """-c settings that switch off every filter driver the repo itself defines.

    Filters configured by the user (e.g. git-lfs in ~/.gitconfig) are trusted and kept.
    `--includes` matters: a repo can define drivers in a file its config includes.
    Returns None if the repo's drivers can't be safely overridden.
    """
    drivers: set = set()
    for scope in ("--local", "--worktree"):
        r = _run(path, ("config", scope, "--includes", "--null", "--name-only", "--get-regexp",
                        r"^filter\."))
        if r is None:
            return None
        if r.returncode not in (0, 1):  # 1: nothing matched
            if scope == "--worktree":
                continue  # older git or no worktree config: --local covered it
            return None
        for name in r.stdout.split("\0"):
            name = name.strip()
            if name.count(".") >= 2:
                drivers.add(name[len("filter."):name.rindex(".")])
    out: list = []
    for d in sorted(drivers):
        if "=" in d or "\n" in d:
            return None
        out += [f"filter.{d}.clean=", f"filter.{d}.smudge=", f"filter.{d}.process=",
                f"filter.{d}.required=false"]
    return tuple(out)


def run(path: Path, *args: str, timeout: float = 20):
    """CompletedProcess for git `args` in `path`, or None if git couldn't run safely."""
    extra: tuple = ()
    if args and args[0] == "status":
        overrides = _filter_overrides(path)
        if overrides is None:
            return None
        extra = overrides
    return _run(path, args, extra, timeout)


def output(path: Path, *args: str, timeout: float = 20) -> str | None:
    """Stripped stdout of a successful git call, else None."""
    r = run(path, *args, timeout=timeout)
    return r.stdout.strip() if r is not None and r.returncode == 0 else None
