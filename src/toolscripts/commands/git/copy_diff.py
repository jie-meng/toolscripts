"""``git-copy-diff`` - copy various git diffs to the clipboard, optionally with an AI review prompt.

Requires ``git``; the PR mode also requires the GitHub CLI ``gh``. Failing
git/gh commands are reported (via the shared excepthook) rather than being
mistaken for an empty diff.
"""

from __future__ import annotations

import argparse
import re
import sys
from urllib.parse import urlparse

from toolscripts.core.clipboard import copy_to_clipboard
from toolscripts.core.log import add_logging_flags, configure_from_args, get_logger
from toolscripts.core.prompts import ask
from toolscripts.core.shell import capture, require
from toolscripts.core.ui_curses import select_many, select_one
from toolscripts.git_utils import current_branch, default_base_ref, require_git_repo

log = get_logger(__name__)

# A handler returns (diff, info), or None when the user backed out of a picker.
HandlerResult = tuple[str | None, dict[str, str]] | None


def _git(*args: str) -> str:
    return capture(["git", *args], strip=False)


def _commit_format() -> str | None:
    branch = current_branch()
    if not branch or branch.count("/") < 1:
        return None
    parts = branch.split("/", 2)
    return f"{parts[0]}[{parts[1]}] <message>"


def _recent_commits(n: int) -> list[tuple[str, str]]:
    """Return ``[(short_hash, subject), ...]`` for the last ``n`` commits of HEAD."""
    # check=False: an unborn HEAD has no log; that is "no commits", not an error
    out = capture(["git", "log", "-n", str(n), "--format=%h%x09%s"], check=False)
    commits: list[tuple[str, str]] = []
    for line in out.splitlines():
        h, _, subject = line.partition("\t")
        if h:
            commits.append((h, subject))
    return commits


def _commit_labels(commits: list[tuple[str, str]]) -> list[str]:
    return [f"{h}  {subject}" for h, subject in commits]


def _staged_diff(_count: int) -> HandlerResult:
    require_git_repo()
    return (
        _git("diff", "--cached"),
        {"success_msg": "Staged diff copied to clipboard.", "empty_msg": "No staged diff to copy."},
    )


def _working_diff(_count: int) -> HandlerResult:
    require_git_repo()
    return (
        _git("diff"),
        {
            "success_msg": "Working directory diff copied to clipboard.",
            "empty_msg": "No diff to copy.",
        },
    )


def _single_commit_diff(count: int) -> HandlerResult:
    require_git_repo()
    commits = _recent_commits(count)
    if not commits:
        return None, {"empty_msg": "No commits found."}
    idx = select_one(f"Select a commit (last {len(commits)})", _commit_labels(commits))
    if idx is None:
        return None
    h = commits[idx][0]
    return _git("show", h), {
        "success_msg": f"Diff of commit {h} copied to clipboard.",
        "empty_msg": "No diff to copy.",
    }


def _multi_commit_diff(count: int) -> HandlerResult:
    require_git_repo()
    commits = _recent_commits(count)
    if not commits:
        return None, {"empty_msg": "No commits found."}
    picked = select_many(f"Select commits (last {len(commits)})", _commit_labels(commits))
    if picked is None:
        return None
    if not picked:
        return None, {"empty_msg": "No commits selected."}
    hashes = [commits[i][0] for i in sorted(picked)]

    chunks = [d.rstrip() for d in (_git("show", h) for h in hashes) if d.strip()]
    labels = " ".join(hashes)
    return "\n\n".join(chunks), {
        "success_msg": f"Diff of {labels} copied to clipboard.",
        "empty_msg": "No diff to copy.",
    }


def _parse_pr(value: str) -> tuple[str | None, str | None, str, str | None]:
    value = value.strip()
    if re.match(r"^\d+$", value):
        return None, value, value, None
    m = re.match(r"^([^/\s]+/[^#\s]+)#(\d+)$", value)
    if m:
        return m.group(1), m.group(2), value, None
    try:
        parsed = urlparse(value)
        if parsed.scheme and parsed.netloc:
            host = parsed.netloc.split(":", 1)[0]
            parts = [p for p in parsed.path.split("/") if p]
            if len(parts) >= 4 and parts[-2] in ("pull", "pulls"):
                owner, repo_name = parts[0], parts[1]
                number = parts[3] if parts[2] in ("pull", "pulls") else parts[-1]
                if re.match(r"^\d+$", number):
                    return f"{owner}/{repo_name}", number, value, host
            for part in reversed(parts):
                if re.match(r"^\d+$", part):
                    repo = f"{parts[0]}/{parts[1]}" if len(parts) >= 2 else None
                    return repo, part, value, host
    except (ValueError, AttributeError):
        pass
    return None, None, value, None


def _pr_diff(_count: int) -> HandlerResult:
    require("gh")
    raw = ask("Enter PR URL, number (e.g. 123) or owner/repo#number")
    if not raw:
        return None, {"empty_msg": "No PR provided."}
    repo, number, original, host = _parse_pr(raw)

    if host and host.lower() not in ("github.com", "api.github.com"):
        cmd = ["gh", "pr", "diff", original]
    elif repo and number:
        cmd = ["gh", "pr", "diff", number, "--repo", repo]
    elif number:
        cmd = ["gh", "pr", "diff", number]
    else:
        cmd = ["gh", "pr", "diff", original]

    log.info("running: %s", " ".join(cmd))
    return capture(cmd, strip=False), {
        "success_msg": "PR diff copied to clipboard.",
        "empty_msg": "No diff to copy.",
    }


def _branch_diff(_count: int) -> HandlerResult:
    require_git_repo()
    branch = current_branch()
    current = branch or "HEAD"  # detached HEAD: diff the checked-out commit
    auto = default_base_ref()
    if auto:
        base = ask("Base branch or commit to diff against", default=auto)
    else:
        base = ask("Could not detect a base branch. Enter a base branch or commit hash")
    if not base:
        return None, {"empty_msg": "No base branch provided. Aborting."}

    log.info("running: git diff %s...%s", base, current)
    return _git("diff", f"{base}...{current}"), {
        "success_msg": f"Diff of '{current}' from base '{base}' copied to clipboard.",
        "empty_msg": "No diff to copy.",
        "current_branch": branch,
    }


_PROMPT_EN = (
    "As a professional code reviewer, please analyze the above git diff and output your review in clear, "
    "structured English Markdown. Strictly follow this format:\n\n"
    "1. **Problematic Code & Explanation**\n"
    "   - List all code snippets with potential issues (bugs, design flaws, maintainability, performance, etc.), "
    "and clearly explain the reason and impact for each.\n\n"
    "2. **Improvement Suggestions**\n"
    "   - For each issue, provide concrete suggestions for improvement or fixes.\n\n"
    "3. **Overall Assessment**\n"
    "   - Summarize the strengths and risks of this change, and highlight anything that needs special attention.\n\n"
    "4. **Recommended Commit Message**\n"
    "{commit_msg_instruction}\n\n"
    "Format your output in clean Markdown for easy copy-paste into review tools or commit descriptions."
)

_PROMPT_ZH = (
    "作为一名专业的代码审查员，请分析上述 git diff 并以清晰、结构化的中文 Markdown 格式输出您的审查意见。请严格遵循以下格式：\n\n"
    "1. **问题代码及说明**\n"
    "   - 列出所有存在潜在问题的代码片段（bug、设计缺陷、可维护性、性能等），并清楚说明每个问题的原因和影响。\n\n"
    "2. **改进建议**\n"
    "   - 针对每个问题，提供具体的改进或修复建议。\n\n"
    "3. **整体评估**\n"
    "   - 总结此次变更的优势和风险，并突出需要特别关注的地方。\n\n"
    "4. **推荐提交信息**\n"
    "{commit_msg_instruction}\n\n"
    "请以清晰的 Markdown 格式输出，便于复制粘贴到审查工具或提交描述中。"
)


def _ask_prompt_type() -> str | None:
    items = ["No", "En (English)", "Zh (中文)"]
    sel = select_one("Include review prompt?", items, default_index=0)
    if sel is None:
        return "back"
    return [None, "en", "zh-cn"][sel]


def _format_and_copy(diff: str, prompt_type: str | None, info: dict[str, str]) -> None:
    payload = "```\n" + diff + "\n```\n"
    if prompt_type:
        current = info.get("current_branch") or current_branch()
        fmt = _commit_format()
        if prompt_type == "en":
            commit_instr = "   - Generate a concise, accurate, and conventional commit message for this change."
            if fmt:
                commit_instr = (
                    "   - Generate a concise, accurate commit message for this change. "
                    f"Based on the branch name '{current}', use the format: '{fmt}'."
                )
            payload += "\n\n" + _PROMPT_EN.format(commit_msg_instruction=commit_instr)
        elif prompt_type == "zh-cn":
            commit_instr = "   - 为此变更生成简洁、准确且符合规范的提交信息，提交信息使用英文。"
            if fmt:
                commit_instr = (
                    "   - 为此变更生成简洁、准确且符合规范的提交信息。"
                    f"基于分支名 '{current}'，使用格式: '{fmt}'。提交信息使用英文。"
                )
            payload += "\n\n" + _PROMPT_ZH.format(commit_msg_instruction=commit_instr)

    if not copy_to_clipboard(payload):
        log.error("could not copy to clipboard (install pbcopy / wl-copy / xclip / xsel)")
        sys.exit(1)
    log.success(info.get("success_msg", "Diff copied to clipboard."))


def _review_prompt_only() -> None:
    items = ["English (en)", "中文 (zh-cn)"]
    sel = select_one("Select review prompt language", items)
    if sel is None:
        return
    if sel == 0:
        text = _PROMPT_EN.format(
            commit_msg_instruction="   - Generate a concise, accurate, and conventional commit message."
        )
        done = "English review prompt copied to clipboard."
    else:
        text = _PROMPT_ZH.format(
            commit_msg_instruction="   - 为此变更生成简洁、准确且符合规范的提交信息，提交信息使用英文。"
        )
        done = "中文审查提示已复制到剪贴板。"
    if copy_to_clipboard(text):
        log.success(done)
    else:
        log.error("could not copy to clipboard (install pbcopy / wl-copy / xclip / xsel)")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="git-copy-diff",
        description="Interactively copy git diffs (staged, working, commit, branch, PR) to clipboard.",
    )
    parser.add_argument(
        "-n",
        "--count",
        type=int,
        default=50,
        help="number of recent commits to list for commit selection (default: 50)",
    )
    add_logging_flags(parser)
    args = parser.parse_args()
    configure_from_args(args)

    options = [
        "Staged diff (git diff --cached)",
        "Working directory diff (git diff)",
        "Diff of a specific commit",
        "Diffs of multiple commits",
        "Branch diff from merge-base (e.g. vs main/master)",
        "PR diff (gh pr diff)",
        "Generate review prompt for clipboard",
    ]
    handlers = {
        0: _staged_diff,
        1: _working_diff,
        2: _single_commit_diff,
        3: _multi_commit_diff,
        4: _branch_diff,
        5: _pr_diff,
    }

    while True:
        sel = select_one("Select the diff type to copy", options)
        if sel is None:
            return
        if sel == 6:
            _review_prompt_only()
            continue

        result = handlers[sel](max(1, args.count))
        if result is None:  # backed out of a picker
            continue
        diff, info = result
        if diff is None or not diff.strip():
            log.info(info.get("empty_msg", "No diff to copy."))
            return

        prompt_type = _ask_prompt_type()
        if prompt_type == "back":
            continue

        _format_and_copy(diff, prompt_type, info)
        return


if __name__ == "__main__":
    main()
