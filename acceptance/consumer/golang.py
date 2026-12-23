"""Go's public scaffold and updater commands."""

import os
import shutil

from .project import FIXTURES, replace, run

WINDOWS = os.name == "nt"
framework = ".ckeletin"


def init(source):
    run(source, "task", "init", "name=demo", "module=example.org/demo")


def build(project):
    binary = project.parent / ("demo-cli.exe" if WINDOWS else "demo-cli")
    run(project, "go", "build", "-o", binary, ".")
    return [binary]


def customize(project):
    shutil.copytree(FIXTURES / "go", project, dirs_exist_ok=True)
    # Released scaffolds keep their original commands during updates.
    catalog = project / "cmd/catalog.go"
    if catalog.exists() and "func withPositional(" in catalog.read_text():
        replace(project / "cmd/demo.go",
                'return &cobra.Command{Use: name + " ID", Short: description, Args: cobra.ExactArgs(1), RunE: runDemo}',
                'return withPositional(&cobra.Command{Use: name, Short: description, RunE: runDemo}, "id", true)')
    path = project / "internal/projectdefaults/ckeletin-project.toml"
    path.write_text('[defaults]\n"app.output_format" = "json"\n')


def extend_catalog(project):
    """Add invoice inspect and an optional label on both validation paths."""
    replace(project / "cmd/demo.go", "\tcustomer.AddCommand(",
            '\tinvoice.AddCommand(idCommand("inspect", "Inspect a numeric ID"))\n\tcustomer.AddCommand(')
    source = project / "cmd/demo.go"
    replace(source, 'parent.AddCommand(idCommand("validate", "Check a numeric ID"))',
            'validate := idCommand("validate", "Check a numeric ID")\n'
            '\t\tvalidate.Flags().String("label", "", "Optional label")\n'
            '\t\tparent.AddCommand(validate)')


def update(project, upstream, mode, *, ref="main", discard=False, commit=True):
    tasks = {"apply": "", "preview": ":check-compatibility", "dry": ":dry-run"}
    args = ["version=" + ref] if ref else []
    if discard:
        args.append("discard_local=1")
    if not commit:
        args.append("commit=false")
    return run(project, "task", "--silent", "ckeletin:update" + tasks[mode], *args, check=False)


managed = (framework, "go.mod", "go.sum", ".go-arch-lint.yml")
lock = "go.mod"


def break_build(tree):
    (tree / "pkg/config/lifecycle.go").write_text("package config\nvar _ = missingDemoSymbol\n")


def reference_scripts(project):
    """Compare native artifacts with the generator independently of the CLI writers."""
    output = project.parent / "reference-scripts"
    output.mkdir()
    run(project, "go", "run", FIXTURES / "reference/completion.go", output)
    return {path.name: path.read_bytes() for path in output.iterdir()}
