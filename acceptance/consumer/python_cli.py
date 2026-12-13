"""Python uses a source checkout and an import record, without release tags."""

import os
import shutil
import sys

from .project import FIXTURES, replace, run

WINDOWS = os.name == "nt"
framework = "framework"
lock = ".ckeletin-imported"
managed = (framework, lock)


def python():
    return os.environ.get("CKELETIN_PYTHON", sys.executable)


def init(upstream, project):
    run(upstream, python(), "-m", "framework.scaffold", project)
    run(project, python(), "-m", "venv", ".venv")
    run(project, build(project)[0], "-m", "pip", "install", "-q", "-r", "requirements.txt")


def build(project):
    return [project / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python"), "-m", "app"]


def customize(project):
    shutil.copytree(FIXTURES / "python", project, dirs_exist_ok=True)
    commands = project / "app/commands"
    surface = commands / "surface.py"
    replace(
        surface,
        "    flags: tuple[Flag, ...] = ()",
        "    flags: tuple[Flag, ...] = ()\n    children: tuple[str, ...] = ()",
    )
    replace(
        surface,
        "    return (\n        Command(",
        """    from app.commands.records import run as records

    return (
        Command("customer", "Customer records", records, children=("add", "list", "validate")),
        Command("invoice", "Invoice records", records, children=("validate",)),
        Command(""",
    )
    replace(
        commands / "dispatch.py",
        "        for flag in command.flags:",
        """        if command.children:
            nested = command_parser.add_subparsers(dest="action", required=True)
            for name in command.children:
                child = nested.add_parser(name)
                if name != "list":
                    child.add_argument("id")
        for flag in command.flags:""",
    )
    replace(
        commands / "catalog.py",
        '"commands": [],',
        '"commands": [_command(Command(name, name, command.run)) for name in command.children],',
    )
    with (project / "ckeletin-project.toml").open("a") as out:
        out.write('"app.output_format" = "json"\n')


def update(project, upstream, mode):
    modes = {"apply": [], "preview": ["--check"], "dry": ["--dry-run"]}
    return run(
        project,
        *build(project),
        "--output",
        "json",
        "update",
        "--upstream",
        upstream,
        "--ref",
        "main",
        *modes[mode],
        check=False,
    )


def break_build(tree):
    (tree / "lifecycle.py").write_text("deliberately_invalid(\n")
