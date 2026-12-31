"""ARCH-006 and ENF-001. Challenge generated entry points without grading application design."""
import json
import os
import re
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
        "discard": ("os.Exit(run())", "run(); os.Exit(0)"),
    }),
    "python": ("app/__main__.py", python_cli, {
        "business": ("return main()", "tax = 20 * 0.25\n    return main()"),
        "config": ("raise SystemExit", 'import os\n    fast = os.getenv("DEMO_MODE") == "fast"\n    raise SystemExit'),
        "status": ("SystemExit(entry())", "SystemExit(entry() + 1)"),
        "discard": ("raise SystemExit(entry())", "entry()"),
    }),
    "rust": ("crates/cli/src/main.rs", rust, {
        "business": ("std::process::exit", "let _tax = 20 * 25 / 100;\n    std::process::exit"),
        "config": ("std::process::exit", 'let _fast = std::env::var("DEMO_MODE").unwrap_or_default() == "fast";\n    std::process::exit'),
        "status": ("))", ") + 1)"),
        # Replace the exit function with a no-op that still evaluates its argument.
        "discard": ("std::process::exit", "(|_: i32| ())"),
    }),
}


def rejected(project, language):
    """Missing tests, unrelated failures and compiler errors are inconclusive."""
    if language == "python":
        script = ("from framework.checks.gate import static_failures\n"
                  "from pathlib import Path\nimport json\n"
                  "print(json.dumps(static_failures(Path.cwd())))")
        errors = json.loads(run(project, python_cli.build(project)[0], "-c", script).stdout)
        if not isinstance(errors, list) or not all(isinstance(item, str) for item in errors):
            raise ValueError(f"Invalid Python inspection: {errors}")
        if not errors:
            return False
        if errors == ["app/__main__.py: ARCH-006 expects entry() to return dispatch.main() "
                      "and the __main__ guard to raise SystemExit(entry())"]:
            return True
        raise ValueError(f"Unexpected Python inspection: {errors}")
    if language == "go":
        name = "TestEntryOnlyBootstraps"
        result = run(project, "go", "test", "-count=1", "-v", "-run", f"^{name}$", ".", check=False)
        event = rf"--- (PASS|FAIL|SKIP): {name} \([0-9.]+s\)"
        passed, failed, refusal = "PASS", "FAIL", 1
        reason = "ARCH-006: main.go should only execute the root command and forward its status"
    else:
        name = "entry_only_bootstraps"
        result = run(project, "cargo", "test", "--locked", "-p", "cli", "--test",
                     "entry_boundary", name, "--", "--exact", check=False)
        event = rf"test {name} \.\.\. (ok|FAILED|ignored.*)"
        passed, failed, refusal = "ok", "FAILED", 101
        reason = "should only pass application identity to commands and forward the status"
    output = result.stdout + "\n" + result.stderr
    lines = output.splitlines()
    events = [match[1] for line in lines if (match := re.fullmatch(event, line))]
    errors = [line for line in lines if "ARCH-006:" in line]
    if result.returncode == 0 and events == [passed] and not errors:
        return False
    if (result.returncode == refusal and events == [failed]
            and len(errors) == 1 and reason in errors[0]):
        return True
    raise ValueError(f"Could not confirm {name}: {output[-1800:]}")


def expect_status(project, build, code):
    result = cli(project, build(project), "customer", "validate", "bad", code=code)
    if result["command"] != "customer validate":
        raise ValueError("Unexpected status control command")


def expect_discarded(project, build, baseline):
    # cli() rightly refuses a success exit with an error response in ordinary runs.
    result = run(project, *build(project), "customer", "validate", "bad", check=False)
    value = json.loads(result.stdout)
    if (result.returncode != 0 or result.stderr
            or any(value[key] != baseline[key] for key in ("command", "status", "data", "error"))):
        raise ValueError("Expected a discarded failure status with the validation error intact")


def challenge(project, language, path, controls, build, baseline):
    if set(controls) != {"business", "config", "status", "discard"}:
        raise ValueError("Missing entry control")
    if rejected(project, language):
        raise ValueError("Entry differs from the scaffold bootstrap. Review the change.")
    original = path.read_bytes()
    for kind, (before, after) in controls.items():
        try:
            replace(path, before, after)
            if kind == "status":
                # Show that the edited file actually controls the process exit.
                expect_status(project, build, 43)
            elif kind == "discard":
                expect_discarded(project, build, baseline)
            if not rejected(project, language):
                raise ValueError(f"Entry check missed {kind}")
            print("ARCH-006", language, kind, "detected")
        finally:
            path.write_bytes(original)


def relocated_rust(project, path, build):
    """Leave a clean decoy at the conventional path. Cargo must build the edited one."""
    manifest = path.parents[1] / "Cargo.toml"
    original = manifest.read_bytes()
    target = path.with_name("application.rs")
    if target.exists():
        raise ValueError("Rust alternate entry already exists")
    try:
        # The diverging exit call may be a tail expression in the relocated binary.
        target.write_bytes(path.read_bytes().replace(b"));", b"))"))
        replace(manifest, "[package]", "[package]\nautobins = false")
        replace(manifest, 'path = "src/main.rs"', 'path = "src/application.rs"')
        if rejected(project, "rust"):
            raise ValueError("Clean relocated entry rejected")
        expect_status(project, build, 42)
        replace(target, *ENTRIES["rust"][2]["status"])
        expect_status(project, build, 43)
        if not rejected(project, "rust"):
            raise ValueError("Entry check missed the relocated binary's status edit")
        print("ENF-001 rust detected status edit in Cargo's selected binary")
    finally:
        manifest.write_bytes(original)
        target.unlink(missing_ok=True)


def enforcement(project, language, path, build):
    """Distinguish executable code from identical text and require recovery."""
    original = path.read_bytes()
    comment = "#" if language == "python" else "//"
    edit = ENTRIES[language][2]["status"][1]
    try:
        path.write_bytes(original + f"\n{comment} {edit}\n".encode())
        if rejected(project, language):
            raise ValueError("Native guard rejected a comment")
    finally:
        path.write_bytes(original)
    if language == "rust":
        relocated_rust(project, path, build)
    if rejected(project, language):
        raise ValueError("Native guard rejected the restored entry")
    expect_status(project, build, 42)
    print("ENF-001", language, "accepted comment and restored entry, observed exit 42")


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
            if name == "customer" and code == 42:
                baseline = result
    print("ARCH-006", language, "unchanged entry, customer and invoice returned 0 and 42")
    challenge(project, language, path, controls, adapter.build, baseline)
    enforcement(project, language, path, adapter.build)
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print("arch006=partial", file=out)
            print("enf001=partial", file=out)
    print("ARCH-006", language, "partial")


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_entry_bootstrap(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
