"""Opt-in system scripts module (boot/GDM/Chrome/keyboard fnmode — NEVER runs destructive ops silently)."""

from typing import List, Tuple

from core.base import Context, ModuleBase


class SystemModule(ModuleBase):
    """Stage opt-in privileged helper scripts into ``~/bin`` without executing them."""

    id = "system"
    name = "系统底层辅助脚本"
    name_en = "System Helper Scripts"
    category = "system"
    order = 900
    description = "部署 boot/GDM/Chrome/键盘 fnmode 脚本到 ~/bin（不静默改写 GRUB/GDM）"
    description_en = "Deploy boot/GDM/Chrome/keyboard fnmode scripts to ~/bin (no silent GRUB/GDM edits)"

    def is_applicable(self, ctx: Context) -> Tuple[bool, str]:
        if not ctx.env.is_linux:
            return False, ctx.t("Linux only", "仅 Linux 适用")
        return True, ""

    def _scripts(self, ctx: Context) -> List[str]:
        sdir = ctx.configs / "system" / "scripts"
        if not sdir.is_dir():
            return []
        return sorted(p.name for p in sdir.glob("*.sh"))

    def check(self, ctx: Context) -> Tuple[bool, str]:
        """Verify that all system helper scripts are staged in ``~/bin``.

        Args:
            ctx: Shared execution context.

        Returns:
            Tuple of ``(is_synced, status_detail)``.
        """
        sdir = ctx.configs / "system" / "scripts"
        scripts = self._scripts(ctx)
        missing = [name for name in scripts if not (ctx.env.home / "bin" / name).is_file()]
        if not missing:
            return True, ctx.t(
                f"{len(scripts)} system script(s) deployed to ~/bin",
                f"{len(scripts)} 个系统脚本已部署到 ~/bin",
            )
        items = ", ".join(missing)
        return False, ctx.t(f"Pending deployment to ~/bin: {items}", f"待部署到 ~/bin: {items}")

    def apply(self, ctx: Context) -> None:
        """Copy executable helper scripts into ``~/bin`` for manual execution.

        Args:
            ctx: Shared execution context.
        """
        sdir = ctx.configs / "system" / "scripts"
        for name in self._scripts(ctx):
            ctx.ensure_copy(sdir / name, ctx.env.home / "bin" / name, executable=True)
        ctx.log.info(
            ctx.t(
                "Safety note: boot/GDM/keyboard helper scripts were placed in ~/bin/; run manually as needed (e.g. sudo ~/bin/apply-boot-theme.sh).",
                "安全提示: 系统引导/GDM/键盘脚本已就位 ~/bin/，请按需手动执行（如 sudo ~/bin/apply-boot-theme.sh）。",
            )
        )
