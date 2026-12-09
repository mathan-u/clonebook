"""Install a global git template whose post-checkout hook records fresh clones."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from clonebook import core
from clonebook.paths import data_dir

KEY = "init.templateDir"
_PREV = "hook_previous_template"


class HookError(Exception):
    pass


def template_dir() -> Path:
    return data_dir() / "git-template"


def _git(*args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", *args], capture_output=True, encoding="utf-8",
                              errors="replace", stdin=subprocess.DEVNULL, timeout=20)
    except FileNotFoundError:
        raise HookError("git is not installed or not on PATH")
    except subprocess.TimeoutExpired:
        raise HookError("git timed out")


def _get_global() -> str | None:
    r = _git("config", "--global", "--get", KEY)
    if r.returncode == 1:  # key not set
        return None
    if r.returncode != 0:
        raise HookError(f"git config failed: {r.stderr.strip()}")
    return r.stdout.strip() or None


def _set_global(value: str | None) -> None:
    args = ["config", "--global", "--unset", KEY] if value is None \
        else ["config", "--global", KEY, value]
    r = _git(*args)
    if r.returncode not in (0, 5):  # 5: unset of a missing key
        raise HookError(f"git config failed: {r.stderr.strip()}")


def _same(a: str | None, b: Path) -> bool:
    if not a:
        return False
    try:
        return os.path.normcase(os.path.realpath(os.path.expanduser(a))) == \
            os.path.normcase(os.path.realpath(str(b)))
    except OSError:
        return False


def _hook_text() -> str:
    return (Path(__file__).parent / "hook_template" / "post-checkout").read_text(
        encoding="utf-8")


def status() -> dict:
    cur = _get_global()
    installed = _same(cur, template_dir())
    return {"installed": installed,
            "template_dir": cur if installed else None,
            "previous": core.load_config().get(_PREV) if installed else None}


def install() -> str:
    ours = template_dir()
    cur = _get_global()
    if _same(cur, ours):
        return "already installed"
    try:
        shutil.rmtree(ours, ignore_errors=True)  # rebuild from scratch: no stale .chained
        if cur:
            src = Path(os.path.expanduser(cur))
            if src.is_dir():
                shutil.copytree(src, ours, dirs_exist_ok=True)
            existing = ours / "hooks" / "post-checkout"
            if existing.exists():
                os.replace(existing, ours / "hooks" / "post-checkout.chained")
        hooks = ours / "hooks"
        hooks.mkdir(parents=True, exist_ok=True)
        target = hooks / "post-checkout"
        with open(target, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(_hook_text())
        target.chmod(0o755)
        cfg = core.load_config(strict=True)
        cfg[_PREV] = cur
        core.save_config(cfg)
    except core.ConfigError as exc:
        raise HookError(str(exc))
    except OSError as exc:
        raise HookError(f"could not write the hook template: {exc}")
    _set_global(str(ours))
    return f"installed: new clones will be recorded ({ours})"


def uninstall() -> str:
    if not status()["installed"]:
        return "not installed"
    try:
        cfg = core.load_config(strict=True)
    except core.ConfigError as exc:
        raise HookError(str(exc))
    if _PREV not in cfg:
        # We don't know what was there before; unsetting could break the user's setup.
        raise HookError(
            "clonebook doesn't know your previous git template setting, so it left it alone. "
            f"Check `git config --global {KEY}` and set or unset it yourself.")
    _set_global(cfg[_PREV])  # null: there was no setting before, so unset it
    cfg.pop(_PREV, None)
    core.save_config(cfg)
    return "uninstalled (previous git template setting restored)"
