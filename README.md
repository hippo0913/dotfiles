<div align="center">

# Personal Dotfiles (`~/dotfiles`)

**Zero-dependency Python 3 Linux/Ubuntu workstation setup, Catppuccin Mocha theming & multi-machine sync**

<p>
  <a href="https://github.com/hippo0913/dotfiles"><img alt="README in English" src="https://img.shields.io/badge/English-89b4fa?style=flat-square"></a>
  <a href="./README.zh-CN.md"><img alt="简体中文 README" src="https://img.shields.io/badge/%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-45475a?style=flat-square"></a>
</p>

<p>
  <img alt="Python >= 3.8" src="https://img.shields.io/badge/Python-%3E%3D3.8%20stdlib%20only-a6e3a1?style=flat-square&logo=python&logoColor=1e1e2e">
  <img alt="Ubuntu 22.04 / 24.04" src="https://img.shields.io/badge/Ubuntu-22.04%20%7C%2024.04-fab387?style=flat-square&logo=ubuntu&logoColor=1e1e2e">
  <img alt="Catppuccin Mocha" src="https://img.shields.io/badge/Theme-Catppuccin%20Mocha-cba6f7?style=flat-square">
  <a href="https://hippo0913.com/"><img alt="Blog" src="https://img.shields.io/badge/Blog-hippo0913.com-89dceb?style=flat-square"></a>
</p>

</div>

A zero-dependency (Python >= 3.8 standard library only) Linux/Ubuntu workstation setup, theming, and multi-machine dotfiles synchronization framework:

- **Architecture**: Modular plugin discovery & numbered interactive menu (inspired by `fishros/install`) combined with symlink / deep-merge / snapshot dotfiles management.
- **Cross-Unix Core (`core/`)**: Zsh + Oh-My-Zsh + Powerlevel10k, zero-plugin Catppuccin Mocha Tmux, Vim 9 / `vimplus` (with 2MB buffer-local large-file guard), Git + `delta` (`zdiff3`), and modern CLI toolchain (`bat`, `delta`, `eza`, `fd`, `fzf`, `zoxide`, `fastfetch`).
- **Desktop & IDE Layer (`desktop/`)**: VS Code & Cursor (JSONC key-level deep merge preserving machine-local paths), Typora, Terminator, Guake, gedit / GNOME Text Editor (auto-detects Ubuntu 22.04 `gtksourceview-4` vs Ubuntu 24.04 `libgedit-gtksourceview-300` & `gtksourceview-5`), and GNOME desktop (`Fluent-round-Dark`, `Colloid-Dark`, `Blur my Shell`, D-Bus aware curated `dconf`).
- **Safety & Hygiene**: Refuses `sudo ./run.py`, creates timestamped backups with a generated one-click `restore.sh` before any write, and ships a built-in secret / internal-IP / hardcoded-path scanner + Git `pre-commit` hook.
- **Bilingual CLI**: Automatically matches your system locale (`LANG` / `LC_ALL` / `DOTFILES_LANG`), or switch explicitly with `--lang en` / `--lang zh`.

---

## Showcase

| GNOME Frosted Dark Desktop (`Fluent-round-Dark` + `Colloid-Dark` + `fastfetch` / `eza`) | Terminal Efficiency Chain (Zero-Plugin Catppuccin Mocha Tmux + `git-delta` + `bat` + `eza`) |
| :---: | :---: |
| ![GNOME Desktop Showcase](docs/assets/desktop-hero.webp) | ![Tmux and Git Delta Showcase](docs/assets/tmux-delta-showcase.webp) |

---

## Quick Start

```bash
git clone https://github.com/hippo0913/dotfiles.git ~/dotfiles
cd ~/dotfiles

# 1. Interactive menu (auto-detects system language; pass --lang en|zh to override)
./run.py
./run.py --lang en

# 2. Read-only status audit (touches zero files)
./run.py --check

# 3. Dry-run preview (zero disk writes)
./run.py --dry-run --profile cli

# 4. Servers / headless CLI machines (Linux / macOS / BSD)
./run.py --profile cli

# 5. Full Linux desktop workstation (Core + IDE + Desktop Apps + GNOME + Curated Packages)
./run.py --profile desktop

# 6. Sync specific modules only (dependencies resolved automatically)
./run.py --only vim,tmux,git

# 7. Stage optional system helper scripts into ~/bin (opt-in; never mutates GRUB/GDM silently)
./run.py --only system
```

## Module Overview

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

## Offline Asset Bundle

On a configured machine, bundle local CLI binaries, fonts, themes, and icons into a single archive:

```bash
./pack_assets.py -o /tmp/dotfiles-assets.tar.gz
```

Transfer to a new or restricted-network machine and apply offline:

```bash
./run.py --profile desktop --assets-tar /tmp/dotfiles-assets.tar.gz
```

You can also pass a GitHub mirror prefix via environment variable: `GH_PROXY=https://your-mirror ./run.py --profile cli`.

## Reverse Snapshot & Secret Hygiene

After installing new VS Code/Cursor extensions or tweaking GNOME settings:

```bash
./run.py --snapshot       # Export latest manifests & sanitized dconf, then run secret scan
./run.py --scan-secrets   # Run static secret, private-IP & hardcoded-path scan only
```

## Machine-Local Overrides (Never Committed)

- `~/.zshrc.local`: Work/company environment variables, CUDA/ROS/Go paths, proxies, private aliases, or AI CLI hooks
- `~/.gitconfig.local`: Machine-specific `[user]`, credentials, or internal mirrors
- `~/.tmux.conf.local`: Per-host Tmux overrides

## Automated Tests (100% Isolated `$HOME`)

```bash
python3 -m unittest discover -s tests -v
```
