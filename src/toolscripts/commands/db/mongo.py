"""``mongo-tool`` - dump / restore a mongodb to/from a zip archive.

Migrated from ``db/mongo/run.py``. Reads a config from
``~/.config/toolscripts/mongo.json`` (or the legacy bundled config when the
package is run from a checkout).
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import json
import os
import shutil
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from toolscripts.core.log import add_logging_flags, configure_from_args, get_logger
from toolscripts.core.prompts import ask
from toolscripts.core.shell import require, run
from toolscripts.core.ui_curses import select_one

log = get_logger(__name__)

CONFIG_DIR = Path.home() / ".config" / "toolscripts"
CONFIG_FILE = CONFIG_DIR / "mongo.json"
DUMP_DIR = CONFIG_DIR / "mongo-dump"


def _load_config() -> dict:
    if CONFIG_FILE.is_file():
        try:
            return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            log.error("could not read %s: %s", CONFIG_FILE, exc)
            sys.exit(1)
    log.warning("config file not found at %s", CONFIG_FILE)
    log.info(
        'create one with: {"port":27017,"host":"127.0.0.1",'
        '"username":"...","password":"...","dbname":"...",'
        '"recordsCount":10}'
    )
    sys.exit(1)


@contextmanager
def _password_config(password: str) -> Iterator[str]:
    """Yield a private (0600) temp YAML config holding the password.

    Passing ``-p <password>`` would expose it to other users via ``ps`` and
    to our own ``-v`` debug log; mongodump/mongorestore 100.x read it from
    ``--config`` instead.
    """
    fd, path = tempfile.mkstemp(prefix="mongo-tool-", suffix=".yaml")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            # A JSON string literal is a valid YAML double-quoted scalar.
            fh.write(f"password: {json.dumps(password)}\n")
        yield path
    finally:
        with contextlib.suppress(OSError):
            os.unlink(path)


def _dump(config: dict) -> None:
    require("mongodump")
    DUMP_DIR.mkdir(parents=True, exist_ok=True)
    target = DUMP_DIR / config["dbname"]
    if target.is_dir():
        shutil.rmtree(target)
    with _password_config(config["password"]) as password_file:
        run(
            [
                "mongodump",
                f"--config={password_file}",
                "--forceTableScan",
                "--host",
                f"{config['host']}:{config['port']}",
                "--authenticationDatabase",
                config["dbname"],
                "-u",
                config["username"],
                "-d",
                config["dbname"],
                "-o",
                str(DUMP_DIR),
            ]
        )

    timestamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    archive = DUMP_DIR / f"{config['dbname']}_{timestamp}.zip"
    shutil.make_archive(
        str(archive.with_suffix("")), "zip", root_dir=DUMP_DIR, base_dir=config["dbname"]
    )
    shutil.rmtree(target)

    archives = sorted(p for p in DUMP_DIR.iterdir() if p.is_file() and p.suffix == ".zip")
    keep = config.get("recordsCount", 10)
    if len(archives) > keep:
        for old in archives[: len(archives) - keep]:
            log.info("rotating out old dump: %s", old.name)
            old.unlink(missing_ok=True)
    log.success("created %s", archive)


def _list_archives() -> list[Path]:
    if not DUMP_DIR.is_dir():
        return []
    return sorted(
        (p for p in DUMP_DIR.iterdir() if p.is_file() and p.suffix == ".zip"),
        reverse=True,
    )


def _select_archive() -> Path | None:
    archives = _list_archives()
    if not archives:
        log.warning("no archives in %s", DUMP_DIR)
        return None
    idx = select_one("Select archive:", [p.name for p in archives])
    return None if idx is None else archives[idx]


def _restore(config: dict, *, full: bool) -> None:
    require("mongorestore")
    archive = _select_archive()
    if archive is None:
        return
    DUMP_DIR.mkdir(parents=True, exist_ok=True)
    extracted = DUMP_DIR / config["dbname"]
    if extracted.is_dir():
        shutil.rmtree(extracted)
    shutil.unpack_archive(archive, DUMP_DIR, "zip")

    restore_args = [
        "--drop",
        "--host",
        f"{config['host']}:{config['port']}",
        "-u",
        config["username"],
        "-d",
        config["dbname"],
    ]

    if full:
        restore_args.append(str(extracted))
    else:
        class_name = ask("Collection name to restore")
        if not class_name:
            return
        restore_args.extend(["-c", class_name, str(extracted / f"{class_name}.bson")])

    with _password_config(config["password"]) as password_file:
        run(["mongorestore", f"--config={password_file}", *restore_args])
    shutil.rmtree(extracted)
    log.success("restore complete")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="mongo-tool",
        description="Dump / restore a mongo database to/from a zip archive.",
    )
    parser.add_argument(
        "--mode",
        choices=("dump", "restore-collection", "restore-all"),
        help="non-interactive mode",
    )
    add_logging_flags(parser)
    args = parser.parse_args()
    configure_from_args(args)

    config = _load_config()

    if args.mode == "dump":
        _dump(config)
        return
    if args.mode == "restore-collection":
        _restore(config, full=False)
        return
    if args.mode == "restore-all":
        _restore(config, full=True)
        return

    action = select_one(
        "Select action:",
        ["dump database", "restore single collection", "restore whole database"],
    )
    if action == 0:
        _dump(config)
    elif action == 1:
        _restore(config, full=False)
    elif action == 2:
        _restore(config, full=True)


if __name__ == "__main__":
    main()
