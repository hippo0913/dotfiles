"""Tmux module: Catppuccin Mocha zero-plugin statusbar + cross-platform clipboard."""

from typing import Tuple

from core.base import Context, ModuleBase


class TmuxModule(ModuleBase):
    """Manage zero-plugin Catppuccin Mocha ``~/.tmux.conf`` symlink."""

    id = "tmux"
    name = "Tmux 终端复用"
    name_en = "Tmux Multiplexer"
    category = "core"
    order = 30
    description = "Catppuccin Mocha 胶囊状态栏 + TrueColor + 跨平台剪贴板"
    description_en = "Zero-plugin Catppuccin Mocha capsule statusbar + TrueColor + clipboard"

    def check(self, ctx: Context) -> Tuple[bool, str]:
        """Check whether ``~/.tmux.conf`` points to the repo config.

        Args:
            ctx: Shared execution context.

        Returns:
            Tuple of ``(is_synced, status_detail)``.
        """
        src = ctx.configs / "core" / "tmux" / ".tmux.conf"
        target = ctx.env.home / ".tmux.conf"
        if ctx.is_linked_to(target, src):
            return True, ctx.t("~/.tmux.conf symlinked", "~/.tmux.conf 已软链")
        return False, ctx.t("~/.tmux.conf not symlinked", "~/.tmux.conf 未软链")

    def apply(self, ctx: Context) -> None:
        """Idempotently symlink ``~/.tmux.conf`` with automatic backup.

        Args:
            ctx: Shared execution context.
        """
        src = ctx.configs / "core" / "tmux" / ".tmux.conf"
        ctx.ensure_symlink(src, ctx.env.home / ".tmux.conf")
