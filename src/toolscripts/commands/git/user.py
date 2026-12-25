"""``git-user`` - interactively view or update local git user.name / user.email."""

from __future__ import annotations

import argparse

from toolscripts.core.log import add_logging_flags, configure_from_args, get_logger
from toolscripts.core.prompts import ask
from toolscripts.core.shell import run
from toolscripts.core.ui_actions import BrowserAction, action_browser
from toolscripts.git_utils import config_get, require_git_repo

log = get_logger(__name__)


def _show() -> None:
    print(f"Git Username: {config_get('user.name') or '(not set)'}")
    print(f"Git Email:    {config_get('user.email') or '(not set)'}")


def _set() -> None:
    name = ask("Enter Git Username")
    if not name:
        log.warning("no name entered, skipping")
        return
    email = ask("Enter Git Email")
    if not email:
        log.warning("no email entered, skipping")
        return
    run(["git", "config", "user.name", name])
    run(["git", "config", "user.email", email])
    log.success("git config updated")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="git-user",
        description="Display or update local git user.name and user.email.",
    )
    add_logging_flags(parser)
    args = parser.parse_args()
    configure_from_args(args)

    require_git_repo()

    action_browser(
        "git-user - local git identity",
        [
            BrowserAction(
                name="Display Git Username and Email",
                handler=_show,
                command="git config user.name; git config user.email",
                description="Show the identity git uses in this repository.",
            ),
            BrowserAction(
                name="Set Git Username and Email",
                handler=_set,
                command="git config user.name <name>; git config user.email <email>",
                description="Set the identity for this repository only.",
            ),
        ],
    )


if __name__ == "__main__":
    main()
