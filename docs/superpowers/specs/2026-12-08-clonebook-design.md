# clonebook — design

*Working name; `clonebook` is free on PyPI and npm (checked 2026-12-08).*

## Intent

People find GitHub repos in reels, tweets, newsletters and AI chats, download them
(`git clone`, an AI assistant installing it, or a ZIP), and weeks later can't remember
**what each one is, why they grabbed it, where they saw it, or whether they ever used it**.
The disk fills with forgotten folders like `coco`, `TwinDesk`, `MoneyPrinterTurbo`.

clonebook is a local "shelf" for everything you've downloaded from GitHub: for each repo it
shows what it is in plain words, *why you got it and where you found it*, whether you've
touched it since, how to launch it, and whether it's safe to delete.

Success: someone with 40 forgotten repos runs one install command and one scan, and within
five minutes can tell what each repo is, tag why they wanted the ones they remember, and
see which are safe to remove. New downloads get recorded automatically from then on.

## Who it's for

Anyone who downloads GitHub repos they discover online: developers and the
"saw it in a reel, asked Claude to install it" crowd. Windows, macOS and Linux.

## Goals

1. **Find** every repo already on disk: git clones *and* ZIP downloads (no `.git`).
2. **Explain** each one in plain words without needing an AI key.
3. **Remember why**: capture the source link + reason at download time where possible,
   and make it quick to add after the fact.
4. **Show usage**: last time you touched it, local changes, disk size.
5. **Launch**: open folder, open in editor, terminal here, run (detected start command).
6. **Help clean up**: flag repos that are idle, large, and have nothing unpushed.

## Non-goals (v1)

- Deleting or moving repos. clonebook shows what's safe to delete; the user deletes.
- Mac apps, Homebrew, Claude plugin/skill auditing (the earlier mac-inventory scope).
  Plenty of Claude auditors exist already.
- Syncing across machines, accounts, cloud anything.
- Keeping repos updated (`git pull` automation).
- A native desktop/menu-bar app (could come later on the same data).

## Anti-goals (failure even if it works)

- Sends anything off the machine without being asked. Only outbound call allowed is the
  public GitHub API for repo descriptions, and it must be possible to turn off (`--offline`).
- Modifies a user's repos, git config beyond the one documented hook setting, or shell
  profiles without an explicit command.
- Dashboard can be driven by another website (CSRF / DNS rebinding) to launch things.
- Needs a paid API key, an account, Docker, or Node to be useful.
- Install is more than one command for someone with Python.

## Constraints

- Python ≥ 3.9, **standard library only** (no dependencies → trivial install, small attack surface).
- Distributed on PyPI; install via `pipx install clonebook` or `uv tool install clonebook`.
- Works on Windows 10+, macOS 12+, mainstream Linux desktops. Paths, terminals, "open"
  commands and data directories all differ per OS — isolate them in one module.
- Must not be slow on a home folder: a scan of a typical home dir in < 30 s.

## Approaches considered

- **A. CLI + local web dashboard (chosen).** Python CLI; `clonebook ui` serves a dashboard on
  127.0.0.1. Reaches all three OSes, builds on the working mac-inventory scanner, easiest to
  publish. Cost: one terminal command to install.
- **B. Desktop menu-bar app.** Friendliest for ZIP-only users, but 3–4× the work and
  per-OS signing/notarisation. Deferred; could sit on top of A's data later.
- **C. Claude Code plugin only.** Fastest, but limits the audience to Claude users and lands
  in a crowded space (≥ 9 existing usage auditors). Rejected as the product; kept as one
  *capture path* inside A.

The user picked A and asked for Windows + Linux support alongside macOS.

## How it works

### Data store

One JSON file in the per-OS data dir:
macOS `~/Library/Application Support/clonebook/`, Linux `$XDG_DATA_HOME/clonebook/`
(default `~/.local/share/clonebook/`), Windows `%APPDATA%\clonebook\`.

```json
{
  "version": 1,
  "repos": {
    "<stable id>": {
      "path": "/home/u/Projects/coco",
      "remote": "https://github.com/coco-research/coco",
      "kind": "git" | "zip",
      "added": "2026-12-08T10:15:00Z",
      "added_via": "scan" | "git-hook" | "cli" | "assistant",
      "source_url": "https://www.instagram.com/reel/…",
      "source_label": "@gittrend.io reel",
      "why": "local research agent to try for job search",
      "tags": ["ai", "try-later"],
      "summary": "…plain-words description…",
      "summary_from": "github" | "readme" | "user" | "assistant",
      "pinned": false, "dismissed": false
    }
  }
}
```

Stable id: normalised remote URL for git repos (so a moved folder keeps its notes);
path hash for ZIPs/no-remote repos. Scanned facts (size, last touched, dirty, ahead/behind,
run command) are **computed fresh each scan and not stored**, except a cached copy for
the dashboard. Writes are atomic (write temp + rename). Missing folders are kept and shown
as "gone" until the user removes the entry, so notes aren't lost when a drive is unplugged.

### Finding repos (`clonebook scan`)

- Roots: home dir by default (depth 6), configurable (`clonebook roots add D:\code`).
- Skip: OS/system/cache dirs per platform (Library, AppData, node_modules, .cache,
  venvs, Trash, package-manager caches, editor/plugin caches like `~/.vscode/extensions`,
  `~/.claude/plugins`).
- **Git repos:** a dir containing `.git` (don't descend further).
- **ZIP downloads:** a dir without `.git` whose name matches `<name>-(main|master|<semver>)`
  **or** that contains a README plus a project manifest (package.json, pyproject.toml,
  requirements.txt, Cargo.toml, go.mod, *.sln, Makefile), located in Downloads/Desktop/
  Documents/configured roots, and not inside another found repo. Mark `kind: "zip"`,
  source unknown until the user sets it.

### Plain-words summary (no AI key)

Priority: user's own text → GitHub repo description + topics (public API, unauthenticated,
cached, respects 60 req/h; skipped with `--offline`) → first meaningful paragraph of the
README (strip badges/HTML/headings). The Claude skill (below) can write a better summary
into the same field when an assistant is used.

### Remembering why — capture paths

1. **`git clone` hook.** Git runs `post-checkout` after a clone. `clonebook hook install`
   sets the global `init.templateDir` to a clonebook template containing a `post-checkout`
   hook that calls `clonebook record --via git-hook "$PWD"` (non-interactive, never fails
   the clone, no-op if clonebook isn't installed). If the user already has
   `init.templateDir`, copy their template into ours and chain to any existing
   post-checkout; `clonebook hook uninstall` restores the previous setting.
   Git for Windows runs sh hooks via its bundled bash; ship a `.sh` hook only.
2. **`clonebook clone <url> [--from <link>] [--why "..."]`.** Wraps `git clone`, then
   records. If run in a terminal without `--why`, asks one optional question.
3. **AI assistant.** A Claude Code skill (`skills/clonebook/SKILL.md`, shipped in the repo
   and installable as a plugin) tells the assistant: when the user asks to clone/install a
   repo, run `clonebook record <path> --via assistant --from <link the user pasted>
   --why "<reason from the conversation>" --summary "<one line>"`. Same instructions in
   an `AGENTS.md` snippet for other assistants.
4. **After the fact.** Dashboard and `clonebook note <repo> --why … --from …`.
   The dashboard puts a "Why did you get this?" prompt on every repo with no `why`,
   newest first, so tagging 40 repos is quick.

### Dashboard (`clonebook ui`)

- Python `http.server` on 127.0.0.1, random free port, opens the browser.
- Security: random token baked into the page; every POST needs it in an `X-Token` header
  (forces CORS preflight, which the server never approves); Host header must be
  127.0.0.1/localhost; launch/edit actions accept only ids that exist in the store; the run
  command always comes from the scan, never from the request.
- Single self-contained HTML page (no CDN), light/dark, carried over from mac-inventory.
- Views: **All repos** table (name, summary, why/source, status, last touched, size,
  local changes, launch buttons), filters (needs-a-why, idle > 90d, large, ZIPs, gone),
  search across name/summary/why/tags, inline edit of why / source link / tags.
- "Safe to delete?" column: ✅ when no uncommitted changes, nothing unpushed and the remote
  still exists on GitHub; ⚠️ otherwise with the reason. Shows total reclaimable size.
- `clonebook html` writes a read-only static snapshot (no launch/edit) for sharing.

### Status

Last touched = max(latest commit by the local git user, newest working-tree file mtime,
bounded walk). Active ≤ 30 days, Idle ≤ 180, Forgotten older. Thresholds configurable.

### Launching (per OS, one module)

| Action | macOS | Windows | Linux |
|---|---|---|---|
| Open folder | `open` | `os.startfile` | `xdg-open` |
| Editor | first of `code`, `cursor`, `zed`, `subl` on PATH (configurable) | same | same |
| Terminal here | Terminal.app via `osascript` (iTerm if configured) | Windows Terminal `wt -d`, else `cmd /k` | `$TERMINAL`, then `x-terminal-emulator`, `gnome-terminal`, `konsole`, `xterm` |
| Run | terminal-here + detected command | same | same |

Run command detection carried over from mac-inventory (package.json scripts with the
right package manager, compose file, Makefile target, server/app/main.py, index.html),
plus `Cargo.toml` → `cargo run`, `go.mod` → `go run .`. Shown before running; never auto-run.

### CLI

```
clonebook scan                      # find repos, update store
clonebook ui                        # dashboard (scans first unless --no-scan)
clonebook list [--needs-why|--idle|--zip] [--json]
clonebook clone <url> [--from L] [--why W]
clonebook record <path> [--via V] [--from L] [--why W] [--summary S]
clonebook note <name|path> [--why W] [--from L] [--tag T]
clonebook hook install|uninstall|status
clonebook roots list|add|remove
clonebook html [-o file]
```

### Repo layout & release

`src/clonebook/` (cli, store, scan, describe, hook, launch/platform, server, ui.html),
`skills/clonebook/SKILL.md` + `.claude-plugin/` manifest, `tests/`, README with a GIF,
MIT licence. CI: GitHub Actions running tests on ubuntu/macos/windows × Python 3.9 & 3.13.
Release to PyPI via trusted publishing on tag.

Publishing the GitHub repo and PyPI package happens only after the user confirms
(account, public visibility, name).

## Left to the builder

- Exact skip lists per OS, README paragraph extraction heuristics, table styling details.
- Test fixtures (fake home dirs with git repos, ZIP-style folders, moved repos).
- How the scan reports progress.
