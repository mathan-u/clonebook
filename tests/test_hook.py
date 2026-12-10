import os
import stat
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from clonebook import hook
from conftest import hook_cmd

pytestmark = pytest.mark.skipif(sys.platform == "win32" and not os.environ.get("CI"),
                                reason="needs sh + git")


def wait_for(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def tmp_env(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    gcfg = tmp_path / "gitconfig"
    gcfg.write_text("")
    shim = tmp_path / "shim"
    shim.mkdir()
    log = shim / "shim.log"
    (shim / "clonebook").write_bytes(f'#!/bin/sh\necho "$*" >> "{log}"\n'.encode())
    (shim / "clonebook").chmod(0o755)
    vals = {
        "HOME": str(home), "USERPROFILE": str(home),
        "GIT_CONFIG_GLOBAL": str(gcfg), "GIT_CONFIG_NOSYSTEM": "1",
        "CLONEBOOK_HOME": str(tmp_path / "cbdata"),
        "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.com",
        "PATH": str(shim) + os.pathsep + os.environ["PATH"],
    }
    for k, v in vals.items():
        monkeypatch.setenv(k, v)
    env = dict(os.environ)

    def git(*a, **kw):
        return subprocess.run(["git", *a], check=True, env=env, capture_output=True,
                              text=True, **kw)

    def make_bare(name):
        src = root / "work"
        git("init", "-q", str(src))
        (src / "f").write_text("x")
        git("-C", str(src), "add", "-A")
        git("-C", str(src), "commit", "-q", "-m", "c")
        bare = root / name
        git("clone", "-q", "--bare", str(src), str(bare))
        return bare

    def commit(r):
        (r / "g").write_text("y")
        git("-C", str(r), "add", "-A")
        git("-C", str(r), "commit", "-q", "-m", "c2")

    def get(key):
        r = subprocess.run(["git", "config", "--global", "--get", key], env=env,
                           capture_output=True, text=True)
        return r.stdout.strip() or None

    return SimpleNamespace(
        root=root, env=env, make_bare=make_bare, commit=commit, git=git,
        git_config=lambda k, v: git("config", "--global", k, v),
        git_config_get=get,
        log=lambda: log.read_text(encoding="utf-8") if log.exists() else "")


def _clone(tmp_env, name="dst"):
    bare = tmp_env.make_bare("src.git")
    return subprocess.run(["git", "clone", "-q", str(bare), str(tmp_env.root / name)],
                          env=tmp_env.env, capture_output=True, text=True)


def test_clone_records(tmp_env):
    hook.install()
    bare = tmp_env.make_bare("src.git")
    subprocess.run(["git", "clone", str(bare), str(tmp_env.root / "dst")], check=True,
                   env=tmp_env.env)
    assert wait_for(lambda: "record --via git-hook" in tmp_env.log())
    assert "dst" in tmp_env.log()


def test_git_init_does_not_record(tmp_env):
    hook.install()
    r = tmp_env.root / "mine"
    subprocess.run(["git", "init", str(r)], check=True, env=tmp_env.env)
    tmp_env.commit(r)
    subprocess.run(["git", "-C", str(r), "checkout", "-b", "x"], check=True, env=tmp_env.env)
    time.sleep(1)
    assert tmp_env.log() == ""


def test_uninstall_restores_previous(tmp_env):
    tmp_env.git_config("init.templateDir", "/old")
    hook.install()
    hook.uninstall()
    assert tmp_env.git_config_get("init.templateDir") == "/old"


def test_uninstall_unsets_when_no_previous(tmp_env):
    hook.install()
    assert tmp_env.git_config_get("init.templateDir")
    hook.uninstall()
    assert tmp_env.git_config_get("init.templateDir") is None
    assert hook.uninstall() == "not installed"


def test_install_idempotent_keeps_previous(tmp_env):
    tmp_env.git_config("init.templateDir", "/old")
    hook.install()
    assert hook.install() == "already installed"
    hook.uninstall()
    assert tmp_env.git_config_get("init.templateDir") == "/old"


def test_status_before_after(tmp_env):
    s = hook.status()
    assert s["installed"] is False and s["previous"] is None
    tmp_env.git_config("init.templateDir", "/old")
    hook.install()
    s = hook.status()
    assert s["installed"] is True and s["previous"] == "/old"
    assert s["template_dir"] == tmp_env.git_config_get("init.templateDir")


def test_hook_file_format(tmp_env):
    hook.install()
    p = hook.template_dir() / "hooks" / "post-checkout"
    data = p.read_bytes()
    assert data.startswith(b"#!/bin/sh\n") and b"\r" not in data
    if os.name != "nt":
        assert stat.S_IMODE(p.stat().st_mode) == 0o755


def test_chained_hook_runs_and_exit_propagates(tmp_env):
    old = tmp_env.root / "oldtpl"
    (old / "hooks").mkdir(parents=True)
    marker = tmp_env.root / "chained.ran"
    h = old / "hooks" / "post-checkout"
    h.write_bytes(f'#!/bin/sh\necho "$@" > "{marker}"\nexit 3\n'.encode())
    h.chmod(0o755)
    (old / "info").mkdir()
    (old / "info" / "exclude").write_text("zzz\n")
    tmp_env.git_config("init.templateDir", str(old))
    hook.install()
    ours = hook.template_dir()
    assert (ours / "hooks" / "post-checkout.chained").exists()
    assert (ours / "info" / "exclude").read_text(encoding="utf-8") == "zzz\n"
    # run our hook directly (inside a real clone) with a fresh-clone style argument
    assert _clone(tmp_env, "pre").returncode in (0, 3)  # git propagates the hook's code
    r = subprocess.run(hook_cmd(ours / "hooks" / "post-checkout") + ["0" * 40, "abc", "1"],
                       env=tmp_env.env, cwd=str(tmp_env.root / "pre"))
    assert r.returncode == 3
    assert marker.read_text(encoding="utf-8").split()[0] == "0" * 40
    assert wait_for(lambda: "record --via git-hook" in tmp_env.log())


def test_sha256_fresh_clone_detected(tmp_env):
    hook.install()
    assert _clone(tmp_env, "pre").returncode == 0
    assert wait_for(lambda: "git-hook" in tmp_env.log())
    subprocess.run(hook_cmd(hook.template_dir() / "hooks" / "post-checkout") + ["0" * 64, "a", "1"],
                   env=tmp_env.env, cwd=str(tmp_env.root / "pre"), check=True)
    assert wait_for(lambda: len(_records(tmp_env)) == 2)


def _records(tmp_env):
    return [l for l in tmp_env.log().splitlines() if "record --via git-hook" in l]


def test_reinstall_no_previous_has_no_stale_chained(tmp_env):
    old = tmp_env.root / "tplA"
    (old / "hooks").mkdir(parents=True)
    h = old / "hooks" / "post-checkout"
    h.write_bytes(b"#!/bin/sh\nexit 0\n")
    h.chmod(0o755)
    tmp_env.git_config("init.templateDir", str(old))
    hook.install()
    hook.uninstall()
    tmp_env.git_config("init.templateDir", str(tmp_env.root / "tplB"))  # nonexistent
    hook.install()
    hooks = hook.template_dir() / "hooks"
    assert not (hooks / "post-checkout.chained").exists()
    hook.uninstall()
    tmp_env.git("config", "--global", "--unset", "init.templateDir")
    hook.install()
    assert not (hooks / "post-checkout.chained").exists()


def test_reinstall_over_template_without_hook_records_once(tmp_env):
    a = tmp_env.root / "tplA"
    (a / "hooks").mkdir(parents=True)
    ha = a / "hooks" / "post-checkout"
    ha.write_bytes(b"#!/bin/sh\nexit 0\n")
    ha.chmod(0o755)
    tmp_env.git_config("init.templateDir", str(a))
    hook.install()
    hook.uninstall()
    b = tmp_env.root / "tplB"
    (b / "info").mkdir(parents=True)
    tmp_env.git_config("init.templateDir", str(b))
    hook.install()
    assert not (hook.template_dir() / "hooks" / "post-checkout.chained").exists()
    assert _clone(tmp_env).returncode == 0
    assert wait_for(lambda: len(_records(tmp_env)) >= 1)
    time.sleep(1)
    assert len(_records(tmp_env)) == 1


def test_worktree_add_does_not_record(tmp_env):
    hook.install()
    assert _clone(tmp_env).returncode == 0
    assert wait_for(lambda: len(_records(tmp_env)) == 1)
    dst = tmp_env.root / "dst"
    tmp_env.git("-C", str(dst), "worktree", "add", "-q", str(tmp_env.root / "wt"), "-b", "w")
    time.sleep(1)
    assert len(_records(tmp_env)) == 1


def test_unborn_init_checkout_does_not_record(tmp_env):
    hook.install()
    r = tmp_env.root / "fresh"
    tmp_env.git("init", "-q", str(r))
    tmp_env.git("-C", str(r), "checkout", "-q", "-b", "x")
    time.sleep(1)
    assert tmp_env.log() == ""


def test_template_dir_with_space(tmp_env, monkeypatch):
    monkeypatch.setenv("CLONEBOOK_HOME", str(tmp_env.root / "my data"))
    tmp_env.env["CLONEBOOK_HOME"] = str(tmp_env.root / "my data")
    hook.install()
    assert hook.status()["installed"]
    assert _clone(tmp_env).returncode == 0
    assert wait_for(lambda: len(_records(tmp_env)) == 1)
    hook.uninstall()
    assert tmp_env.git_config_get("init.templateDir") is None


def test_uninstall_without_saved_previous_leaves_setting(tmp_env):
    import json
    from clonebook.paths import data_dir
    tmp_env.git_config("init.templateDir", "/old")
    hook.install()
    cfg_file = data_dir() / "config.json"
    cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
    del cfg["hook_previous_template"]  # e.g. config.json was lost or reset
    cfg_file.write_text(json.dumps(cfg))
    with pytest.raises(hook.HookError, match="init.templateDir"):
        hook.uninstall()
    assert tmp_env.git_config_get("init.templateDir")  # not unset blindly


def test_uninstall_with_saved_null_unsets(tmp_env):
    import json
    from clonebook.paths import data_dir
    hook.install()
    assert json.loads((data_dir() / "config.json").read_text(encoding="utf-8"))["hook_previous_template"] is None
    hook.uninstall()
    assert tmp_env.git_config_get("init.templateDir") is None
