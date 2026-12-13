"""Check that the lifecycle assertions actually catch lost consumer work."""

from pathlib import Path

import pytest

from acceptance.consumer.project import assert_preserved, commit, git, seed, snapshot


@pytest.fixture
def project(tmp_path: Path):
    (tmp_path / "customer.txt").write_text("123\n")
    (tmp_path / ".gitignore").write_text("local.txt\n")
    (tmp_path / "framework").mkdir()
    (tmp_path / "framework/VERSION").write_text("1")
    seed(tmp_path)
    (tmp_path / "local.txt").write_text("ignored")
    (tmp_path / "draft.txt").write_text("untracked")
    return tmp_path


@pytest.mark.parametrize("filename", ["local.txt", "draft.txt", "customer.txt"])
def test_changed_files_are_detected(project, filename):
    before = snapshot(project)
    (project / filename).write_text("changed")
    with pytest.raises(AssertionError, match=filename):
        assert_preserved(project, before)


def test_same_contents_cannot_hide_a_retargeted_link(project):
    link = project / "active"
    link.symlink_to("customer.txt")
    (project / "other").write_bytes((project / "customer.txt").read_bytes())
    before = snapshot(project)
    link.unlink()
    link.symlink_to("other")
    with pytest.raises(AssertionError, match="active"):
        assert_preserved(project, before)


def test_staging_alone_changes_the_index(project):
    before = snapshot(project)
    git(project, "add", "draft.txt")
    with pytest.raises(AssertionError, match="index"):
        assert_preserved(project, before)


def test_committing_a_staged_draft_can_leave_files_and_index_identical(project):
    git(project, "add", "draft.txt")
    managed = ("framework",)
    before = snapshot(project, managed)
    (project / "framework/VERSION").write_text("2")
    commit(project, "Update accidentally includes the draft")
    with pytest.raises(AssertionError, match="committed unrelated work"):
        assert_preserved(project, before, managed, same_head=False)
