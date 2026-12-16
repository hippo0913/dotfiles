"""Modern CLI toolchain module: bat config + delta/eza/fd/fzf/zoxide/fastfetch."""

import json
import os
import shutil
import stat
import tarfile
import tempfile
from pathlib import Path
from typing import List, Tuple

from core.base import Context, ModuleBase, safe_extract_tar


class CliModule(ModuleBase):
    """Manage ``bat`` configuration and modern CLI binaries under ``~/.local/bin``."""

    id = "cli"
    name = "现代 CLI 工具链"
    name_en = "Modern CLI Tools"
    category = "core"
    order = 20
    description = "bat/delta/eza/fd/fzf/zoxide/fastfetch（支持离线包与镜像）"
    description_en = "bat/delta/eza/fd/fzf/zoxide/fastfetch (offline bundle & mirror ready)"

    def _manifest(self, ctx: Context) -> List[dict]:
        data = json.loads((ctx.configs / "core" / "cli" / "cli-tools.json").read_text(encoding="utf-8"))
        return data.get("tools", [])

    def _has_tool(self, ctx: Context, binary: str) -> bool:
        if (ctx.env.local_bin / binary).is_file():
            return True
        found = shutil.which(binary)
        # Ignore Snap-confined glow (cannot read dotfiles/hidden dirs or /tmp)
        if found and not (binary == "glow" and Path(found).parts[:3] == ("/", "snap", "bin")):
            return True
        if binary == "bat" and shutil.which("batcat"):
            return True
        if binary == "fd" and shutil.which("fdfind"):
            return True
        return False

    def check(self, ctx: Context) -> Tuple[bool, str]:
        """Check whether ``bat`` config and all manifest CLI tools are available.

        Args:
            ctx: Shared execution context.

        Returns:
            Tuple of ``(is_synced, status_detail)``.
        """
        bat_src = ctx.configs / "core" / "cli" / "bat.config"
        bat_ok = ctx.is_linked_to(ctx.env.xdg_config / "bat" / "config", bat_src)
        missing = [t["name"] for t in self._manifest(ctx) if not self._has_tool(ctx, t["binary"])]
        if bat_ok and not missing:
            return True, ctx.t(
                "bat config symlinked; all modern CLI tools ready",
                "bat 配置已软链，全部现代 CLI 工具就绪",
            )
        parts = []
        if not bat_ok:
            parts.append(ctx.t("bat/config not symlinked", "bat/config 未软链"))
        if missing:
            items = ", ".join(missing)
            parts.append(ctx.t(f"missing tools: {items}", f"缺少工具: {items}"))
        return False, "; ".join(parts)

    def _install_from_tarball(self, tar_path: Path, binary: str, dest: Path) -> bool:
        """Safely extract ``binary`` from a release tarball into ``dest``.

        Args:
            tar_path: Downloaded archive path.
            binary: Executable file name to locate inside the archive.
            dest: Destination path under ``~/.local/bin``.

        Returns:
            True if the binary was found and installed, False otherwise.
        """
        with tempfile.TemporaryDirectory() as tmp:
            with tarfile.open(tar_path, "r:*") as tf:
                safe_extract_tar(tf, Path(tmp))
            for p in Path(tmp).rglob(binary):
                if p.is_file():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, dest)
                    dest.chmod(dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
                    return True
        return False

    def apply(self, ctx: Context) -> None:
        """Symlink ``bat`` config and install missing CLI binaries.

        Resolution priority: offline ``--assets-tar`` bundle > Homebrew (macOS)
        > direct GitHub Release tarball download.

        Args:
            ctx: Shared execution context.
        """
        bat_src = ctx.configs / "core" / "cli" / "bat.config"
        ctx.ensure_symlink(bat_src, ctx.env.xdg_config / "bat" / "config")

        tools = self._manifest(ctx)
        missing = [t for t in tools if not self._has_tool(ctx, t["binary"])]
        if not missing:
            ctx.log.skip(ctx.t("All modern CLI binaries already installed", "所有现代 CLI 二进制均已存在"))
            return

        with tempfile.TemporaryDirectory() as tmp_str:
            tmp_dir = Path(tmp_str)
            bundle_dir = ctx.extract_assets_tar(tmp_dir) if ctx.assets_tar else None
            platform_key = f"{ctx.env.os_name}_{ctx.env.arch}"

            for tool in missing:
                name = tool["name"]
                binary = tool["binary"]
                dest = ctx.env.local_bin / binary

                # Priority 1: Offline bundle
                if bundle_dir and (bundle_dir / "bin" / binary).is_file():
                    ctx.ensure_copy(bundle_dir / "bin" / binary, dest, executable=True)
                    continue

                if os.environ.get("DOTFILES_SKIP_NETWORK") == "1":
                    ctx.log.skip(ctx.t(f"DOTFILES_SKIP_NETWORK=1, skipping download for {name}", f"DOTFILES_SKIP_NETWORK=1，跳过下载 {name}"))
                    continue

                # Priority 2: Homebrew on macOS
                if ctx.env.is_macos and shutil.which("brew") and tool.get("brew"):
                    try:
                        ctx.run_cmd(["brew", "install", tool["brew"]])
                        continue
                    except Exception as exc:
                        ctx.warn(ctx.t(f"brew install {name} failed: {exc}", f"brew 安装 {name} 失败: {exc}"))
                        continue

                # Priority 3: Direct GitHub Release tarball (no API rate limit)
                url = tool.get("urls", {}).get(platform_key)
                if not url:
                    ctx.warn(
                        ctx.t(
                            f"No release URL for {name} on {platform_key}; install manually",
                            f"无适配 {platform_key} 的 {name} 下载地址，请手动安装",
                        )
                    )
                    continue

                if ctx.dry_run:
                    ctx.log.dry(f"download & install {name} ({url}) -> {dest}")
                    continue

                archive = tmp_dir / f"{name}.tar.gz"
                try:
                    ctx.fetch_file(url, archive)
                    if self._install_from_tarball(archive, binary, dest):
                        ctx.log.ok(f"installed {name} -> {dest}")
                    else:
                        ctx.warn(ctx.t(f"Binary '{binary}' not found in archive: {url}", f"压缩包中未找到二进制 {binary}: {url}"))
                except Exception as exc:
                    ctx.warn(
                        ctx.t(
                            f"Failed to download {name} (use --assets-tar for offline install): {exc}",
                            f"下载安装 {name} 失败（可用 --assets-tar 离线安装）: {exc}",
                        )
                    )
