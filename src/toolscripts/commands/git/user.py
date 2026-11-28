"""``git-user`` - interactively view or update local git user.name / user.email."""

from __future__ import annotations

import argparse

from toolscripts.core.log import add_logging_flags, configure_from_args, get_logger
from toolscripts.core.prompts import ask, choice
from toolscripts.core.shell import run
from toolscripts.git_utils import config_get, require_git_repo

log = get_logger(__name__)


def _show() -> None:
    print()
    print(f"Git Username: {config_get('user.name') or '(not set)'}")
    print(f"Git Email:    {config_get('user.email') or '(not set)'}")
    print()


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

    options = ["Display Git Username and Email", "Set Git Username and Email", "Exit"]
    while True:
        print()
        sel = choice("Please select an option:", options)
        if sel == 0:
            _show()
        elif sel == 1:
            _set()
        else:
            return


if __name__ == "__main__":
    main()
