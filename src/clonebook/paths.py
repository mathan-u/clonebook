from __future__ import annotations

import os
import platform
from collections.abc import Mapping
from pathlib import Path

_COMMON_SKIP_NAMES = frozenset({
    # dependency and build caches
    "node_modules", ".venv", "venv", ".cache", "__pycache__", "site-packages",
    ".npm", ".cargo", ".rustup", ".gradle", ".m2", ".pyenv", ".nvm",
    # trash and personal media libraries
    ".Trash", "$RECYCLE.BIN", "Pictures", "Movies", "Music",
})

_OS_SKIP_NAMES = {
    "Darwin": frozenset({"Library"}),
    "Windows": frozenset({"AppData"}),
}


def data_dir(
    system: str | None = None,
    env: Mapping | None = None,
    home: Path | None = None,
) -> Path:
    """Return the per-OS directory where clonebook keeps its data."""
    system = system if system is not None else platform.system()
    env = env if env is not None else os.environ
    home = home if home is not None else Path.home()

    override = env.get("CLONEBOOK_HOME")
    if override:
        return Path(override)
    if system == "Darwin":
        return home / "Library" / "Application Support" / "clonebook"
    if system == "Windows":
        return Path(env["APPDATA"]) / "clonebook"
    xdg = env.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else home / ".local" / "share"
    return base / "clonebook"


def default_roots(home: Path) -> list[Path]:
    """Directories to scan for downloaded repositories by default."""
    return [home]


def skip_names(system: str) -> frozenset[str]:
    """Directory names that are never descended into while scanning."""
    return _COMMON_SKIP_NAMES | _OS_SKIP_NAMES.get(system, frozenset())


def skip_paths(home: Path, system: str) -> list[Path]:
    """Absolute subtrees that are never descended into while scanning."""
    return [
        home / ".claude" / "plugins",
        home / ".vscode" / "extensions",
        home / "go" / "pkg",
    ]


def venv_python(venv_dir: Path, system: str | None = None) -> Path:
    """Path of the Python interpreter inside a virtualenv directory."""
    system = system if system is not None else platform.system()
    if system == "Windows":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"
