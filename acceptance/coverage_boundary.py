"""TEST-002. Run the pinned gates with known statement counts."""
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from xml.etree import ElementTree

import pytest

from .consumer import python_cli
from .consumer.project import replace, run, seed, unpack


def go_project(source, project):
    # Keep both real Taskfiles and all shell checks. Supply tiny Go packages
    # with a known number of statements for the project coverage gate.
    project.mkdir()
    shutil.copyfile(source / "Taskfile.yml", project / "Taskfile.yml")
    framework = project / ".ckeletin"
    shutil.copytree(source / ".ckeletin", framework, ignore=shutil.ignore_patterns("*.go"))
    (framework / "scripts/stub.go").write_text("package stub\n")
    (framework / "pkg/stub.go").write_text("package stub\nvar n int\nfunc Miss(){\n" + "n++\n" * 50 + "}\n")
    (project / "internal/check").mkdir(parents=True)
    (project / "pkg/demo").mkdir(parents=True)
    (project / ".ckeletin-output-allowlist").touch()
    # The mandatory upgrade tests need the real generators, which cannot
    # contribute statements to the 1,000-statement coverage fixture. Run
    # the pinned tests against the intact source in their own test process.
    tests = Path(".ckeletin/test/upgradecheck")
    shutil.copytree(source / tests, project / tests, dirs_exist_ok=True)
    with (project / tests / "source_test.go").open("x") as entry:
        entry.write(
            'package upgradecheck\nimport ("os"; "testing")\n'
            'func TestMain(m *testing.M) {\n'
            f'    if err := os.Chdir({json.dumps(str(source.resolve()))}); err != nil {{ panic(err) }}\n'
            '    os.Exit(m.Run())\n}\n'
        )
    shutil.copyfile(source / "go.mod", project / "go.mod")
    replace(project / "go.mod", "module github.com/peiman/ckeletin-go", "module example.org/floor")
    shutil.copyfile(source / "go.sum", project / "go.sum")
    (project / "main.go").write_text("package main\nfunc main() {}\n")
    (project / "main_test.go").write_text(
        'package main\nimport "testing"\nfunc TestHit(t *testing.T){main();hit()}\n'
    )
    # Each of these locations used to be excluded by filename.
    for i, name in enumerate(("internal/check/executor.go", "internal/check/summary.go", "pkg/demo/main.go")):
        (project / name).write_text(f"package sample\nvar x{i} int\nfunc miss{i}(){{\n" + f"x{i}++\n" * 25 + "}\n")

    def write(n):
        (project / "sample_tui.go").write_text(
            "package main\nvar x int\nfunc hit(){\n" + "x++\n" * n + "}\nfunc miss(){\n" + "x++\n" * (875 - n) + "}\n"
        )

    write(849)
    seed(project)
    return write


def rust_scope(source):
    # Detect drift in the pinned exclusion list. The rationale itself is prose.
    text = (source / "README.md").read_text().partition("### Coverage\n")[2]
    section = " ".join(text.split("\n#", 1)[0].lower().split())
    if not all(name in section for name in ("tests", "examples", "benches", "build scripts",
                                           "conformance generator", "coverage tool", "#[cfg(test)]")):
        raise ValueError("Reassess the documented Rust coverage scope")


def rust_cli_manifest(manifest):
    """Keep the coverage example and its dependencies, including span locations."""
    package, _ = manifest.split("[[bin]]", 1)
    dev = manifest.split("[dev-dependencies]\n", 1)[1]
    dependencies, examples = dev.split("[[example]]", 1)
    # The fixture has no application crates or CLI integration tests.
    needed = {"serde", "serde_json", "syn", "proc-macro2"}
    lines = [line for line in dependencies.splitlines() if line.partition("=")[0].strip() in needed]
    return package + "[dev-dependencies]\n" + "\n".join(lines) + "\n\n[[example]]" + examples


def rust_project(source, project):
    rust_scope(source)
    # Preserve the validation recipes, toolchain and coverage code. Keep the
    # real health integration test which just check runs under a build lock.
    project.mkdir()
    for name in ("Justfile", "Cargo.lock", "rust-toolchain.toml", "deny.toml", "ckeletin-project.toml"):
        shutil.copyfile(source / name, project / name)
    for name in ("Justfile", "VERSION", "scripts"):
        src = source / ".ckeletin" / name
        dst = project / ".ckeletin" / name
        dst.parent.mkdir(exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst)
        else:
            shutil.copyfile(src, dst)
    (project / "Cargo.toml").write_text(
        '[workspace]\nmembers = ["crates/cli", ".ckeletin/crate"]\nresolver = "2"\n'
        + (source / "Cargo.toml").read_text().split('resolver = "2"\n', 1)[1]
    )
    crate = project / ".ckeletin/crate"
    (crate / "tests").mkdir(parents=True)
    (crate / "src").mkdir()
    shutil.copyfile(source / ".ckeletin/crate/tests/health.rs", crate / "tests/health.rs")
    (crate / "Cargo.toml").write_text(
        '[package]\nname = "ckeletin"\nversion.workspace = true\nedition.workspace = true\n'
        'license.workspace = true\n[dev-dependencies]\ntempfile.workspace = true\n'
    )
    statement = "std::hint::black_box(1);"
    (crate / "src/lib.rs").write_text("#[rustfmt::skip]\npub fn unused() { " + statement * 50 + " }\n")
    cli = project / "crates/cli"
    (cli / "src").mkdir(parents=True)
    manifest = (source / "crates/cli/Cargo.toml").read_text()
    (cli / "Cargo.toml").write_text(rust_cli_manifest(manifest))
    shutil.copytree(source / "crates/cli/examples", cli / "examples")

    def write(n):
        # The missed statements occupy a single line per package. A line
        # threshold alone passes both examples at more than 99% coverage.
        (cli / "src/lib.rs").write_text(
            "pub fn hit() {\n" + f"    {statement}\n" * n + "}\n\n#[rustfmt::skip]\n"
            + "pub fn miss() { " + statement * (950 - n) + " }\n\n#[test]\nfn runs() {\n    hit();\n}\n"
        )

    write(849)
    seed(project)
    return write


def confirm(result, language, covered):
    out = result.stdout + result.stderr
    if language == "go":
        counts = re.findall(r"Project Coverage: [\d.]+% \((\d+)/1000 statements\)", out)
        failed = "Coverage check failed!" in out
    else:
        counts = re.findall(r"Statement coverage: (\d+)/1000 \(minimum 85%\)", out)
        failed = "statement coverage below 85% or empty" in out
    expected = covered < 850
    if counts != [str(covered)] or bool(result.returncode) != expected or failed != expected:
        raise ValueError(f"Unexpected {language} gate at {covered}/1000: {result.returncode}\n{out[-1800:]}")


def python_check(source, work):
    project = work / "demo"
    python_cli.init(source, project)
    program = python_cli.build(project)
    # Run the exact-count test on the generated project. Reject missing or skipped cases.
    name = "test_exact_coverage_floor"
    xml = work / "floor.xml"
    run(project, program[0], "-m", "pytest", "-q", "--junitxml", xml,
        f"tests/test_conform.py::ConformTest::{name}")
    matched = [case for case in ElementTree.parse(xml).iter("testcase") if case.get("name") == name]
    if len(matched) != 1 or any(matched[0].find(tag) is not None for tag in ("skipped", "failure", "error")):
        raise ValueError(f"{name} needs exactly one passing result")
    for negative in (False, True):
        if negative:
            (project / "framework/uncovered.py").write_text("def never():\n" + "    value = 1\n" * 2000)
        result = run(project, *program, "--output", "json", "check", check=False, redirect_log=False)
        body = json.loads(result.stdout)
        if result.returncode != int(negative) or body["command"] != "check":
            raise ValueError(f"Unexpected Python check result: {result.stdout[-500:]}")
        if negative:
            if body["error"]["code"] != "check" or not re.search(
                    r"framework/uncovered.py\s+2001\s+2001\s+0%", body["error"]["message"]):
                raise ValueError("Missing coverage failure for the untested module")
        elif body["data"]["ok"] is not True:
            raise ValueError("The original validation pipeline failed")
        report = run(project, program[0], "-m", "coverage", "json", "--fail-under=0", "-o", "-")
        data = json.loads(report.stdout)
        expected = {p.relative_to(project).as_posix() for root in ("app", "framework")
                    for p in (project / root).rglob("*.py")}
        totals = data["totals"]
        if set(data["files"]) != expected or totals["excluded_lines"] or not totals["num_statements"]:
            raise ValueError("Review Python coverage scope")
        if (totals["covered_lines"] * 100 < totals["num_statements"] * 85) != negative:
            raise ValueError("Python coverage counts disagree with the gate")


def check(language, work):
    source = unpack(work, "py" if language == "python" else language, "next")
    if language == "python":
        python_check(source, work)
    else:
        project = work / "fixture"
        builder, tool = {"go": (go_project, "task"), "rust": (rust_project, "just")}[language]
        write = builder(source, project)
        for covered in (849, 850):
            write(covered)
            confirm(run(project, tool, "check", check=False), language, covered)
    print("TEST-002", language, "849/1000 rejected, 850/1000 accepted, standard check enforced coverage")
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as out:
            print("test002=verified", file=out)


@pytest.mark.parametrize("language", ["go", "python", "rust"])
def test_coverage_gate(tmp_path, language):
    check(language, tmp_path)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(sys.argv[1], Path(work))
