"""Rust application scaffolding and framework commands."""

import os
import shutil

from .project import FIXTURES, replace, run

WINDOWS = os.name == "nt"
framework = ".ckeletin"
version_manifests = ("crate/Cargo.toml", "catalog-clap/Cargo.toml")
managed = (framework, "Cargo.lock", ".ckeletin-imported")
lock = "Cargo.lock"


def init(project):
    run(project, "just", "init", "demo")


def build(project):
    run(project, "cargo", "build", "--locked", "-p", "cli")
    return [project / "target/debug" / ("demo.exe" if WINDOWS else "demo")]


def customize(project):
    # Released scaffolds keep dispatch in the binary. New scaffolds have a
    # command library, so adding a command must leave the entry point alone.
    crates = project / "crates"
    package = "commands" if (crates / "commands/Cargo.toml").is_file() else "cli"
    src = crates / package / "src"
    fixtures = FIXTURES / "rust/crates"
    shutil.copytree(fixtures / "domain", crates / "domain", dirs_exist_ok=True)
    shutil.copytree(fixtures / "cli/src", src, dirs_exist_ok=True)
    lib = project / "crates/domain/src/lib.rs"
    replace(lib, "pub mod ping;", "pub mod customers;\npub mod ping;")
    replace(
        src / "root.rs",
        "pub enum Commands {",
        """pub enum Commands {
    #[command(subcommand)]
    Customer(crate::records::Customer),
    #[command(subcommand)]
    Invoice(crate::records::Invoice),""",
    )
    dispatch_file = src / ("lib.rs" if package == "commands" else "main.rs")
    replace(dispatch_file, "mod root;", "mod records;\nmod root;")
    replace(
        dispatch_file,
        'root::Commands::Catalog => "catalog",',
        """root::Commands::Catalog => "catalog",
        root::Commands::Customer(records::Customer::Add { .. }) => "customer add",
        root::Commands::Customer(records::Customer::List) => "customer list",
        root::Commands::Customer(records::Customer::Validate { .. }) => "customer validate",
        root::Commands::Invoice(records::Invoice::Validate { .. }) => "invoice validate",""",
    )
    dispatch = "root::Commands::Catalog => catalog::execute(&output).map_err(|e| Box::new(e) as _),"
    replace(
        dispatch_file,
        dispatch,
        dispatch
        + """
        command => records::execute(&output, &command).map_err(|e| Box::new(e) as _),""",
    )
    replace(project / "ckeletin-project.toml", "# [defaults]", "[defaults]\njson = true")
    # Keep scaffold assertions about human rendering meaningful with JSON as the project default.
    tests = project / "crates/cli/tests/cli.rs"
    for command in ("ping", "version", "catalog"):
        flag = f'.arg("{command}")'
        text = f'.args(["--output", "text", "{command}"])'
        tests.write_text(tests.read_text().replace(flag, text))
    # The binary tests are edited even when dispatch lives in the library.
    extra = ["-p", "commands"] if package == "commands" else []
    run(project, "cargo", "fmt", "-p", "cli", "-p", "domain", *extra)


def extend_catalog(project):
    """Add invoice inspect and an optional label on both validation paths."""
    src = project / "crates/commands/src"
    records = src / "records.rs"
    replace(records, "pub enum Invoice {", "pub enum Invoice {\n    Inspect { id: String },")
    replace(records, "Invoice::Validate { id }", "Invoice::Validate { id } | Invoice::Inspect { id }")
    arm = 'root::Commands::Invoice(records::Invoice::Validate { .. }) => "invoice validate",'
    replace(src / "lib.rs", arm,
            arm + '\n        root::Commands::Invoice(records::Invoice::Inspect { .. }) => "invoice inspect",')
    variant = "Validate { id: String },"
    source = records.read_text()
    assert source.count(variant) == 2, "expected both validation commands"
    records.write_text(source.replace(variant, "Validate { id: String, #[arg(long)] label: Option<String> },"))
    for parent in ("Customer", "Invoice"):
        replace(records, parent + "::Validate { id }", parent + "::Validate { id, .. }")


def update(project, upstream, mode, *, ref="main", discard=False, commit=True):
    tasks = {"apply": "", "preview": "-check-compatibility", "dry": "-dry-run"}
    args = [ref] if ref else []
    if discard:
        args.append("discard_local=true")
    if not commit:
        args.append("commit=false")
    return run(project, "just", "ckeletin-update" + tasks[mode], *args, check=False)


def break_build(tree):
    with (tree / "crate/src/lib.rs").open("a") as out:
        out.write('\ncompile_error!("deliberately broken lifecycle fixture");\n')
