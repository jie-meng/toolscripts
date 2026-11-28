"""Lazy imports of optional third-party dependencies (pyproject extras).

The core install has zero runtime deps; anything else lives behind an
extra. Wrap the lazy import in :func:`optional_deps` so every command gives
the same, correct install hint when the extra is missing::

    with optional_deps("text"):
        import requests
        from bs4 import BeautifulSoup
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from toolscripts.core.log import get_logger

log = get_logger(__name__)


def install_hint(extra: str) -> str:
    return f"./manage.py install --extras {extra}  (or: pip install 'toolscripts[{extra}]')"


@contextmanager
def optional_deps(extra: str) -> Iterator[None]:
    """Exit 1 with an install hint for ``extra`` if an import in the block fails."""
    try:
        yield
    except ImportError as exc:
        missing = exc.name or str(exc)
        log.error("missing optional dependency %r; install with: %s", missing, install_hint(extra))
        raise SystemExit(1) from exc
