"""Curated software packages module: apt-core, apt-desktop, and language global tools."""

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import List, Tuple

from core.base import Context, ModuleBase


class PackagesModule(ModuleBase):
    id = "packages"
    name = "精简软件清单"
    name_en = "Curated Packages"
    category = "packages"
    order = 200
    description = "按需安装精简 apt-core / apt-desktop 与 pipx / npm 全局工具"
    description_en = "On-demand curated apt-core / apt-desktop and pipx / npm global tools"

    def _read_pkg_file(self, path: Path) -> List[str]:
        if not path.is_file():
            return []
        return [
            ln.strip()
            for ln in path.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]

    # Avoid apt-installing packages already provided by source builds or user installs
    CMD_PROVIDED = {"vim": "vim", "pipx": "pipx"}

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

    def check(self, ctx: Context) -> Tuple[bool, str]:
        pdir = ctx.configs / "desktop" / "packages"
        if not ctx.env.is_ubuntu_or_debian:
            os_label = ctx.env.distro_id or ctx.env.os_name
            return True, ctx.t(
                f"Non-Debian/Ubuntu ({os_label}); skipping apt manifest",
                f"非 Debian/Ubuntu ({os_label})，apt 清单跳过",
            )
        pkgs = self._read_pkg_file(pdir / "apt-core.txt")
        if ctx.env.has_desktop_session or ctx.env.gnome_major:
            pkgs += self._read_pkg_file(pdir / "apt-desktop.txt")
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

    def apply(self, ctx: Context) -> None:
        pdir = ctx.configs / "desktop" / "packages"
        if os.environ.get("DOTFILES_SKIP_NETWORK") == "1":
            ctx.log.skip(
                ctx.t(
                    "DOTFILES_SKIP_NETWORK=1, skipping online package installs",
                    "DOTFILES_SKIP_NETWORK=1，跳过软件包在线安装",
                )
            )
            return

        if ctx.env.is_ubuntu_or_debian and shutil.which("apt-get"):
            pkgs = self._read_pkg_file(pdir / "apt-core.txt")
            if ctx.env.has_desktop_session or ctx.env.gnome_major:
                pkgs += self._read_pkg_file(pdir / "apt-desktop.txt")
            missing = self._missing_apt_packages(pkgs)
            if missing:
                ctx.run_cmd(["apt-get", "update"], sudo=True)
                ctx.run_cmd(["apt-get", "install", "-y"] + missing, sudo=True)
            else:
                ctx.log.skip(ctx.t("Curated APT manifest already satisfied", "精简 APT 清单已全部满足"))

        lang_file = pdir / "lang-tools.json"
        if lang_file.is_file():
            lang = json.loads(lang_file.read_text(encoding="utf-8"))
            if shutil.which("pipx"):
                for pkg in lang.get("pipx", []):
                    if not shutil.which(pkg):
                        try:
                            ctx.run_cmd(["pipx", "install", pkg])
                        except Exception as exc:
                            ctx.warn(ctx.t(f"pipx install {pkg} failed: {exc}", f"pipx install {pkg} 失败: {exc}"))
            if shutil.which("npm"):
                for pkg in lang.get("npm_global", []):
                    bin_name = "hexo" if pkg == "hexo-cli" else pkg
                    if not shutil.which(bin_name):
                        try:
                            ctx.run_cmd(["npm", "install", "-g", pkg])
                        except Exception as exc:
                            ctx.warn(ctx.t(f"npm install -g {pkg} failed: {exc}", f"npm install -g {pkg} 失败: {exc}"))
