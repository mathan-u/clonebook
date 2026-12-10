<p align="center">
  <a href="https://github.com/mathan-u/clonebook">
    <img alt="clonebook" src="https://raw.githubusercontent.com/mathan-u/clonebook/main/docs/logo.svg?sanitize=true" width="420">
  </a>
</p>

<h2 align="center">Remember why you cloned it</h2>

<p align="center">
  <em>git clone</em>
  · <em>ZIP downloads</em>
  · <em>AI assistants</em>
  <br/>
  <em>Windows</em>
  · <em>macOS</em>
  · <em>Linux</em>
</p>

<p align="center">
  <a href="https://github.com/mathan-u/clonebook/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/mathan-u/clonebook/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://pypi.org/project/clonebook/"><img alt="PyPI" src="https://img.shields.io/pypi/v/clonebook?color=2da44e"></a>
  <a href="https://pypi.org/project/clonebook/"><img alt="Python versions" src="https://img.shields.io/pypi/pyversions/clonebook"></a>
  <img alt="Zero dependencies" src="https://img.shields.io/badge/dependencies-0-2da44e">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-blue"></a>
</p>

## Intro

You saw a cool GitHub repo in a reel, cloned it, and forgot why. clonebook remembers.

It finds every repo you have downloaded, explains each one in plain words, remembers where
you found it (like an Instagram reel link) and why you wanted it, and tells you which ones are
safe to delete. Everything stays on your own computer.

### Before

```
$ ls ~/Projects
awesome  cua  flask  next.js  paperless-ngx  postiz-app  system-design-primer
```

### After

```
$ clonebook list
paperless-ngx         active        412.0 MB  Scan and organize my paper documents
system-design-primer  active         96.0 MB  Study system design for interviews
cua                   idle          240.0 MB  Let AI agents use a computer
postiz-app            forgotten     520.0 MB  Schedule social posts for the side proj…
flask                 idle           38.0 MB
awesome               forgotten      14.0 MB
```

Or open the dashboard with `clonebook ui`:

![The clonebook dashboard](https://raw.githubusercontent.com/mathan-u/clonebook/main/docs/screenshot.png)

---

**[Install](#install)** · **[Quick start](#60-second-quick-start)** · **[Commands](#commands)** · **[Privacy and safety](#privacy-and-safety)** · **[Claude Code plugin](#claude-code-plugin)** · **[FAQ](#faq)**

---

## Install

clonebook needs **git** and **Python 3.9 or newer**. It has no other dependencies.

```
pipx install clonebook
# or
uv tool install clonebook
```

## 60-second quick start

```
clonebook scan          # find the repos already on your computer
clonebook ui            # open the dashboard in your browser
clonebook hook install  # from now on, every `git clone` is remembered automatically
```

In the dashboard, every repo without a reason shows a "Why did you get this?" box. Type
a few words, paste the link you found it through, done.

## Four ways clonebook learns *why* you got a repo

1. **Automatically, when you clone (git hook).** After `clonebook hook install`, a plain
   `git clone` is recorded by itself, with no extra typing.
2. **Clone with a note.**
   ```
   clonebook clone https://github.com/owner/repo --from https://instagram.com/reel/abc --why "Study system design"
   ```
3. **Ask your AI assistant.** Install the Claude Code skill (below), or paste
   [`docs/AGENTS-snippet.md`](docs/AGENTS-snippet.md) into your `AGENTS.md`. When you say
   "clone this repo, I saw it in this reel", the assistant records the link and your reason.
4. **After the fact.** For repos you cloned long ago, use the dashboard's "why" prompt, or
   ```
   clonebook note system-design-primer --from https://instagram.com/reel/abc --label "@creator reel" --why "Study system design"
   ```

## Commands

| Command | What it does |
|---|---|
| `clonebook scan` | Find repos in your scan folders and refresh the list |
| `clonebook ui [--no-scan] [--no-open] [--port N]` | Open the dashboard |
| `clonebook list [--needs-why] [--idle] [--zip] [--json]` | Show known repos in the terminal |
| `clonebook clone URL [DEST] [--from LINK] [--why TEXT] [--label TEXT]` | `git clone`, then remember it |
| `clonebook record PATH [--via V] [--from LINK] [--why TEXT] [--label TEXT] [--summary TEXT]` | Remember a repo that is already on disk |
| `clonebook note NAME [--why TEXT] [--from LINK] [--label TEXT] [--tag T] [--unskip]` | Add a reason, source or tag to a known repo; `--unskip` asks for a reason again after you pressed Skip |
| `clonebook forget NAME-OR-ID` | Remove a repo from clonebook's list (only clonebook's note; your files are never touched) |
| `clonebook roots list / add PATH / remove PATH` | Choose which folders are scanned (default: your home folder) |
| `clonebook hook install / uninstall / status` | Turn automatic recording of `git clone` on or off |
| `clonebook html [-o FILE]` | Write a read-only dashboard snapshot file (it contains your folder paths and repo names: check before sharing) |
| `clonebook --offline ...` | Never touch the network |

## Privacy and safety

**Network.** clonebook asks the public GitHub API for each repo's one-line description
(no login, results cached). That means the owner/name of each repo with a GitHub remote is
sent to api.github.com, **including private repos**. Nothing else is sent, and no code,
paths or notes ever leave your machine. Use `--offline` to turn it off completely; clonebook
then falls back to the first paragraph of the repo's README.

**What it changes on your machine.**
- It keeps its own data in one folder: `~/Library/Application Support/clonebook` (macOS),
  `~/.local/share/clonebook` or `$XDG_DATA_HOME/clonebook` (Linux), `%APPDATA%\clonebook`
  (Windows). Set `CLONEBOOK_HOME` to put it somewhere else.
- `clonebook hook install` is the only thing that touches your git setup: it sets git's global
  `init.templateDir` to a small clonebook template containing a `post-checkout` hook. If you
  already had a template directory, it is copied at install time and your old hook still runs.
  `clonebook hook uninstall` puts your previous setting back (or removes the setting if there was none).
- It **never deletes or modifies your repos.** It only reads them, with git's optional writes
  (index refresh) and any programs a repo's own git config asks for (fsmonitor, filters, hooks)
  switched off. "Safe to delete" is only a hint; you delete things yourself.

**The dashboard** listens on `127.0.0.1` only (not reachable from other computers), and every
change needs a random token that exists only in the page it served you. On a shared computer,
other people logged in to the same machine can still connect to that port and read the list
(but not change anything without the token); stop the dashboard (Ctrl-C) when you are done.

**The hook in old clones.** Repos cloned while the hook was on keep a copy of clonebook's
`.git/hooks/post-checkout`. It only acts on the very first checkout of a fresh clone, so in an
existing repo it is a harmless no-op (and it is skipped if clonebook is not installed). Delete it
from those repos if you like.

## Claude Code plugin

```
/plugin marketplace add mathan-u/clonebook
/plugin install clonebook@clonebook
```

The plugin teaches Claude to run `clonebook record` after it clones a repo for you. It needs the
`clonebook` command installed (see Install).

## FAQ

**Where is my data?** In the data folder listed above: `store.json` (your notes) plus small caches.
Run `clonebook roots list` to see which folders are scanned.

**How is "safe to delete" decided?** A repo is marked safe only if it is a real git clone with
a remote, git could check it, and all of these hold: no uncommitted changes, no unpushed commits
on *any* local branch, every local branch has an upstream, no stashed changes, and no submodules.
When you are online, clonebook also checks the repo still exists on GitHub (a deleted, renamed or
private repo is never marked safe); offline, that check is skipped. ZIP downloads are never marked
safe, and the dashboard shows the reason for everything else. **Git-ignored files are not
checked**: a `.env`, local database or downloaded model inside the folder is not on GitHub, so
look before you delete.

**What does scanning skip?** Dependency and cache folders (`node_modules`, `.venv`, `Library`,
`AppData`, ...) and hidden folders whose name starts with `.`. To scan a hidden folder, add it
with `clonebook roots add ~/.something`. Sizes marked `≥` did not count dependency folders.

**Opening a terminal on Linux** is best effort: clonebook tries `gnome-terminal`, `konsole`,
`x-terminal-emulator` and `xterm`. If yours is not detected, set `"terminal": "your-terminal"`
in `config.json` in the data folder (or the `TERMINAL` environment variable).

**Does it work on Windows?** Yes. Git for Windows runs the hook through its bundled bash, so
install Git for Windows. Data lives in `%APPDATA%\clonebook`.

**The hook did not record one of my clones.** The hook only records clones whose remote is named
`origin`, and it skips clones made with `--separate-git-dir`. `clonebook scan` still finds those.

**I already use a git template directory.** `hook install` copies it into clonebook's template and
chains to any existing `post-checkout`. `hook uninstall` restores your original setting.

**Can I use it without the hook?** Yes. `scan` plus the dashboard's "why" prompts is enough.

## Contributing

Bug reports and pull requests are welcome at
[github.com/mathan-u/clonebook/issues](https://github.com/mathan-u/clonebook/issues).

### Development

```
python -m venv .venv && .venv/bin/pip install -e . pytest
.venv/bin/pytest -q
python scripts/demo_data.py demo.html   # fake-data dashboard, used for the screenshot
```

## License

[MIT](LICENSE)
