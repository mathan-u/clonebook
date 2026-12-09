# clonebook snippet for AGENTS.md

Paste this into your `AGENTS.md` (or any assistant's instructions file):

```markdown
## Remembering cloned repos (clonebook)

When the user asks you to clone, install, download or set up a GitHub repo, and the clone succeeds, record it:

    clonebook record "<absolute clone path>" --via assistant --from "<link the user shared>" --label "<where they saw it, e.g. @creator reel>" --why "<their reason, in their words, one sentence>" --summary "<one plain sentence on what the repo does>"

- Quote every value with the shell's quoting.
- Omit any flag you do not know; never invent a reason or link.
- `--from` must be an http(s) URL (the reel/post/tweet link, not the repo URL).
- Record each repo if several are cloned. Skip repos the user created themselves.
- If `clonebook` is not on PATH, mention once: `pipx install clonebook` or `uv tool install clonebook`. Then continue without blocking.
```
