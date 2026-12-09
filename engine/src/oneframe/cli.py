"""What every developer tool shares (spec 028, requirement 2): its `--help`, which says in one line
what it does, gives an example and helps with each argument; its exit codes; the arguments several
tools take, worded once; and how it ends, with a message for a person that says what happened and
what to do next, never a stack trace or an exception's name.

Exit codes, the same for every tool and documented in docs/development.md:

    0    done
    1    failed: the work began and did not finish, or a check found a problem
    2    bad input: an unknown name, a missing argument, a data root that cannot be used; nothing
         was started
    130  stopped by Ctrl+C
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import NoReturn

from oneframe import __version__
from oneframe.errors import Failure
from oneframe.files import join_and
from oneframe.layout import RootRefused, open_root

DONE, FAILED, BAD_INPUT, STOPPED = 0, 1, 2, 130
EXIT_CODES = "Exit codes: 0 done, 1 failed, 2 bad input (nothing was started), 130 stopped by Ctrl+C."
HELP_NEXT = "Add --help to see how to use it."
BUG_NEXT = (
    "This is a fault in the tool, not in what you asked. `npm run diagnose` writes a report to hand over."
)


class BadInput(Exception):
    """What the person asked for cannot be done as asked; the message says why and what to do."""


class ToolParser(argparse.ArgumentParser):
    """A tool's arguments: `summary` is its one line, `example` a command a person may copy. A
    mistake in the arguments says what was wrong and how to see the help, and exits BAD_INPUT."""

    def __init__(self, prog: str, summary: str, example: str, **kwargs: object) -> None:
        super().__init__(
            prog=prog,
            description=summary,
            epilog=f"Example:\n  {example}\n\n{EXIT_CODES}",
            formatter_class=argparse.RawDescriptionHelpFormatter,
            **kwargs,  # type: ignore[arg-type]
        )

    def error(self, message: str) -> NoReturn:
        say(f"{self.prog}: {message[:1].upper()}{message[1:]}. {HELP_NEXT}")
        raise SystemExit(BAD_INPUT)


def add_data(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--data",
        type=Path,
        default=None,
        help="the data folder to use (default: ONEFRAME_DATA, else the dev data folder)",
    )


def add_nodes(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--nodes",
        type=Path,
        action="append",
        default=None,
        metavar="FOLDER",
        help="a folder of nodes; repeat for more (default: the repo's nodes/)",
    )


def add_runtimes(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--runtimes",
        type=Path,
        action="append",
        default=None,
        metavar="FOLDER",
        help="a folder of runtime definitions; repeat for more (default: the repo's runtimes/)",
    )


def add_uv(parser: argparse.ArgumentParser, home: bool = True) -> None:
    parser.add_argument("--uv", default=None, help="the uv to run (default: ONEFRAME_UV, else uv on PATH)")
    if home:
        parser.add_argument(
            "--uv-home",
            type=Path,
            default=None,
            metavar="FOLDER",
            help="where uv keeps its cache and Pythons (default: under the data folder)",
        )


def add_out(parser: argparse.ArgumentParser, what: str = "the report") -> None:
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        metavar="FILE",
        help=f"where to write {what}, a file or a folder (default: the data folder's reports/)",
    )


def open_tool_root(data: Path | None) -> Path:
    """The data root a tool opens (`--data`, else the dev root), as the engine opens it, with its
    warnings said; BadInput when it cannot be used: a newer layout, or a folder that cannot be made
    or written."""
    try:
        root, warnings = open_root(data.resolve() if data else None, version=__version__)
    except RootRefused as exc:
        raise BadInput(message_of(exc)) from exc
    except OSError as exc:
        where = data or exc.filename or "the data folder"
        raise BadInput(
            f"The data folder {where} cannot be used: {exc.strerror or exc}. Choose a folder you can "
            "write to, with --data or ONEFRAME_DATA, then try again."
        ) from exc
    for warning in warnings:
        say(warning)
    return root.resolve()


def say(text: str) -> None:
    """A line for the person running the tool, on stderr, at once."""
    print(text, file=sys.stderr, flush=True)


def not_found(kind: str, name: str, choices: Iterable[str]) -> BadInput:
    """An unknown name, with the names there are: "No node called 'x'. The nodes are: a and b."."""
    known = sorted(choices)
    listed = f" The {kind}s are: {join_and(known)}." if known else f" There are no {kind}s to choose from."
    return BadInput(f"No {kind} called {name!r}.{listed}")


def message_of(exc: BaseException) -> str:
    """An error as a person reads it: what happened and what to do next."""
    if isinstance(exc, Failure):
        return " ".join(part for part in (str(exc), exc.next) if part)
    if isinstance(exc, BadInput):
        return str(exc)
    if isinstance(exc, OSError):
        what = exc.strerror or str(exc)
        where = f": {exc.filename}" if exc.filename else ""
        return f"{what}{where}. Check the folder exists and you may write to it, then try again."
    text = str(exc).strip().rstrip(".") or "Something went wrong"
    return f"{text}. {BUG_NEXT}"


def run(main: Callable[[list[str] | None], int], argv: list[str] | None = None) -> int:
    """`main(argv)`, ended as every tool ends: its own code; BAD_INPUT for a BadInput; STOPPED for
    Ctrl+C; FAILED for anything else, said as message_of says it, with no trace."""
    try:
        return main(argv)
    except KeyboardInterrupt:
        say("Stopped.")
        return STOPPED
    except BadInput as exc:
        say(message_of(exc))
        return BAD_INPUT
    except Exception as exc:  # the person gets words, never a trace (spec 028)
        say(message_of(exc))
        return FAILED
