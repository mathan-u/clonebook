from __future__ import annotations

import argparse

from clonebook import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="clonebook",
        description="Track GitHub repositories you have downloaded.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"clonebook {__version__}",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 0
    del args  # no subcommands yet; later tasks add them
    parser.print_help()
    return 0
