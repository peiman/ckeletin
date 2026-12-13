"""Only copies under pytest's temporary directory are ever initialized or updated."""

import hashlib
import json
import os
import subprocess
import tarfile
import tempfile
from pathlib import Path

FIXTURES = Path(__file__).parent
PINS = json.loads((FIXTURES / "sources.json").read_text())


def environment(cwd, redirect_log=True):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "CKELETIN_", "DEMO_"))}
    for key in ("CARGO_TARGET_DIR", "PYTHONPATH", "PYTEST_ADDOPTS", "PYTEST_CURRENT_TEST"):
        env.pop(key, None)
    env.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_NAME="Consumer Test",
        GIT_COMMITTER_NAME="Consumer Test",
        GIT_AUTHOR_EMAIL="demo@example.invalid",
        GIT_COMMITTER_EMAIL="demo@example.invalid",
        GIT_TERMINAL_PROMPT="0",
        PYTHONDONTWRITEBYTECODE="1",
        GOWORK="off",
        CKELETIN_NO_UPDATE_NOTICE="1",
        XDG_CONFIG_HOME=str(cwd.parent / "config"),
    )
    if redirect_log:
        env["CKELETIN_APP_LOG_FILE"] = str(cwd.parent / "audit.log")
    return env


def run(cwd, *args, check=True, redirect_log=True, stdin=None):
    env = environment(cwd, redirect_log)
    result = subprocess.run(args, cwd=cwd, env=env, text=True, input=stdin, capture_output=True, timeout=1800)
    if check and result.returncode:
        raise AssertionError(
            f"{args} failed in {cwd}\n{result.stdout[-4000:]}\n{result.stderr[-2000:]}"
        )
    return result


def git(cwd, *args):
    return run(cwd, "git", *args).stdout.strip()


def commit(cwd, message):
    git(cwd, "add", "-A")
    git(cwd, "commit", "-qm", message)
    return git(cwd, "rev-parse", "HEAD")


def unpack(work, language, revision):
    """Fetch one public source archive. Only cache archives identified by commit."""
    sha = PINS[language][revision]
    repo = language if language in {"muster", "ioguard"} else f"ckeletin-{language}"
    root = work / revision
    root.mkdir()
    cache = Path(os.environ.get("CKELETIN_ARCHIVES", work)).resolve()
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / f"{sha}.tar.gz"
    print(f"{language} {revision} {sha}", flush=True)
    if not archive.exists():
        url = f"https://codeload.github.com/peiman/{repo}/tar.gz/{sha}"
        with tempfile.TemporaryDirectory(dir=cache) as staging:
            download = Path(staging) / archive.name
            run(work, "curl", "--retry", "3", "-fsSL", "-o", download, url)
            download.replace(archive)
    prefix = f"{repo}-{sha}"
    with tarfile.open(archive) as source:
        assert source.pax_headers.get("comment") == sha, archive
        assert all(m.name.split("/")[0] == prefix for m in source), archive
        source.extractall(root, filter="data")
    return root / prefix


def cli(project, program, *args, code=0):
    p = run(project, *program, *args, check=False)
    assert p.returncode == code, (args, p.returncode, p.stdout[:500], p.stderr[:500])
    assert not p.stderr, (args, p.stderr[:500])
    value = json.loads(p.stdout)
    assert value["status"] == ("error" if code else "success"), value
    if code:
        assert value["data"] is None and value["error"]["message"]
    else:
        assert value["error"] is None
    return value


def catalog_paths(entry, prefix=""):
    for child in entry["commands"]:
        path = (prefix + " " + child["name"]).strip()
        yield path
        yield from catalog_paths(child, path)


def replace(path, before, after):
    body = path.read_text()
    assert body.count(before) == 1, (path, before)
    path.write_text(body.replace(before, after))


def files(root, exclude=()):
    """Content and modes, including untracked and ignored project files."""
    result = {}
    for folder, dirs, names in os.walk(root):
        if Path(folder) == root:
            dirs[:] = [d for d in dirs if d not in (".git", "target", ".venv", *exclude)]
        for name in [*names, *(d for d in dirs if (Path(folder) / d).is_symlink())]:
            path = Path(folder) / name
            rel = str(path.relative_to(root))
            if rel in exclude:
                continue
            if path.is_symlink():
                result[rel] = ("link", os.readlink(path))
            else:
                result[rel] = (
                    path.stat().st_mode & 0o777,
                    hashlib.sha256(path.read_bytes()).hexdigest(),
                )
    return result


def snapshot(project, exclude=()):
    paths = [":(exclude)" + name for name in exclude]
    return (
        git(project, "rev-parse", "HEAD"),
        git(project, "ls-files", "--stage", "-z", "--", ".", *paths),
        files(project, exclude),
    )


def assert_preserved(project, expected, exclude=(), same_head=True):
    head, index, tree = snapshot(project, exclude)
    if same_head:
        assert head == expected[0], "the update unexpectedly committed"
    else:
        assert head != expected[0], "the update did not commit"
        paths = [":(exclude)" + name for name in exclude]
        unexpected = git(project, "diff", "--name-only", expected[0], head, "--", ".", *paths)
        assert not unexpected, f"committed unrelated work: {unexpected}"
    assert index == expected[1], "the update changed protected index entries"
    changed = sorted(
        name for name in tree.keys() | expected[2].keys() if tree.get(name) != expected[2].get(name)
    )
    assert not changed, f"changed consumer files: {changed}"


def install_candidate(upstream, adapter, version, broken=False):
    """Advance the local upstream with a synthetic framework revision."""
    tree = upstream / adapter.framework
    version_file = tree / "VERSION"
    previous = version_file.read_text().strip()
    for path in getattr(adapter, "version_manifests", ()):
        replace(tree / path, f'version = "{previous}"', f'version = "{version}"')
    version_file.write_text(version + "\n")
    (tree / "lifecycle.txt").write_text(version + "\n")
    if broken:
        adapter.break_build(tree)
    return commit(upstream, f"Candidate {version}")


def seed(root):
    git(root, "init", "-b", "main")
    return commit(root, "Source")


def update_result(p):
    rows = [
        line.removeprefix("CKELETIN_UPDATE_RESULT=")
        for line in p.stdout.splitlines()
        if line.startswith("CKELETIN_UPDATE_RESULT=")
    ]
    assert len(rows) == 1, (p.stdout[-900:], p.stderr[-500:])
    return json.loads(rows[0])


def check_result(p, success):
    assert (p.returncode == 0) == success, (
        p.args,
        p.returncode,
        p.stdout[-1800:],
        p.stderr[-1300:],
    )
