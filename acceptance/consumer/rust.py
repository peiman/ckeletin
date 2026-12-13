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
    shutil.copytree(FIXTURES / "rust", project, dirs_exist_ok=True)
    lib = project / "crates/domain/src/lib.rs"
    replace(lib, "pub mod ping;", "pub mod customers;\npub mod ping;")
    src = project / "crates/cli/src"
    replace(
        src / "root.rs",
        "pub enum Commands {",
        """pub enum Commands {
    #[command(subcommand)]
    Customer(crate::records::Customer),
    #[command(subcommand)]
    Invoice(crate::records::Invoice),""",
    )
    main = src / "main.rs"
    replace(main, "mod root;", "mod records;\nmod root;")
    replace(
        main,
        'root::Commands::Catalog => "catalog",',
        """root::Commands::Catalog => "catalog",
        root::Commands::Customer(records::Customer::Add { .. }) => "customer add",
        root::Commands::Customer(records::Customer::List) => "customer list",
        root::Commands::Customer(records::Customer::Validate { .. }) => "customer validate",
        root::Commands::Invoice(records::Invoice::Validate { .. }) => "invoice validate",""",
    )
    dispatch = "root::Commands::Catalog => catalog::execute(&output).map_err(|e| Box::new(e) as _),"
    replace(
        main,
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
    run(project, "cargo", "fmt", "-p", "cli", "-p", "domain")


def update(project, upstream, mode):
    tasks = {"apply": "", "preview": "-check-compatibility", "dry": "-dry-run"}
    return run(project, "just", "ckeletin-update" + tasks[mode], "main", check=False)


def break_build(tree):
    with (tree / "crate/src/lib.rs").open("a") as out:
        out.write('\ncompile_error!("deliberately broken lifecycle fixture");\n')
