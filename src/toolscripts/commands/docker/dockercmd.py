"""``dockercmd`` - interactive browser for common docker operations.

The browser itself is ``core.ui_actions.action_browser``; each entry below
carries its own handler, so reordering the list can never run the wrong
command (dispatch used to be by list index).
"""

from __future__ import annotations

import argparse
import subprocess
from collections.abc import Callable
from dataclasses import dataclass

from toolscripts.core.log import add_logging_flags, configure_from_args, get_logger
from toolscripts.core.shell import capture, require, run
from toolscripts.core.ui_actions import BrowserAction, action_browser
from toolscripts.core.ui_curses import select_many, select_one

log = get_logger(__name__)


@dataclass
class DockerCommand:
    name: str
    command: str
    description: str
    examples: list[str]


_DOCKER_COMMANDS: list[DockerCommand] = [
    DockerCommand(
        name="List containers",
        command="docker container ls -a",
        description="Run anywhere. Lists all containers — both running and stopped.",
        examples=["docker container ls -a", "docker ps -a"],
    ),
    DockerCommand(
        name="Stop container(s)",
        command="docker container stop <ID>...",
        description="Run anywhere. Stops one or more running containers. "
        "A picker will show all running containers to choose from.",
        examples=["docker container stop <id>", "docker stop myapp db"],
    ),
    DockerCommand(
        name="Remove container(s)",
        command="docker container rm -f <ID>...",
        description="Run anywhere. Force-removes containers (running or stopped). "
        "A picker will show all containers to choose from.",
        examples=["docker container rm -f <id>", "docker rm myapp"],
    ),
    DockerCommand(
        name="List images",
        command="docker image ls",
        description="Run anywhere. Lists all Docker images on the host.",
        examples=["docker image ls", "docker images"],
    ),
    DockerCommand(
        name="Remove image(s)",
        command="docker image rm <ID>...",
        description="Run anywhere. Removes one or more Docker images. "
        "A picker will show all local images to choose from.",
        examples=["docker image rm <id>", "docker rmi myimage:latest"],
    ),
    DockerCommand(
        name="Show logs",
        command="docker logs --tail 100 <ID>",
        description="Run anywhere. Shows the last 100 log lines of a container. "
        "A picker will let you choose the container.",
        examples=["docker logs --tail 100 <id>", "docker logs -f myapp"],
    ),
    DockerCommand(
        name="Inspect network",
        command="docker network inspect <NAME>",
        description="Run anywhere. Inspects a Docker network in detail. "
        "A picker will show all available networks.",
        examples=["docker network inspect bridge", "docker network ls"],
    ),
    DockerCommand(
        name="Exec bash",
        command="docker container exec -it <ID> bash",
        description="Run anywhere. Opens an interactive bash shell inside a running container. "
        "A picker will show all running containers.",
        examples=["docker exec -it myapp bash", "docker exec -it <id> sh"],
    ),
    DockerCommand(
        name="Disk usage",
        command="docker system df -v",
        description="Run anywhere. Shows Docker disk usage: images, containers, and volumes.",
        examples=["docker system df -v", "docker system df"],
    ),
    DockerCommand(
        name="System prune",
        command="docker system prune -a",
        description="Run anywhere. Removes ALL unused images, stopped containers, and "
        "unused networks. This cannot be undone.",
        examples=["docker system prune -a", "docker system prune"],
    ),
    DockerCommand(
        name="Volume prune",
        command="docker volume prune",
        description="Run anywhere. Removes all unused local volumes. This cannot be undone.",
        examples=["docker volume prune"],
    ),
]


def _run(cmd: list[str]) -> None:
    log.info("executing: %s", " ".join(cmd))
    run(cmd, check=False)


def _list_rows(cmd: list[str]) -> list[str]:
    try:
        out = capture(cmd)
    except subprocess.CalledProcessError as exc:
        log.error("%s failed: %s", " ".join(cmd[:3]), (exc.stderr or "").strip())
        return []
    return [r.strip() for r in out.splitlines() if r.strip()]


def _pick_containers(
    title: str, *, running_only: bool = False, multi: bool = True
) -> list[tuple[str, str]]:
    """Curses picker; returns list of (id, name) for selected containers."""
    flags = [] if running_only else ["-a"]
    rows = _list_rows(
        ["docker", "container", "ls", *flags, "--format", "{{.ID}}\t{{.Names}}\t{{.Status}}"]
    )
    if not rows:
        log.warning("no containers found")
        return []
    ids, names, display = [], [], []
    for row in rows:
        parts = row.split("\t")
        cid = parts[0][:12]
        name = parts[1] if len(parts) > 1 else cid
        status = parts[2] if len(parts) > 2 else ""
        ids.append(cid)
        names.append(name)
        display.append(f"{name}  [{cid}]  {status}")
    if multi:
        chosen = select_many(title, display)
        if chosen is None:
            return []
        return [(ids[i], names[i]) for i in chosen]
    chosen = select_one(title, display)
    return [(ids[chosen], names[chosen])] if chosen is not None else []


def _pick_images(title: str) -> list[tuple[str, str]]:
    """Curses multi-select; returns list of (id, repo_tag) for selected images."""
    rows = _list_rows(
        ["docker", "image", "ls", "--format", "{{.ID}}\t{{.Repository}}:{{.Tag}}\t{{.Size}}"]
    )
    if not rows:
        log.warning("no images found")
        return []
    ids, names, display = [], [], []
    for row in rows:
        parts = row.split("\t")
        iid = parts[0][:12]
        repo_tag = parts[1] if len(parts) > 1 else iid
        size = parts[2] if len(parts) > 2 else ""
        ids.append(iid)
        names.append(repo_tag)
        display.append(f"{repo_tag}  [{iid}]  {size}")
    chosen = select_many(title, display)
    if chosen is None:
        return []
    return [(ids[i], names[i]) for i in chosen]


def _pick_network(title: str) -> str | None:
    """Curses single-select; returns selected network name or None."""
    rows = _list_rows(["docker", "network", "ls", "--format", "{{.Name}}\t{{.Driver}}\t{{.Scope}}"])
    if not rows:
        log.warning("no networks found")
        return None
    names, display = [], []
    for row in rows:
        parts = row.split("\t")
        name = parts[0]
        driver = parts[1] if len(parts) > 1 else ""
        scope = parts[2] if len(parts) > 2 else ""
        names.append(name)
        display.append(f"{name}  [{driver}]  {scope}")
    chosen = select_one(title, display)
    return names[chosen] if chosen is not None else None


def _stop_containers() -> None:
    selected = _pick_containers("Select containers to stop:", running_only=True)
    if selected:
        _run(["docker", "container", "stop", *(cid for cid, _ in selected)])


def _remove_containers() -> None:
    selected = _pick_containers("Select containers to remove:")
    if selected:
        _run(["docker", "container", "rm", "-f", *(cid for cid, _ in selected)])


def _remove_images() -> None:
    selected = _pick_images("Select images to remove:")
    if selected:
        _run(["docker", "image", "rm", *(iid for iid, _ in selected)])


def _show_logs() -> None:
    selected = _pick_containers("Select container for logs:", multi=False)
    if selected:
        _run(["docker", "logs", "--tail", "100", selected[0][0]])


def _inspect_network() -> None:
    net = _pick_network("Select network to inspect:")
    if net:
        _run(["docker", "network", "inspect", net])


def _exec_bash() -> None:
    selected = _pick_containers(
        "Select container to exec bash into:", running_only=True, multi=False
    )
    if selected:
        _run(["docker", "container", "exec", "-it", selected[0][0], "bash"])


_HANDLERS: dict[str, Callable[[], None]] = {
    "List containers": lambda: _run(["docker", "container", "ls", "-a"]),
    "Stop container(s)": _stop_containers,
    "Remove container(s)": _remove_containers,
    "List images": lambda: _run(["docker", "image", "ls"]),
    "Remove image(s)": _remove_images,
    "Show logs": _show_logs,
    "Inspect network": _inspect_network,
    "Exec bash": _exec_bash,
    "Disk usage": lambda: _run(["docker", "system", "df", "-v"]),
    "System prune": lambda: _run(["docker", "system", "prune", "-a"]),
    "Volume prune": lambda: _run(["docker", "volume", "prune"]),
}


def browser_actions() -> list[BrowserAction]:
    return [
        BrowserAction(
            name=c.name,
            handler=_HANDLERS[c.name],
            command=c.command,
            description=c.description,
            examples=c.examples,
        )
        for c in _DOCKER_COMMANDS
    ]


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="dockercmd",
        description="Interactive browser for common docker operations.",
    )
    add_logging_flags(parser)
    args = parser.parse_args()
    configure_from_args(args)

    require("docker")
    action_browser("dockercmd - docker command browser", browser_actions())


if __name__ == "__main__":
    main()
