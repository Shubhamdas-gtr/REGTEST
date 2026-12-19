"""Tests for gitutil against a real temporary git repository (offline)."""

import subprocess
from pathlib import Path

import pytest

from promptgress.gitutil import GitError, get_file_at_ref


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


@pytest.fixture(scope="module")
def repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    # Module-scoped: tests only read via `git show`, never mutate the repo.
    tmp_path = tmp_path_factory.mktemp("repo")
    git(tmp_path, "init", "-b", "main")
    git(tmp_path, "config", "user.email", "test@example.com")
    git(tmp_path, "config", "user.name", "Tester")
    suite = tmp_path / "prompts" / "suite.yaml"
    suite.parent.mkdir()
    suite.write_text("version: 1\n", encoding="utf-8")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "v1")
    git(tmp_path, "tag", "v1")

    suite.write_text("version: 2\n", encoding="utf-8")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-m", "v2")
    return tmp_path


def test_reads_file_at_head_and_at_tag(repo: Path) -> None:
    assert get_file_at_ref("HEAD", "prompts/suite.yaml", repo_dir=repo) == (
        "version: 2\n"
    )
    assert get_file_at_ref("v1", "prompts/suite.yaml", repo_dir=repo) == (
        "version: 1\n"
    )
    assert get_file_at_ref("HEAD~1", "prompts/suite.yaml", repo_dir=repo) == (
        "version: 1\n"
    )


def test_missing_path_at_ref_is_git_error(repo: Path) -> None:
    with pytest.raises(GitError, match="missing.yaml"):
        get_file_at_ref("HEAD", "missing.yaml", repo_dir=repo)


def test_unknown_ref_is_git_error(repo: Path) -> None:
    with pytest.raises(GitError, match="no-such-ref"):
        get_file_at_ref("no-such-ref", "prompts/suite.yaml", repo_dir=repo)


@pytest.mark.parametrize("bad_path", ["../outside.txt", "prompts/../../outside.txt"])
def test_traversal_paths_rejected(repo: Path, bad_path: str) -> None:
    with pytest.raises(GitError, match="relative"):
        get_file_at_ref("HEAD", bad_path, repo_dir=repo)


def test_absolute_path_rejected(repo: Path) -> None:
    with pytest.raises(GitError, match="relative"):
        get_file_at_ref("HEAD", str(repo / "prompts" / "suite.yaml"), repo_dir=repo)


@pytest.mark.parametrize("bad_ref", ["", "   ", "-oProxyCommand=evil"])
def test_bad_refs_rejected(repo: Path, bad_ref: str) -> None:
    with pytest.raises(GitError, match="ref"):
        get_file_at_ref(bad_ref, "prompts/suite.yaml", repo_dir=repo)


def test_non_git_directory_is_git_error(tmp_path: Path) -> None:
    with pytest.raises(GitError, match="Could not read"):
        get_file_at_ref("HEAD", "suite.yaml", repo_dir=tmp_path)
