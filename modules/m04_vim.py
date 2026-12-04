"""Vim module: vimplus custom plugins/config (Catppuccin Mocha + Buffer-local largefile) + clang-format."""

from typing import Tuple

from core.base import Context, ModuleBase


class VimModule(ModuleBase):
    id = "vim"
    name = "Vim & ClangFormat"
    category = "core"
    order = 40
    description = "vimplus 自定义配置（Catppuccin + 2MB Buffer 级大文件防卡死）与 .clang-format"

    FILES = (
        ".vimrc.custom.plugins",
        ".vimrc.custom.config",
        ".clang-format",
    )

    def check(self, ctx: Context) -> Tuple[bool, str]:
        src_dir = ctx.configs / "core" / "vim"
        missing = [f for f in self.FILES if not ctx.is_linked_to(ctx.env.home / f, src_dir / f)]
        if not missing:
            return True, "Vim 自定义配置与 .clang-format 已软链"
        return False, f"待软链: {', '.join(missing)}"

    def apply(self, ctx: Context) -> None:
        src_dir = ctx.configs / "core" / "vim"
        for fname in self.FILES:
            ctx.ensure_symlink(src_dir / fname, ctx.env.home / fname)
        if not (ctx.env.home / ".vimplus").is_dir():
            ctx.log.info("提示: 尚未检测到 ~/.vimplus，可在新机按需安装 vimplus 后执行 Vim :PlugInstall")
