"""Vim module: full vimrc (coc.nvim + Catppuccin Mocha + 2MB guard), vim-plug, coc extensions, and clang-format."""

import json
import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from core.base import Colors, Context, ModuleBase, colorize

_PLUG_LINE_RE = re.compile(r"^\s*Plug\s+['\"]([^'\"]+)['\"](.*)$")
_PLUG_AS_RE = re.compile(r"['\"]as['\"]\s*:\s*['\"]([^'\"]+)['\"]")


class VimModule(ModuleBase):
    """Manage full Vim configuration, ``vim-plug`` plugins, and ``coc.nvim`` extensions."""

    id = "vim"
    name = "Vim & ClangFormat"
    name_en = "Vim & ClangFormat"
    category = "core"
    order = 40
    description = "完整 Vim 配置（coc.nvim + 多语言扩展 + Catppuccin Mocha + 大文件保护）与 .clang-format"
    description_en = "Full Vim config (coc.nvim + LSP extensions + Catppuccin Mocha + large-file guard) & .clang-format"

    PREF_PLUGINS = "vim.install_plugins"
    PREF_COC_EXT = "vim.coc_extensions"  # "match" | "all" | "skip"

    # (group_id, label_en, label_zh, coc_extensions)
    COC_GROUPS: Tuple[Tuple[str, str, str, Tuple[str, ...]], ...] = (
        ("cpp", "C/C++", "C/C++", ("coc-clangd",)),
        ("rust", "Rust", "Rust", ("coc-rust-analyzer",)),
        ("go", "Go", "Go", ("coc-go",)),
        ("python", "Python", "Python", ("coc-pyright",)),
        (
            "frontend",
            "Frontend",
            "前端",
            ("coc-tsserver", "coc-json", "coc-html", "coc-css", "coc-eslint", "coc-prettier"),
        ),
    )

    ALL_COC_EXTENSIONS: Tuple[str, ...] = tuple(
        ext for _, _, _, exts in COC_GROUPS for ext in exts
    )

    # (source relative to configs/core/vim/, target relative to $HOME)
    SYMLINKS: Tuple[Tuple[str, str], ...] = (
        (".vimrc", ".vimrc"),
        (".vimrc.custom.plugins", ".vimrc.custom.plugins"),
        (".vimrc.custom.config", ".vimrc.custom.config"),
        (".clang-format", ".clang-format"),
        ("coc-settings.json", ".vim/coc-settings.json"),
        ("autoload/plug.vim", ".vim/autoload/plug.vim"),
        ("colors/onedark.vim", ".vim/colors/onedark.vim"),
    )

    def __init__(self) -> None:
        self._want_plug_install: Optional[bool] = None
        self._coc_mode: Optional[str] = None  # "match" | "all" | "skip" | None

    @classmethod
    def _expected_plugin_names(cls, src_dir: Path) -> List[str]:
        """Parse declared vim-plug directory names from .vimrc and .vimrc.custom.plugins."""
        names: List[str] = []
        seen = set()
        for fname in (".vimrc", ".vimrc.custom.plugins"):
            path = src_dir / fname
            if not path.is_file():
                continue
            for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
                m = _PLUG_LINE_RE.match(line)
                if not m:
                    continue
                spec, rest = m.group(1).strip().rstrip("/"), m.group(2)
                as_match = _PLUG_AS_RE.search(rest)
                if as_match:
                    name = as_match.group(1).strip()
                else:
                    name = spec.rsplit("/", 1)[-1]
                    if name.endswith(".git"):
                        name = name[:-4]
                if name and name not in seen:
                    seen.add(name)
                    names.append(name)
        return names

    def _missing_plugins(self, ctx: Context) -> List[str]:
        src_dir = ctx.configs / "core" / "vim"
        plugged_dir = ctx.env.home / ".vim" / "plugged"
        return [name for name in self._expected_plugin_names(src_dir) if not (plugged_dir / name).is_dir()]

    # --- coc.nvim extension helpers ---------------------------------------

    @staticmethod
    def _find_bin(name: str, extra_paths: Tuple[Path, ...]) -> Optional[str]:
        for p in extra_paths:
            if p.is_file() and os.access(p, os.X_OK):
                return str(p)
        return shutil.which(name)

    def _coc_ext_dir(self, ctx: Context) -> Path:
        return ctx.env.xdg_config / "coc" / "extensions"

    def _installed_coc_extensions(self, ctx: Context) -> set:
        ext_dir = self._coc_ext_dir(ctx)
        pkg_json = ext_dir / "package.json"
        if not pkg_json.is_file():
            return set()
        try:
            data = json.loads(pkg_json.read_text(encoding="utf-8"))
        except Exception:
            return set()
        deps = data.get("dependencies", {})
        if not isinstance(deps, dict):
            return set()
        return {name for name in deps if (ext_dir / "node_modules" / name).is_dir()}

    def _matched_coc_groups(self, ctx: Context) -> List[Tuple[str, str, str, Tuple[str, ...]]]:
        """Detect which language groups match this host (installed binaries or opted-in prefs)."""
        home = ctx.env.home
        has_cpp = bool(
            shutil.which("clangd")
            or (ctx.env.is_ubuntu_or_debian and ctx.get_pref("packages.apt_manifest") is True)
        )
        has_rust = bool(
            self._find_bin("cargo", (home / ".cargo" / "bin" / "cargo",))
            or ctx.get_pref("toolchains.rust") is True
        )
        has_go = bool(
            self._find_bin("go", (home / ".local" / "go" / "bin" / "go", Path("/usr/local/go/bin/go")))
            or ctx.get_pref("toolchains.go") is True
        )
        has_python = bool(
            shutil.which("python3")
            or self._find_bin("uv", (ctx.env.local_bin / "uv",))
            or ctx.get_pref("toolchains.uv") is True
        )
        has_frontend = bool(
            self._find_bin("node", (home / ".local" / "node" / "bin" / "node",))
            or ctx.get_pref("toolchains.frontend") is True
        )
        flags = {
            "cpp": has_cpp,
            "rust": has_rust,
            "go": has_go,
            "python": has_python,
            "frontend": has_frontend,
        }
        return [g for g in self.COC_GROUPS if flags.get(g[0], False)]

    def _target_coc_groups(self, ctx: Context, mode: Optional[str]) -> List[Tuple[str, str, str, Tuple[str, ...]]]:
        if mode == "all":
            return list(self.COC_GROUPS)
        if mode == "match":
            return self._matched_coc_groups(ctx)
        return []

    def _missing_coc_extensions(self, ctx: Context, mode: Optional[str]) -> List[str]:
        installed = self._installed_coc_extensions(ctx)
        wanted: List[str] = []
        for _, _, _, exts in self._target_coc_groups(ctx, mode):
            for ext in exts:
                if ext not in installed and ext not in wanted:
                    wanted.append(ext)
        return wanted

    def _can_install_coc(self, ctx: Context) -> bool:
        coc_ready = (ctx.env.home / ".vim" / "plugged" / "coc.nvim").is_dir() or bool(self._want_plug_install)
        if not coc_ready:
            return False
        has_npm = bool(
            self._find_bin("npm", (ctx.env.home / ".local" / "node" / "bin" / "npm",))
            or ctx.get_pref("toolchains.frontend") is True
        )
        return has_npm

    def _prompt_coc_mode(self, ctx: Context) -> Optional[str]:
        """Prompt for per-host ``coc.nvim`` extension installation strategy.

        Displays both the host-matched extension scope (``m``) and the full
        10-extension scope (``a``), persisting ``"match"``, ``"all"``, or
        ``"skip"`` into ``prefs.json``.

        Args:
            ctx: Shared execution context.

        Returns:
            Selected mode (``"match"``, ``"all"``, ``"skip"``), or ``None``
            when skipped once or unavailable.
        """
        saved = ctx.get_pref(self.PREF_COC_EXT)
        if saved in ("match", "all", "skip"):
            return saved
        if saved is False:
            return "skip"
        if ctx.assume_yes:
            return "match"
        if ctx.dry_run or not ctx.is_interactive():
            return None

        matched_exts = self._missing_coc_extensions(ctx, "match")
        all_missing = self._missing_coc_extensions(ctx, "all")
        if not all_missing:
            return None

        ctx.had_interactive_prompts = True
        hint = ""
        if ctx.reconfigure:
            prev = ctx.saved_pref_raw(self.PREF_COC_EXT)
            if prev in ("match", "all", "skip"):
                hint = ctx.t(f" (current: {prev})", f"（当前已记住: {prev}）")

        matched_str = ", ".join(matched_exts) if matched_exts else ctx.t("(none pending)", "（当前无新增匹配项）")
        all_str = ", ".join(self.ALL_COC_EXTENSIONS)
        header = ctx.t(
            f"[vim] Install Vim coc.nvim language extensions?{hint}\n"
            f"         - [m] Match host languages ({len(matched_exts)} pending: {matched_str})\n"
            f"         - [a] Install all {len(self.ALL_COC_EXTENSIONS)} ({all_str})",
            f"[vim] 是否安装 Vim coc.nvim 多语言扩展？{hint}\n"
            f"         - [m] 按本机语言自动匹配（本次 {len(matched_exts)} 个: {matched_str}）\n"
            f"         - [a] 全量安装全部 {len(self.ALL_COC_EXTENSIONS)} 个（{all_str}）",
        )
        choices = ctx.t(
            "         [m=match & remember / a=all & remember / n=skip once / s=always skip on this host] (default n): ",
            "         [m=按匹配并记住 / a=全装并记住 / n=仅本次跳过 / s=本机永久跳过] (默认 n): ",
        )
        print(f"  {colorize('[ASK]', Colors.YELLOW)}  {header}", flush=True)
        while True:
            try:
                ans = input(choices).strip().lower()
            except EOFError:
                print()
                return None
            if not ans or ans in ("n", "no"):
                return None
            if ans in ("m", "match"):
                ctx.set_pref(self.PREF_COC_EXT, "match")
                return "match"
            if ans in ("a", "all"):
                ctx.set_pref(self.PREF_COC_EXT, "all")
                return "all"
            if ans in ("s", "skip", "never"):
                ctx.set_pref(self.PREF_COC_EXT, "skip")
                return "skip"
            ctx.log.warn(
                ctx.t(
                    f"Invalid input '{ans}'; please enter m, a, n, or s.",
                    f"无效输入 '{ans}'，请输入 m / a / n / s。",
                )
            )

    # --- Legacy symlink migration -----------------------------------------

    @staticmethod
    def _ensure_real_parent_dir(ctx: Context, target: Path) -> None:
        """Replace legacy directory symlinks (e.g. ~/.vim/autoload -> ~/.vimplus/autoload) safely."""
        parent = target.parent
        if not parent.is_symlink():
            return
        if ctx.dry_run:
            ctx.log.dry(f"replace symlink dir {parent} with real directory")
            return
        ctx.backup.backup(parent)
        parent.unlink()
        parent.mkdir(parents=True, exist_ok=True)
        ctx.log.ok(
            ctx.t(
                f"migrated legacy symlink dir to real dir: {parent}",
                f"已将旧目录软链迁移为实体目录: {parent}",
            )
        )

    # --- Module lifecycle -------------------------------------------------

    def check(self, ctx: Context) -> Tuple[bool, str]:
        """Verify all managed Vim symlinks and ensure no legacy symlink parent dirs.

        Args:
            ctx: Shared execution context.

        Returns:
            Tuple of ``(is_synced, status_detail)``.
        """
        src_dir = ctx.configs / "core" / "vim"
        missing: List[str] = []
        for src_rel, dst_rel in self.SYMLINKS:
            dst = ctx.env.home / dst_rel
            src = src_dir / src_rel
            if dst.parent.is_symlink() or not ctx.is_linked_to(dst, src):
                missing.append(dst_rel)
        if not missing:
            return True, ctx.t(
                "Vim configs, vim-plug, coc-settings & .clang-format symlinked",
                "Vim 配置、vim-plug、coc-settings 与 .clang-format 已软链",
            )
        items = ", ".join(missing)
        return False, ctx.t(f"Pending symlinks: {items}", f"待软链: {items}")

    def prepare(self, ctx: Context) -> None:
        """Collect per-machine plugin & coc extension preferences in the pre-apply plan stage."""
        self._want_plug_install = False
        self._coc_mode = None
        if os.environ.get("DOTFILES_SKIP_NETWORK") == "1":
            return

        missing = self._missing_plugins(ctx)
        if missing and shutil.which("vim") and shutil.which("git"):
            self._want_plug_install = ctx.prompt_feature_pref(
                self.PREF_PLUGINS,
                ctx.t(
                    f"Vim has {len(missing)} uninstalled plugin(s) (coc.nvim, etc., requires network). Install via :PlugInstall?",
                    f"检测到 {len(missing)} 个 Vim 插件尚未安装（含 coc.nvim 等，需联网）。是否通过 :PlugInstall 安装？",
                ),
                default=False,
                module_tag="vim",
            )

        if self._can_install_coc(ctx):
            saved = ctx.get_pref(self.PREF_COC_EXT)
            if saved in ("match", "all"):
                self._coc_mode = saved
            elif saved in ("skip", False):
                self._coc_mode = "skip"
            elif self._missing_coc_extensions(ctx, "all"):
                self._coc_mode = self._prompt_coc_mode(ctx)

    def plan_summary(self, ctx: Context) -> Optional[str]:
        parts: List[str] = []
        if self._want_plug_install:
            missing = self._missing_plugins(ctx)
            if missing:
                parts.append(
                    ctx.t(
                        f"install {len(missing)} Vim plugin(s) via :PlugInstall (network)",
                        f"联网安装 {len(missing)} 个 Vim 插件 (:PlugInstall)",
                    )
                )
        if self._coc_mode in ("match", "all"):
            missing_coc = self._missing_coc_extensions(ctx, self._coc_mode)
            if missing_coc:
                parts.append(
                    ctx.t(
                        f"install {len(missing_coc)} coc.nvim extension(s) ({self._coc_mode}: {', '.join(missing_coc)})",
                        f"安装 {len(missing_coc)} 个 coc.nvim 扩展（{self._coc_mode}: {', '.join(missing_coc)}）",
                    )
                )
        return "; ".join(parts) if parts else None

    def _install_plugins(self, ctx: Context) -> None:
        missing = self._missing_plugins(ctx)
        if not missing:
            ctx.log.skip(ctx.t("All Vim plugins already installed", "Vim 插件已全部安装"))
            return

        if os.environ.get("DOTFILES_SKIP_NETWORK") == "1":
            ctx.log.skip(
                ctx.t(
                    "DOTFILES_SKIP_NETWORK=1, skipping Vim :PlugInstall",
                    "DOTFILES_SKIP_NETWORK=1，跳过 Vim :PlugInstall",
                )
            )
            return

        vim_bin = shutil.which("vim")
        if not vim_bin:
            ctx.warn(ctx.t("vim not found; skipping :PlugInstall", "未找到 vim，跳过 :PlugInstall"))
            return
        if not shutil.which("git"):
            ctx.warn(ctx.t("git not found; skipping :PlugInstall", "未找到 git，跳过 :PlugInstall"))
            return

        if self._want_plug_install is None:
            self.prepare(ctx)

        if ctx.dry_run:
            ctx.log.dry(f"{vim_bin} +PlugInstall --sync +qall ({len(missing)} missing plugin(s), opt-in)")
            return

        if not self._want_plug_install:
            if ctx.get_pref(self.PREF_PLUGINS) is False:
                ctx.log.skip(
                    ctx.t(
                        "Vim :PlugInstall skipped by host preference (use --reconfigure to enable)",
                        "已按本机偏好跳过 Vim :PlugInstall（可用 --reconfigure 重新开启）",
                    )
                )
            else:
                ctx.log.skip(
                    ctx.t(
                        f"Skipped Vim :PlugInstall ({len(missing)} plugin(s)); run 'vim +PlugInstall +qall' anytime later",
                        f"已跳过 Vim :PlugInstall（剩余 {len(missing)} 个插件）；以后可随时手动运行 'vim +PlugInstall +qall'",
                    )
                )
            return

        plugged_dir = ctx.env.home / ".vim" / "plugged"
        ctx.log.info(
            ctx.t(
                f"Installing {len(missing)} Vim plugin(s) via :PlugInstall ...",
                f"正在通过 :PlugInstall 安装 {len(missing)} 个 Vim 插件...",
            )
        )
        interactive_tty = sys.stdin.isatty() and sys.stdout.isatty()
        if interactive_tty:
            cmd = [
                vim_bin,
                "-X",
                "-N",
                "-u",
                str(ctx.env.home / ".vimrc"),
                "+PlugInstall --sync",
                "+qall",
            ]
        else:
            cmd = [
                vim_bin,
                "-X",
                "-T",
                "dumb",
                "--not-a-term",
                "-N",
                "-u",
                str(ctx.env.home / ".vimrc"),
                "+PlugInstall --sync",
                "+qall",
            ]
        try:
            if interactive_tty:
                res = ctx.run_cmd(cmd, check=False)
            else:
                res = ctx.run_cmd(cmd, check=False, input_text="", capture=True)
            rc = res.returncode if res is not None else 0
        except Exception as exc:
            ctx.warn(
                ctx.t(
                    f"Vim :PlugInstall failed ({exc}); run 'vim +PlugInstall +qall' manually",
                    f"Vim :PlugInstall 失败 ({exc})，可手动执行 'vim +PlugInstall +qall'",
                )
            )
            return

        still_missing = self._missing_plugins(ctx)
        if not still_missing and rc == 0:
            ctx.log.ok(
                ctx.t(
                    f"Installed {len(missing)} Vim plugin(s) into {plugged_dir}",
                    f"已安装 {len(missing)} 个 Vim 插件到 {plugged_dir}",
                )
            )
        elif not still_missing:
            ctx.log.ok(
                ctx.t(
                    f"Vim plugins present in {plugged_dir} (vim exited {rc})",
                    f"Vim 插件已就绪于 {plugged_dir}（vim 退出码 {rc}）",
                )
            )
        else:
            preview = ", ".join(still_missing[:5]) + ("..." if len(still_missing) > 5 else "")
            ctx.warn(
                ctx.t(
                    f"Some Vim plugins still missing ({len(still_missing)}: {preview}); run 'vim +PlugInstall +qall' manually",
                    f"仍有 {len(still_missing)} 个 Vim 插件未安装 ({preview})，可手动执行 'vim +PlugInstall +qall'",
                )
            )

    def _install_coc_extensions(self, ctx: Context) -> None:
        """Install selected ``coc.nvim`` extensions per language group via ``npm``.

        Args:
            ctx: Shared execution context.
        """
        if os.environ.get("DOTFILES_SKIP_NETWORK") == "1":
            return
        if not (ctx.env.home / ".vim" / "plugged" / "coc.nvim").is_dir():
            return

        if self._coc_mode is None and ctx.get_pref(self.PREF_COC_EXT) in ("match", "all", "skip", False):
            saved = ctx.get_pref(self.PREF_COC_EXT)
            self._coc_mode = "skip" if saved is False else saved

        if self._coc_mode == "skip":
            ctx.log.skip(
                ctx.t(
                    "coc.nvim extensions skipped by host preference (use --reconfigure to enable)",
                    "已按本机偏好跳过 coc.nvim 扩展（可用 --reconfigure 重新开启）",
                )
            )
            return
        if self._coc_mode not in ("match", "all"):
            missing_any = self._missing_coc_extensions(ctx, "all")
            if missing_any:
                ctx.log.skip(
                    ctx.t(
                        "Skipped coc.nvim language extensions (opt-in; run './run.py --only vim' anytime)",
                        "已跳过 coc.nvim 语言扩展（可随时运行 './run.py --only vim' 选装）",
                    )
                )
            return

        installed = self._installed_coc_extensions(ctx)
        pending_groups: List[Tuple[str, str, Sequence[str]]] = []
        for _, label_en, label_zh, exts in self._target_coc_groups(ctx, self._coc_mode):
            need = [e for e in exts if e not in installed]
            if need:
                pending_groups.append((label_en, label_zh, need))

        if not pending_groups:
            ctx.log.skip(
                ctx.t(
                    f"All selected coc.nvim extensions ({self._coc_mode}) already installed",
                    f"已选 coc.nvim 扩展（{self._coc_mode}）已全部就绪",
                )
            )
            return

        node_bin_dir = ctx.env.home / ".local" / "node" / "bin"
        npm_bin = self._find_bin("npm", (node_bin_dir / "npm",))
        if not npm_bin:
            ctx.warn(ctx.t("npm not found; cannot install coc.nvim extensions", "未找到 npm，无法安装 coc.nvim 扩展"))
            return

        ext_dir = self._coc_ext_dir(ctx)
        if ctx.dry_run:
            flat = [e for _, _, exts in pending_groups for e in exts]
            ctx.log.dry(f"npm install coc.nvim extensions into {ext_dir}: {', '.join(flat)}")
            return

        ext_dir.mkdir(parents=True, exist_ok=True)
        pkg_json = ext_dir / "package.json"
        if not pkg_json.is_file():
            pkg_json.write_text('{"dependencies":{}}\n', encoding="utf-8")

        env_extra = None
        if node_bin_dir.is_dir():
            env_extra = {"PATH": f"{node_bin_dir}:{os.environ.get('PATH', '')}"}

        total = len(pending_groups)
        for idx, (label_en, label_zh, exts) in enumerate(pending_groups, 1):
            ext_list = ", ".join(exts)
            ctx.log.info(
                ctx.t(
                    f"[{idx}/{total}] Installing {label_en} coc.nvim extension(s): {ext_list} ...",
                    f"[{idx}/{total}] 正在安装 {label_zh} coc.nvim 扩展: {ext_list} ...",
                )
            )
            t0 = time.monotonic()
            try:
                ctx.run_cmd(
                    [
                        npm_bin,
                        "install",
                        "--ignore-scripts",
                        "--no-package-lock",
                        "--no-audit",
                        "--no-fund",
                        "--omit=dev",
                        "--save",
                    ]
                    + list(exts),
                    env_extra=env_extra,
                    cwd=ext_dir,
                )
                elapsed = time.monotonic() - t0
                ctx.log.ok(
                    ctx.t(
                        f"[{idx}/{total}] Installed {label_en} extension(s) ({elapsed:.1f}s)",
                        f"[{idx}/{total}] {label_zh} 扩展安装完成 ({elapsed:.1f}s)",
                    )
                )
            except Exception as exc:
                ctx.warn(
                    ctx.t(
                        f"[{idx}/{total}] Failed to install {label_en} extension(s) ({ext_list}): {exc}",
                        f"[{idx}/{total}] {label_zh} 扩展安装失败 ({ext_list}): {exc}",
                    )
                )

    def apply(self, ctx: Context) -> None:
        """Migrate legacy ``~/.vimplus`` dir symlinks, link configs, and install plugins.

        Args:
            ctx: Shared execution context.
        """
        src_dir = ctx.configs / "core" / "vim"
        for src_rel, dst_rel in self.SYMLINKS:
            dst = ctx.env.home / dst_rel
            self._ensure_real_parent_dir(ctx, dst)
            ctx.ensure_symlink(src_dir / src_rel, dst)
        self._install_plugins(ctx)
        self._install_coc_extensions(ctx)
