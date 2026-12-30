"""AGENT-006. Challenge the Go reference's actual Cobra parser and machine output."""

import json
from pathlib import Path
import sys

from .catalog_fidelity import compare
from .consumer.project import run


def go_reference(project, check_json):
    """Use only the disposable upstream copy, keeping the generated demo independent."""
    reader = Path(__file__).parent / "consumer/reference/catalog.go"
    binary = project.parent / ("reference.exe" if sys.platform == "win32" else "reference")

    def invoke(*args):
        return run(project, binary, *args)

    def rejected(*args):
        failure = run(project, binary, *args, check=False)
        if failure.returncode != 1 or not failure.stderr.strip():
            raise AssertionError(f"Reassess the reference parser for {args}")

    def probe():
        run(project, "go", "build", "-o", binary, ".")
        tree = json.loads(run(project, "go", "run", reader).stdout)
        actual = check_json(invoke("--output", "json", "catalog"), "catalog")["data"]
        compare(tree, actual)
        return tree

    baseline = probe()
    root = invoke("--help").stdout
    child = invoke("ping", "--help").stdout
    if ("--version" not in root or "--help" not in root or "--version" in child
            or "--help" not in child or child != invoke("help", "ping").stdout):
        raise AssertionError("Reassess Go help and version scope")
    invoke("--version")
    check_json(invoke("--output", "json", "--version"), "version")
    for args in [("version",), ("--version", "ping"), ("ping", "--version"),
                 ("completion", "invalid"), ("completion", "bash", "zsh")]:
        rejected(*args)
    for args in [(), ("bash",), ("zsh",), ("fish",), ("powershell",)]:
        invoke("completion", *args)

    # Cobra resolves the child before parsing its flags. A non-persistent
    # option works on the root itself, on neither side of a child command.
    fixture = project / "cmd/trial_region.go"
    with fixture.open("x") as source:
        source.write('''package cmd

func init() {
    RootCmd.Flags().String("trial-region", "", "Root-only catalog trial")
}
''')
    try:
        probe()
        check_json(invoke("--trial-region", "east", "--output", "json", "--version"), "version")
        rejected("--trial-region")
        rejected("--trial-region", "east", "ping")
        rejected("ping", "--trial-region", "east")
    finally:
        fixture.unlink()
    compare(baseline, probe())
    rejected("--trial-region", "east", "--version")
    print("AGENT-006 go reference, parser-only root option and restoration matched", flush=True)
