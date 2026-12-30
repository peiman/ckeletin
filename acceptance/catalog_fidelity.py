"""AGENT-006. Challenge the reference executable independently of the generated demo."""

import json
from pathlib import Path
import subprocess
import sys

from .consumer.project import environment, replace, run
from .inventory import CatalogViolation


def compare(expected, actual, path="catalog"):
    """Match by owner and identity, never by order or a subset of names."""
    if type(expected) is not type(actual):
        raise CatalogViolation(f"{path}: wrong JSON type")
    if isinstance(expected, dict):
        for key, value in expected.items():
            if key not in actual:
                raise CatalogViolation(f"{path}: missing {key}")
            compare(value, actual[key], f"{path}.{key}")
        # Unknown extensions are allowed. Known claims absent from the parser
        # must not invent extra flags, choices or positional constraints.
        for key in ("commands", "flags", "global_flags", "parser_exits", "root_flags",
                    "positional_args", "aliases", "valid_args", "possible_values"):
            if key not in expected and key in actual and actual[key] != []:
                raise CatalogViolation(f"{path}: unexpected {key}")
        for key in ("short", "default", "value_count", "exclusive_groups", "external_subcommands"):
            if key not in expected and key in actual:
                raise CatalogViolation(f"{path}: unexpected {key}")
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            raise CatalogViolation(f"{path}: expected {len(expected)} entries, got {len(actual)}")
        if expected and isinstance(expected[0], dict):
            key = next(k for k in ("path", "name", "long") if k in expected[0])

            def index(items):
                if not all(isinstance(item, dict) and key in item for item in items):
                    raise CatalogViolation(f"{path}: missing {key}")
                by_key = {json.dumps(item[key]): item for item in items}
                if len(items) != len(by_key):
                    raise CatalogViolation(f"{path}: duplicate {key}")
                return by_key

            observed = index(actual)
            for name, value in index(expected).items():
                compare(value, observed.get(name), f"{path}[{name}]")
        elif expected != actual:
            raise CatalogViolation(f"{path}: unexpected values")
    elif expected != actual:
        raise CatalogViolation(f"{path}: expected {expected!r}, got {actual!r}")


def reference(tree):
    """Project this reference's built parser, including the help command and its topics."""
    exits = []

    def node(src, path, *, topic=False):
        result = {key: src[key] for key in ("name", "description")}
        flags, controls, commands, topics = [], [], [], []
        for arg in src["args"]:
            if path and arg["global"]:
                continue
            flag = {k: v for k, v in arg.items() if k not in ("global", "exit") and v is not None and v != []}
            if arg["exit"]:
                controls.append(flag)
            elif not path and not arg["global"]:
                result.setdefault("root_flags", []).append(flag)
            else:
                flags.append(flag)
        for child in src["commands"]:
            help_tree = not topic and child["name"] == "help"
            entry = node(child, path + [child["name"]], topic=topic or help_tree)
            if help_tree:
                entry["global_flags"] = entry.pop("flags")
                topics.append(entry)
            else:
                commands.append(entry)
        if controls or topics:
            exits.append(dict(path=path, flags=controls, commands=topics))
        result["global_flags" if not path else "flags"] = flags
        result["commands"] = commands
        return result

    return dict(node(tree, []), parser_exits=exits)


def rust_reference(project, check_json):
    """Run on a disposable 'next' archive before and after a parser-only edit."""
    root = project / "crates/commands/src/root.rs"
    reader = Path(__file__).parent / "consumer/reference/catalog.rs"
    suffix = ".exe" if sys.platform == "win32" else ""
    binary = project / "target/debug" / ("ckeletin-rust" + suffix)
    inspect = project / ("inspect" + suffix)
    original = root.read_bytes()

    def probe():
        run(project, "cargo", "build", "--locked", "-p", "cli")
        args = ["rustc", "--edition=2024", "-L", "dependency=target/debug/deps"]
        for dep in ("clap", "serde_json"):
            lib, = (project / "target/debug/deps").glob(f"lib{dep}-*.rlib")
            args.extend(["--extern", f"{dep}={lib}"])
        env = dict(environment(project), PARSER_RS=str(root), CARGO_PKG_DESCRIPTION="")
        subprocess.run([*args, reader, "-o", inspect], cwd=project, env=env, timeout=300, check=True)
        version = run(project, binary, "--version").stdout.strip()
        tree = json.loads(run(project, inspect, version).stdout)
        result = run(project, binary, "--no-audit", "--output", "json", "catalog")
        compare(reference(tree), check_json(result, "catalog")["data"])

    probe()
    for argv in [("ping", "--help"), ("help", "ping"), ("--version",),
                 ("--verbose", "--output", "json", "ping", "--no-audit")]:
        run(project, binary, *argv)
    for argv in [("ping", "--version"), ("--config",), ("--output", "invalid", "ping")]:
        if run(project, binary, *argv, check=False).returncode != 2:
            raise AssertionError(f"Reassess the reference parser for {argv}")
    try:
        replace(root, "pub struct Cli {", '''pub struct Cli {
    /// Root-only control for the catalog comparison.
    #[arg(long)]
    pub trial_region: Option<String>,''')
        probe()
        run(project, binary, "--trial-region", "east", "ping")
        if run(project, binary, "ping", "--trial-region", "east", check=False).returncode != 2:
            raise AssertionError("Root-only option fixture no longer discriminates")
    finally:
        root.write_bytes(original)
    probe()
    print("AGENT-006 rust reference, parser-only root option and restoration matched", flush=True)
