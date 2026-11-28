"""Every browser entry in uvcmd/llamacmd/graphifycmd/dockercmd must be wired to a handler.

Dispatch used to be by list index or display name in a long if/elif chain;
a renamed or reordered entry silently did nothing (or ran the wrong thing).
"""

from __future__ import annotations

from toolscripts.commands.ai import graphifycmd, llamacmd
from toolscripts.commands.docker import dockercmd
from toolscripts.commands.system import uvcmd


def test_dockercmd_every_entry_has_handler() -> None:
    assert {c.name for c in dockercmd._DOCKER_COMMANDS} == set(dockercmd._HANDLERS)
    assert len(dockercmd.browser_actions()) == len(dockercmd._DOCKER_COMMANDS)


def test_llamacmd_every_entry_has_handler() -> None:
    assert {c.name for c in llamacmd._LLAMA_COMMANDS} == set(llamacmd._HANDLERS)


def test_uvcmd_special_handlers_match_entries() -> None:
    names = {c.name for c in uvcmd._UV_COMMANDS}
    assert set(uvcmd._SPECIAL_HANDLERS) <= names


def test_graphifycmd_every_action_has_handler_and_group() -> None:
    assert {a.handler for a in graphifycmd._ACTIONS} == set(graphifycmd._HANDLERS)
    actions = graphifycmd.browser_actions()
    assert len(actions) == len(graphifycmd._ACTIONS)
    assert all(a.group for a in actions)
    assert not any("{project}" in a.command for a in actions)
