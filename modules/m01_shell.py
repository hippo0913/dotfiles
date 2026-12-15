"""Shell module: Zsh, Oh-My-Zsh custom plugins, Powerlevel10k, and ~/.zshrc.local stub."""

import json
import os
import pwd
import shutil
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple

from core.base import Context, ModuleBase


ZSHRC_LOCAL_STUB = """# Machine-local Zsh overrides (NOT tracked by ~/dotfiles git repo)
# Put work paths, CUDA/ROS/Go env vars, proxies, or private aliases here.
"""


class ShellModule(ModuleBase):
    """Manage Zsh, Powerlevel10k, UTF-8 locales, default login shell, and OMZ."""

    id = "shell"
    name = "Zsh & P10k"
    name_en = "Zsh & P10k"
    category = "core"
    order = 10
    description = "Zsh + Oh-My-Zsh + Powerlevel10k + ~/.zshrc.local 分离"
    description_en = "Zsh + Oh-My-Zsh + Powerlevel10k + ~/.zshrc.local isolation"

    def check(self, ctx: Context) -> Tuple[bool, str]:
        """Verify that ``.zshrc``, ``.p10k.zsh``, and ``.zshrc.local`` are aligned.

        Args:
            ctx: Shared execution context.

        Returns:
            Tuple of ``(is_synced, status_detail)``.
        """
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

    @staticmethod
    def _current_login_shell() -> str:
        override = os.environ.get("DOTFILES_CURRENT_SHELL")
        if override is not None:
            return override.strip()
        try:
            return pwd.getpwuid(os.getuid()).pw_shell or ""
        except Exception:
            return os.environ.get("SHELL", "")

    @staticmethod
    def _current_username() -> str:
        try:
            return pwd.getpwuid(os.getuid()).pw_name
        except Exception:
            return os.environ.get("USER", "")

    @staticmethod
    def _resolve_zsh_path() -> Optional[str]:
        zsh_bin = shutil.which("zsh")
        if not zsh_bin:
            return None
        shells_file = Path("/etc/shells")
        if shells_file.is_file():
            try:
                registered = [
                    ln.strip()
                    for ln in shells_file.read_text(encoding="utf-8", errors="ignore").splitlines()
                    if ln.strip() and not ln.strip().startswith("#")
                ]
                if zsh_bin in registered:
                    return zsh_bin
                real_zsh = os.path.realpath(zsh_bin)
                for candidate in registered:
                    if Path(candidate).name == "zsh" and os.path.realpath(candidate) == real_zsh:
                        return candidate
            except OSError:
                pass
        return zsh_bin

    def _ensure_default_zsh(self, ctx: Context) -> None:
        """Switch the user's default login shell to Zsh via ``sudo chsh`` if needed.

        Args:
            ctx: Shared execution context.
        """
        zsh_path = self._resolve_zsh_path()
        if not zsh_path:
            ctx.log.info(
                ctx.t(
                    "zsh not installed yet; skipping default login shell switch",
                    "尚未安装 zsh，跳过默认登录 Shell 切换",
                )
            )
            return

        current_shell = self._current_login_shell()
        if current_shell and Path(current_shell).name == "zsh":
            ctx.log.skip(
                ctx.t(
                    f"default login shell already zsh ({current_shell})",
                    f"默认登录 Shell 已是 zsh ({current_shell})",
                )
            )
            return

        if not shutil.which("chsh"):
            ctx.warn(
                ctx.t(
                    f"chsh not found; switch manually to {zsh_path}",
                    f"未找到 chsh，请手动将默认 Shell 切换为 {zsh_path}",
                )
            )
            return

        username = self._current_username()
        cmd = ["chsh", "-s", zsh_path] + ([username] if username else [])
        try:
            res = ctx.run_cmd(cmd, sudo=True)
            if res is not None:
                ctx.log.ok(
                    ctx.t(
                        f"default login shell switched to {zsh_path} (run 'exec zsh' or re-login for current session)",
                        f"默认登录 Shell 已切换为 {zsh_path}（当前会话请执行 exec zsh 或重新登录生效）",
                    )
                )
        except Exception as exc:
            ctx.warn(
                ctx.t(
                    f"Failed to switch default shell via chsh ({exc}); run: sudo chsh -s {zsh_path} {username}",
                    f"自动切换默认 Shell 失败 ({exc})，可手动执行: sudo chsh -s {zsh_path} {username}",
                )
            )

    REQUIRED_UTF8_LOCALES = ("en_US.UTF-8", "zh_CN.UTF-8")

    @staticmethod
    def _available_locales() -> Optional[List[str]]:
        override = os.environ.get("DOTFILES_AVAILABLE_LOCALES")
        if override is not None:
            return [ln.strip() for ln in override.splitlines() if ln.strip()]
        if not shutil.which("locale"):
            return None
        try:
            res = subprocess.run(["locale", "-a"], capture_output=True, text=True, timeout=5)
            if res.returncode != 0:
                return None
            return [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
        except Exception:
            return None

    @staticmethod
    def _norm_locale(name: str) -> str:
        return name.strip().lower().replace("-", "").replace("_", "")

    def _ensure_utf8_locales(self, ctx: Context) -> None:
        """Generate required UTF-8 locales on Debian/Ubuntu when missing.

        Args:
            ctx: Shared execution context.
        """
        if not ctx.env.is_ubuntu_or_debian:
            return
        avail = self._available_locales()
        if avail is None:
            return
        avail_norm = {self._norm_locale(x) for x in avail}
        missing = [loc for loc in self.REQUIRED_UTF8_LOCALES if self._norm_locale(loc) not in avail_norm]
        if not missing:
            ctx.log.skip(
                ctx.t(
                    f"UTF-8 locales already ready ({', '.join(self.REQUIRED_UTF8_LOCALES)})",
                    f"UTF-8 语言环境已就绪 ({', '.join(self.REQUIRED_UTF8_LOCALES)})",
                )
            )
            return

        locale_gen = shutil.which("locale-gen")
        if not locale_gen and Path("/usr/sbin/locale-gen").is_file():
            locale_gen = "/usr/sbin/locale-gen"
        if not locale_gen:
            ctx.warn(
                ctx.t(
                    f"locale-gen not found; install 'locales' and run: sudo locale-gen {' '.join(missing)}",
                    f"未找到 locale-gen，请先安装 locales 后执行: sudo locale-gen {' '.join(missing)}",
                )
            )
            return

        try:
            res = ctx.run_cmd([locale_gen] + missing, sudo=True)
            if res is not None:
                ctx.log.ok(
                    ctx.t(
                        f"generated UTF-8 locale(s): {', '.join(missing)}",
                        f"已生成 UTF-8 语言环境: {', '.join(missing)}",
                    )
                )
        except Exception as exc:
            ctx.warn(
                ctx.t(
                    f"Failed to generate locale(s) ({exc}); run: sudo locale-gen {' '.join(missing)}",
                    f"生成语言环境失败 ({exc})，可手动执行: sudo locale-gen {' '.join(missing)}",
                )
            )

    def apply(self, ctx: Context) -> None:
        """Link shell configs, ensure UTF-8 locales & Zsh login shell, and clone OMZ.

        Args:
            ctx: Shared execution context.
        """
        src_dir = ctx.configs / "core" / "shell"
        ctx.ensure_symlink(src_dir / ".zshrc", ctx.env.home / ".zshrc")
        ctx.ensure_symlink(src_dir / ".p10k.zsh", ctx.env.home / ".p10k.zsh")
        ctx.ensure_stub_file(ctx.env.home / ".zshrc.local", ZSHRC_LOCAL_STUB)
        self._ensure_utf8_locales(ctx)
        self._ensure_default_zsh(ctx)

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
