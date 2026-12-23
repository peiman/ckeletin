"""Python records the source commit used to initialize or update a project."""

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
    # Historical projects keep their app code across framework upgrades.
    structured = "class Positional:" in surface.read_text()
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
    child = "Command(name, name, command.run)"
    register = 'if name != "list":\n                    child.add_argument("id")'
    if structured:
        field = "    positionals: tuple[Positional, ...] = ()"
        replace(surface, field, field + """

    def child(self, name):
        args = () if name == "list" else (Positional("id"),)
        return Command(name, name, self.run, positionals=args)""")
        child = "command.child(name)"
        register = "add_positionals(child, command.child(name))"
    replace(
        commands / "dispatch.py",
        "        for flag in command.flags:",
        """        if command.children:
            nested = command_parser.add_subparsers(dest="action", required=True)
            for name in command.children:
                child = nested.add_parser(name)
                child.set_defaults(_command_path=f"{command.name} {name}")
                """ + register + """
        for flag in command.flags:""",
    )
    replace(
        commands / "catalog.py",
        '"commands": [],',
        f'"commands": [_command({child}) for name in command.children],',
    )
    with (project / "ckeletin-project.toml").open("a") as out:
        out.write('"app.output_format" = "json"\n')

    # The scaffold tests now run against a nested CLI with a JSON default.
    tests = project / "tests"
    replace(tests / "test_version.py", '"app", "version"]', '"app", "--output", "text", "version"]')
    replace(
        tests / "test_probe.py",
        '        self.assertEqual(proc.stdout, "hello\\n")',
        '''        import json
        self.assertEqual(json.loads(proc.stdout)["data"]["message"], "hello")''',
    )
    replace(
        tests / "test_catalog.py",
        '            if command.name == "update":',
        '''            if command.children:
                with tempfile.TemporaryDirectory() as tmp:
                    for child in command.children:
                        args = [] if child == "list" else ["123"]
                        proc = run(
                            [sys.executable, "-m", "app", "--output", "json", command.name, child, *args],
                            Path(tmp), {**env, "PYTHONPATH": str(ROOT)},
                        )
                        self.assertEqual(proc.returncode, 0, proc.stderr)
                        body = json.loads(proc.stdout)
                        self.assertEqual(body["command"], f"{command.name} {child}")
                        self.assertEqual(body["status"], "success")
                        self.assertIsNone(body["error"])
                        self.assertIsNotNone(body["data"])
                continue
            if command.name == "update":''',
    )


def extend_catalog(project):
    """Add invoice inspect and an optional label on both validation paths."""
    replace(project / "app/commands/surface.py", 'children=("validate",)',
            'children=("validate", "inspect")')
    commands = project / "app/commands"
    replace(commands / "surface.py", "return Command(name, name, self.run, positionals=args)",
            'flags = (Flag("--label", False, True),) if name == "validate" else ()\n'
            '        return Command(name, name, self.run, flags=flags, positionals=args)')
    replace(commands / "dispatch.py", "add_positionals(child, command.child(name))",
            "definition = command.child(name)\n"
            "                add_positionals(child, definition)\n"
            "                for flag in definition.flags:\n"
            "                    child.add_argument(flag.long, required=flag.required)")


def update(project, upstream, mode, *, ref="main", discard=False):
    modes = {"apply": [], "preview": ["--check"], "dry": ["--dry-run"]}
    return run(
        project,
        *build(project),
        "--output",
        "json",
        "update",
        "--upstream",
        upstream,
        *(["--ref", ref] if ref else []),
        *(["--discard"] if discard else []),
        *modes[mode],
        check=False,
    )


def break_build(tree):
    (tree / "lifecycle.py").write_text("deliberately_invalid(\n")
