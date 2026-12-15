"""Git module: .gitconfig (+ ~/.gitconfig.local include) + delta Catppuccin Mocha theme."""

from typing import Tuple

from core.base import Context, ModuleBase


GITCONFIG_LOCAL_STUB = """# Machine-local Git settings (NOT tracked by ~/dotfiles git repo)
# [user]
#     name = Your Name
#     email = you@example.com
"""


class GitModule(ModuleBase):
    """Manage ``~/.gitconfig``, ``delta`` theme symlink, and ``~/.gitconfig.local`` stub."""

    id = "git"
    name = "Git & Delta"
    name_en = "Git & Delta"
    category = "core"
    order = 50
    deps = ("cli",)
    description = "Git diff (delta Catppuccin Mocha + zdiff3) 与 ~/.gitconfig.local 隔离"
    description_en = "Git diff (delta Catppuccin Mocha + zdiff3) & ~/.gitconfig.local isolation"

    def check(self, ctx: Context) -> Tuple[bool, str]:
        """Verify Git config, delta theme symlink, and machine-local stub.

        Args:
            ctx: Shared execution context.

        Returns:
            Tuple of ``(is_synced, status_detail)``.
        """
        src_dir = ctx.configs / "core" / "git"
        gc_ok = ctx.is_linked_to(ctx.env.home / ".gitconfig", src_dir / ".gitconfig")
        delta_ok = ctx.is_linked_to(
            ctx.env.xdg_config / "delta" / "catppuccin.gitconfig",
            src_dir / "catppuccin.gitconfig",
        )
        local_ok = (ctx.env.home / ".gitconfig.local").exists()
        if gc_ok and delta_ok and local_ok:
            return True, ctx.t(
                ".gitconfig / delta theme / .gitconfig.local ready",
                ".gitconfig / delta 主题 / .gitconfig.local 就绪",
            )
        missing = []
        if not gc_ok:
            missing.append(".gitconfig")
        if not delta_ok:
            missing.append("delta/catppuccin.gitconfig")
        if not local_ok:
            missing.append(".gitconfig.local")
        items = ", ".join(missing)
        return False, ctx.t(f"Pending: {items}", f"待同步: {items}")

    def apply(self, ctx: Context) -> None:
        """Symlink ``.gitconfig`` & delta theme and create ``.gitconfig.local`` if absent.

        Args:
            ctx: Shared execution context.
        """
        src_dir = ctx.configs / "core" / "git"
        ctx.ensure_symlink(src_dir / ".gitconfig", ctx.env.home / ".gitconfig")
        ctx.ensure_symlink(
            src_dir / "catppuccin.gitconfig",
            ctx.env.xdg_config / "delta" / "catppuccin.gitconfig",
        )
        ctx.ensure_stub_file(ctx.env.home / ".gitconfig.local", GITCONFIG_LOCAL_STUB)
