"""Opt-in system scripts module (boot/GDM/Chrome/keyboard fnmode — NEVER runs destructive ops silently)."""

from typing import List, Tuple

from core.base import Context, ModuleBase


class SystemModule(ModuleBase):
    id = "system"
    name = "系统底层辅助脚本"
    category = "system"
    order = 900
    description = "部署 boot/GDM/Chrome/键盘 fnmode 脚本到 ~/bin（不静默改写 GRUB/GDM）"

    def is_applicable(self, ctx: Context) -> Tuple[bool, str]:
        if not ctx.env.is_linux:
            return False, "仅 Linux 适用"
        return True, ""

    def _scripts(self, ctx: Context) -> List[str]:
        sdir = ctx.configs / "system" / "scripts"
        if not sdir.is_dir():
            return []
        return sorted(p.name for p in sdir.glob("*.sh"))

    def check(self, ctx: Context) -> Tuple[bool, str]:
        sdir = ctx.configs / "system" / "scripts"
        missing = [
            name
            for name in self._scripts(ctx)
            if not (ctx.env.home / "bin" / name).is_file()
        ]
        if not missing:
            return True, f"{len(self._scripts(ctx))} 个系统脚本已部署到 ~/bin"
        return False, f"待部署到 ~/bin: {', '.join(missing)}"

    def apply(self, ctx: Context) -> None:
        sdir = ctx.configs / "system" / "scripts"
        for name in self._scripts(ctx):
            ctx.ensure_copy(sdir / name, ctx.env.home / "bin" / name, executable=True)
        ctx.log.info(
            "安全提示: 系统引导/GDM/键盘脚本已就位 ~/bin/，请按需手动执行（如 sudo ~/bin/apply-boot-theme.sh）。"
        )
