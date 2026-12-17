"""ARCH-006. Challenge generated entry points without grading application design."""
import json
import os
from pathlib import Path
import sys
import tempfile

import pytest

from .consumer import golang, python_cli, rust
from .consumer.project import cli, replace, run
from .lifecycle import initialize

ENTRIES = {
    "go": ("main.go", golang, {
        "business": ("return output.Execute", "_ = 20 * 25 / 100\n\treturn output.Execute"),
        "config": ("os.Exit(run())", '_ = os.Getenv("DEMO_MODE") == "fast"\n\tos.Exit(run())'),
        "status": ("os.Exit(run())", "os.Exit(run() + 1)"),
    }),
    "python": ("app/__main__.py", python_cli, {
        "business": ("return main()", "tax = 20 * 0.25\n    return main()"),
        "config": ("raise SystemExit", 'import os\n    fast = os.getenv("DEMO_MODE") == "fast"\n    raise SystemExit'),
        "status": ("SystemExit(entry())", "SystemExit(entry() + 1)"),
    }),
    "rust": ("crates/cli/src/main.rs", rust, {
        "business": ("std::process::exit", "let _tax = 20 * 25 / 100;\n    std::process::exit"),
        "config": ("std::process::exit", 'let _fast = std::env::var("DEMO_MODE").unwrap_or_default() == "fast";\n    std::process::exit'),
        "status": ("));", ") + 1);"),
    }),
}


def rejected(project, language):
    """Missing tests, unrelated failures and compiler errors are inconclusive."""
    if language == "python":
        script = ("from framework.checks.layers import entry_is_bootstrap\n"
                  "from pathlib import Path\nimport json\n"
                  "print(json.dumps(entry_is_bootstrap(Path.cwd())))")
        errors = json.loads(run(project, python_cli.build(project)[0], "-c", script).stdout)
        if not isinstance(errors, list) or not all(isinstance(item, str) for item in errors):
            raise ValueError(f"Invalid Python inspection: {errors}")
        if not errors:
            return False
        if len(errors) == 1 and errors[0].startswith("app/__main__.py: ARCH-006"):
            return True
        raise ValueError(f"Unexpected Python inspection: {errors}")
    if language == "go":
        name = "TestEntryOnlyBootstraps"
        result = run(project, "go", "test", "-count=1", "-v", "-run", f"^{name}$", ".", check=False)
        passed, failed = f"--- PASS: {name} ", f"--- FAIL: {name} "
    else:
        name = "entry_only_bootstraps"
        result = run(project, "cargo", "test", "--locked", "-p", "cli", "--test",
                     "entry_boundary", name, "--", "--exact", check=False)
        passed, failed = f"test {name} ... ok", f"test {name} ... FAILED"
    output = result.stdout + result.stderr
    if result.returncode == 0 and output.count(passed) == 1 and failed not in output:
        return False
    if result.returncode > 0 and output.count(failed) == 1 and passed not in output and "ARCH-006:" in output:
        return True
    raise ValueError(f"Could not confirm {name}: {output[-1800:]}")


def challenge(project, language, path, controls, build):
    if set(controls) != {"business", "config", "status"}:
        raise ValueError("Missing entry control")
    if rejected(project, language):
        raise ValueError("Entry differs from the scaffold bootstrap. Review the change.")
    original = path.read_bytes()
    for kind, (before, after) in controls.items():
        try:
            replace(path, before, after)
            if kind == "status":
                # Show that the edited file actually controls the process exit.
                changed = cli(project, build(project), "customer", "validate", "bad", code=43)
                if changed["command"] != "customer validate":
                    raise ValueError("Unexpected status control command")
            if not rejected(project, language):
                raise ValueError(f"Entry check missed {kind}")
            print("ARCH-006", language, kind, "detected")
        finally:
            path.write_bytes(original)


def check(language, work):
    relative, adapter, controls = ENTRIES[language]
    project, _ = initialize(work, "py" if language == "python" else language, adapter, "next")
    path = project / relative
    original = path.read_bytes()
    adapter.customize(project)
    if path.read_bytes() != original:
        raise ValueError("Adding commands changed the generated entry")
    program = adapter.build(project)
    for name in ("customer", "invoice"):
        for value, code in (("123", 0), ("bad", 42)):
            result = cli(project, program, name, "validate", value, code=code)
            if result["command"] != f"{name} validate":
                raise ValueError("Unexpected validation command")
    print("ARCH-006", language, "unchanged entry, customer and invoice returned 0 and 42")
    challenge(project, language, path, controls, adapter.build)
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print("arch006=partial", file=out)
    print("ARCH-006", language, "partial")


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_entry_bootstrap(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
