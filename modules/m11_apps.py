"""Desktop apps module: Typora, Terminator, gedit & GNOME Text Editor (auto 22.04/24.04 detect)."""

import os
import shutil
import subprocess
from pathlib import Path
from typing import List, Tuple

from core.base import Context, ModuleBase, dict_contains_subset, load_jsonc


class AppsModule(ModuleBase):
    """Manage Typora, Terminator, and gedit / GNOME Text Editor themes."""

    id = "apps"
    name = "桌面应用配置"
    name_en = "Desktop Apps"
    category = "desktop"
    order = 110
    description = "Typora + Terminator + gedit/TextEditor（自动探测 GtkSourceView 4 / 300 / 5）"
    description_en = "Typora + Terminator + gedit/TextEditor (auto GtkSourceView 4 / 300 / 5)"

    def _detect_gtksourceview_targets(self, ctx: Context) -> List[Tuple[Path, Path]]:
        """Feature-detect which GtkSourceView style dirs this system needs (Ubuntu 22/24/future)."""
        apps_dir = ctx.configs / "desktop" / "apps"
        v4_src = apps_dir / "gedit-catppuccin-mocha-v4.xml"
        v5_src = apps_dir / "gedit-catppuccin-mocha-v5.xml"
        targets: List[Tuple[Path, Path]] = []

        override = os.environ.get("DOTFILES_GTKSOURCEVIEW", "").strip()
        if override:
            modes = {x.strip() for x in override.split(",") if x.strip()}
        else:
            modes = set()
            gedit_bin = shutil.which("gedit")
            if gedit_bin and shutil.which("ldd"):
                try:
                    out = subprocess.run(["ldd", gedit_bin], capture_output=True, text=True, timeout=3).stdout
                    if "libgedit-gtksourceview-300" in out:
                        modes.add("300")
                    if "libgtksourceview-4" in out:
                        modes.add("4")
                except Exception:
                    pass
            if shutil.which("gnome-text-editor") or (ctx.env.gnome_major and ctx.env.gnome_major >= 45):
                modes.add("5")
            if not modes:
                # Safe fallback: populate based on GNOME major version or both v4 variants
                if ctx.env.gnome_major and ctx.env.gnome_major >= 45:
                    modes.update({"300", "5"})
                else:
                    modes.add("4")

        if "4" in modes:
            targets.append((v4_src, ctx.env.xdg_data / "gtksourceview-4" / "styles" / "catppuccin-mocha.xml"))
        if "300" in modes:
            targets.append((v4_src, ctx.env.xdg_data / "libgedit-gtksourceview-300" / "styles" / "catppuccin-mocha.xml"))
        if "5" in modes:
            targets.append((v5_src, ctx.env.xdg_data / "gtksourceview-5" / "styles" / "catppuccin-mocha.xml"))
        return targets

    def _terminator_vars(self, ctx: Context) -> dict:
        env_bg = os.environ.get("TERMINATOR_BG_IMAGE", "").strip()
        candidates = []
        if env_bg:
            candidates.append(Path(env_bg).expanduser())
        candidates.extend([
            ctx.env.home / "Pictures" / "terminal-bg.png",
            ctx.env.home / "Pictures" / "wallhaven-d5pjjj.png",
        ])
        for p in candidates:
            if p.is_file():
                return {"TERMINATOR_BG_TYPE": "image", "TERMINATOR_BG_IMAGE": str(p)}
        return {"TERMINATOR_BG_TYPE": "solid", "TERMINATOR_BG_IMAGE": ""}

    def check(self, ctx: Context) -> Tuple[bool, str]:
        """Audit Typora, Terminator, and GtkSourceView theme files.

        Args:
            ctx: Shared execution context.

        Returns:
            Tuple of ``(is_synced, status_detail)``.
        """
        apps_dir = ctx.configs / "desktop" / "apps"
        issues: List[str] = []

        typora_conf = ctx.env.typora_dir() / "conf" / "conf.user.json"
        if not typora_conf.is_file():
            issues.append("Typora conf")
        else:
            try:
                if not dict_contains_subset(load_jsonc(typora_conf), load_jsonc(apps_dir / "typora-base.json")):
                    issues.append(ctx.t("Typora conf pending merge", "Typora conf 待合并"))
            except Exception:
                issues.append(ctx.t("Typora conf parse error", "Typora conf 解析异常"))

        if not (ctx.env.typora_dir() / "themes" / "catppuccin-mocha.css").is_file():
            issues.append(ctx.t("Typora theme", "Typora 主题"))

        if ctx.env.is_linux:
            if not (ctx.env.xdg_config / "terminator" / "config").is_file():
                issues.append("Terminator")
            for _, dst in self._detect_gtksourceview_targets(ctx):
                if not dst.is_file():
                    issues.append(f"GtkSourceView({dst.parent.parent.name})")

        if not issues:
            return True, ctx.t(
                "Typora / Terminator / gedit themes ready",
                "Typora / Terminator / gedit 主题配置已就绪",
            )
        items = ", ".join(issues)
        return False, ctx.t(f"Pending: {items}", f"待同步: {items}")

    def apply(self, ctx: Context) -> None:
        """Merge Typora settings, render Terminator config, and install editor themes.

        Args:
            ctx: Shared execution context.
        """
        apps_dir = ctx.configs / "desktop" / "apps"

        # 1. Typora (JSONC merge + Catppuccin themes)
        typora_dir = ctx.env.typora_dir()
        ctx.ensure_jsonc_merge(apps_dir / "typora-base.json", typora_dir / "conf" / "conf.user.json")
        themes_src = apps_dir / "typora-themes"
        if themes_src.is_dir():
            for src_file in sorted(themes_src.rglob("*")):
                if src_file.is_file():
                    rel = src_file.relative_to(themes_src)
                    ctx.ensure_copy(src_file, typora_dir / "themes" / rel)

        if not ctx.env.is_linux:
            return

        # 2. Terminator (template with safe wallpaper fallback)
        ctx.ensure_template(
            apps_dir / "terminator.config.tmpl",
            ctx.env.xdg_config / "terminator" / "config",
            self._terminator_vars(ctx),
        )

        # 3. gedit & gnome-text-editor (auto-detected GtkSourceView targets)
        for src_xml, dst_xml in self._detect_gtksourceview_targets(ctx):
            ctx.ensure_copy(src_xml, dst_xml)
