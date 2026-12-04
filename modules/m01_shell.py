"""Shell module: Zsh, Oh-My-Zsh custom plugins, Powerlevel10k, and ~/.zshrc.local stub."""

import json
import os
import shutil
from typing import Tuple

from core.base import Context, ModuleBase


ZSHRC_LOCAL_STUB = """# Machine-local Zsh overrides (NOT tracked by ~/dotfiles git repo)
# Put work paths, CUDA/ROS/Go env vars, proxies, or private aliases here.
"""


class ShellModule(ModuleBase):
    id = "shell"
    name = "Zsh & P10k"
    name_en = "Zsh & P10k"
    category = "core"
    order = 10
    description = "Zsh + Oh-My-Zsh + Powerlevel10k + ~/.zshrc.local 分离"
    description_en = "Zsh + Oh-My-Zsh + Powerlevel10k + ~/.zshrc.local isolation"

    def check(self, ctx: Context) -> Tuple[bool, str]:
        src_dir = ctx.configs / "core" / "shell"
        zshrc_ok = ctx.is_linked_to(ctx.env.home / ".zshrc", src_dir / ".zshrc")
        p10k_ok = ctx.is_linked_to(ctx.env.home / ".p10k.zsh", src_dir / ".p10k.zsh")
        local_ok = (ctx.env.home / ".zshrc.local").exists()
        if zshrc_ok and p10k_ok and local_ok:
            return True, ctx.t(
                ".zshrc / .p10k.zsh symlinked, ~/.zshrc.local ready",
                ".zshrc / .p10k.zsh 已软链，~/.zshrc.local 就绪",
            )
        missing = []
        if not zshrc_ok:
            missing.append(".zshrc")
        if not p10k_ok:
            missing.append(".p10k.zsh")
        if not local_ok:
            missing.append(".zshrc.local")
        items = ", ".join(missing)
        return False, ctx.t(f"Pending: {items}", f"待同步: {items}")

    def apply(self, ctx: Context) -> None:
        src_dir = ctx.configs / "core" / "shell"
        ctx.ensure_symlink(src_dir / ".zshrc", ctx.env.home / ".zshrc")
        ctx.ensure_symlink(src_dir / ".p10k.zsh", ctx.env.home / ".p10k.zsh")
        ctx.ensure_stub_file(ctx.env.home / ".zshrc.local", ZSHRC_LOCAL_STUB)

        if os.environ.get("DOTFILES_SKIP_NETWORK") == "1":
            ctx.log.skip(
                ctx.t(
                    "DOTFILES_SKIP_NETWORK=1, skipping remote Oh-My-Zsh / plugin clones",
                    "DOTFILES_SKIP_NETWORK=1，跳过 Oh-My-Zsh / 插件远端克隆",
                )
            )
            return

        omz_dir = ctx.env.home / ".oh-my-zsh"
        if not omz_dir.is_dir():
            if shutil.which("git"):
                try:
                    ctx.run_cmd(
                        ["git", "clone", "--depth=1", ctx.download_url("https://github.com/ohmyzsh/ohmyzsh.git"), str(omz_dir)]
                    )
                except Exception as exc:
                    ctx.warn(
                        ctx.t(
                            f"Failed to clone Oh-My-Zsh (retry when online): {exc}",
                            f"克隆 Oh-My-Zsh 失败（可联网后重试）: {exc}",
                        )
                    )
                    return
            else:
                ctx.warn(ctx.t("git not found; skipping Oh-My-Zsh installation", "未找到 git，跳过 Oh-My-Zsh 安装"))
                return

        manifest = json.loads((src_dir / "omz-plugins.json").read_text(encoding="utf-8"))
        custom_root = omz_dir / "custom"
        for item in manifest.get("plugins", []):
            dest = custom_root / item["dest"]
            if dest.is_dir():
                ctx.log.skip(ctx.t(f"OMZ plugin already present: {item['name']}", f"OMZ 插件已存在: {item['name']}"))
                continue
            if not shutil.which("git"):
                ctx.warn(ctx.t(f"git not found; skipping plugin {item['name']}", f"未找到 git，跳过插件 {item['name']}"))
                continue
            try:
                ctx.run_cmd(["git", "clone", "--depth=1", ctx.download_url(item["repo"]), str(dest)])
            except Exception as exc:
                ctx.warn(
                    ctx.t(
                        f"Failed to clone OMZ plugin {item['name']}: {exc}",
                        f"克隆 OMZ 插件 {item['name']} 失败: {exc}",
                    )
                )
