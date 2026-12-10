import os
import subprocess
from pathlib import Path

import pytest

_ENV = {
    "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
}


def _git(path, *args):
    env = {**os.environ, **_ENV}
    subprocess.run(["git", "-C", str(path), *args], check=True, env=env,
                   capture_output=True, text=True)


def make_git_repo(path, remote=None, commits=1):
    """Create a real git repo at path with the given origin and commit count."""
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q")
    _git(path, "config", "user.name", "Test")
    _git(path, "config", "user.email", "test@example.com")
    if remote:
        _git(path, "remote", "add", "origin", remote)
    for i in range(commits):
        (path / f"f{i}.txt").write_text(str(i))
        _git(path, "add", "-A")
        _git(path, "commit", "-q", "-m", f"c{i}")
    return path


@pytest.fixture
def tree(tmp_path):
    home = tmp_path / "home"
    make_git_repo(home / "proj/a", remote="git@github.com:o/a.git")
    make_git_repo(home / "proj/a/vendor/b")
    make_git_repo(home / "proj/node_modules/c")
    make_git_repo(home / "proj/empty", commits=0)
    # worktree-style checkout: .git is a file
    (home / "proj/wt").mkdir(parents=True)
    (home / "proj/wt/.git").write_text("gitdir: ../a/.git\n")
    (home / "Downloads/tool-main").mkdir(parents=True)
    (home / "Downloads/tool-main/README.md").write_text("hi")
    (home / "Downloads/notes").mkdir()
    (home / "Downloads/notes/todo.txt").write_text("x")
    try:
        (home / "proj/loop").symlink_to(home / "proj", target_is_directory=True)
    except (OSError, NotImplementedError):
        pass
    locked = home / "proj/locked"
    locked.mkdir()
    (locked / "x").write_text("x")
    chmod = os.name != "nt"
    if chmod:
        locked.chmod(0o000)
    yield home
    if chmod:
        locked.chmod(0o755)


@pytest.fixture
def cb_home(tmp_path, monkeypatch):
    """Isolated clonebook data dir and fake HOME so tests never touch the real one."""
    data = tmp_path / "cbdata"
    fake_home = tmp_path / "fakehome"
    fake_home.mkdir()
    monkeypatch.setenv("CLONEBOOK_HOME", str(data))
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))
    return data


def rmtree_force(path):
    """shutil.rmtree that also removes git's read-only object files on Windows."""
    import shutil
    import stat

    def onerror(func, p, _exc):
        os.chmod(p, stat.S_IWRITE)
        func(p)

    shutil.rmtree(path, onerror=onerror)


def hook_cmd(script):
    """Command list that runs a shell hook script directly, on every OS.

    Windows cannot execute a '#!/bin/sh' file itself; use the bash that ships with Git for
    Windows (git.exe lives in <Git>/cmd, bash in <Git>/bin), as git does when it runs hooks.
    """
    if os.name != "nt":
        return [str(script)]
    import shutil
    git = Path(shutil.which("git")).resolve()
    for bash in (git.parent.parent / "bin" / "bash.exe", git.parent.parent.parent / "bin" / "bash.exe"):
        if bash.exists():
            return [str(bash), str(script)]
    return ["sh", str(script)]
