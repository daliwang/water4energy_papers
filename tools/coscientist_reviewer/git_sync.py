"""Safe GitHub fetch/pull helpers for pulling updated manuscripts before review."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class GitSyncResult:
    repo_root: Path
    remote: str
    branch: str
    current_branch: str
    head_before: str
    head_after: str
    dirty_tracked_files: list[str]
    incoming_commits: list[str]
    pulled: bool
    message: str


def _run_git(repo_root: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        check=False,
        capture_output=True,
        text=True,
    )


def get_git_state(repo_root: Path) -> tuple[str, str, list[str]]:
    branch_proc = _run_git(repo_root, ["rev-parse", "--abbrev-ref", "HEAD"])
    head_proc = _run_git(repo_root, ["rev-parse", "--short", "HEAD"])
    status_proc = _run_git(repo_root, ["status", "--porcelain"])

    current_branch = branch_proc.stdout.strip() if branch_proc.returncode == 0 else "unknown"
    head = head_proc.stdout.strip() if head_proc.returncode == 0 else "unknown"
    dirty_tracked: list[str] = []
    if status_proc.returncode == 0:
        for line in status_proc.stdout.splitlines():
            if line and not line.startswith("??"):
                dirty_tracked.append(line.strip())
    return current_branch, head, dirty_tracked


def pull_latest_paper(
    repo_root: Path,
    remote: str = "origin",
    branch: str | None = None,
    allow_dirty: bool = False,
) -> GitSyncResult:
    """Fetch remote branch and fast-forward pull if clean and safe."""
    current_branch, head_before, dirty_tracked = get_git_state(repo_root)
    target_branch = branch or current_branch

    fetch_proc = _run_git(repo_root, ["fetch", remote, target_branch])
    if fetch_proc.returncode != 0:
        err = (fetch_proc.stderr or fetch_proc.stdout).strip()
        return GitSyncResult(
            repo_root=repo_root,
            remote=remote,
            branch=target_branch,
            current_branch=current_branch,
            head_before=head_before,
            head_after=head_before,
            dirty_tracked_files=dirty_tracked,
            incoming_commits=[],
            pulled=False,
            message=f"git fetch {remote} {target_branch} failed: {err}",
        )

    incoming_proc = _run_git(
        repo_root,
        ["log", "--oneline", f"HEAD..{remote}/{target_branch}"],
    )
    incoming = [
        line.strip()
        for line in incoming_proc.stdout.splitlines()
        if line.strip()
    ]

    if not incoming:
        return GitSyncResult(
            repo_root=repo_root,
            remote=remote,
            branch=target_branch,
            current_branch=current_branch,
            head_before=head_before,
            head_after=head_before,
            dirty_tracked_files=dirty_tracked,
            incoming_commits=[],
            pulled=False,
            message=f"Already up to date with {remote}/{target_branch} ({head_before}).",
        )

    if current_branch != target_branch:
        return GitSyncResult(
            repo_root=repo_root,
            remote=remote,
            branch=target_branch,
            current_branch=current_branch,
            head_before=head_before,
            head_after=head_before,
            dirty_tracked_files=dirty_tracked,
            incoming_commits=incoming,
            pulled=False,
            message=(
                f"Checked out branch is '{current_branch}', expected '{target_branch}'. "
                f"Switch branches manually before pulling ({len(incoming)} incoming commit(s))."
            ),
        )

    if dirty_tracked and not allow_dirty:
        return GitSyncResult(
            repo_root=repo_root,
            remote=remote,
            branch=target_branch,
            current_branch=current_branch,
            head_before=head_before,
            head_after=head_before,
            dirty_tracked_files=dirty_tracked,
            incoming_commits=incoming,
            pulled=False,
            message=(
                f"Refusing to pull over {len(dirty_tracked)} modified tracked file(s). "
                "Commit or stash changes first, or pass --allow-dirty."
            ),
        )

    pull_proc = _run_git(repo_root, ["pull", "--ff-only", remote, target_branch])
    _, head_after, _ = get_git_state(repo_root)
    if pull_proc.returncode != 0:
        err = (pull_proc.stderr or pull_proc.stdout).strip()
        return GitSyncResult(
            repo_root=repo_root,
            remote=remote,
            branch=target_branch,
            current_branch=current_branch,
            head_before=head_before,
            head_after=head_after,
            dirty_tracked_files=dirty_tracked,
            incoming_commits=incoming,
            pulled=False,
            message=f"git pull --ff-only failed: {err}",
        )

    return GitSyncResult(
        repo_root=repo_root,
        remote=remote,
        branch=target_branch,
        current_branch=current_branch,
        head_before=head_before,
        head_after=head_after,
        dirty_tracked_files=dirty_tracked,
        incoming_commits=incoming,
        pulled=True,
        message=f"Fast-forwarded {target_branch} from {head_before} to {head_after} ({len(incoming)} commit(s)).",
    )
