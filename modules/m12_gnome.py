"""GNOME desktop theme & customization module (Linux only, D-Bus aware, offline assets supported)."""

import os
import shutil
import tempfile
from pathlib import Path
from typing import List, Tuple

from core.base import Context, ModuleBase


RIME_ICE_REPO = "https://github.com/iDvel/rime-ice.git"
RIME_UPSTREAM_SKIP = {".git", "build", "sync", "installation.yaml", "user.yaml"}


# Curated dconf subtrees — NEVER dump '/' or gedit history/state!
DCONF_MAP = (
    ("interface.dconf", "/org/gnome/desktop/interface/"),
    ("wm-preferences.dconf", "/org/gnome/desktop/wm/preferences/"),
    ("blur-my-shell.dconf", "/org/gnome/shell/extensions/blur-my-shell/"),
    ("just-perfection.dconf", "/org/gnome/shell/extensions/just-perfection/"),
    ("gedit.dconf", "/org/gnome/gedit/"),
    ("guake.dconf", "/apps/guake/"),
)


class GnomeModule(ModuleBase):
    """Manage Linux GNOME desktop styling, Fcitx5 + Rime Ice, Qt5ct, and dconf."""

    id = "gnome"
    name = "GNOME 桌面美化"
    name_en = "GNOME Desktop"
    category = "desktop"
    order = 120
    description = "GTK3/Fontconfig/Fcitx5+雾凇拼音/Qt5ct/精选 dconf（D-Bus 感知）/离线字体主题"
    description_en = "GTK3/Fontconfig/Fcitx5+Rime Ice/Qt5ct/curated dconf (D-Bus aware)/offline assets"

    def is_applicable(self, ctx: Context) -> Tuple[bool, str]:
        if not ctx.env.is_linux:
            return False, ctx.t(
                f"Non-Linux OS ({ctx.env.os_name}); skipping GNOME module",
                f"非 Linux 环境 ({ctx.env.os_name})，自动跳过 GNOME 模块",
            )
        return True, ""

    def check(self, ctx: Context) -> Tuple[bool, str]:
        """Verify GTK3, Fontconfig, Fcitx5, Rime Ice patches, and Qt5ct files.

        Args:
            ctx: Shared execution context.

        Returns:
            Tuple of ``(is_synced, status_detail)``.
        """
        gdir = ctx.configs / "desktop" / "gnome"
        issues: List[str] = []
        if not ctx.is_linked_to(ctx.env.xdg_config / "gtk-3.0" / "gtk.css", gdir / "gtk-3.0.css"):
            issues.append("gtk-3.0/gtk.css")
        if not ctx.is_linked_to(ctx.env.xdg_config / "fontconfig" / "fonts.conf", gdir / "fonts.conf"):
            issues.append("fontconfig/fonts.conf")
        if not (ctx.env.xdg_config / "fcitx5" / "config").is_file():
            issues.append("fcitx5/config")
        if not (ctx.env.xdg_config / "fcitx5" / "profile").is_file():
            issues.append("fcitx5/profile")
        if not (ctx.env.xdg_config / "fcitx5" / "conf" / "classicui.conf").is_file():
            issues.append("fcitx5/classicui.conf")
        if not (ctx.env.xdg_config / "fcitx5" / "conf" / "rime.conf").is_file():
            issues.append("fcitx5/rime.conf")
        if not (ctx.env.xdg_data / "fcitx5" / "themes" / "macOS-dark" / "theme.conf").is_file():
            issues.append("fcitx5/themes/macOS-dark")
        if not (ctx.env.xdg_data / "fcitx5" / "rime" / "default.custom.yaml").is_file():
            issues.append("rime/default.custom.yaml")
        if not (ctx.env.xdg_data / "fcitx5" / "rime" / "rime_ice.custom.yaml").is_file():
            issues.append("rime/rime_ice.custom.yaml")
        if not (ctx.env.xdg_data / "fcitx5" / "rime" / "rime.lua").is_file():
            issues.append("rime/rime.lua")
        if not (ctx.env.xdg_config / "qt5ct" / "qt5ct.conf").is_file():
            issues.append("qt5ct/qt5ct.conf")
        if not issues:
            return True, ctx.t(
                "GTK / Fontconfig / Fcitx5 + Rime Ice / Qt5ct aligned",
                "GTK / Fontconfig / Fcitx5 + 雾凇拼音 / Qt5ct 已对齐",
            )
        items = ", ".join(issues)
        return False, ctx.t(f"Pending: {items}", f"待同步: {items}")

    def _install_offline_assets(self, ctx: Context) -> None:
        if not ctx.assets_tar:
            return
        with tempfile.TemporaryDirectory() as tmp_str:
            bundle = ctx.extract_assets_tar(Path(tmp_str))
            if not bundle:
                return
            mapping = (
                (bundle / "fonts", ctx.env.xdg_data / "fonts"),
                (bundle / "themes", ctx.env.home / ".themes"),
                (bundle / "icons", ctx.env.xdg_data / "icons"),
                (bundle / "rime-ice", ctx.env.xdg_data / "fcitx5" / "rime"),
            )
            fonts_updated = False
            for src_root, dst_root in mapping:
                if not src_root.is_dir():
                    continue
                for src_file in sorted(src_root.rglob("*")):
                    if src_file.is_file():
                        rel = src_file.relative_to(src_root)
                        changed = ctx.ensure_copy(src_file, dst_root / rel)
                        if changed and src_root.name == "fonts":
                            fonts_updated = True
            if fonts_updated and shutil.which("fc-cache"):
                ctx.run_cmd(["fc-cache", "-f"], check=False)

    def _ensure_rime_ice_upstream(self, ctx: Context, rime_dir: Path) -> bool:
        """Clone upstream iDvel/rime-ice schema & dicts when not yet present (honors GH_PROXY & offline skip)."""
        if (rime_dir / "rime_ice.schema.yaml").is_file():
            ctx.log.skip(ctx.t("Rime Ice upstream schema already present", "雾凇拼音上游词库与方案已存在"))
            return False
        if os.environ.get("DOTFILES_SKIP_NETWORK") == "1":
            ctx.log.skip(
                ctx.t(
                    "DOTFILES_SKIP_NETWORK=1, skipping online iDvel/rime-ice clone",
                    "DOTFILES_SKIP_NETWORK=1，跳过在线克隆雾凇拼音词库 (iDvel/rime-ice)",
                )
            )
            return False
        if not shutil.which("git"):
            ctx.warn(ctx.t("git not found; skipping iDvel/rime-ice clone", "未找到 git，跳过克隆雾凇拼音词库"))
            return False
        if ctx.dry_run:
            ctx.log.dry(f"git clone --depth=1 {ctx.download_url(RIME_ICE_REPO)} -> {rime_dir}")
            return False

        with tempfile.TemporaryDirectory(prefix="rime-ice-") as tmp_str:
            clone_dir = Path(tmp_str) / "rime-ice"
            try:
                ctx.run_cmd(["git", "clone", "--depth=1", ctx.download_url(RIME_ICE_REPO), str(clone_dir)])
            except Exception as exc:
                ctx.warn(
                    ctx.t(
                        f"Failed to clone iDvel/rime-ice (retry online or use --assets-tar): {exc}",
                        f"克隆雾凇拼音词库失败（可联网重试或使用 --assets-tar）: {exc}",
                    )
                )
                return False

            rime_dir.mkdir(parents=True, exist_ok=True)
            copied = 0
            for src_file in sorted(clone_dir.rglob("*")):
                if not src_file.is_file():
                    continue
                rel = src_file.relative_to(clone_dir)
                if any(part in RIME_UPSTREAM_SKIP or part.endswith(".userdb") for part in rel.parts):
                    continue
                if rel.name.endswith(".custom.yaml"):
                    continue
                dst = rime_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, dst)
                copied += 1
            ctx.log.ok(
                ctx.t(
                    f"Installed iDvel/rime-ice upstream ({copied} files) -> {rime_dir}",
                    f"已部署雾凇拼音上游词库 ({copied} 个文件) -> {rime_dir}",
                )
            )
            return copied > 0

    def apply(self, ctx: Context) -> None:
        """Deploy desktop theme configs, Rime Ice assets, and curated D-Bus dconf.

        Args:
            ctx: Shared execution context.
        """
        gdir = ctx.configs / "desktop" / "gnome"

        # 1. User-level style, font, Fcitx5 & Rime Ice configs (always safe, even over SSH)
        ctx.ensure_symlink(gdir / "gtk-3.0.css", ctx.env.xdg_config / "gtk-3.0" / "gtk.css")
        ctx.ensure_symlink(gdir / "fonts.conf", ctx.env.xdg_config / "fontconfig" / "fonts.conf")

        fcitx_changed = False
        fcitx_dir = gdir / "fcitx5"
        fcitx_cfg = ctx.env.xdg_config / "fcitx5"
        for rel in ("config", "profile", "conf/classicui.conf", "conf/rime.conf"):
            src = fcitx_dir / rel
            if src.is_file():
                fcitx_changed |= ctx.ensure_copy(src, fcitx_cfg / rel)

        fcitx_themes = fcitx_dir / "themes"
        if fcitx_themes.is_dir():
            for src_file in sorted(fcitx_themes.rglob("*")):
                if src_file.is_file():
                    rel = src_file.relative_to(fcitx_themes)
                    fcitx_changed |= ctx.ensure_copy(src_file, ctx.env.xdg_data / "fcitx5" / "themes" / rel)

        # 2. Qt5ct (rendered with dynamic $HOME + color/qss assets)
        ctx.ensure_template(
            gdir / "qt5ct.conf.tmpl",
            ctx.env.xdg_config / "qt5ct" / "qt5ct.conf",
            {"HOME": str(ctx.env.home)},
        )
        qt_assets = gdir / "qt5ct"
        if qt_assets.is_dir():
            for src_file in sorted(qt_assets.rglob("*")):
                if src_file.is_file():
                    rel = src_file.relative_to(qt_assets)
                    ctx.ensure_copy(src_file, ctx.env.xdg_config / "qt5ct" / rel)

        # 3. Optional offline fonts/themes/icons/rime-ice bundle
        self._install_offline_assets(ctx)

        # 4. Rime Ice (iDvel/rime-ice upstream + custom patches)
        rime_dir = ctx.env.xdg_data / "fcitx5" / "rime"
        fcitx_changed |= self._ensure_rime_ice_upstream(ctx, rime_dir)
        rime_src = gdir / "rime"
        if rime_src.is_dir():
            for src_file in sorted(rime_src.iterdir()):
                if src_file.is_file():
                    fcitx_changed |= ctx.ensure_copy(src_file, rime_dir / src_file.name)

        if fcitx_changed and not ctx.dry_run and ctx.env.has_desktop_session and shutil.which("fcitx5-remote"):
            ctx.run_cmd(["fcitx5-remote", "-r"], check=False, capture=True, env_extra=ctx.dbus_env())

        # 5. Curated dconf fragments (requires active desktop D-Bus session)
        if not shutil.which("dconf"):
            ctx.log.skip(ctx.t("dconf not installed; skipping GNOME dconf import", "未安装 dconf，跳过 GNOME dconf 导入"))
            return
        if not ctx.env.has_desktop_session:
            ctx.warn(
                ctx.t(
                    "No active desktop D-Bus session (e.g. headless SSH); skipped dconf import. Run --only gnome in a desktop terminal later.",
                    "当前无图形桌面 D-Bus 会话（如纯 SSH），已跳过 dconf 导入；请在桌面终端补跑 --only gnome",
                )
            )
            return

        dconf_dir = gdir / "dconf"
        for fname, dconf_path in DCONF_MAP:
            fpath = dconf_dir / fname
            if not fpath.is_file():
                continue
            content = fpath.read_text(encoding="utf-8")
            if not content.strip():
                continue
            try:
                ctx.run_cmd(["dconf", "load", dconf_path], env_extra=ctx.dbus_env(), input_text=content)
                if not ctx.dry_run:
                    ctx.log.ok(f"dconf load {dconf_path}")
            except Exception as exc:
                ctx.warn(ctx.t(f"dconf load {dconf_path} failed: {exc}", f"dconf load {dconf_path} 失败: {exc}"))

    def snapshot(self, ctx: Context) -> List[str]:
        """Export sanitized curated dconf subtrees and enabled GNOME extensions.

        Args:
            ctx: Shared execution context.

        Returns:
            Repository-relative paths of updated snapshot files.
        """
        if not ctx.env.is_linux or not ctx.env.has_desktop_session:
            return []
        gdir = ctx.configs / "desktop" / "gnome"
        dconf_dir = gdir / "dconf"
        dconf_dir.mkdir(parents=True, exist_ok=True)
        updated: List[str] = []

        if shutil.which("dconf"):
            for fname, dconf_path in DCONF_MAP:
                res = ctx.run_cmd(["dconf", "dump", dconf_path], check=False, capture=True, env_extra=ctx.dbus_env())
                if not res or res.returncode != 0 or not res.stdout.strip():
                    continue
                content = res.stdout
                if fname == "gedit.dconf":
                    # Strictly strip history/state & filebrowser paths to prevent IP/path leakage
                    safe_secs = {"[plugins]", "[preferences/editor]", "[preferences/ui]"}
                    kept: List[str] = []
                    keep = False
                    for line in content.splitlines():
                        if line.startswith("[") and line.endswith("]"):
                            keep = line.strip() in safe_secs
                        if keep:
                            kept.append(line)
                    content = "\n".join(kept).strip() + "\n"
                out = dconf_dir / fname
                out.write_text(content, encoding="utf-8")
                updated.append(str(out.relative_to(ctx.repo_root)))

        if shutil.which("gnome-extensions"):
            res = ctx.run_cmd(
                ["gnome-extensions", "list", "--enabled"],
                check=False,
                capture=True,
                env_extra=ctx.dbus_env(),
            )
            if res and res.returncode == 0 and res.stdout.strip():
                lines = sorted({ln.strip() for ln in res.stdout.splitlines() if ln.strip()})
                out = gdir / "gnome-extensions.txt"
                out.write_text("\n".join(lines) + "\n", encoding="utf-8")
                updated.append(str(out.relative_to(ctx.repo_root)))
        return updated
