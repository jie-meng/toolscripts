"""``nvim-update-all`` - update Neovim plugins (lazy.nvim) and Mason packages.

Requires ``nvim`` on PATH, configured with lazy.nvim; Mason is optional.
"""

from __future__ import annotations

import argparse
import subprocess
import sys

from toolscripts.core.log import add_logging_flags, configure_from_args, get_logger
from toolscripts.core.shell import require, run

log = get_logger(__name__)

# Both snippets expect a ``verbose`` local (see ``_run_nvim``) and print only
# what changed, one item per line, to stdout.

# Same as ``:Lazy! sync``, with lazy.nvim's per-task output silenced. Failures
# are read from the plugin state because ``:Lazy`` exits 0 regardless.
_LAZY_SYNC_LUA = """
local ok, config = pcall(require, 'lazy.core.config')
if not ok then
  io.stderr:write('lazy.nvim is not available\\n')
  vim.cmd('1cquit')
end
if not verbose then
  config.options.headless = { process = false, log = false, task = false, colors = false }
end

local removed = vim.tbl_map(function(p) return p.name end, config.to_clean)
require('lazy').sync({ wait = true, show = false })

local lines, failed = {}, false
for _, name in ipairs(removed) do
  table.insert(lines, name .. ': removed')
end
for name, plugin in pairs(config.plugins) do
  local state = plugin._
  if state.cloned then
    table.insert(lines, name .. ': installed')
  elseif state.updated and state.updated.from ~= state.updated.to then
    local from, to = state.updated.from:sub(1, 7), state.updated.to:sub(1, 7)
    table.insert(lines, ('%s: %s -> %s'):format(name, from, to))
  end
  for _, task in ipairs(state.tasks or {}) do
    if task:has_errors() then
      failed = true
      local output = task:output(vim.log.levels.ERROR)
      io.stderr:write(('%s: %s failed: %s\\n'):format(name, task.name, output))
    end
  end
end

table.sort(lines)
if #lines > 0 then
  io.write(table.concat(lines, '\\n') .. '\\n')
elseif not failed then
  io.write('All plugins are up to date\\n')
end
if failed then
  io.flush()
  vim.cmd('1cquit')
end
"""

# :MasonUpdate only refreshes the registry index, and Mason has no "upgrade all"
# command, so compare versions here and hand outdated packages to :MasonInstall
# (which blocks in headless mode and exits non-zero on failure).
_MASON_UPGRADE_LUA = """
local ok, registry = pcall(require, 'mason-registry')
if not ok or vim.fn.exists(':MasonInstall') ~= 2 then
  io.write('Mason is not available, skipping\\n')
  return
end

local success, err
registry.update(function(s, e) success, err = s, e end)
vim.wait(120000, function() return success ~= nil end, 50)
if not success then
  io.stderr:write('Mason registry update failed: ' .. tostring(err or 'timed out') .. '\\n')
  vim.cmd('1cquit')
end

local outdated = {}
for _, name in ipairs(registry.get_installed_package_names()) do
  if registry.has_package(name) then
    local pkg = registry.get_package(name)
    local installed, latest = pkg:get_installed_version(), pkg:get_latest_version()
    if installed ~= latest then
      io.write(('%s: %s -> %s\\n'):format(name, installed, latest))
      table.insert(outdated, name)
    end
  else
    io.write(name .. ': no longer in the Mason registry, skipping\\n')
  end
end

if #outdated == 0 then
  io.write('All Mason packages are up to date\\n')
else
  io.flush()
  vim.cmd('MasonInstall ' .. (verbose and '' or '--quiet ') .. table.concat(outdated, ' '))
end
"""


# nvim exits 0 after an uncaught Lua error in a ``+cmd``, so turn it into a failure.
_LUA_WRAPPER = """
local verbose = %s
local ok, err = xpcall(function()
%s
end, debug.traceback)
if not ok then
  io.stderr:write(tostring(err) .. '\\n')
  vim.cmd('1cquit')
end
"""


def _run_nvim(label: str, lua: str, *, verbose: bool) -> bool:
    script = _LUA_WRAPPER % (str(verbose).lower(), lua)
    try:
        run(["nvim", "--headless", f"+lua {script}", "+qa"])
    except subprocess.CalledProcessError as exc:
        log.error("%s failed (exit code %d)", label, exc.returncode)
        return False
    return True


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="nvim-update-all",
        description=(
            "Update Neovim plugins (lazy.nvim) and Mason packages in one step. "
            "Lists only what changed; use -v for the full output."
        ),
    )
    add_logging_flags(parser)
    args = parser.parse_args()
    configure_from_args(args)

    require("nvim")

    # Plugins first, so Mason packages are upgraded by the updated mason.nvim.
    log.info("Syncing lazy.nvim plugins...")
    plugins_ok = _run_nvim("Lazy sync", _LAZY_SYNC_LUA, verbose=args.verbose)

    log.info("Upgrading Mason packages...")
    mason_ok = _run_nvim("Mason upgrade", _MASON_UPGRADE_LUA, verbose=args.verbose)

    if not (plugins_ok and mason_ok):
        sys.exit(1)
    log.success("Done.")


if __name__ == "__main__":
    main()
