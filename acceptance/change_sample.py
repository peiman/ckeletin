"""Replay a sampled behavior change. The health reporter never runs these commands."""
import argparse
import hashlib
import json
from pathlib import Path

from scripts.aggregate_conformance import archive
from scripts.samples import CHANGES, PY_CASE, RUST_CASE, SIGNALS, probe_digest
from .consumer.project import PINS, run
from .consumer.python_cli import python


def expect(root, *args, code, message):
    result = run(root, *args, check=False)
    messages = [message] if isinstance(message, str) else message
    if result.returncode != code or not all(text in result.stdout + result.stderr for text in messages):
        raise RuntimeError(f"Expected exit {code} and {message!r}, got {result}")
    print(*args, f"exit={code}", message, flush=True)
    return {"exit": result.returncode, "observed": messages}


def check(root, lang, *, before):
    signal = SIGNALS[lang][0 if before else 1]
    expected = dict(code=signal["exit"], message=signal["observed"])
    if lang == "py":
        return expect(root, python(), "-m", "pytest", "-v", PY_CASE, **expected)
    if lang == "rust":
        return expect(root, "cargo", "test", "--locked", "-p", "cli", "--test", "entry_boundary",
                      RUST_CASE, "--", "--exact", **expected)
    # The Go parent has no parser. Test the task's behavior, not a missing symbol.
    expect(root, "task", "validate:constants", code=0, message="Config constants are up-to-date")
    ping = root / "cmd/ping.go"
    source = ping.read_bytes()
    key = b"config.KeyAppPingOutputMessage"
    if source.count(key) != 1:
        raise ValueError("Reassess the ping configuration lookup")
    try:
        ping.write_bytes(source.replace(key, b'"app.ping.output_message"'))
        observation = expect(root, "task", "validate:constants", **expected)
    finally:
        ping.write_bytes(source)
    if not before:
        expect(root, "go", "test", "-count=1", "-v", "./.ckeletin/scripts/config-keys",
               code=0, message="--- PASS: TestLiteralConfigKeys")
    return observation


def replay(lang):
    parent, commit, implementation, test = CHANGES[lang]
    repo, pin = "ckeletin-" + lang, PINS[lang]["next"]
    with archive(repo, parent) as old, archive(repo, commit) as fixed:
        if lang == "py":
            (old / test).write_bytes((fixed / test).read_bytes())
        if lang == "rust":
            # The predicate and its examples share one file. Keep the old predicate.
            marker = "fn bootstrap_only("
            original = (old / test).read_text()
            updated = (fixed / test).read_text()
            if original.count(marker) != 1 or updated.count(marker) != 1:
                raise ValueError("Reassess the Rust boundary test")
            (old / test).write_text(updated.partition(marker)[0] + marker + original.partition(marker)[2])
        old_result = check(old, lang, before=True)
        fixed_result = check(fixed, lang, before=False)
    with archive(repo, pin) as current:
        current_result = check(current, lang, before=False)
        files = {path: hashlib.sha256((current / path).read_bytes()).hexdigest()
                 for path in sorted({implementation, test})}
    return dict(pin=pin, parent=parent, commit=commit, files=files, probe_sha256=probe_digest(),
                stages=dict(parent=old_result, commit=fixed_result, current=current_result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("language", choices=CHANGES)
    parser.add_argument("--record", type=Path, required=True)
    args = parser.parse_args()
    args.record.write_text(json.dumps(replay(args.language), indent=2) + "\n", encoding="utf-8")
