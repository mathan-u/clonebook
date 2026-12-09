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


def _windows_terminal(run_cmd: str) -> list[str]:
    # The path never appears in argv; launch() passes it as cwd instead.
    return ["cmd", "/k", run_cmd] if run_cmd else ["cmd"]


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
    t = which("x-terminal-emulator")
    if t:
        return [t] + e_form
    t = which("xterm")
    if t:
        return [t] + e_form
    raise LaunchError("No terminal found; set \"terminal\" in clonebook's config.json "
                      "or the TERMINAL environment variable")


def _editor_argv(resolved: str, path: Path, system: str) -> list[str]:
    if (system == "Windows" and resolved.lower().endswith((".cmd", ".bat"))
            and any(c in str(path) for c in '&|<>^%!"')):
        raise LaunchError(
            "This folder name has characters that can't be passed safely to "
            f"{Path(resolved).name}; use Folder or Terminal instead"
        )
    return [resolved, str(path)]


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
            return _editor_argv(resolved, path, system)
        for name in _EDITORS:
            found = which(name)
            if found:
                return _editor_argv(found, path, system)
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
            return _windows_terminal(run_cmd)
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
        elif system == "Windows" and action in ("terminal", "run"):
            # Raw string so the scanned command's quotes reach cmd verbatim.
            cmdline = "cmd /k " + run_cmd if action == "run" else "cmd"
            subprocess.Popen(
                cmdline, cwd=str(path),
                creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0x10),
            )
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
