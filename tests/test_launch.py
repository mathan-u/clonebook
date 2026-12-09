import re
import shlex
import subprocess
from pathlib import Path

import pytest

from clonebook.launch import LaunchError, build, launch

P = Path("/tmp/My Repos/it's-ñ")


def test_mac_run_roundtrips_quotes():
    argv = build("run", P, "npm run dev", system="Darwin", which=lambda x: None)
    lit = re.search(r'do script "(.*)"$', argv[2]).group(1).replace('\\"', '"').replace("\\\\", "\\")
    assert shlex.split(lit) == ["cd", str(P), "&&", "npm", "run", "dev"]


def test_mac_terminal_no_cmd_roundtrips():
    argv = build("terminal", P, system="Darwin", which=lambda x: None)
    assert argv[:2] == ["osascript", "-e"]
    assert argv[3:] == ["-e", 'tell application "Terminal" to activate']
    lit = re.search(r'do script "(.*)"$', argv[2]).group(1).replace('\\"', '"').replace("\\\\", "\\")
    assert shlex.split(lit) == ["cd", str(P)]


def test_folder_per_os():
    assert build("folder", P, system="Darwin") == ["open", str(P)]
    assert build("folder", P, system="Windows") == ["explorer", str(P)]
    assert build("folder", P, system="Linux", which=lambda x: "/usr/bin/xdg-open") == [
        "/usr/bin/xdg-open", str(P)]
    with pytest.raises(LaunchError):
        build("folder", P, system="Linux", which=lambda x: None)


def test_linux_gnome():
    which = lambda x: "/usr/bin/gnome-terminal" if x == "gnome-terminal" else None
    argv = build("terminal", P, system="Linux", which=which, env={})
    assert argv[:2] == ["/usr/bin/gnome-terminal", f"--working-directory={P}"]


def test_linux_prefers_gnome_and_konsole_over_x_terminal_emulator():
    have = {"gnome-terminal", "konsole", "x-terminal-emulator", "xterm"}
    which = lambda x: f"/usr/bin/{x}" if x in have else None
    argv = build("run", P, "make", system="Linux", which=which, env={})
    assert argv == ["/usr/bin/gnome-terminal", f"--working-directory={P}", "--",
                    "bash", "-lc", "make; exec bash"]
    have.discard("gnome-terminal")
    argv = build("run", P, "make", system="Linux", which=which, env={})
    assert argv == ["/usr/bin/konsole", "--workdir", str(P), "-e", "bash", "-lc",
                    "make; exec bash"]
    have.discard("konsole")
    assert build("run", P, "make", system="Linux", which=which, env={})[0] == \
        "/usr/bin/x-terminal-emulator"
    have.add("foot")
    argv = build("run", P, "make", system="Linux", which=which, env={}, terminal="foot")
    assert argv[0] == "/usr/bin/foot"  # explicit config still wins


def test_linux_xterm_fallback_and_env_terminal():
    which = lambda x: "/usr/bin/xterm" if x == "xterm" else None
    argv = build("run", P, "make", system="Linux", which=which, env={})
    assert argv[:3] == ["/usr/bin/xterm", "-e", "bash"]
    assert argv[-1] == f"cd {shlex.quote(str(P))} && make; exec bash"
    which = lambda x: f"/bin/{x}" if x in ("foot", "xterm") else None
    argv = build("terminal", P, system="Linux", which=which, env={"TERMINAL": "foot"})
    assert argv == ["/bin/foot", "-e", "bash", "-lc", f"cd {shlex.quote(str(P))}; exec bash"]


def test_linux_no_terminal_raises():
    with pytest.raises(LaunchError, match="TERMINAL"):
        build("terminal", P, system="Linux", which=lambda x: None, env={})


def test_windows_run_never_puts_path_in_argv():
    argv = build("run", Path("C:/x/proj&calc"), "npm run dev", system="Windows", which=lambda x: "wt.exe", env={})
    assert argv == ["cmd", "/k", "npm run dev"]


def test_windows_terminal_argv():
    assert build("terminal", P, system="Windows", which=lambda x: "wt.exe", env={}) == ["cmd"]


def test_windows_cmd_editor_rejects_metachar_path():
    with pytest.raises(LaunchError, match="code.cmd"):
        build("editor", Path("C:/x/proj&calc"), system="Windows", which=lambda x: "C:/bin/code.cmd", env={})


def test_windows_exe_editor_allows_metachar_path():
    p = Path("C:/x/proj&calc")
    assert build("editor", p, system="Windows", which=lambda x: "C:/bin/code.exe", env={}) == ["C:/bin/code.exe", str(p)]


def test_windows_launch_passes_raw_cmdline_and_cwd(monkeypatch):
    calls = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: calls.append((a, k)))
    msg = launch("run", Path("C:/x/proj&calc"), 'python "my app.py"', system="Windows", which=lambda x: None, env={})
    assert calls[0][0] == ('cmd /k python "my app.py"',)
    assert calls[0][1]["cwd"] == str(Path("C:/x/proj&calc"))
    assert "creationflags" in calls[0][1]
    assert msg.startswith("Running")


def test_no_editor_raises():
    with pytest.raises(LaunchError):
        build("editor", P, system="Linux", which=lambda x: None, env={})


def test_editor_config_not_on_path_raises():
    with pytest.raises(LaunchError):
        build("editor", P, system="Linux", which=lambda x: None, env={}, editor="nvim-qt")


def test_editor_config_and_default():
    argv = build("editor", P, system="Linux", which=lambda x: f"/bin/{x}", editor="nvim-qt")
    assert argv == ["/bin/nvim-qt", str(P)]
    which = lambda x: "/bin/cursor" if x == "cursor" else None
    assert build("editor", P, system="Linux", which=which) == ["/bin/cursor", str(P)]


def test_run_empty_cmd_raises():
    with pytest.raises(LaunchError, match="No start command"):
        build("run", P, "", system="Darwin", which=lambda x: None)
