---
name: clonebook
description: Record where a GitHub repo came from and why, using the clonebook CLI. Use whenever the user asks to clone, install, download, or "set up" a GitHub repository (e.g. "clone this repo", "install this tool", "set up github.com/owner/name"). A link pasted from a reel, post, tweet, video or article alongside the request is a strong signal to use this skill.
---

# clonebook: remember where a repo came from

clonebook keeps a personal log of downloaded repos, including the link the user found them through and why they wanted them.

## When to run

After you successfully clone a GitHub repo for the user, record it. If they cloned several repos from a list, record each one. Do not record repos the user created themselves.

## Command

```
clonebook record "<absolute path of the clone>" --via assistant --from "<link the user shared>" --label "<where they saw it>" --why "<their reason>" --summary "<what the repo does>"
```

Rules:
- Run it only AFTER the clone succeeded, with the clone's absolute path.
- Always quote every value with the shell's quoting; never put the user's text in unquoted.
- Omit any flag you do not know. Never invent a reason or a link.
- `--from` must be an http(s) URL: the post/reel/tweet link the user pasted, not the repo URL.
- `--label` is a short source name when clear, like "@creator reel" or "Hacker News".
- `--why` uses the user's own words, trimmed to one sentence.
- `--summary` is one plain sentence on what the repo does, no jargon.
- Global flags go before the subcommand (e.g. `clonebook --offline record ...`).

## If clonebook is missing

If `clonebook` is not on PATH, tell the user once: install with `pipx install clonebook` or `uv tool install clonebook`. Then carry on with their task; do not block on it.
