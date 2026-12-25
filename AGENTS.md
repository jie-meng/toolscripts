# AGENTS.md

`toolscripts` is a monorepo of small, single-purpose CLI utilities ("make
work simple"): one Python 3.11.5+ package, each user-facing command a
`[project.scripts]` entry point. Targets macOS, Linux and Windows.

Detailed reference (module skeleton, full helper table, README sync,
bundled data, reinstall): `.agents/skills/_shared/CONVENTIONS.md`.
For adding, changing or removing a command, use the `toolscripts-command-add`
/ `-modify` / `-remove` skills — they keep `pyproject.toml`, `README.md` and
`README.zh-CN.md` in sync. Never edit only one of those three when touching
the public command surface.

## Layout and layering

```
src/toolscripts/
  core/                 # pure utilities, no business logic
  adb/ git_utils/ ios/  # plumbing shared by android-* / git-* / ios-* commands
  commands/<domain>/<snake_name>.py   # one command per file
  data/<domain>/        # bundled resources, read via importlib.resources
scripts/                # bash, only when Python genuinely can't do the job
tests/                  # pytest
```

- `core/` imports nothing from the other packages; the shared packages
  import only `core/`; `commands/` may import any of them.
- A command never imports from another command. Shared code goes to
  `core/` (generic) or a shared package (tool-specific), never into a
  command module.

## Reuse first

Before writing behavior, check `core/`, the shared packages and the
relevant `commands/<domain>/` for an existing helper. If a helper almost
fits, extend it with a backwards-compatible kwarg. The second time a piece
of logic is about to appear, lift it and route every call site through it
in the same change. When you add a shared helper, add a row to the helper
table in CONVENTIONS.md (§5).

Never hand-roll what `core/` already does:

- subprocess → `core.shell` (`run`, `capture`, `spawn`, `try_run`, `which`, `require`)
- ANSI colors → `core.colors`
- prompts → `core.prompts`
- list pickers → `core.ui_curses.select_one` / `select_many` /
  `browse_commands`, or `core.ui_actions.action_browser`. A custom curses
  loop is only for live-updating rows or multi-pane layouts, and says so
  in its docstring.
- clipboard → `core.clipboard.copy_to_clipboard`
- OS detection → `core.platform`

## Command rules

- `def main()` entry point, no top-level side effects; `argparse` with
  `prog=` set to the kebab-case command name.
- Always call `add_logging_flags(parser)` and `configure_from_args(args)`.
  The latter installs the shared excepthook (`core/errors.py`), so don't
  add `try/except` just to hide tracebacks — catch only to recover or
  explain.
- Results go to stdout; logs go through `core.log.get_logger` to stderr.
- Platform-specific commands call `require_platform(...)`, which warns and
  exits 0.
- External binaries: mention them in the module docstring and fail fast
  with `core.shell.require(...)`.
- Command names, flags and output formats are a user contract — don't
  change them unless that is the ask.

## Dependencies

The base install is stdlib only. Third-party deps go behind an extra in
`pyproject.toml` and are imported lazily inside
`with core.optional.optional_deps("<extra>"):`.

## Style

- `from __future__ import annotations` in new files; no shebang under `src/`.
- `ruff check src/ && ruff format src/` must pass. Commit a mass reformat
  separately (`ruff format: apply across the codebase`), never mixed into a
  feature commit.
- Project skills live in `.agents/skills/` (the local, gitignored `.claude`
  is a symlink to `.agents`). `CLAUDE.md` / `CODEBUDDY.md` are symlinks to
  this file.

## graphify

A knowledge graph lives in `graphify-out/`; git hooks keep it updated on
commit/checkout. For codebase questions, run `graphify query "<question>"`
first, and `graphify path "<A>" "<B>"` / `graphify explain "<concept>"` for
relationships and concepts. Read `graphify-out/GRAPH_REPORT.md` only for
broad architecture review. A dirty `graphify-out/` is normal. When the user
types `/graphify`, use the graphify skill.
