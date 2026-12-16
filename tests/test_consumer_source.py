"""The PR check must use the exact checked-out commit and the right adapter."""

import pytest

from acceptance import candidate
from acceptance.consumer.project import PINS, seed, unpack


@pytest.fixture
def checkout(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    (root / "app").write_text("committed")
    sha = seed(root)
    (root / "app").write_text("unstaged")
    return root, sha


@pytest.mark.parametrize("language", ["go", "rust", "py"])
def test_candidate_archive_never_reads_uncommitted_work(checkout, language, tmp_path, monkeypatch):
    root, sha = checkout
    cache = tmp_path / "archives"
    cache.mkdir()
    monkeypatch.setenv("CKELETIN_ARCHIVES", str(cache))
    monkeypatch.setitem(PINS[language], "next", sha)
    candidate.archive(root, language, sha, cache)
    assert (unpack(tmp_path, language, "next") / "app").read_text() == "committed"


@pytest.mark.parametrize("sha", ["", "HEAD", "0" * 7, "0" * 40, "../outside", "A" * 40])
def test_bad_candidate_cannot_fall_back_to_the_pin(checkout, sha, tmp_path, capsys):
    root, _ = checkout
    assert candidate.main(["peiman/ckeletin-go", sha, str(root)]) != 0
    err = capsys.readouterr().err
    assert "candidate" in err and "Traceback" not in err
    assert not list(tmp_path.glob("*.tar.gz"))


@pytest.mark.parametrize("repo", ["", "ckeletin-go", "else/ckeletin-py", "peiman/ckeletin"])
def test_unknown_source_is_rejected(checkout, repo, capsys):
    root, sha = checkout
    assert candidate.main([repo, sha, str(root)]) != 0
    assert "repository" in capsys.readouterr().err


def test_missing_checkout_cannot_use_an_ancestor_repo(checkout, capsys):
    root, sha = checkout
    child = root / "child"
    child.mkdir()
    assert candidate.main(["peiman/ckeletin-go", sha, str(child)]) != 0
    assert "checkout" in capsys.readouterr().err


@pytest.mark.parametrize("language,case", [("py", "python"), ("rust", "rust"), ("go", "go")])
def test_native_mode_runs_only_the_requested_checkout(checkout, monkeypatch, language, case):
    root, sha = checkout
    released = PINS[language]["latest"]
    monkeypatch.setitem(PINS[language], "next", "other")
    monkeypatch.setenv("CKELETIN_ARCHIVES", "")
    calls = []
    monkeypatch.setattr(candidate.pytest, "main", lambda args: calls.append(args) or 0)
    args = ["peiman/ckeletin-" + language, sha, str(root), "native"]
    assert candidate.main(args) == 0
    assert PINS[language]["next"] == sha
    assert PINS[language]["latest"] == released
    assert calls == [["-sv", f"acceptance/platforms.py::test_native_demo[{case}]"]]
    assert candidate.main([*args[:3], "typo"]) != 0
    assert len(calls) == 1


@pytest.mark.parametrize("language,case", [("py", "python"), ("rust", "rust"), ("go", "go")])
def test_full_candidate_checks_identity_and_audit(checkout, monkeypatch, language, case):
    root, sha = checkout
    monkeypatch.setitem(PINS[language], "next", "other")
    monkeypatch.setenv("CKELETIN_ARCHIVES", "")
    calls = []
    monkeypatch.setattr(candidate.pytest, "main", lambda args: calls.append(args) or 0)
    assert candidate.main(["peiman/ckeletin-" + language, sha, str(root)]) == 0
    assert PINS[language]["next"] == sha
    assert "acceptance/build_identity.py" in calls[0]
    assert "acceptance/shadow.py" in calls[0]
    assert "acceptance/machine.py" in calls[0]
    assert calls[0][-2:] == ["-k", case]
