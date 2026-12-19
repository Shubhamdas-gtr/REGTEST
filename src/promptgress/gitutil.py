"""Read files as they existed at a git ref (for ``compare --against``).

Uses ``git show <ref>:<path>`` via subprocess with an argument list
(never a shell), so refs/paths cannot inject shell commands. Only
relative, in-repo paths are accepted.
"""

import posixpath
import subprocess
from pathlib import Path

from promptgress.config import SuiteConfig, parse_suite_text

_TIMEOUT_SECONDS = 30


class GitError(RuntimeError):
    """A git lookup failed (bad ref, missing path, not a repository...)."""


def _run_git(
    args: list[str], cwd: Path, failure_message: str
) -> subprocess.CompletedProcess[str]:
    """Run a git command, mapping every failure mode to GitError."""
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            timeout=_TIMEOUT_SECONDS,
            check=False,
        )
    except FileNotFoundError as exc:
        raise GitError(
            "git executable not found; install git to use --against"
        ) from exc
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitError(f"{failure_message}: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise GitError(f"{failure_message}: output is not valid UTF-8 text") from exc

    if proc.returncode != 0:
        detail = (
            proc.stderr.strip().splitlines()[0]
            if proc.stderr.strip()
            else "git command failed"
        )
        raise GitError(f"{failure_message}: {detail}")
    return proc


def get_file_at_ref(ref: str, path: str | Path, *, repo_dir: str | Path = ".") -> str:
    """Return the text of ``path`` as committed at ``ref``.

    Args:
        ref: Any git ref accepted by ``git show`` — a branch, tag, or
            commit, e.g. ``"main"``, ``"v0.1.0"``, ``"HEAD~1"``.
        path: Path of the file inside the repository tree (relative,
            no ``..`` components).
        repo_dir: Directory of the git working tree to run git in.

    Returns:
        The file's decoded (UTF-8) content at that ref.

    Raises:
        GitError: If the ref/path is invalid, git is unavailable, the
            lookup times out, or the file does not exist at that ref.
    """
    clean_ref = ref.strip() if isinstance(ref, str) else ""
    if not clean_ref or clean_ref.startswith("-"):
        raise GitError(
            f"git ref must be a non-empty name not starting with '-': {ref!r}"
        )

    rel_path = Path(path)
    if rel_path.is_absolute() or ".." in rel_path.parts or not rel_path.parts:
        raise GitError(
            f"path must be relative to the repository root "
            f"(no absolute paths or '..'): {path!r}"
        )
    if ":" in rel_path.as_posix():
        raise GitError(f"path must not contain ':': {path!r}")

    object_spec = f"{clean_ref}:{rel_path.as_posix()}"
    failure = f"Could not read {rel_path} at ref {clean_ref!r}"
    proc = _run_git(["show", object_spec], Path(repo_dir), failure)
    return proc.stdout


def find_repo_root(start_dir: str | Path = ".") -> Path:
    """Return the top-level directory of the git repo containing a path.

    Raises:
        GitError: If ``start_dir`` is not inside a git working tree.
    """
    start = Path(start_dir)
    proc = _run_git(
        ["rev-parse", "--show-toplevel"],
        start,
        f"Could not find a git repository from {start}",
    )
    return Path(proc.stdout.strip())


def load_suite_at_ref(
    ref: str, suite_path: str | Path, *, repo_dir: str | Path = "."
) -> tuple[SuiteConfig, str]:
    """Load a suite **and its prompt template** as of a git ref.

    Args:
        ref: Git ref to read from (branch, tag, commit…).
        suite_path: Suite YAML path relative to the repository root.
        repo_dir: Repository working tree to run git in.

    Returns:
        (suite config at that ref, its prompt template text) — the
        template comes from the inline ``prompt`` or, for
        ``prompt_file``, from that file *at the same ref*, resolved
        relative to the suite file's directory in the tree.

    Raises:
        GitError: Git lookup failures (bad ref, missing suite/prompt file).
        SuiteError: The suite at that ref is invalid YAML/config.
    """
    suite_rel = Path(suite_path)
    suite_text = get_file_at_ref(ref, suite_rel, repo_dir=repo_dir)
    suite = parse_suite_text(suite_text, f"{suite_rel.as_posix()} at {ref}")

    if suite.prompt is not None:
        return suite, suite.prompt
    if suite.prompt_file is None:  # pragma: no cover - config forbids this
        raise GitError("suite at ref has neither prompt nor prompt_file")

    suite_dir_posix = posixpath.dirname(suite_rel.as_posix())
    prompt_rel = posixpath.normpath(
        posixpath.join(suite_dir_posix, suite.prompt_file.as_posix())
    )
    prompt_text = get_file_at_ref(ref, prompt_rel, repo_dir=repo_dir)
    return suite, prompt_text
