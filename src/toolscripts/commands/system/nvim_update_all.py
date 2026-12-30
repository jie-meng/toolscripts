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

# :MasonUpdate only refreshes the registry index, and Mason has no "upgrade all"
# command, so compare versions here and hand outdated packages to :MasonInstall
# (which blocks in headless mode and exits non-zero on failure).
_MASON_UPGRADE_LUA = """
local ok, registry = pcall(require, 'mason-registry')
if not ok or vim.fn.exists(':MasonInstall') ~= 2 then
  print('Mason is not available, skipping')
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
      print(('%s: %s -> %s'):format(name, installed, latest))
      table.insert(outdated, name)
    end
  else
    print(name .. ': no longer in the Mason registry, skipping')
  end
end

if #outdated == 0 then
  print('All Mason packages are up to date')
else
  vim.cmd('MasonInstall ' .. table.concat(outdated, ' '))
end
"""


def _run_nvim(label: str, command: str) -> bool:
    try:
        run(["nvim", "--headless", f"+{command}", "+qa"])
    except subprocess.CalledProcessError as exc:
        log.error("%s failed (exit code %d)", label, exc.returncode)
        return False
    finally:
        print(flush=True)  # headless nvim doesn't end its output with a newline
    return True


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="nvim-update-all",
        description="Update Neovim plugins (lazy.nvim) and Mason packages in one step.",
    )
    add_logging_flags(parser)
    args = parser.parse_args()
    configure_from_args(args)

    require("nvim")

    # Plugins first, so Mason packages are upgraded by the updated mason.nvim.
    log.info("Syncing lazy.nvim plugins...")
    plugins_ok = _run_nvim("Lazy sync", "Lazy! sync")

    log.info("Upgrading Mason packages...")
    mason_ok = _run_nvim("Mason upgrade", f"lua {_MASON_UPGRADE_LUA}")

    if not (plugins_ok and mason_ok):
        sys.exit(1)
    log.success("Done.")


if __name__ == "__main__":
    main()
