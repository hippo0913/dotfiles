<div align="center">

# Personal Dotfiles (`~/dotfiles`)

**Zero-dependency Python 3 Linux/Ubuntu workstation setup, Catppuccin Mocha theming & multi-machine sync**  
**零第三方依赖的 Python 3 Linux/Ubuntu 开发工作站美化与多机同步框架**

<p>
  <a href="#english"><img alt="English" src="https://img.shields.io/badge/English-89b4fa?style=flat-square"></a>
  <a href="#简体中文"><img alt="简体中文" src="https://img.shields.io/badge/%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-a6e3a1?style=flat-square"></a>
</p>

<p>
  <img alt="Python 3.8+" src="https://img.shields.io/badge/Python-3.8%2B%20stdlib%20only-a6e3a1?style=flat-square&logo=python&logoColor=1e1e2e">
  <img alt="Ubuntu 22.04 and 24.04" src="https://img.shields.io/badge/Ubuntu-22.04%20%7C%2024.04-fab387?style=flat-square&logo=ubuntu&logoColor=1e1e2e">
  <img alt="Catppuccin Mocha" src="https://img.shields.io/badge/Theme-Catppuccin%20Mocha-cba6f7?style=flat-square">
  <a href="https://hippo0913.com/"><img alt="Blog" src="https://img.shields.io/badge/Blog-hippo0913.com-89dceb?style=flat-square"></a>
</p>

</div>

## Showcase / 效果预览

| GNOME Frosted Dark (`Fluent-round-Dark` + `Colloid-Dark` + `fastfetch` / `eza`) | Terminal Toolchain (Zero-Plugin Catppuccin Mocha Tmux + `git-delta` + `bat` + `eza`) |
| :---: | :---: |
| ![GNOME Desktop Showcase](docs/assets/desktop-hero.webp) | ![Tmux and Git Delta Showcase](docs/assets/tmux-delta-showcase.webp) |

---

## English

> Jump to [简体中文 ↓](#简体中文)

A zero-dependency (Python 3.8+ standard library only) Linux/Ubuntu workstation setup, theming, and multi-machine dotfiles sync framework:

- **Architecture**: Modular plugin discovery & numbered interactive menu (inspired by `fishros/install`) combined with symlink / deep-merge / reverse-snapshot dotfiles management.
- **Cross-Unix Core (`core/`)**: Zsh + Oh-My-Zsh + Powerlevel10k, zero-plugin Catppuccin Mocha Tmux, Vim 9 / `vimplus` (with 2MB buffer-local large-file guard), Git + `delta` (`zdiff3`), and modern CLI tools (`bat`, `delta`, `eza`, `fd`, `fzf`, `zoxide`, `fastfetch`).
- **Desktop & IDE (`desktop/`)**: VS Code & Cursor (JSONC key-level deep merge preserving machine-local paths), Typora, Terminator, Guake, gedit / GNOME Text Editor (auto-detects Ubuntu 22.04 `gtksourceview-4` vs Ubuntu 24.04 `libgedit-gtksourceview-300` & `gtksourceview-5`), and GNOME desktop (`Fluent-round-Dark`, `Colloid-Dark`, `Blur my Shell`, D-Bus aware curated `dconf`).
- **Safety & Hygiene**: Blocks `sudo ./run.py`, creates timestamped backups with a one-click `restore.sh` before any write, and includes a built-in secret / internal-IP / hardcoded-path scanner + Git `pre-commit` hook.
- **Bilingual CLI**: Auto-detects system locale (`DOTFILES_LANG` / `LC_ALL` / `LANG`), or switch explicitly with `--lang en` / `--lang zh`.

### Quick Start

```bash
git clone https://github.com/hippo0913/dotfiles.git ~/dotfiles
cd ~/dotfiles

./run.py                              # Interactive menu (use --lang en|zh to switch language)
./run.py --check                      # Read-only status audit (zero files modified)
./run.py --dry-run --profile cli      # Preview every action with zero disk writes
./run.py --profile cli                # Servers / headless CLI machines (Linux / macOS / BSD)
./run.py --profile desktop            # Full Linux desktop (Core + IDE + Apps + GNOME + Packages)
./run.py --only vim,tmux,git          # Sync specific modules (auto-resolves dependencies)
./run.py --only system                # Stage optional boot/GDM/Chrome/fnmode scripts into ~/bin
```

### Module Overview

| Category | Module ID | Summary |
| :--- | :--- | :--- |
| `core` | `shell` | Zsh + Oh-My-Zsh + Powerlevel10k + `~/.zshrc.local` isolation |
| `core` | `cli` | `bat` config + `delta` / `eza` / `fd` / `fzf` / `zoxide` / `fastfetch` |
| `core` | `tmux` | Zero-plugin Catppuccin Mocha capsule statusbar + TrueColor + clipboard |
| `core` | `vim` | `vimplus` custom configs (Catppuccin Mocha + 2MB buffer-local guard) & `.clang-format` |
| `core` | `git` | `git-delta` Catppuccin Mocha + `zdiff3` + `~/.gitconfig.local` isolation |
| `desktop` | `ide` | VS Code & Cursor JSONC deep merge + keybindings + extension manifest |
| `desktop` | `apps` | Typora + Terminator + gedit / GNOME Text Editor (`GtkSourceView` 4 / 300 / 5) |
| `desktop` | `gnome` | GTK3 CSS + Fontconfig + Fcitx5 + Qt5ct + curated D-Bus `dconf` |
| `packages` | `packages` | Curated `apt-core` / `apt-desktop` and `pipx` / `npm` global tools |
| `system` | `system` | Opt-in boot / GDM / Chrome (Classic Dark) / keyboard `fnmode` scripts in `~/bin` |

### Offline Bundle, Snapshot & Local Overrides

```bash
./pack_assets.py -o /tmp/dotfiles-assets.tar.gz                     # Pack fonts/themes/icons/CLI binaries
./run.py --profile desktop --assets-tar /tmp/dotfiles-assets.tar.gz # Install offline on a new host
./run.py --snapshot                                                 # Export IDE/GNOME lists + secret scan
./run.py --scan-secrets                                             # Static secret/IP/path hygiene check
python3 -m unittest discover -s tests -v                            # 100% isolated $HOME tests
```

- **GitHub Mirror**: `GH_PROXY=https://your-mirror ./run.py --profile cli`
- **Machine-Local Files (never committed)**: `~/.zshrc.local` (work/CUDA/ROS/Go/proxy/AI hooks), `~/.gitconfig.local` (`[user]`/credentials), `~/.tmux.conf.local`

---

## 简体中文

> 返回 [English ↑](#english)

零第三方依赖（仅需 Python 3.8+ 标准库）的 Linux/Ubuntu 开发工作站美化、环境迁移与多机同步框架：

- **设计风格**：`fishros/install` 插件化架构与编号交互菜单 + `dotfiles` 软链 / 键级合并 / 反向快照管理。
- **跨平台核心层（`core/`）**：Linux / macOS / BSD 通用，覆盖 Zsh + Oh-My-Zsh + Powerlevel10k、零插件 Catppuccin Mocha Tmux、Vim 9 / `vimplus`（含 2MB Buffer 级大文件防卡死）、Git + `delta`（`zdiff3`）与现代 CLI 工具链（`bat` / `delta` / `eza` / `fd` / `fzf` / `zoxide` / `fastfetch`）。
- **桌面与 IDE 层（`desktop/`）**：VS Code / Cursor（JSONC 键级合并，保留本机路径）、Typora、Terminator、Guake、gedit / GNOME Text Editor（自动探测 Ubuntu 22.04 `gtksourceview-4` 与 24.04 `libgedit-gtksourceview-300` / `gtksourceview-5`）、GNOME 桌面美化（`Fluent-round-Dark`、`Colloid-Dark`、`Blur my Shell`、D-Bus 感知与脱敏精选 `dconf`）。
- **安全兜底**：禁止 `sudo ./run.py`、所有写入前自动时间戳备份并生成一键 `restore.sh`、内置敏感词 / 内网 IP / 硬编码路径静态扫描与 Git `pre-commit` 钩子。
- **中英文双语 CLI**：自动识别系统语言环境（`DOTFILES_LANG` / `LC_ALL` / `LANG`），也支持通过 `--lang zh` / `--lang en` 手动切换。

### 快速使用

```bash
git clone https://github.com/hippo0913/dotfiles.git ~/dotfiles
cd ~/dotfiles

./run.py                              # 交互式菜单（可用 --lang zh|en 手动切换语言）
./run.py --check                      # 只读状态体检（不修改任何文件）
./run.py --dry-run --profile cli      # 预览模式（零磁盘写入）
./run.py --profile cli                # 服务器 / 纯 CLI 机器（跨 Linux / macOS / BSD）
./run.py --profile desktop            # 完整桌面开发机（核心 + IDE + 桌面应用 + GNOME + 软件清单）
./run.py --only vim,tmux,git          # 单项同步（自动解析模块依赖）
./run.py --only system                # 部署可选引导 / GDM / Chrome / 键盘脚本到 ~/bin（不静默改系统）
```

### 模块一览

| 层级 | 模块 ID | 说明 |
| :--- | :--- | :--- |
| `core` | `shell` | Zsh + Oh-My-Zsh + Powerlevel10k + `~/.zshrc.local` 分离 |
| `core` | `cli` | `bat` 配置 + `delta` / `eza` / `fd` / `fzf` / `zoxide` / `fastfetch` |
| `core` | `tmux` | 零插件 Catppuccin Mocha 胶囊状态栏 + TrueColor + 跨平台剪贴板 |
| `core` | `vim` | `vimplus` 自定义配置（Catppuccin + 2MB Buffer 级大文件防卡死）与 `.clang-format` |
| `core` | `git` | `git-delta` Catppuccin Mocha + `zdiff3` + `~/.gitconfig.local` 隔离 |
| `desktop` | `ide` | VS Code / Cursor JSONC 键级合并 + 快捷键 + 扩展清单同步/快照 |
| `desktop` | `apps` | Typora + Terminator + gedit / GNOME Text Editor（自动探测 `GtkSourceView` 4 / 300 / 5） |
| `desktop` | `gnome` | GTK3 CSS + Fontconfig + Fcitx5 + Qt5ct + 脱敏精选 D-Bus `dconf` |
| `packages` | `packages` | 按需安装精简 `apt-core` / `apt-desktop` 与 `pipx` / `npm` 全局工具 |
| `system` | `system` | 可选部署引导 / GDM / Chrome（Classic Dark）/ 键盘 `fnmode` 脚本到 `~/bin` |

### 离线包、反向快照与本地覆盖

```bash
./pack_assets.py -o /tmp/dotfiles-assets.tar.gz                     # 打包字体 / 主题 / 图标 / CLI 二进制
./run.py --profile desktop --assets-tar /tmp/dotfiles-assets.tar.gz # 离线还原到新机
./run.py --snapshot                                                 # 导出扩展清单 & 脱敏 dconf 并扫描
./run.py --scan-secrets                                             # 单独运行敏感信息与硬编码路径扫描
python3 -m unittest discover -s tests -v                            # 100% 隔离 $HOME 自动化测试
```

- **镜像加速**：`GH_PROXY=https://your-mirror ./run.py --profile cli`
- **机器本地覆盖（永不入库）**：`~/.zshrc.local`（公司/CUDA/ROS/Go/代理/私有 AI 钩子）、`~/.gitconfig.local`（本机 `[user]` 与凭据）、`~/.tmux.conf.local`
