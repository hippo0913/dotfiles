"""IDE module: VS Code & Cursor JSONC deep-merge settings, keybindings, and extension lists."""

import os
import shutil
from pathlib import Path
from typing import List, Set, Tuple

from core.base import Context, ModuleBase, dict_contains_subset, load_jsonc


class IdeModule(ModuleBase):
    """Manage VS Code & Cursor JSONC settings merges, keybindings, and extensions."""

    id = "ide"
    name = "VS Code & Cursor"
    name_en = "VS Code & Cursor"
    category = "desktop"
    order = 100
    description = "JSONC 键级合并（保留本机路径）+ 快捷键 + 扩展清单同步/快照"
    description_en = "JSONC deep-merge (preserves local paths) + keybindings + extension sync"

    EDITORS = (
        ("vscode", "code", "vscode-base.json", "vscode-keybindings.json", "vscode-extensions.txt"),
        ("cursor", "cursor", "cursor-base.json", "cursor-keybindings.json", "cursor-extensions.txt"),
    )

    def _read_ext_list(self, path: Path) -> List[str]:
        if not path.is_file():
            return []
        return [
            line.strip()
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]

    def _installed_extensions(self, cli: str, ctx: Context) -> Set[str]:
        if not shutil.which(cli):
            return set()
        res = ctx.run_cmd([cli, "--list-extensions"], check=False, capture=True)
        if not res or res.returncode != 0:
            return set()
        return {line.strip().lower() for line in res.stdout.splitlines() if line.strip()}

    def check(self, ctx: Context) -> Tuple[bool, str]:
        """Check whether VS Code and Cursor settings contain all baseline keys.

        Args:
            ctx: Shared execution context.

        Returns:
            Tuple of ``(is_synced, status_detail)``.
        """
        ide_dir = ctx.configs / "desktop" / "ide"
        issues: List[str] = []
        for name, _, base_file, _, _ in self.EDITORS:
            user_dir = ctx.env.code_user_dir(name)
            settings_path = user_dir / "settings.json"
            if not settings_path.is_file():
                issues.append(ctx.t(f"{name}: settings.json missing", f"{name}: settings.json 不存在"))
                continue
            try:
                cur = load_jsonc(settings_path)
                base = load_jsonc(ide_dir / base_file)
                if not dict_contains_subset(cur, base):
                    issues.append(ctx.t(f"{name}: settings keys pending merge", f"{name}: settings 存在待合并键"))
            except Exception as exc:
                issues.append(ctx.t(f"{name}: parse error ({exc})", f"{name}: 解析失败({exc})"))
        if not issues:
            return True, ctx.t("VS Code & Cursor base settings aligned", "VS Code & Cursor 核心配置键已对齐")
        return False, "; ".join(issues)

    def apply(self, ctx: Context) -> None:
        """Deep-merge editor settings, copy keybindings, and install missing extensions.

        Args:
            ctx: Shared execution context.
        """
        ide_dir = ctx.configs / "desktop" / "ide"
        skip_net = os.environ.get("DOTFILES_SKIP_NETWORK") == "1"

        for name, cli, base_file, kb_file, ext_file in self.EDITORS:
            user_dir = ctx.env.code_user_dir(name)
            ctx.ensure_jsonc_merge(ide_dir / base_file, user_dir / "settings.json")
            kb_src = ide_dir / kb_file
            if kb_src.is_file():
                ctx.ensure_copy(kb_src, user_dir / "keybindings.json")

            if skip_net:
                ctx.log.skip(
                    ctx.t(
                        f"DOTFILES_SKIP_NETWORK=1, skipping {name} extension installs",
                        f"DOTFILES_SKIP_NETWORK=1，跳过 {name} 扩展安装",
                    )
                )
                continue

            if not shutil.which(cli):
                ctx.log.skip(
                    ctx.t(
                        f"'{cli}' command not found; skipping {name} extension installs",
                        f"未检测到 {cli} 命令，跳过 {name} 扩展安装",
                    )
                )
                continue

            desired = self._read_ext_list(ide_dir / ext_file)
            installed = set() if ctx.dry_run else self._installed_extensions(cli, ctx)
            to_install = [ext for ext in desired if ext.lower() not in installed]
            if not to_install:
                ctx.log.skip(
                    ctx.t(
                        f"{name}: all {len(desired)} extension(s) already installed",
                        f"{name}: {len(desired)} 个扩展已全部安装",
                    )
                )
                continue
            for ext in to_install:
                try:
                    ctx.run_cmd([cli, "--install-extension", ext, "--force"])
                except Exception as exc:
                    ctx.warn(
                        ctx.t(
                            f"{name} failed to install extension {ext}: {exc}",
                            f"{name} 安装扩展 {ext} 失败: {exc}",
                        )
                    )

    def snapshot(self, ctx: Context) -> List[str]:
        """Export currently installed VS Code & Cursor extensions back to ``configs/``.

        Args:
            ctx: Shared execution context.

        Returns:
            Repository-relative paths of updated extension manifest files.
        """
        ide_dir = ctx.configs / "desktop" / "ide"
        updated: List[str] = []
        for _, cli, _, _, ext_file in self.EDITORS:
            if not shutil.which(cli):
                continue
            res = ctx.run_cmd([cli, "--list-extensions"], check=False, capture=True)
            if res and res.returncode == 0 and res.stdout.strip():
                lines = sorted({ln.strip() for ln in res.stdout.splitlines() if ln.strip()})
                out = ide_dir / ext_file
                out.write_text("\n".join(lines) + "\n", encoding="utf-8")
                updated.append(str(out.relative_to(ctx.repo_root)))
        return updated
