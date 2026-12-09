"""Dev-only: build a static dashboard export from fake demo data (for the README screenshot).

Usage: python scripts/demo_data.py OUTPUT.html

Nothing here touches your real clonebook data; rows are made up in memory.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from clonebook import core, server  # noqa: E402

NOW = datetime.now(timezone.utc)


def iso(days: int) -> str:
    return (NOW - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def stamp(days: int) -> float:
    return (NOW - timedelta(days=days)).timestamp()


# (owner/repo, folder, days since touched, status, why, source label, source url,
#  summary, size MB, dirty, ahead, kind)
DEMO = [
    ("paperless-ngx/paperless-ngx", "paperless-ngx", 4, "active",
     "Scan and organize my paper documents", "@gittrend.io reel", "https://www.instagram.com/reel/DemoAAA1111/",
     "A document management system that turns scanned paper into a searchable archive.", 412, 0, 0, "git"),
    ("donnemartin/system-design-primer", "system-design-primer", 21, "active",
     "Study system design for interviews", "@thenadcoder reel", "https://www.instagram.com/reel/DemoBBB2222/",
     "A big collection of notes and diagrams on how large systems are designed.", 96, 0, 0, "git"),
    ("trycua/cua", "cua", 60, "idle",
     "Let AI agents use a computer", "@gittrend.io reel", "https://www.instagram.com/reel/DemoCCC3333/",
     "Tools that let AI agents click, type and browse inside a sandboxed computer.", 240, 3, 0, "git"),
    ("pallets/flask", "flask", 95, "idle", "", "", "",
     "A small and flexible framework for building web apps in Python.", 38, 0, 0, "git"),
    ("sindresorhus/awesome", "awesome", 300, "forgotten", "", "", "",
     "A curated list of awesome lists on every topic.", 14, 0, 0, "git"),
    ("gitroomhq/postiz-app", "postiz-app", 240, "forgotten",
     "Schedule social posts for the side project", "@repo.creative reel", "https://www.instagram.com/reel/DemoDDD4444/",
     "A self-hosted tool for scheduling and managing social media posts.", 520, 0, 0, "git"),
    ("vercel/next.js", "next.js", 410, "forgotten", "", "", "",
     "The React framework for building fast web applications.", 1850, 0, 0, "git"),
    (None, "cool-dashboard-main", 150, "idle",
     "Template I downloaded as a ZIP to copy ideas from", "", "",
     "", 22, None, None, "zip"),
]


def build_rows() -> list[dict]:
    rows = []
    for i, (slug, folder, days, status, why, label, url, summary, mb, dirty, ahead, kind) in enumerate(DEMO):
        git = kind == "git"
        facts = {
            "kind": kind, "last_commit": stamp(days) if git else None, "last_touched": stamp(days),
            "dirty": dirty, "ahead": ahead, "behind": 0 if git else None,
            "has_upstream": git, "size": mb * 1024 * 1024, "run": "", "status": status,
        }
        entry = {
            "path": f"/home/demo/Projects/{folder}",
            "remote": f"https://github.com/{slug}.git" if slug else None,
            "kind": kind, "added": iso(days + 1), "added_via": "hook" if why else "scan",
            "source_url": url, "source_label": label, "why": why, "tags": [],
            "summary": summary, "summary_from": "github" if summary else "",
            "pinned": False, "dismissed": False,
        }
        row = {**entry, **facts, "id": f"demo-{i}", "gone": False, "name": folder}
        row["safe_to_delete"], row["unsafe_reason"] = core.safe_to_delete(row)
        rows.append(row)
    return rows


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    out = Path(argv[1])
    out.write_text(server.render(build_rows(), None), encoding="utf-8")
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
