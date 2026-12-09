"""Every developer tool helps and ends as oneframe/cli.py says (spec 028, AC2): `--help` with a
one-line description, an example and help for each argument; human text, never a trace; the
documented exit codes; not-found names the choices; an unusable `--data` says what to do."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import fit_check
import pytest

from oneframe import BUILTIN_NODES_DIR, bench_fit, bench_runtime, cli, diagnose, runtime_check
from oneframe.models import tools as model_tools


def _run_on_cpu() -> ModuleType:
    from models import run_on_cpu

    return run_on_cpu


TOOLS: dict[str, Callable[[], ModuleType]] = {
    "bench:fit": lambda: bench_fit,
    "bench:runtime": lambda: bench_runtime,
    "diagnose": lambda: diagnose,
    "runtime:check": lambda: runtime_check,
    "models": lambda: model_tools,
    "bench:fit-check": lambda: fit_check,
    "run_on_cpu": _run_on_cpu,
}


def _parsers(found: argparse.ArgumentParser) -> list[argparse.ArgumentParser]:
    """The parser and each of its subcommands' parsers."""
    subs = [a for a in found._actions if isinstance(a, argparse._SubParsersAction)]
    return [found, *(p for sub in subs for p in sub.choices.values())]


@pytest.mark.parametrize("name", sorted(TOOLS))
def test_each_dev_tool_helps_and_exits_cleanly(
    name: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = TOOLS[name]()
    for found in _parsers(module.parser()):
        assert isinstance(found, cli.ToolParser), f"{found.prog} is not a cli.ToolParser"
        text = found.format_help()
        # One line that says what it does, an example a person may copy, and the exit codes.
        assert found.description and "\n" not in found.description.strip(), found.prog
        assert "Example:\n  " in text, found.prog
        assert cli.EXIT_CODES in text, found.prog
        for action in found._actions:
            assert action.help and action.help.strip(), f"{found.prog}: {action.dest} has no help"
        # A mistake in the arguments: what was wrong, how to see the help, exit 2, no trace.
        with pytest.raises(SystemExit) as ended:
            found.parse_args(["--no-such-option"])
        assert ended.value.code == cli.BAD_INPUT
        err = capsys.readouterr().err
        assert cli.HELP_NEXT in err and "Traceback" not in err and "usage:" not in err, err

    # An unusable data folder: a path under a file, made here, inside the test's own folder.
    blocker = tmp_path / "a-file"
    blocker.write_text("not a folder", encoding="utf-8")
    argv = {"models": ["download", "any.node"], "bench:fit": ["any.node"], "bench:runtime": ["any_runtime"]}
    code = module.main([*argv.get(name, []), "--data", str(blocker / "data")])
    out, err = capsys.readouterr()
    assert code == cli.BAD_INPUT, (name, out, err)
    # What happened (the folder, or the report in it, cannot be used) and what to do next.
    assert "cannot be" in err and str(blocker) in err, err
    assert "folder you can write to, with --data or ONEFRAME_DATA" in err, err
    assert "Traceback" not in out + err and "Error:" not in err, err


def test_not_found_names_the_choices_and_says_what_to_do(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = model_tools.main(["download", "no.such.node", "--data", str(tmp_path / "data")])
    err = capsys.readouterr().err
    assert code == cli.BAD_INPUT
    assert "No node called 'no.such.node'. The nodes are: " in err
    known = sorted(p.parent.name for p in BUILTIN_NODES_DIR.glob("*/node.json"))
    assert all(node in err for node in known), err
    assert " and " in err  # natural English, not a bare comma list
    assert str(cli.not_found("thing", "x", [])) == "No thing called 'x'. There are no things to choose from."


def test_the_exit_codes_are_the_documented_four(capsys: pytest.CaptureFixture[str]) -> None:
    def done(argv: list[str] | None) -> int:
        return cli.DONE

    def bad(argv: list[str] | None) -> int:
        raise cli.BadInput("No graph called 'x'. Pick one of the graphs in graphs/.")

    def stopped(argv: list[str] | None) -> int:
        raise KeyboardInterrupt

    def broken(argv: list[str] | None) -> int:
        raise ValueError("the scale went negative")

    def unwritable(argv: list[str] | None) -> int:
        raise PermissionError(13, "Permission denied", "D:/somewhere/report.md")

    assert (cli.DONE, cli.FAILED, cli.BAD_INPUT, cli.STOPPED) == (0, 1, 2, 130)
    assert cli.run(done) == 0
    assert cli.run(bad) == 2
    assert "No graph called 'x'." in capsys.readouterr().err
    assert cli.run(stopped) == 130
    assert capsys.readouterr().err.strip() == "Stopped."
    assert cli.run(broken) == 1
    err = capsys.readouterr().err
    # What happened, and what to do next; never the exception's name or a trace.
    assert err.startswith("the scale went negative. ") and cli.BUG_NEXT in err
    assert "ValueError" not in err and "Traceback" not in err
    assert cli.run(unwritable) == 1
    err = capsys.readouterr().err
    assert "Permission denied: D:/somewhere/report.md. Check the folder exists" in err
    assert "PermissionError" not in err
    docs = (Path(__file__).resolve().parents[2] / "docs" / "development.md").read_text(encoding="utf-8")
    for code, meaning in ((0, "done"), (1, "failed"), (2, "bad input"), (130, "stopped")):
        assert f"| {code} " in docs and meaning in docs.lower(), (code, meaning)


def test_a_download_says_size_destination_and_completion(capsys: pytest.CaptureFixture[str]) -> None:
    last: dict[str, object] = {"title": "MoGe-2 (depth)", "store": Path("D:/store")}
    start = {"event": "model.start", "what": "download", "files": ["a", "b"], "bytes": 1_323_815_904}
    model_tools._shown(start, last)
    model_tools._shown({"event": "model.done", "files": [{"name": "a", "outcome": "downloaded"}]}, last)
    err = capsys.readouterr().err
    assert "Downloading 2 files of MoGe-2 (depth) (1.3 GB) into the model store, " in err, err
    assert str(Path("D:/store")) in err, err
    assert "Done: MoGe-2 (depth)'s files are in the model store" in err, err
    assert "{" not in err  # human text, no JSON dump
