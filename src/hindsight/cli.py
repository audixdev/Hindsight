# SPDX-License-Identifier: GPL-3.0-or-later
"""Command line entry point: `hindsight` starts the app, `hindsight save` saves a clip."""

from __future__ import annotations

import argparse
import logging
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
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="show gpu-screen-recorder's output"
    )
    parser.add_argument(
        "--no-hotkey",
        action="store_true",
        help="don't register a global shortcut (use `hindsight save` instead)",
    )
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    sub.add_parser("save", help="save the running instance's replay buffer as a clip")
    return parser


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="hindsight: %(message)s",
        stream=sys.stderr,
    )


def _save() -> int:
    from PySide6.QtCore import QCoreApplication

    from hindsight.service import Client, ClientError

    _app = QCoreApplication.instance() or QCoreApplication(sys.argv[:1])  # noqa: F841
    try:
        path = Client().save()
    except ClientError as e:
        print(f"hindsight: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(f"Clip saved: {path}")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    _setup_logging(args.verbose)
    if args.command == "save":
        return _save()
    from dataclasses import replace

    from hindsight.app import run
    from hindsight.settings import load_settings

    return run(replace(load_settings(), use_global_shortcut=not args.no_hotkey))
