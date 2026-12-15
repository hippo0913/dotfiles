"""Vim module: full vimrc (coc.nvim + Catppuccin Mocha + 2MB guard), vim-plug, coc-settings, and clang-format."""

import os
import re
import shutil
import sys
from pathlib import Path
from typing import List, Optional, Tuple

from core.base import Context, ModuleBase

_PLUG_LINE_RE = re.compile(r"^\s*Plug\s+['\"]([^'\"]+)['\"](.*)$")
_PLUG_AS_RE = re.compile(r"['\"]as['\"]\s*:\s*['\"]([^'\"]+)['\"]")


class VimModule(ModuleBase):
    id = "vim"
    name = "Vim & ClangFormat"
    name_en = "Vim & ClangFormat"
    category = "core"
    order = 40
    description = "完整 Vim 配置（coc.nvim + vim-plug + Catppuccin Mocha + 大文件保护）与 .clang-format"
    description_en = "Full Vim config (coc.nvim + vim-plug + Catppuccin Mocha + large-file guard) & .clang-format"

    PREF_PLUGINS = "vim.install_plugins"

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

    def check(self, ctx: Context) -> Tuple[bool, str]:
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
        """Collect per-machine plugin preference in the pre-apply plan stage (never mid-apply)."""
        missing = self._missing_plugins(ctx)
        if not missing or os.environ.get("DOTFILES_SKIP_NETWORK") == "1":
            self._want_plug_install = False
            return
        if not shutil.which("vim") or not shutil.which("git"):
            self._want_plug_install = False
            return
        self._want_plug_install = ctx.prompt_feature_pref(
            self.PREF_PLUGINS,
            ctx.t(
                f"Vim has {len(missing)} uninstalled plugin(s) (coc.nvim, etc., requires network). Install via :PlugInstall?",
                f"检测到 {len(missing)} 个 Vim 插件尚未安装（含 coc.nvim 等，需联网）。是否通过 :PlugInstall 安装？",
            ),
            default=False,
        )

    def plan_summary(self, ctx: Context) -> Optional[str]:
        if not self._want_plug_install:
            return None
        missing = self._missing_plugins(ctx)
        if not missing:
            return None
        return ctx.t(
            f"install {len(missing)} Vim plugin(s) via :PlugInstall (network)",
            f"联网安装 {len(missing)} 个 Vim 插件 (:PlugInstall)",
        )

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

    def apply(self, ctx: Context) -> None:
        src_dir = ctx.configs / "core" / "vim"
        for src_rel, dst_rel in self.SYMLINKS:
            dst = ctx.env.home / dst_rel
            self._ensure_real_parent_dir(ctx, dst)
            ctx.ensure_symlink(src_dir / src_rel, dst)
        self._install_plugins(ctx)
