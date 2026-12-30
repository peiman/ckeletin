"""Compare the Python reference with its live argparse tree and actual calls."""

import json
from pathlib import Path

from .catalog_fidelity import compare
from .consumer.project import replace, run
from .consumer.python_cli import python


def python_reference(project, check_json):
    reader = Path(__file__).parent / "consumer/reference/catalog.py"
    source = project / "app/commands/dispatch.py"
    original = source.read_bytes()

    def invoke(*args):
        return run(project, python(), "-m", "app", *args)

    def rejected(*args):
        result = run(project, python(), "-m", "app", *args, check=False)
        if result.returncode != 2 or not result.stderr:
            raise AssertionError(f"Reassess argparse refusal for {args}")

    def probe():
        expected = json.loads(run(project, python(), "-", stdin=reader.read_text()).stdout)
        actual = check_json(invoke("--output", "json", "catalog"), "catalog")["data"]
        compare(expected, actual)
        return expected

    baseline = probe()
    for path in [(), ("hello",)]:
        help_text = invoke(*path, "--help").stdout
        if "--help" not in help_text or help_text != invoke(*path, "-h").stdout:
            raise AssertionError(f"Reassess Python help for {path}")
        rejected(*path, "--version")
    check_json(invoke("--output", "json", "version"), "version")
    check_json(invoke("hello", "--output", "json"), "hello")
    rejected("hello", "--output", "invalid")
    rejected("update", "--dry-run")
    anchor = '    sub = parser.add_subparsers(dest="command")'
    try:
        replace(source, anchor, '    parser.add_argument("--trial-root", action="store_true", help="trial root")\n' + anchor)
        probe()
        check_json(invoke("--trial-root", "--output", "json", "hello"), "hello")
        rejected("hello", "--trial-root")
    finally:
        source.write_bytes(original)
    compare(baseline, probe())
    rejected("--trial-root", "hello")
    print("AGENT-006 python reference, parser-only root option and restoration matched", flush=True)
