# SPDX-License-Identifier: GPL-3.0-or-later
"""Command line entry point: `hindsight` starts the app, `hindsight save` saves a clip."""

from __future__ import annotations

import argparse
import sys

from hindsight import APP_NAME, __version__

# Exit codes shared by the CLI.
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hindsight",
        description=f"{APP_NAME}: instant replay clipping for Linux.",
    )
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    sub.add_parser("save", help="save the running instance's replay buffer as a clip")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "save":
        print("hindsight save: not built yet (milestone 1).", file=sys.stderr)
        return EXIT_ERROR
    print(f"{APP_NAME} {__version__}: the app isn't built yet (milestone 1).", file=sys.stderr)
    return EXIT_ERROR
