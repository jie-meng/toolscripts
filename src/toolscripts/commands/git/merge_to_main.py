"""``git-merge-to-main`` - merge current branch into the main branch.

Flow: refuse on a dirty tree → update main from its remote → rebase the
branch onto main → merge → push main → optionally delete the branch locally
and on its remote. The remote branch is only offered for deletion after main
was pushed successfully, so the work always exists on the remote somewhere.
The branch's remote and upstream name are read *before* the local branch is
deleted (``git branch -d`` drops that config).
"""

from __future__ import annotations

import argparse
import contextlib
import subprocess
import sys

from toolscripts.core.log import add_logging_flags, configure_from_args, get_logger
from toolscripts.core.prompts import yes_no
from toolscripts.core.shell import capture, run
from toolscripts.core.ui_curses import select_one
from toolscripts.git_utils.repo import current_branch, require_git_repo

log = get_logger(__name__)

MAIN_BRANCH_CANDIDATES = ["main", "master"]


def _list_local_branches() -> list[str]:
    out = capture(["git", "for-each-ref", "--format=%(refname:short)", "refs/heads"], check=False)
    return [line for line in out.splitlines() if line]


def _detect_main_branch() -> str | None:
    """Return the main branch name if exactly one candidate exists locally."""
    local = _list_local_branches()
    found = [b for b in MAIN_BRANCH_CANDIDATES if b in local]
    if len(found) == 1:
        return found[0]
    return None


def _pick_main_branch() -> str | None:
    """Let the user choose a main branch from candidates that exist locally."""
    local = _list_local_branches()
    candidates = [b for b in MAIN_BRANCH_CANDIDATES if b in local]
    if not candidates:
        log.error(
            "none of the main branch candidates (%s) exist locally",
            ", ".join(MAIN_BRANCH_CANDIDATES),
        )
        return None
    if len(candidates) == 1:
        return candidates[0]

    # Mark the preferred one with a star
    labels = []
    for b in candidates:
        labels.append(f"{b}  *" if b == candidates[0] else b)
    idx = select_one("Select the main branch to merge into:", labels)
    if idx is None:
        return None
    return candidates[idx]


def _upstream(branch: str) -> tuple[str, str] | None:
    """Return ``(remote, remote_branch_name)`` for ``branch``'s upstream, if configured."""
    remote = capture(["git", "config", "--get", f"branch.{branch}.remote"], check=False)
    merge_ref = capture(["git", "config", "--get", f"branch.{branch}.merge"], check=False)
    if not remote or remote == "." or not merge_ref.startswith("refs/heads/"):
        return None
    return remote, merge_ref.removeprefix("refs/heads/")


def _remote_ref_exists(remote: str, name: str) -> bool:
    out = capture(["git", "show-ref", "--verify", f"refs/remotes/{remote}/{name}"], check=False)
    return bool(out)


def _is_dirty() -> bool:
    return bool(capture(["git", "status", "--porcelain", "--untracked-files=no"], check=False))


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="git-merge-to-main",
        description=(
            "Merge the current branch into the main branch. "
            "Rebases current branch onto main first, then merges. "
            "Optionally deletes the source branch (local + remote)."
        ),
    )
    add_logging_flags(parser)
    args = parser.parse_args()
    configure_from_args(args)

    require_git_repo()

    branch = current_branch()
    if not branch:
        log.error("detached HEAD — cannot determine current branch")
        sys.exit(1)

    # Step 0: pick main branch
    main_branch = _detect_main_branch()
    if main_branch is None:
        main_branch = _pick_main_branch()
    if main_branch is None:
        sys.exit(1)

    if branch == main_branch:
        log.error("already on the main branch (%s), nothing to merge", main_branch)
        sys.exit(1)

    if _is_dirty():
        log.error("working tree has uncommitted changes — commit or stash them first")
        sys.exit(1)

    main_upstream = _upstream(main_branch)
    remote = main_upstream[0] if main_upstream else "origin"
    branch_upstream = _upstream(branch)

    log.info("source branch: %s", branch)
    log.info("target branch: %s (remote: %s)", main_branch, remote)

    # Step 1: update main branch
    log.info("updating %s to latest...", main_branch)
    try:
        run(["git", "fetch", remote, main_branch])
    except subprocess.CalledProcessError as exc:
        log.error("failed to fetch %s/%s", remote, main_branch)
        _print_failure("fetch", exc)
        sys.exit(1)

    try:
        run(["git", "checkout", main_branch])
    except subprocess.CalledProcessError as exc:
        log.error("failed to checkout %s", main_branch)
        _print_failure("checkout", exc)
        sys.exit(1)

    try:
        run(["git", "pull", "--ff-only", remote, main_branch])
    except subprocess.CalledProcessError as exc:
        log.error("failed to pull %s", main_branch)
        _print_failure("pull", exc)
        _restore_branch(branch)
        sys.exit(1)

    # Step 2: ask merge strategy
    use_ff = yes_no("fast-forward merge (no merge commit)?", default=True)

    # Step 3: rebase current branch onto main
    log.info("rebasing %s onto %s...", branch, main_branch)
    try:
        run(["git", "checkout", branch])
    except subprocess.CalledProcessError as exc:
        log.error("failed to checkout %s", branch)
        _print_failure("checkout", exc)
        sys.exit(1)

    original_commit = capture(["git", "rev-parse", "HEAD"]).strip()

    try:
        run(["git", "rebase", main_branch])
    except subprocess.CalledProcessError as exc:
        log.error("rebase failed — there may be conflicts")
        _print_failure("rebase", exc)
        log.info("you are now on branch %s with a conflicted rebase", branch)
        log.info("resolve conflicts, then run: git rebase --continue")
        sys.exit(1)

    # Step 4: merge into main
    ff_flag = "--ff-only" if use_ff else "--no-ff"
    log.info("merging %s into %s (%s)...", branch, main_branch, ff_flag)
    try:
        run(["git", "checkout", main_branch])
    except subprocess.CalledProcessError as exc:
        log.error("failed to checkout %s", main_branch)
        _print_failure("checkout", exc)
        _restore_branch(branch)
        sys.exit(1)

    try:
        run(["git", "merge", ff_flag, "--no-edit", branch])
    except subprocess.CalledProcessError as exc:
        log.error("merge failed — restoring to previous state")
        _print_failure("merge", exc)
        # Never `reset --hard` while possibly on main: abort the merge, then
        # move only the feature branch ref back to its pre-rebase commit.
        run(["git", "merge", "--abort"], check=False)
        run(["git", "branch", "-f", branch, original_commit], check=False)
        log.info(
            "state restored — %s unchanged, %s back at %s", main_branch, branch, original_commit[:9]
        )
        sys.exit(1)

    log.success("%s merged into %s (%s)", branch, main_branch, ff_flag)

    has_errors = False

    # Step 5: push main — before any remote deletion, so the work is never
    # only on the local machine.
    pushed = False
    if yes_no(f"push {main_branch} to {remote}?", default=True):
        log.info("pushing %s...", main_branch)
        try:
            run(["git", "push", remote, main_branch])
            log.success("pushed %s", main_branch)
            pushed = True
        except subprocess.CalledProcessError as exc:
            log.error("failed to push %s", main_branch)
            _print_failure("push", exc)
            has_errors = True
    else:
        log.warning("skipped push — %s is only updated locally", main_branch)

    # Step 6: delete local branch
    if yes_no(f"delete local branch '{branch}'?", default=True):
        try:
            capture(["git", "branch", "-d", branch])
            log.success("deleted local branch %s", branch)
        except subprocess.CalledProcessError as exc:
            log.warning("branch has unmerged commits")
            _print_failure("branch -d", exc)
            if yes_no(f"force delete local branch '{branch}'?", default=False):
                try:
                    capture(["git", "branch", "-D", branch])
                    log.success("force deleted local branch %s", branch)
                except subprocess.CalledProcessError as exc2:
                    log.error("failed to force delete local branch %s", branch)
                    _print_failure("branch -D", exc2)
                    has_errors = True
            else:
                has_errors = True

    # Step 7: delete remote branch (upstream was resolved before step 6)
    if branch_upstream and _remote_ref_exists(*branch_upstream):
        br_remote, br_name = branch_upstream
        if not pushed:
            log.warning("keeping %s/%s because %s was not pushed", br_remote, br_name, main_branch)
        elif yes_no(f"delete remote branch '{br_remote}/{br_name}'?", default=True):
            try:
                run(["git", "push", br_remote, "--delete", "--no-verify", br_name])
                log.success("deleted remote branch %s/%s", br_remote, br_name)
            except subprocess.CalledProcessError as exc:
                log.error("failed to delete remote branch %s/%s", br_remote, br_name)
                _print_failure("push --delete", exc)
                has_errors = True
    else:
        log.debug("no remote tracking branch for %s, skipping remote delete", branch)

    if has_errors:
        log.warning("completed with errors (see above)")
        sys.exit(1)
    log.success("done!")


def _restore_branch(branch: str) -> None:
    """Best-effort checkout back to the given branch."""
    with contextlib.suppress(FileNotFoundError):
        capture(["git", "checkout", branch], check=False)


def _print_failure(step: str, exc: subprocess.CalledProcessError) -> None:
    """Print details of a failed git subprocess."""
    stderr = (exc.stderr or "").strip()
    stdout = (exc.stdout or "").strip()
    if stderr:
        print(f"\n--- git stderr ---\n{stderr}", file=sys.stderr)
    if stdout:
        print(f"\n--- git stdout ---\n{stdout}", file=sys.stderr)
    print(f"\nfailed at step: {step}\n", file=sys.stderr)


if __name__ == "__main__":
    main()
