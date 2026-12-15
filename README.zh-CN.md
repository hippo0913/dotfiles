<div align="center">

# Personal Dotfiles (`~/dotfiles`)

**零第三方依赖的 Python 3 Linux/Ubuntu 开发工作站美化（Catppuccin Mocha）与多机同步框架**

<p>
  <a href="https://github.com/hippo0913/dotfiles"><img alt="README in English" src="https://img.shields.io/badge/English-45475a?style=flat-square"></a>
  <a href="./README.zh-CN.md"><img alt="简体中文 README" src="https://img.shields.io/badge/%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-89b4fa?style=flat-square"></a>
</p>

<p>
  <a href="https://github.com/hippo0913/dotfiles/actions/workflows/ci.yml"><img alt="CI Status" src="https://github.com/hippo0913/dotfiles/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python 3.8+" src="https://img.shields.io/badge/Python-3.8%2B%20%E4%BB%85%E6%A0%87%E5%87%86%E5%BA%93-a6e3a1?style=flat-square&logo=python&logoColor=1e1e2e">
  <img alt="Ubuntu 22.04 / 24.04" src="https://img.shields.io/badge/Ubuntu-22.04%20%7C%2024.04-fab387?style=flat-square&logo=ubuntu&logoColor=1e1e2e">
  <img alt="Catppuccin Mocha" src="https://img.shields.io/badge/Theme-Catppuccin%20Mocha-cba6f7?style=flat-square">
  <a href="./LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-f9e2af?style=flat-square"></a>
  <a href="https://hippo0913.com/2026/12/03/linux-tools/ubuntu-gnome/ubuntu-gnome-series-index/"><img alt="Blog Series" src="https://img.shields.io/badge/Blog-8%E7%AF%87%E5%AE%9E%E6%88%98%E7%B3%BB%E5%88%97-89dceb?style=flat-square"></a>
</p>

</div>

零第三方依赖（仅需 Python >= 3.8 标准库）的 Linux/Ubuntu 开发工作站美化、环境迁移与多机同步框架：

- **设计风格**：`fishros/install` 插件化架构与编号交互菜单 + `dotfiles` 软链 / 键级合并 / 反向快照管理。
- **跨平台核心层（`core/`）**：Linux / macOS / BSD 通用，覆盖 Zsh + Oh-My-Zsh + Powerlevel10k、零插件 Catppuccin Mocha Tmux、Vim 9 / `vimplus`（含 2MB Buffer 级大文件防卡死）、Git + `delta`（`zdiff3`）与现代 CLI 工具链（`bat` / `delta` / `eza` / `fd` / `fzf` / `zoxide` / `fastfetch`）。
- **桌面与 IDE 层（`desktop/`）**：VS Code / Cursor（JSONC 键级合并，保留本机路径）、Typora、Terminator、Guake、gedit / GNOME Text Editor（自动探测 Ubuntu 22.04 `gtksourceview-4` 与 24.04 `libgedit-gtksourceview-300` / `gtksourceview-5`）、GNOME 桌面美化（`Fluent-round-Dark`、`Colloid-Dark`、`Blur my Shell`、D-Bus 感知与脱敏精选 `dconf`）。
- **安全兜底**：禁止 `sudo ./run.py`、所有写入前自动时间戳备份并生成一键 `restore.sh`、内置敏感词 / 内网 IP / 硬编码路径静态扫描与 Git `pre-commit` 钩子。
- **中英文双语 CLI**：自动识别系统语言环境（`DOTFILES_LANG` / `LC_ALL` / `LANG`），也支持通过 `--lang zh` / `--lang en` 手动切换。

---

## 效果预览

| GNOME 暗色毛玻璃桌面（`Fluent-round-Dark` + `Colloid-Dark` + `fastfetch` / `eza`） | 终端效率链（零插件 Catppuccin Mocha Tmux + `git-delta` + `bat` + `eza`） |
| :---: | :---: |
| ![GNOME Desktop Showcase](docs/assets/desktop-hero.webp) | ![Tmux and Git Delta Showcase](docs/assets/tmux-delta-showcase.webp) |

---

## 快速使用

```bash
git clone https://github.com/hippo0913/dotfiles.git ~/dotfiles
cd ~/dotfiles

# 1. 交互式菜单（自动识别系统语言；可用 --lang zh|en 手动指定）
./run.py
./run.py --lang zh

# 2. 只读状态体检（不修改任何文件）
./run.py --check

# 3. 预览模式（零磁盘写入）
./run.py --dry-run --profile cli

# 4. 服务器 / 纯 CLI 机器（跨 Linux / macOS / BSD）
./run.py --profile cli

# 5. 完整桌面开发机（核心 + IDE + 桌面应用 + GNOME 美化 + 精简软件清单）
./run.py --profile desktop

# 6. 单项同步（自动解析模块依赖，例如同步 Vim / Tmux / Git 到另一台机）
./run.py --only vim,tmux,git

# 7. 按当前本地仓库重新同步配置（无头自动选 cli，桌面自动选 desktop；绝不自动 git pull）
./run.py --update

# 7b. 如需同时拉取最新仓库再同步，显式加上 --pull
./run.py --pull --update

# 8. 重新选择已保存的本机偏好（如是否安装 Vim 插件，存 ~/.config/dotfiles/prefs.json）；-y 免确认
./run.py --only vim --reconfigure

# 9. 部署可选系统底层脚本到 ~/bin（默认不执行，不静默修改 GRUB/GDM）
./run.py --only system
```

## 模块一览

| 层级 | 模块 ID | 说明 |
| :--- | :--- | :--- |
| `core` | `shell` | Zsh + Oh-My-Zsh + Powerlevel10k + `~/.zshrc.local` 分离 |
| `core` | `cli` | `bat` 配置 + `delta` / `eza` / `fd` / `fzf` / `zoxide` / `fastfetch` |
| `core` | `tmux` | 零插件 Catppuccin Mocha 胶囊状态栏 + TrueColor + 跨平台剪贴板 |
| `core` | `vim` | 完整 Vim 配置（`.vimrc` + `coc.nvim` + `vim-plug` + Catppuccin + 2MB 大文件防卡死 + 询问式 `:PlugInstall`）与 `.clang-format` |
| `core` | `git` | `git-delta` Catppuccin Mocha + `zdiff3` + `~/.gitconfig.local` 隔离 |
| `core` | `toolchains` | 按本机偏好选装用户态免 sudo 工具链：Rust（`rustup`）、Go（`~/.local/go`）、Python `uv`、前端（`node` + `pnpm`/`yarn` + `typescript`） |
| `desktop` | `ide` | VS Code / Cursor JSONC 键级合并 + 快捷键 + 扩展清单同步/快照 |
| `desktop` | `apps` | Typora + Terminator + gedit / GNOME Text Editor（自动探测 `GtkSourceView` 4 / 300 / 5） |
| `desktop` | `gnome` | GTK3 CSS + Fontconfig + Fcitx5（`macOS-dark` 主题、静默通知）+ 雾凇拼音（Rime Ice）+ Qt5ct + 脱敏精选 D-Bus `dconf` |
| `packages` | `packages` | 按本机偏好选装精简 `apt-core` / `apt-desktop` 与 `pipx` / `npm` 全局工具 |
| `system` | `system` | 可选部署引导 / GDM / Chrome（Classic Dark）/ 键盘 `fnmode` 脚本到 `~/bin` |

## 离线资源包（解决 GitHub 慢 / 断网）

在已配置好的机器上打包字体、主题、图标和 CLI 二进制：

```bash
./pack_assets.py -o /tmp/dotfiles-assets.tar.gz
```

传到新机器后直接离线安装：

```bash
./run.py --profile desktop --assets-tar /tmp/dotfiles-assets.tar.gz
```

也可以通过环境变量设置镜像前缀：`GH_PROXY=https://your-mirror ./run.py --profile cli`。

## 反向快照 & 脱敏检查

平时新增了 VS Code/Cursor 扩展或调整了 GNOME 外观后：

```bash
./run.py --snapshot       # 导出最新清单 & 安全 dconf，并自动做脱敏扫描
./run.py --scan-secrets   # 单独运行敏感信息、内网 IP 与硬编码路径扫描
```

## 机器本地覆盖（永不入库）

- `~/.zshrc.local`：公司环境变量、ROS/CUDA/Go 路径、代理、私有别名或私有 AI 环境钩子
- `~/.gitconfig.local`：本机 `[user]`、凭据、内网仓库镜像
- `~/.tmux.conf.local`：单机专属 Tmux 微调

## 自动化测试（100% 隔离 `$HOME`，不碰宿主机）

```bash
python3 -m unittest discover -s tests -v
```

## 工程深挖系列教程（8 篇全链路实战）

本仓库每一层的实现细节，以及 Ubuntu 22.04（GNOME 42）与 Ubuntu 24.04（GNOME 46）双机踩坑复盘，均已整理为配套 8 篇连载博客（[查看系列总目录](https://hippo0913.com/2026/12/03/linux-tools/ubuntu-gnome/ubuntu-gnome-series-index/)）：

| 篇目 | 主题 | 核心排坑与看点 |
| :-: | :--- | :--- |
| #1 | [GNOME 桌面基建与常用扩展](https://hippo0913.com/2026/04/02/linux-tools/gnome-setup/) | 新装 GNOME 初始化、14 个精选扩展、窗口习惯与 X11/Wayland 选型 |
| #2 | [暗色毛玻璃与文件管理器透底修复](https://hippo0913.com/2026/12/03/linux-tools/ubuntu-gnome/01-dark-frosted-glass-and-file-manager-blur/) | `Fluent-round-Dark`、`Blur my Shell` v47/v78、X11 Depth 24/32 双层半透根因修复 |
| #3 | [字体混排、`fontconfig` 与 `fcitx5`](https://hippo0913.com/2026/12/03/linux-tools/ubuntu-gnome/02-fonts-fontconfig-fcitx5-and-shortcuts/) | `binding="strong"` 强绑定中英字体、`PreeditEnabledByDefault=False` 修复 Chrome `Ctrl+C` |
| #4 | [终端套件、Qt5、编辑器与 Chrome 统一](https://hippo0913.com/2026/12/03/linux-tools/ubuntu-gnome/03-terminal-qt5-editors-and-chrome-unification/) | 免 `sudo` `~/.local/bin` CLI 套件、`qt5ct` 21 色槽、Chrome Classic Dark 离线脚本 |
| #5 | [GRUB、Plymouth、GDM 与锁屏闭环](https://hippo0913.com/2026/12/03/linux-tools/ubuntu-gnome/04-grub-plymouth-gdm-and-lockscreen-loop/) | `update-alternatives` 无损挂载独立 GDM `.gresource`、baseline JPEG 引导图 |
| #6 | [终端 Vim IDE（`vimplus` + `clangd`）](https://hippo0913.com/2026/04/01/linux-tools/vimplus-setup/) | `coc.nvim` + `clangd` 替代 YCM、Markdown 浏览器与终端双模式预览 |
| #7 | [Vim 9 暗色毛玻璃与大文件防卡死](https://hippo0913.com/2026/12/04/linux-tools/ubuntu-gnome/05-vim9-vimplus-frosted-glass-and-performance/) | 零侵入三文件 Catppuccin Mocha、~130ms 冷启动、>2MB Buffer 级降级秒开 |
| #8 | [全栈开发软件效率与风格对齐](https://hippo0913.com/2026/12/04/linux-tools/ubuntu-gnome/06-dev-tools-unification-vscode-tmux-delta-fzf-typora/) | VS Code/Cursor JSONC 合并、零插件 `tmux`、`delta`/`fzf`/`zoxide`、Typora 与 `gedit` 4/300/5 |

## 开源协议

本项目基于 [MIT License](./LICENSE) 开源。
