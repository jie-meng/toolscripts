# toolscripts

[English](./README.md) | 中文

一个跨平台 CLI 工具集合的 monorepo，让日常工作**更简单**。

它把 90+ 个小而专一的命令（`timestamp-now`、`android-record`、`git-copy-diff`、
`json-format` 等）打包成一个可安装的 Python 包。每个命令都是真正的 Python
入口点：装一次，到处用 —— macOS、Linux、Windows 通吃。

## 安装

仓库自带一个零依赖的小脚本 `manage.py`，封装了 `uv` 和 `pip`，让你不用记
具体命令参数：

```bash
git clone <repo-url>
cd toolscripts
./manage.py install
```

完事 —— `[project.scripts]` 中的所有命令都已经在你的 `$PATH` 上了，**无需任何额外配置**。
更新只要 `git pull && ./manage.py install`（已安装时会自动重装）。

### `manage.py` 速查

```bash
./manage.py install                    # uv，只装核心 —— 飞快，不拉任何三方依赖
./manage.py install --extras all       # uv + 全部可选 extras
./manage.py install --extras media,git # uv，只装指定 extras
./manage.py install --pip              # 用 pip 装到当前 Python 环境
./manage.py install --force            # 强制重装（即使已经是最新）
./manage.py uninstall                  # 两边都尝试卸载，没装的那边自动跳过
./manage.py status                     # 同时查看 uv 和 pip 的安装状态
```

首次安装之后，再次跑 `./manage.py install` 默认是 no-op —— 只要
`pyproject.toml` 没变，editable 安装会自动同步 `src/` 下的源码改动，无需重装。
只有新增 / 重命名 / 删除命令（即 `[project.scripts]` 变更），或者要拉新的可选
依赖时，才需要真的走一次重装。

### 为什么用 `uv` 而不是 `pip`？

`toolscripts` 是一组 CLI 工具，不是用来 `import` 的库。这种场景下 `uv` 才是正解：

- **`pip install`** 把包装到当前激活的 Python 环境（system / user / venv）里，
  容易污染环境并跟其他项目的依赖冲突。
- **`uv tool install`** 为每个包创建独立的 venv，并把命令 symlink 到 `~/.local/bin`。
  没有依赖冲突、不用手动配 `$PATH`，卸载也干脆 —— `./manage.py uninstall` 即可。

如果你还没装 `uv`：

```bash
brew install uv                                          # macOS
curl -LsSf https://astral.sh/uv/install.sh | sh         # macOS / Linux
```

### 不用 `manage.py` 的手动安装

```bash
uv tool install -e .                    # 等价于 ./manage.py install
uv tool install -e ".[all]"             # 等价于 ./manage.py install --extras all
pip install -e .                        # 等价于 ./manage.py install --pip
```

### 可选依赖分组

为了保持安装体积精简，第三方依赖按 extras 拆分。按需安装：

| Extra        | 包含的依赖                                     | 用于                               |
| ------------ | --------------------------------------------- | ---------------------------------- |
| `clipboard`  | `pyperclip`                                   | `git-copy-diff`、`slugify` 等      |
| `media`      | `pillow`、`matplotlib`                        | `img-resize`、`img-scale` 等       |
| `office`     | `openpyxl`                                    | `xlsx-text2num`                    |
| `pdf`        | `pymupdf`、`pypdf`、`pillow`、`numpy`、`scipy` | `pdf-save-ink`、`pdf-merge`       |
| `text`       | `markdownify`、`requests`、`beautifulsoup4`、`translate`、`binaryornot` | `web2md`、`translate` 等 |
| `qrcode`     | `segno`、`zxing-cpp`、`pillow`                | `qr-gen`、`qr-decode`              |
| `windows`    | `windows-curses`（仅 Windows）                | 基于 curses 的交互选择器           |
| `llama`      | `huggingface-hub`                             | `llamacmd`（HF 搜索/下载）         |
| `all`        | 以上全部                                      | —                                  |
| `dev`        | `ruff`、`pytest`、`mypy`                      | 开发                               |

例如：`./manage.py install --extras clipboard,media`。

## 卸载

```bash
./manage.py uninstall          # 两边都尝试卸载
./manage.py uninstall --uv     # 仅 uv
./manage.py uninstall --pip    # 仅 pip
```

`pip` 不会自动清理依赖 —— 用 `--pip` 卸载后，`manage.py` 会列出可能想要手动
卸载的相关依赖。

## 使用

先通过 `toolscripts-list` 查看可用的命令：

```bash
toolscripts-list                          # 按领域分组，纯文本输出
toolscripts-list -i                       # 交互模式（curses 浏览器）
toolscripts-list -i <domain>              # 直接跳转到某个领域（如 git）
```

每个命令也支持 `--help`，并遵循两个全局参数：

```
-v, --verbose   开启 debug 日志
-q, --quiet     只显示 warning 及以上的日志
```

几个环境变量可以微调输出：

| 变量                      | 效果                                                  |
| ------------------------- | ----------------------------------------------------- |
| `TOOLSCRIPTS_LOG_LEVEL`   | 覆盖日志级别（`DEBUG`/`INFO`/...）                    |
| `TOOLSCRIPTS_LOG_TIME=1`  | 在日志行前面加上时间戳                                |
| `NO_COLOR=1`              | 关闭 ANSI 颜色（参考 https://no-color.org/）          |
| `FORCE_COLOR=1`           | 即使 stderr 不是 TTY 也强制启用 ANSI 颜色             |

## 命令一览

按领域分组的部分命令清单（不完全）。每个命令都可以用 `--help` 查看完整选项。

| 领域       | 命令 |
| ---------- | ---- |
| 时间       | `timestamp-now`、`timestamp2date`、`date2timestamp`、`timestamp-offset` |
| 进制转换   | `dec2bin`、`dec2hex`、`hex2bin`、`hex2dec`、`hex2rgb` |
| 编解码     | `json-format`、`decode-format-json`、`url-params-decode`、`convert-oneline` |
| 凭证       | `jwt-decode`、`basic-auth`、`uuid-gen`、`redact-clipboard`、`pem-to-oneline`、`oauth-code` |
| Git        | `git-alias-setup`、`git-copy-diff`、`git-branch-delete`、`git-merge-to-main`、`git-make-patches`、`git-apply-patches`、`git-install-sensitive-hook`、`git-user`、`git-user-batch`、`git-quick-commit` |
| Android    | `android-log`、`android-record`、`android-deeplink`、`android-input-text`、`android-screencast`、`android-logcat`、`android-emulator`、`android-batch-install`、`android-retrieve-media`、`android-rename-project`、`android-adbsync`、`android-keystore-generate`、`android-screenshot`、`android-studio` |
| iOS        | `ios-log`、`ios-log-tail`、`ios-record`、`ios-simulator`、`ios-deeplink`、`xcode-terminal` |
| 媒体       | `img-resize`、`img-scale`、`imgcat`、`playsound`、`stopsound`、`mp4-compress`、`mov-to-mp4`、`mp4cut`、`mp4togif`、`mp3-to-pcm`、`remove-watermark`、`video-remove-black-bars`、`pdf-merge`、`pdf-save-ink`、`kindle-pdf-cropper`、`qr-gen`、`qr-decode`、`audio-record`、`audio-trim` |
| AI 工具    | `cbdo`、`pido`、`free-models-openrouter`、`free-models-nvidia`、`agents-setup`、`agents-cleanup`、`ai-links`、`graphifycmd`、`npm-tools`、`llamacmd`、`pi-extensions-setup` |
| 文本/文档  | `markdown-snippet`、`slugify`、`web2md`、`translate`、`mermaid`、`mmdcmd`、`statcounter-os-coverage`、`xlsx-text2num`、`docs-pick` |
| 系统       | `dotnet-globaljson`、`toolscripts-list`、`myip`、`checkspace`、`agent-clean`、`lsdevcu`、`rm-ds-store`、`rm-meta`、`dirdiff`、`intellij`、`pycharm`、`xcode`、`venv-create`、`uvcmd`、`iterm-setup`、`codebuddy-setup`、`kill-pwchrome`、`brew-upgrade`、`npm-gsync`、`nvim-update-all`、`pi-update-all`、`rpi-vpn-setup` |
| 杂项       | `axios-audit`、`extract-games`、`list-include-dirs-from-here`、`list-include-dirs-clang`、`dockercmd`、`mongo-tool` |

完整列表见 `pyproject.toml` 中的 `[project.scripts]` —— 但更方便的做法是
直接跑上面的 `toolscripts-list`。

## 项目结构

```
toolscripts/
├── pyproject.toml              # 项目元数据、extras、console scripts
├── src/
│   └── toolscripts/
│       ├── core/               # 纯工具层（log、colors、shell 等）
│       ├── adb/                # ADB 设备相关辅助函数
│       ├── git_utils/          # 共享 git 辅助函数
│       ├── data/               # 打包的非代码资源（agents、配置等）
│       └── commands/           # 按领域组织的 CLI 实现
│           ├── android/
│           ├── ios/
│           ├── git/
│           ├── time/
│           └── ...
├── tests/
└── AGENTS.md                   # 给 AI / 人类贡献者的约定
```

`core/` 层不含业务逻辑。`adb/` 和 `git_utils/` 提供跨领域辅助函数。`commands/`
里的全部都是薄薄的编排层 —— 一个文件一个命令，每个文件暴露一个 `def main()`。

## 跨平台行为

某些命令本质上就是平台专属的（例如 `xcode`、`iterm-setup`）。在不支持的平台
上运行时，它们会打印一条黄色的 warning 并干净退出（状态码 `0`）—— 这是有意的
no-op，不是失败：

```
WARN  iterm.setup  this command is only supported on macos, current platform: linux
```

## License

MIT —— 见 [LICENSE](./LICENSE)。
