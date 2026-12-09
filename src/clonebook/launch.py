from __future__ import annotations

import os
import platform
import shlex
import shutil
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path

_EDITORS = ("code", "cursor", "zed", "subl")


class LaunchError(Exception):
    """Raised when an action cannot be performed on this machine."""


def _osa_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _mac_terminal(path: Path, run_cmd: str) -> list[str]:
    script = "cd " + shlex.quote(str(path)) + (" && " + run_cmd if run_cmd else "")
    return [
        "osascript",
        "-e", f'tell application "Terminal" to do script "{_osa_escape(script)}"',
        "-e", 'tell application "Terminal" to activate',
    ]


def _windows_terminal(path: Path, run_cmd: str, which: Callable) -> list[str]:
    wt = which("wt")
    tail = ["cmd", "/k", run_cmd] if run_cmd else []
    if wt:
        return [wt, "-d", str(path)] + tail
    return ["cmd", "/c", "start", "", "/D", str(path), "cmd"] + (["/k", run_cmd] if run_cmd else [])


def _linux_terminal(
    path: Path, run_cmd: str, which: Callable, env: Mapping, terminal: str | None
) -> list[str]:
    p = str(path)
    q = shlex.quote(p)
    shell_cmd = f"cd {q} && {run_cmd}; exec bash" if run_cmd else f"cd {q}; exec bash"
    e_form = ["-e", "bash", "-lc", shell_cmd]

    wanted = terminal or env.get("TERMINAL")
    if wanted:
        t = which(wanted)
        if t:
            return [t] + e_form
    t = which("x-terminal-emulator")
    if t:
        return [t] + e_form
    t = which("gnome-terminal")
    if t:
        argv = [t, f"--working-directory={p}"]
        if run_cmd:
            argv += ["--", "bash", "-lc", f"{run_cmd}; exec bash"]
        return argv
    t = which("konsole")
    if t:
        argv = [t, "--workdir", p]
        if run_cmd:
            argv += ["-e", "bash", "-lc", f"{run_cmd}; exec bash"]
        return argv
    t = which("xterm")
    if t:
        return [t] + e_form
    raise LaunchError("No terminal found; set one with the TERMINAL environment variable")


def build(
    action: str,
    path: Path,
    run_cmd: str = "",
    system: str | None = None,
    which: Callable = shutil.which,
    env: Mapping = os.environ,
    editor: str | None = None,
    terminal: str | None = None,
) -> list[str]:
    """Return the argv that performs `action` on `path`. Pure: runs nothing."""
    system = system if system is not None else platform.system()
    path = Path(path)

    if action == "folder":
        if system == "Darwin":
            return ["open", str(path)]
        if system == "Windows":
            return ["explorer", str(path)]
        opener = which("xdg-open")
        if not opener:
            raise LaunchError("xdg-open not found; cannot open the folder")
        return [opener, str(path)]

    if action == "editor":
        if editor:
            resolved = which(editor)
            if not resolved:
                raise LaunchError(f"Editor '{editor}' not found on PATH")
            return [resolved, str(path)]
        for name in _EDITORS:
            found = which(name)
            if found:
                return [found, str(path)]
        raise LaunchError("No editor found; set one in settings")

    if action in ("terminal", "run"):
        if action == "run":
            if not run_cmd:
                raise LaunchError("No start command detected for this repo")
        else:
            run_cmd = ""
        if system == "Darwin":
            return _mac_terminal(path, run_cmd)
        if system == "Windows":
            return _windows_terminal(path, run_cmd, which)
        return _linux_terminal(path, run_cmd, which, env, terminal)

    raise LaunchError(f"Unknown action: {action}")


def launch(action: str, path: Path, run_cmd: str = "", **cfg) -> str:
    """Run the command for `action` detached; return a human-readable message."""
    path = Path(path)
    argv = build(action, path, run_cmd, **cfg)
    system = cfg.get("system") or platform.system()
    name = path.name
    try:
        if action == "folder" and system == "Windows":
            os.startfile(str(path))  # type: ignore[attr-defined]
        else:
            kwargs: dict = dict(
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            if os.name == "posix":
                kwargs["start_new_session"] = True
            subprocess.Popen(argv, **kwargs)
    except OSError as exc:
        raise LaunchError(f"Could not launch: {exc}") from exc

    if action == "folder":
        return f"Opened {name} in your file manager"
    if action == "editor":
        return f"Opened {name} in {Path(argv[0]).name}"
    if action == "terminal":
        return f"Opened a terminal in {name}"
    return f"Running `{run_cmd}` in a new terminal"
