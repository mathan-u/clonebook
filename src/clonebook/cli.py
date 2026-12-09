from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from clonebook import __version__
from clonebook import core


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="clonebook",
        description="Track GitHub repositories you have downloaded.",
    )
    parser.add_argument("--version", action="version", version=f"clonebook {__version__}")
    parser.add_argument("--offline", action="store_true", help="never call the network")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("scan", help="find repos and refresh the list")

    p = sub.add_parser("list", help="show known repos")
    p.add_argument("--needs-why", action="store_true")
    p.add_argument("--idle", action="store_true")
    p.add_argument("--zip", action="store_true")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("record", help="remember a repo")
    p.add_argument("path")
    p.add_argument("--via", default="manual")
    p.add_argument("--from", dest="source_url", default="")
    p.add_argument("--why", default="")
    p.add_argument("--summary", default="")
    p.add_argument("--label", default="")

    p = sub.add_parser("note", help="add why/source to a repo")
    p.add_argument("query")
    p.add_argument("--why", default="")
    p.add_argument("--from", dest="source_url", default="")
    p.add_argument("--label", default="")
    p.add_argument("--tag", action="append", default=[])
    p.add_argument("--unskip", action="store_true",
                   help="ask for a reason again (undo the dashboard's Skip)")

    p = sub.add_parser("forget", help="remove a repo from clonebook (never touches files)")
    p.add_argument("query", metavar="name-or-id")

    p = sub.add_parser("clone", help="git clone and remember it")
    p.add_argument("url")
    p.add_argument("dest", nargs="?")
    p.add_argument("--from", dest="source_url", default="")
    p.add_argument("--why", default="")
    p.add_argument("--label", default="")

    p = sub.add_parser("roots", help="manage scan folders")
    rs = p.add_subparsers(dest="roots_cmd", required=True)
    rs.add_parser("list")
    rs.add_parser("add").add_argument("path")
    rs.add_parser("remove").add_argument("path")

    p = sub.add_parser("hook", help="record every future git clone automatically")
    hs = p.add_subparsers(dest="hook_cmd", required=True)
    hs.add_parser("install")
    hs.add_parser("uninstall")
    hs.add_parser("status")

    p = sub.add_parser("ui", help="open the local dashboard")
    p.add_argument("--no-scan", action="store_true", help="use the last scan")
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--no-open", action="store_true", help="do not open a browser")

    p = sub.add_parser("html", help="write a static, read-only dashboard file")
    p.add_argument("-o", "--output", default="clonebook.html")
    return parser


def _human(n) -> str:
    if n is None:
        return "-"
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def _trunc(s: str, n: int = 40) -> str:
    s = s or ""
    return s if len(s) <= n else s[: n - 1] + "…"


def _print_table(rows: list[dict]) -> None:
    if not rows:
        print("No repos found.")
        return
    width = max(len(r["name"]) for r in rows)
    for r in rows:
        size = ("≥" if r.get("size_approx") else "") + _human(r.get("size"))
        print(f"{r['name']:<{width}}  {r['status']:<10}  {size:>10}  "
              f"{_trunc(r.get('why', ''))}")


class _Progress:
    """One self-overwriting stderr line, only when stderr is a terminal."""

    def __init__(self) -> None:
        self.on = sys.stderr.isatty()
        self.width = 0

    def __call__(self, msg: str) -> None:
        if not self.on:
            return
        if len(msg) > 100:
            msg = "…" + msg[-99:]  # keep the count at the end visible
        sys.stderr.write("\r" + msg.ljust(self.width))
        sys.stderr.flush()
        self.width = len(msg)

    def done(self) -> None:
        if self.on and self.width:
            sys.stderr.write("\r" + " " * self.width + "\r")
            sys.stderr.flush()


def _scan(args) -> list:
    progress = _Progress()
    try:
        return core.scan_all(core.open_store(), core.get_roots(), args.offline,
                             progress=progress if progress.on else None)
    finally:
        progress.done()


def _cmd_scan(args) -> int:
    rows = _scan(args)
    print(f"Found {len(rows)} repos.")
    return 0


def _cmd_list(args) -> int:
    rows = core.last_rows(core.open_store())
    if rows is None:
        rows = _scan(args)
    if args.needs_why:
        rows = [r for r in rows
                if not r.get("why") and not r.get("gone") and not r.get("dismissed")]
    if args.idle:
        rows = [r for r in rows if r.get("status") in ("idle", "forgotten") and not r.get("gone")]
    if args.zip:
        rows = [r for r in rows if r.get("kind") == "zip"]
    if args.json:
        print(json.dumps(rows))
    else:
        _print_table(rows)
    return 0


def _cmd_record(args) -> int:
    path = Path(args.path)
    if not path.exists():
        print(f"clonebook: path does not exist: {path}", file=sys.stderr)
        return 1
    entry = core.record(core.open_store(), path, args.via, args.source_url, args.why,
                        args.summary, args.label, offline=args.offline)
    print(f"Recorded {entry['path']}")
    return 0


def _cmd_note(args) -> int:
    store = core.open_store()
    hit = store.find(args.query)
    if hit is None:
        print(f"clonebook: no repo matches '{args.query}'", file=sys.stderr)
        return 1
    rid, entry = hit
    fields: dict = {}
    for key, val in (("why", args.why), ("source_url", args.source_url),
                     ("source_label", args.label)):
        if val:
            fields[key] = val
    if args.tag:
        tags = list(entry.get("tags") or [])
        tags += [t for t in args.tag if t not in tags]
        fields["tags"] = tags
    store.upsert(rid, **fields)
    if args.unskip:
        store.set_fields(rid, dismissed=False)
    print(f"Noted {entry.get('path', rid)}")
    return 0


def _cmd_forget(args) -> int:
    store = core.open_store()
    hits = store.matches(args.query)
    if not hits:
        print(f"clonebook: no repo matches '{args.query}'", file=sys.stderr)
        return 1
    if len(hits) > 1:
        print(f"clonebook: '{args.query}' matches several repos; forget one by id or path:",
              file=sys.stderr)
        for rid, e in hits:
            print(f"  {rid}  {e.get('path', '')}", file=sys.stderr)
        return 1
    rid, entry = hits[0]
    store.remove(rid)
    print(f"Forgot {rid} ({entry.get('path') or 'no path'}). No files were touched.")
    return 0


def _cmd_clone(args) -> int:
    dest = args.dest or args.url.rstrip("/").replace("\\", "/").rsplit("/", 1)[-1] \
        .rsplit(":", 1)[-1].removesuffix(".git")
    cmd = ["git", "clone", "--", args.url] + ([args.dest] if args.dest else [])
    rc = subprocess.run(cmd).returncode
    if rc != 0:
        return rc
    why = args.why
    if not why and sys.stdin.isatty():
        try:
            why = input("Why are you grabbing this? (Enter to skip): ").strip()
        except EOFError:
            why = ""
    try:
        core.record(core.open_store(), Path(dest), "cli", args.source_url, why,
                    source_label=args.label, offline=args.offline)
    except Exception as exc:
        print(f"clonebook: the clone succeeded but recording failed: {exc}", file=sys.stderr)
    return 0


def _resolve(p: str) -> str:
    return str(Path(p).resolve())


def _cmd_roots(args) -> int:
    if args.roots_cmd == "list":
        for r in core.get_roots():
            print(r)
        return 0
    cfg = core.load_config(strict=True)
    target = str(Path(args.path).resolve())
    if args.roots_cmd == "add":
        roots = cfg.get("roots")
        if roots is None:
            roots = [str(Path.home())]
        if target not in [_resolve(r) for r in roots]:
            roots.append(target)
        cfg["roots"] = roots
    else:
        cfg["roots"] = [r for r in (cfg.get("roots") or [str(Path.home())])
                        if _resolve(r) != target]
    core.save_config(cfg)
    return 0


def _cmd_hook(args) -> int:
    from clonebook import hook
    try:
        if args.hook_cmd == "status":
            st = hook.status()
            print(f"installed: {'yes' if st['installed'] else 'no'}")
            print(f"template dir: {st['template_dir'] or '-'}")
            print(f"previous: {st['previous'] or '-'}")
        else:
            print(getattr(hook, args.hook_cmd)())
    except hook.HookError as exc:
        print(f"clonebook: {exc}", file=sys.stderr)
        return 1
    return 0


def _rows_provider(args, scan: bool):
    def provider() -> list[dict]:
        store = core.open_store()
        rows = None if scan else core.last_rows(store)
        return rows if rows is not None else _scan(args)
    return provider


def _cmd_ui(args) -> int:
    import secrets
    import webbrowser
    from clonebook import server
    store = core.open_store()
    token = secrets.token_urlsafe(24)
    first = [not args.no_scan]

    def provider() -> list[dict]:
        scan = first[0]
        first[0] = True  # later calls (Rescan) always scan
        return _rows_provider(args, scan)()
    if first[0] or core.last_rows(store) is None:
        print("Scanning… (first run can take a minute)", flush=True)
    srv = server.make_server(store, provider, token, args.port)
    port = srv.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    print(f"clonebook dashboard: {url}  (Ctrl-C to stop)", flush=True)
    if not args.no_open:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


def _cmd_html(args) -> int:
    from clonebook import server
    rows = _rows_provider(args, scan=False)()
    out = Path(args.output)
    out.write_text(server.render(rows, None), encoding="utf-8")
    print(f"Wrote {out}")
    return 0


_COMMANDS = {"ui": _cmd_ui, "html": _cmd_html, "hook": _cmd_hook, "scan": _cmd_scan, "list": _cmd_list, "record": _cmd_record,
             "note": _cmd_note, "forget": _cmd_forget, "clone": _cmd_clone, "roots": _cmd_roots}


def _warn_corrupt_store() -> None:
    try:
        backups = sorted(core.store_path().parent.glob(core.store_path().name + ".corrupt-*"))
    except OSError:
        return
    if backups:
        print(f"clonebook: warning: an unreadable store was set aside at {backups[-1]} "
              "(your notes from before that are in it)", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 0
    if not args.cmd:
        parser.print_help()
        return 0
    for stream in (sys.stdout, sys.stderr):
        # Windows consoles (cp1252 etc.) can't print every why/summary: never crash on it.
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(errors="replace")
            except (ValueError, OSError):
                pass
    _warn_corrupt_store()
    try:
        return _COMMANDS[args.cmd](args)
    except KeyboardInterrupt:
        return 130
    except FileNotFoundError as exc:
        if exc.filename == "git":
            print("clonebook: git is not installed or not on PATH", file=sys.stderr)
        else:
            print(f"clonebook: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"clonebook: {exc}", file=sys.stderr)
        return 1
