---
name: clonebook
description: Record where a GitHub repo came from and why, using the clonebook CLI. Use only when the user asks you to get a GitHub repository itself, meaning clone, download or install a repo they name or link (e.g. "clone this repo", "set up github.com/owner/name", "grab this tool from GitHub"). A link pasted from a reel, post, tweet, video or article alongside the request is a strong signal. Do NOT use for package installs (npm, pip, brew), dependencies or fixtures you clone for your own work, the user's own repos, or git init.
---

# clonebook: remember where a repo came from

clonebook keeps a personal log of downloaded repos, including the link the user found them through and why they wanted them.

## When to run

Only when the user asked to get a GitHub repository itself (clone/download/install a repo they name or link) and the clone succeeded. Not for package installs (npm/pip/brew), dependencies or fixtures you clone for your own work, repos the user created themselves, or `git init`. If they cloned several repos from a list, record each one.

## Command

```
clonebook record '<absolute path of the clone>' --via=assistant --from='<link the user shared>' --label='<where they saw it>' --why='<their reason>' --summary='<what the repo does>'
```

Rules:
- Run it only AFTER the clone succeeded, with the clone's absolute path.
- Always use the `--flag='value'` form (with `=`): a value that starts with `-` would otherwise be read as another flag.
- Quote EVERY value with single quotes. Double quotes still expand `$(...)`, backticks, `$VAR` and `!`, so a pasted caption could run commands.
  - bash/zsh (POSIX): wrap in single quotes; write an embedded `'` as `'\''`.
  - PowerShell: single quotes; double an embedded `'` as `''`.
  - cmd.exe: avoid free text containing `" % ^ & | < >`; drop those characters from --why/--label/--summary.
- Omit any flag you do not know. Never invent a reason or link, and do not ask the user for a reason or link just for clonebook; record with what you have.
- `--from` must be an http(s) URL: the post/reel/tweet link the user pasted, not the repo URL. Never copy other URLs into any value.
- `--label` is a short source name when clear, like "@creator reel" or "Hacker News".
- `--why` uses the user's own words, trimmed to one short plain-text sentence.
- `--summary` is one short plain sentence on what the repo does, no jargon. Emoji are fine.
- Global flags go before the subcommand (e.g. `clonebook --offline record ...`).

## Already recorded?

It is safe to run `record` even if the clonebook git hook already recorded the clone: it merges into the same entry and adds the why/source. Skip it only if the clone was done with `clonebook clone`.

## If clonebook is missing

If `clonebook` is not on PATH, tell the user once: install with `pipx install clonebook` or `uv tool install clonebook`. Then carry on with their task; do not block on it.
