"""Curated software packages module: apt-core, apt-desktop, and optional language global tools."""

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple

from core.base import Context, ModuleBase


class PackagesModule(ModuleBase):
    """Manage opt-in curated APT packages and global ``pipx`` / ``npm`` tools."""

    id = "packages"
    name = "精简软件清单"
    name_en = "Curated Packages"
    category = "packages"
    order = 200
    description = "按需安装精简 apt-core / apt-desktop 与 pipx / npm 全局工具（按本机偏好记忆）"
    description_en = "On-demand curated apt-core / apt-desktop and pipx / npm global tools (per-host prefs)"

    PREF_APT = "packages.apt_manifest"
    PREF_LANG_TOOLS = "packages.lang_tools"

    # Avoid apt-installing packages already provided by source builds or user installs
    CMD_PROVIDED = {"vim": "vim", "pipx": "pipx"}

    def __init__(self) -> None:
        self._want_apt: Optional[bool] = None
        self._want_lang_tools: Optional[bool] = None

    def _read_pkg_file(self, path: Path) -> List[str]:
        if not path.is_file():
            return []
        return [
            ln.strip()
            for ln in path.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]

    def _target_apt_packages(self, ctx: Context) -> List[str]:
        pdir = ctx.configs / "desktop" / "packages"
        pkgs = self._read_pkg_file(pdir / "apt-core.txt")
        if ctx.env.has_desktop_session or ctx.env.gnome_major:
            pkgs += self._read_pkg_file(pdir / "apt-desktop.txt")
        return pkgs

    def _missing_apt_packages(self, pkgs: List[str]) -> List[str]:
        if not shutil.which("dpkg-query"):
            return pkgs
        missing: List[str] = []
        for pkg in pkgs:
            cmd = self.CMD_PROVIDED.get(pkg)
            if cmd and shutil.which(cmd):
                continue
            res = subprocess.run(
                ["dpkg-query", "-W", "-f=${Status}", pkg],
                capture_output=True,
                text=True,
            )
            if res.returncode != 0 or "install ok installed" not in res.stdout:
                missing.append(pkg)
        return missing

    def _missing_lang_tools(self, ctx: Context) -> Tuple[List[str], List[str]]:
        lang_file = ctx.configs / "desktop" / "packages" / "lang-tools.json"
        if not lang_file.is_file():
            return [], []
        lang = json.loads(lang_file.read_text(encoding="utf-8"))
        missing_pipx: List[str] = []
        missing_npm: List[str] = []
        if shutil.which("pipx"):
            for pkg in lang.get("pipx", []):
                if not shutil.which(pkg) and not (ctx.env.local_bin / pkg).is_file():
                    missing_pipx.append(pkg)
        if shutil.which("npm"):
            npm_bin_dir = ctx.env.home / ".npm-global" / "bin"
            for pkg in lang.get("npm_global", []):
                bin_name = "hexo" if pkg == "hexo-cli" else pkg
                if not shutil.which(bin_name) and not (npm_bin_dir / bin_name).is_file():
                    missing_npm.append(pkg)
        return missing_pipx, missing_npm

    def check(self, ctx: Context) -> Tuple[bool, str]:
        """Check whether required APT packages are installed or skipped by host pref.

        Args:
            ctx: Shared execution context.

        Returns:
            Tuple of ``(is_synced, status_detail)``.
        """
        if not ctx.env.is_ubuntu_or_debian:
            os_label = ctx.env.distro_id or ctx.env.os_name
            return True, ctx.t(
                f"Non-Debian/Ubuntu ({os_label}); skipping apt manifest",
                f"非 Debian/Ubuntu ({os_label})，apt 清单跳过",
            )
        if ctx.get_pref(self.PREF_APT) is False:
            return True, ctx.t(
                "APT packages skipped by host preference (use --reconfigure to enable)",
                "APT 软件清单已按本机偏好跳过（可用 --reconfigure 重新开启）",
            )
        pkgs = self._target_apt_packages(ctx)
        missing = self._missing_apt_packages(pkgs)
        if not missing:
            return True, ctx.t(
                f"All {len(pkgs)} curated APT packages installed",
                f"{len(pkgs)} 个精简 APT 包已全部安装",
            )
        preview = ", ".join(missing[:8]) + ("..." if len(missing) > 8 else "")
        return False, ctx.t(
            f"Missing {len(missing)} APT package(s): {preview}",
            f"缺少 {len(missing)} 个 APT 包: {preview}",
        )

    def prepare(self, ctx: Context) -> None:
        """Prompt independently for missing APT packages and optional global tools.

        Args:
            ctx: Shared execution context.
        """
        self._want_apt = False
        self._want_lang_tools = False
        if os.environ.get("DOTFILES_SKIP_NETWORK") == "1":
            return

        if ctx.env.is_ubuntu_or_debian and shutil.which("apt-get") and not ctx.no_sudo:
            missing_apt = self._missing_apt_packages(self._target_apt_packages(ctx))
            if missing_apt:
                preview = ", ".join(missing_apt[:8]) + ("..." if len(missing_apt) > 8 else "")
                self._want_apt = ctx.prompt_feature_pref(
                    self.PREF_APT,
                    ctx.t(
                        f"Install {len(missing_apt)} missing APT package(s) via sudo ({preview})?",
                        f"是否通过 sudo apt-get 安装缺少的 {len(missing_apt)} 个基础软件包（{preview}）？",
                    ),
                    default=False,
                    module_tag="packages",
                )

        missing_pipx, missing_npm = self._missing_lang_tools(ctx)
        all_lang = missing_pipx + missing_npm
        if all_lang:
            names = ", ".join(all_lang)
            self._want_lang_tools = ctx.prompt_feature_pref(
                self.PREF_LANG_TOOLS,
                ctx.t(
                    f"Install optional global CLI tools ({names})?",
                    f"是否安装可选全局工具（{names}）？",
                ),
                default=False,
                module_tag="packages",
            )

    def plan_summary(self, ctx: Context) -> Optional[str]:
        parts: List[str] = []
        if self._want_apt and ctx.env.is_ubuntu_or_debian and shutil.which("apt-get") and not ctx.no_sudo:
            missing_apt = self._missing_apt_packages(self._target_apt_packages(ctx))
            if missing_apt:
                parts.append(
                    ctx.t(
                        f"install {len(missing_apt)} APT package(s) via sudo",
                        f"通过 sudo 安装 {len(missing_apt)} 个 APT 软件包",
                    )
                )
        if self._want_lang_tools:
            missing_pipx, missing_npm = self._missing_lang_tools(ctx)
            all_lang = missing_pipx + missing_npm
            if all_lang:
                parts.append(
                    ctx.t(
                        f"install global tools: {', '.join(all_lang)}",
                        f"安装全局工具: {', '.join(all_lang)}",
                    )
                )
        return "; ".join(parts) if parts else None

    def apply(self, ctx: Context) -> None:
        """Install approved APT packages and user-space global CLI tools.

        Args:
            ctx: Shared execution context.
        """
        if os.environ.get("DOTFILES_SKIP_NETWORK") == "1":
            ctx.log.skip(
                ctx.t(
                    "DOTFILES_SKIP_NETWORK=1, skipping online package installs",
                    "DOTFILES_SKIP_NETWORK=1，跳过软件包在线安装",
                )
            )
            return

        if self._want_apt is None or self._want_lang_tools is None:
            self.prepare(ctx)

        if ctx.env.is_ubuntu_or_debian and shutil.which("apt-get"):
            missing = self._missing_apt_packages(self._target_apt_packages(ctx))
            if not missing:
                ctx.log.skip(ctx.t("Curated APT manifest already satisfied", "精简 APT 清单已全部满足"))
            elif ctx.no_sudo:
                ctx.log.skip(
                    ctx.t(
                        f"(--no-sudo) skipping {len(missing)} APT package(s)",
                        f"(--no-sudo) 跳过 {len(missing)} 个 APT 包安装",
                    )
                )
            elif ctx.dry_run:
                ctx.log.dry(f"sudo apt-get install -y {' '.join(missing)}")
            elif self._want_apt:
                ctx.run_cmd(["apt-get", "update"], sudo=True)
                ctx.run_cmd(["apt-get", "install", "-y"] + missing, sudo=True)
            elif ctx.get_pref(self.PREF_APT) is False:
                ctx.log.skip(
                    ctx.t(
                        "APT packages skipped by host preference (use --reconfigure to enable)",
                        "已按本机偏好跳过 APT 软件包（可用 --reconfigure 重新开启）",
                    )
                )
            else:
                ctx.log.skip(
                    ctx.t(
                        f"Skipped {len(missing)} APT package(s) (opt-in; run './run.py --only packages' anytime)",
                        f"已跳过 {len(missing)} 个 APT 软件包（可随时运行 './run.py --only packages' 安装）",
                    )
                )

        missing_pipx, missing_npm = self._missing_lang_tools(ctx)
        if not missing_pipx and not missing_npm:
            return
        if ctx.dry_run:
            ctx.log.dry(f"optional global tools: {', '.join(missing_pipx + missing_npm)}")
            return
        if not self._want_lang_tools:
            if ctx.get_pref(self.PREF_LANG_TOOLS) is False:
                ctx.log.skip(
                    ctx.t(
                        "Optional global tools skipped by host preference",
                        "已按本机偏好跳过可选全局工具",
                    )
                )
            else:
                ctx.log.skip(
                    ctx.t(
                        f"Skipped optional global tools ({', '.join(missing_pipx + missing_npm)})",
                        f"已跳过可选全局工具 ({', '.join(missing_pipx + missing_npm)})",
                    )
                )
            return

        for pkg in missing_pipx:
            try:
                ctx.run_cmd(["pipx", "install", pkg])
            except Exception as exc:
                ctx.warn(ctx.t(f"pipx install {pkg} failed: {exc}", f"pipx install {pkg} 失败: {exc}"))
        npm_prefix = ctx.env.home / ".npm-global"
        for pkg in missing_npm:
            try:
                npm_prefix.mkdir(parents=True, exist_ok=True)
                ctx.run_cmd(["npm", "install", "-g", "--prefix", str(npm_prefix), pkg])
            except Exception as exc:
                ctx.warn(ctx.t(f"npm install -g {pkg} failed: {exc}", f"npm install -g {pkg} 失败: {exc}"))

    def verify(self, ctx: Context) -> Tuple[bool, str]:
        """Verify APT installation status without warning when intentionally skipped.

        Args:
            ctx: Shared execution context.

        Returns:
            Tuple of ``(is_verified, status_detail)``.
        """
        if not self._want_apt:
            return True, ctx.t("APT package install skipped as configured", "已按配置跳过 APT 软件包安装")
        return self.check(ctx)
