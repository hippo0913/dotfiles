# Personal Dotfiles (`~/dotfiles`)

<p align="center">
  <strong>English</strong> | <a href="README.zh-CN.md">简体中文</a>
</p>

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
