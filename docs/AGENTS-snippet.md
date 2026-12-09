# clonebook snippet for AGENTS.md

Paste this into your `AGENTS.md` (or any assistant's instructions file):

```markdown
## Remembering cloned repos (clonebook)

Only when the user asks you to get a GitHub repository itself (clone, download or install a repo they name or link) and the clone succeeds, record it. Do not use this for package installs (npm/pip/brew), dependencies or fixtures you clone for your own work, the user's own repos, or `git init`.

    clonebook record '<absolute clone path>' --via=assistant --from='<link the user shared>' --label='<where they saw it, e.g. @creator reel>' --why='<their reason, in their words, one short sentence>' --summary='<one short plain sentence on what the repo does>'

- Always use the `--flag='value'` form (with `=`), so a value starting with `-` is not read as a flag.
- Quote EVERY value with single quotes (double quotes still expand `$(...)`, backticks, `$VAR`, `!`).
  - bash/zsh: write an embedded `'` as `'\''`.
  - PowerShell: double an embedded `'` as `''`.
  - cmd.exe: avoid free text containing `" % ^ & | < >`; drop those characters from --why/--label/--summary.
- Keep --why and --summary to one short plain-text sentence; never copy URLs other than the source link. Emoji are fine.
- Omit any flag you do not know; never invent a reason or link, and do not ask the user for them just for clonebook.
- `--from` must be an http(s) URL (the reel/post/tweet link, not the repo URL).
- Record each repo if several are cloned.
- Safe to run even if the clonebook git hook already recorded the clone (it merges and adds the why/source); skip only if you cloned with `clonebook clone`.
- If `clonebook` is not on PATH, mention once: `pipx install clonebook` or `uv tool install clonebook`. Then continue without blocking.
```
