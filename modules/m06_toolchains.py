"""Optional multi-language developer toolchains (Rust, Go, Python uv, Frontend Node/pnpm/TS).

Every toolchain is opt-in per host via ~/.config/dotfiles/prefs.json (y/n/s) and installs
purely into user-space directories (~/.cargo, ~/.local/go, ~/.local/bin, ~/.local/node,
~/.npm-global) with zero sudo required.
"""

import hashlib
import json
import os
import shutil
import stat
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from core.base import Colors, Context, ModuleBase, colorize, safe_extract_tar


class ToolchainsModule(ModuleBase):
    """Manage opt-in user-space Rust, Go, Python ``uv``, and frontend toolchains."""

    id = "toolchains"
    name = "多语言工具链"
    name_en = "Language Toolchains"
    category = "core"
    order = 35
    description = "按需安装 Rust / Go / Python uv / 前端 (Node+pnpm+TS)，用户态免 sudo"
    description_en = "Opt-in Rust / Go / Python uv / Frontend (Node+pnpm+TS) in user-space"

    ITEMS: Tuple[Tuple[str, str, str, str], ...] = (
        (
            "rust",
            "toolchains.rust",
            "Rust (rustup: rustc, cargo, rust-analyzer)",
            "Rust（rustup：rustc、cargo、rust-analyzer）",
        ),
        (
            "go",
            "toolchains.go",
            "Go + gopls (official stable binary -> ~/.local/go)",
            "Go + gopls（官方稳定版二进制 -> ~/.local/go）",
        ),
        (
            "uv",
            "toolchains.uv",
            "Python uv (fast Python & virtualenv manager -> ~/.local/bin)",
            "Python uv（高速 Python / 虚拟环境管理工具 -> ~/.local/bin）",
        ),
        (
            "frontend",
            "toolchains.frontend",
            "Frontend (Node LTS if missing + pnpm/yarn via corepack + TypeScript)",
            "前端工具链（缺 Node 时补 LTS + corepack 启用 pnpm/yarn + TypeScript）",
        ),
    )

    def __init__(self) -> None:
        self._decisions: Dict[str, bool] = {}

    # --- Detection helpers ------------------------------------------------

    @staticmethod
    def _find_bin(name: str, extra_paths: Tuple[Path, ...]) -> Optional[str]:
        for p in extra_paths:
            if p.is_file() and os.access(p, os.X_OK):
                return str(p)
        return shutil.which(name)

    def _has_rust(self, ctx: Context) -> bool:
        cargo_bin = ctx.env.home / ".cargo" / "bin"
        cargo = self._find_bin("cargo", (cargo_bin / "cargo",))
        rustc = self._find_bin("rustc", (cargo_bin / "rustc",))
        if not (cargo and rustc):
            return False
        # Guard against an interrupted rustup install (proxy symlinks exist, but no toolchain downloaded yet)
        if (cargo_bin / "rustup").is_file() and Path(rustc).parent == cargo_bin:
            toolchains_dir = ctx.env.home / ".rustup" / "toolchains"
            if not toolchains_dir.is_dir() or not any(toolchains_dir.iterdir()):
                return False
        return True

    def _has_go(self, ctx: Context) -> bool:
        extra = [ctx.env.home / ".local" / "go" / "bin" / "go"]
        sys_go = os.environ.get("DOTFILES_SYSTEM_GO_BIN", "/usr/local/go/bin/go")
        if sys_go:
            extra.append(Path(sys_go))
        go_bin = self._find_bin("go", tuple(extra))
        return bool(go_bin)

    def _has_uv(self, ctx: Context) -> bool:
        uv_bin = self._find_bin("uv", (ctx.env.local_bin / "uv",))
        return bool(uv_bin)

    def _frontend_missing_parts(self, ctx: Context) -> List[str]:
        home = ctx.env.home
        missing: List[str] = []
        if not self._find_bin("node", (home / ".local" / "node" / "bin" / "node",)):
            missing.append("node")
        if not self._find_bin(
            "pnpm",
            (
                ctx.env.local_bin / "pnpm",
                home / ".npm-global" / "bin" / "pnpm",
                home / ".local" / "node" / "bin" / "pnpm",
            ),
        ):
            missing.append("pnpm")
        if not self._find_bin(
            "tsc",
            (
                home / ".npm-global" / "bin" / "tsc",
                ctx.env.local_bin / "tsc",
                home / ".local" / "node" / "bin" / "tsc",
            ),
        ):
            missing.append("tsc")
        return missing

    def _is_installed(self, ctx: Context, key: str) -> bool:
        if key == "rust":
            return self._has_rust(ctx)
        if key == "go":
            return self._has_go(ctx)
        if key == "uv":
            return self._has_uv(ctx)
        if key == "frontend":
            return not self._frontend_missing_parts(ctx)
        return False

    # --- Module lifecycle -------------------------------------------------

    def check(self, ctx: Context) -> Tuple[bool, str]:
        """Audit installed and opted-in language toolchains on the host.

        Args:
            ctx: Shared execution context.

        Returns:
            Tuple of ``(is_synced, status_detail)``. Returns False only when an
            explicitly opted-in toolchain is missing.
        """
        installed: List[str] = []
        missing_opted_in: List[str] = []
        optional_avail: List[str] = []

        for key, pref_key, _, _ in self.ITEMS:
            if self._is_installed(ctx, key):
                installed.append(key)
                continue
            pref = ctx.get_pref(pref_key)
            if pref is True:
                missing_opted_in.append(key)
            elif pref is None:
                optional_avail.append(key)

        if missing_opted_in:
            items = ", ".join(missing_opted_in)
            return False, ctx.t(
                f"Opted-in toolchain(s) not installed: {items}",
                f"已勾选但未安装的工具链: {items}",
            )

        parts: List[str] = []
        if installed:
            parts.append(ctx.t(f"installed: {', '.join(installed)}", f"已就绪: {', '.join(installed)}"))
        if optional_avail:
            parts.append(ctx.t(f"optional: {', '.join(optional_avail)}", f"可选: {', '.join(optional_avail)}"))
        if not parts:
            return True, ctx.t("All toolchains satisfied or skipped by host preference", "全部工具链已就绪或按本机偏好跳过")
        return True, "; ".join(parts)

    def prepare(self, ctx: Context) -> None:
        """Present a single numbered multi-select prompt for undecided toolchains.

        Persists chosen installations and exclusions into ``prefs.json`` so
        subsequent updates run without re-prompting.

        Args:
            ctx: Shared execution context.
        """
        self._decisions = {}
        if os.environ.get("DOTFILES_SKIP_NETWORK") == "1":
            return

        pending_ask: List[Tuple[str, str, str, str]] = []
        installed_items: List[Tuple[str, str, str, str]] = []
        for item in self.ITEMS:
            key, pref_key, _, _ = item
            if self._is_installed(ctx, key):
                installed_items.append(item)
                continue
            saved = ctx.get_pref(pref_key)
            if isinstance(saved, bool):
                self._decisions[key] = saved
            elif ctx.assume_yes:
                self._decisions[key] = True
            else:
                pending_ask.append(item)

        if not pending_ask or ctx.dry_run or not ctx.is_interactive():
            for key, _, _, _ in pending_ask:
                self._decisions[key] = False
            return

        ctx.had_interactive_prompts = True
        print(
            f"  {colorize('[ASK]', Colors.YELLOW)}  "
            + ctx.t(
                "[toolchains] Select optional language toolchains to install on this host:",
                "[toolchains] 请选择本机需要安装的可选开发语言工具链:",
            ),
            flush=True,
        )
        for key, _, label_en, label_zh in installed_items:
            badge = colorize(ctx.t("(installed)", "（已就绪）"), Colors.GREEN)
            print(f"         {badge} {ctx.t(label_en, label_zh)}", flush=True)

        idx_map: Dict[str, Tuple[str, str]] = {}
        key_map: Dict[str, Tuple[str, str]] = {}
        for idx, (key, pref_key, label_en, label_zh) in enumerate(pending_ask, 1):
            label = ctx.t(label_en, label_zh)
            if key == "frontend":
                missing_parts = ", ".join(self._frontend_missing_parts(ctx))
                label += ctx.t(f" [missing: {missing_parts}]", f" [缺失: {missing_parts}]")
            if ctx.reconfigure:
                prev = ctx.saved_pref_raw(pref_key)
                if prev is True:
                    label += ctx.t(" (current: install)", "（当前: 安装）")
                elif prev is False:
                    label += ctx.t(" (current: skip)", "（当前: 永久跳过）")
            print(f"         [{idx}] {label}", flush=True)
            idx_map[str(idx)] = (key, pref_key)
            key_map[key] = (key, pref_key)

        prompt_line = ctx.t(
            "         Enter numbers (e.g. 1,2 / all=all & remember / n=skip once / s=always skip listed; unselected remembered as skip) (default n): ",
            "         请输入编号（如 1,2 / all=全选并记住 / n=本次跳过 / s=以下全部永久跳过；勾选编号时未选的将记住为跳过）(默认 n): ",
        )
        while True:
            try:
                raw = input(prompt_line).strip().lower()
            except EOFError:
                print()
                for key, _, _, _ in pending_ask:
                    self._decisions[key] = False
                return

            if not raw or raw in ("n", "no", "none"):
                for key, _, _, _ in pending_ask:
                    self._decisions[key] = False
                return
            if raw in ("s", "skip", "never"):
                for key, pref_key, _, _ in pending_ask:
                    ctx.set_pref(pref_key, False)
                    self._decisions[key] = False
                return
            if raw in ("a", "all"):
                for key, pref_key, _, _ in pending_ask:
                    ctx.set_pref(pref_key, True)
                    self._decisions[key] = True
                return

            tokens = [t.strip() for t in raw.replace(" ", ",").split(",") if t.strip()]
            chosen_keys = set()
            invalid: List[str] = []
            for tok in tokens:
                if tok in idx_map:
                    chosen_keys.add(idx_map[tok][0])
                elif tok in key_map:
                    chosen_keys.add(key_map[tok][0])
                else:
                    invalid.append(tok)
            if invalid or not chosen_keys:
                bad = ", ".join(invalid) if invalid else raw
                ctx.log.warn(
                    ctx.t(
                        f"Invalid option(s): {bad}. Use 1..{len(pending_ask)}, all, n, or s.",
                        f"无效选项: {bad}。请输入 1..{len(pending_ask)}（逗号分隔）、all、n 或 s。",
                    )
                )
                continue

            for key, pref_key, _, _ in pending_ask:
                want = key in chosen_keys
                ctx.set_pref(pref_key, want)
                self._decisions[key] = want
            return

    def plan_summary(self, ctx: Context) -> Optional[str]:
        chosen = [key for key, want in self._decisions.items() if want and not self._is_installed(ctx, key)]
        if not chosen:
            return None
        items = ", ".join(chosen)
        return ctx.t(
            f"install toolchain(s) (network): {items}",
            f"联网安装开发工具链: {items}",
        )

    # --- Installers -------------------------------------------------------

    @staticmethod
    def _fetch_json(url: str, timeout: int = 30) -> object:
        req = urllib.request.Request(url, headers={"User-Agent": "dotfiles-installer/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    @staticmethod
    def _sha256(path: Path) -> str:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    def _install_rust(self, ctx: Context) -> None:
        if ctx.dry_run:
            ctx.log.dry("install rustup -> ~/.cargo/bin (with rust-analyzer, --no-modify-path)")
            return
        cargo_home = ctx.env.home / ".cargo"
        rustup_home = ctx.env.home / ".rustup"
        rust_env = {
            "CARGO_HOME": str(cargo_home),
            "RUSTUP_HOME": str(rustup_home),
            "PATH": f"{cargo_home / 'bin'}:{os.environ.get('PATH', '')}",
        }
        existing_rustup = cargo_home / "bin" / "rustup"
        if existing_rustup.is_file() and os.access(existing_rustup, os.X_OK):
            ctx.log.info(
                ctx.t(
                    "Detected existing rustup; installing stable toolchain & rust-analyzer ...",
                    "检测到已有 rustup，正在补装 stable 工具链与 rust-analyzer...",
                )
            )
            ctx.run_cmd([str(existing_rustup), "toolchain", "install", "stable", "--component", "rust-analyzer"], env_extra=rust_env)
            ctx.run_cmd([str(existing_rustup), "default", "stable"], env_extra=rust_env)
        else:
            rust_targets = {
                ("linux", "x86_64"): "x86_64-unknown-linux-gnu",
                ("linux", "arm64"): "aarch64-unknown-linux-gnu",
                ("darwin", "x86_64"): "x86_64-apple-darwin",
                ("darwin", "arm64"): "aarch64-apple-darwin",
            }
            triple = rust_targets.get((ctx.env.os_name, ctx.env.arch))
            with tempfile.TemporaryDirectory() as tmp:
                if triple:
                    installer_bin = Path(tmp) / "rustup-init"
                    url = f"https://static.rust-lang.org/rustup/dist/{triple}/rustup-init"
                    ctx.log.info(
                        ctx.t(
                            f"[1/2] Downloading rustup-init ({triple}) ...",
                            f"[1/2] 正在下载 rustup-init ({triple})...",
                        )
                    )
                    ctx.fetch_file(url, installer_bin, timeout=180, label="rustup-init")
                    installer_bin.chmod(installer_bin.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
                    ctx.log.info(
                        ctx.t(
                            "[2/2] Installing Rust stable toolchain & rust-analyzer ...",
                            "[2/2] 正在安装 Rust stable 工具链与 rust-analyzer...",
                        )
                    )
                    ctx.run_cmd(
                        [str(installer_bin), "-y", "--no-modify-path", "--default-toolchain", "stable", "--component", "rust-analyzer"],
                        env_extra=rust_env,
                    )
                else:
                    installer = Path(tmp) / "rustup-init.sh"
                    ctx.log.info(ctx.t("[1/2] Downloading rustup installer ...", "[1/2] 正在下载 rustup 安装脚本..."))
                    ctx.fetch_file("https://sh.rustup.rs", installer, timeout=60, label="rustup-init.sh")
                    ctx.log.info(
                        ctx.t(
                            "[2/2] Running rustup (rustc, cargo, rust-analyzer) ...",
                            "[2/2] 正在安装 Rust 工具链（rustc、cargo、rust-analyzer）...",
                        )
                    )
                    ctx.run_cmd(
                        ["sh", str(installer), "-y", "--no-modify-path", "--default-toolchain", "stable", "--component", "rust-analyzer"],
                        env_extra=rust_env,
                    )
        ctx.log.ok(ctx.t("Installed Rust toolchain into ~/.cargo/bin", "已安装 Rust 工具链到 ~/.cargo/bin"))

    def _install_go(self, ctx: Context) -> None:
        go_os = ctx.env.os_name
        go_arch = "amd64" if ctx.env.arch == "x86_64" else ("arm64" if ctx.env.arch == "arm64" else ctx.env.arch)
        dest = ctx.env.home / ".local" / "go"
        if ctx.dry_run:
            ctx.log.dry(f"download latest stable Go ({go_os}/{go_arch}) -> {dest}")
            return

        ctx.log.info(ctx.t("[1/4] Querying latest stable Go release ...", "[1/4] 正在查询 Go 最新稳定版本..."))
        releases = self._fetch_json("https://go.dev/dl/?mode=json", timeout=30)
        if not isinstance(releases, list):
            raise RuntimeError("Unexpected response from go.dev/dl/?mode=json")
        chosen_file = None
        for rel in releases:
            if not isinstance(rel, dict) or not rel.get("stable"):
                continue
            for f in rel.get("files", []):
                if f.get("kind") == "archive" and f.get("os") == go_os and f.get("arch") == go_arch:
                    chosen_file = f
                    break
            if chosen_file:
                break
        if not chosen_file:
            raise RuntimeError(f"No official Go binary found for {go_os}/{go_arch}")

        filename = chosen_file["filename"]
        expected_sha = chosen_file.get("sha256", "")
        url = f"https://go.dev/dl/{filename}"

        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / filename
            ctx.log.info(ctx.t(f"[2/4] Downloading {filename} ...", f"[2/4] 正在下载 {filename} ..."))
            ctx.fetch_file(url, archive, timeout=180, label=filename)
            if expected_sha:
                ctx.log.info(ctx.t("[3/4] Verifying SHA-256 & extracting Go ...", "[3/4] 正在校验 SHA-256 并解压 Go..."))
                actual_sha = self._sha256(archive)
                if actual_sha != expected_sha:
                    raise RuntimeError(f"SHA256 mismatch for {filename}: expected {expected_sha}, got {actual_sha}")
            else:
                ctx.log.info(ctx.t("[3/4] Extracting Go ...", "[3/4] 正在解压 Go..."))

            extract_dir = Path(tmp) / "extract"
            extract_dir.mkdir(parents=True, exist_ok=True)
            with tarfile.open(archive, "r:*") as tf:
                safe_extract_tar(tf, extract_dir)
            extracted_go = extract_dir / "go"
            if not (extracted_go / "bin" / "go").is_file():
                raise RuntimeError(f"Unexpected Go tarball layout: {filename}")

            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists() or dest.is_symlink():
                shutil.rmtree(dest) if dest.is_dir() and not dest.is_symlink() else dest.unlink()
            shutil.move(str(extracted_go), str(dest))
        ctx.log.ok(ctx.t(f"Installed Go ({filename}) -> {dest}", f"已安装 Go ({filename}) -> {dest}"))

        go_bin = dest / "bin" / "go"
        gopath = ctx.env.home / "go"
        gobin = gopath / "bin"
        if not (gobin / "gopls").is_file() and not shutil.which("gopls"):
            try:
                ctx.log.info(ctx.t("[4/4] Installing gopls (Go language server) ...", "[4/4] 正在安装 gopls（Go 语言服务）..."))
                ctx.run_cmd(
                    [str(go_bin), "install", "golang.org/x/tools/gopls@latest"],
                    env_extra={
                        "GOPATH": str(gopath),
                        "GOBIN": str(gobin),
                        "PATH": f"{dest / 'bin'}:{gobin}:{os.environ.get('PATH', '')}",
                    },
                )
                ctx.log.ok(ctx.t(f"Installed gopls -> {gobin / 'gopls'}", f"已安装 gopls -> {gobin / 'gopls'}"))
            except Exception as exc:
                ctx.warn(ctx.t(f"Failed to install gopls: {exc}", f"安装 gopls 失败: {exc}"))

    def _install_uv(self, ctx: Context) -> None:
        if ctx.dry_run:
            ctx.log.dry(f"install uv -> {ctx.env.local_bin / 'uv'} (UV_NO_MODIFY_PATH=1)")
            return
        ctx.env.local_bin.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            installer = Path(tmp) / "uv-install.sh"
            ctx.log.info(ctx.t("[1/2] Downloading uv installer ...", "[1/2] 正在下载 uv 安装脚本..."))
            ctx.fetch_file("https://astral.sh/uv/install.sh", installer, timeout=60, label="uv-install.sh")
            ctx.log.info(ctx.t("[2/2] Installing uv binary ...", "[2/2] 正在安装 uv 二进制..."))
            ctx.run_cmd(
                ["sh", str(installer)],
                env_extra={
                    "UV_NO_MODIFY_PATH": "1",
                    "UV_INSTALL_DIR": str(ctx.env.local_bin),
                },
            )
        ctx.log.ok(ctx.t(f"Installed uv -> {ctx.env.local_bin / 'uv'}", f"已安装 uv -> {ctx.env.local_bin / 'uv'}"))

    def _install_node_lts(self, ctx: Context) -> Path:
        node_os = ctx.env.os_name
        node_arch = "x64" if ctx.env.arch == "x86_64" else ("arm64" if ctx.env.arch == "arm64" else ctx.env.arch)
        dest = ctx.env.home / ".local" / "node"

        index = self._fetch_json("https://nodejs.org/dist/index.json", timeout=30)
        if not isinstance(index, list):
            raise RuntimeError("Unexpected response from nodejs.org/dist/index.json")
        lts_ver = None
        for entry in index:
            if isinstance(entry, dict) and entry.get("lts"):
                lts_ver = entry.get("version")
                break
        if not lts_ver:
            raise RuntimeError("No LTS Node.js release found")

        stem = f"node-{lts_ver}-{node_os}-{node_arch}"
        filename = f"{stem}.tar.gz"
        url = f"https://nodejs.org/dist/{lts_ver}/{filename}"

        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / filename
            ctx.log.info(ctx.t(f"Downloading Node.js LTS {filename} ...", f"正在下载 Node.js LTS {filename} ..."))
            ctx.fetch_file(url, archive, timeout=180)
            extract_dir = Path(tmp) / "extract"
            extract_dir.mkdir(parents=True, exist_ok=True)
            with tarfile.open(archive, "r:gz") as tf:
                safe_extract_tar(tf, extract_dir)
            extracted = extract_dir / stem
            if not (extracted / "bin" / "node").is_file():
                raise RuntimeError(f"Unexpected Node tarball layout: {filename}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists() or dest.is_symlink():
                shutil.rmtree(dest) if dest.is_dir() and not dest.is_symlink() else dest.unlink()
            shutil.move(str(extracted), str(dest))
        ctx.log.ok(ctx.t(f"Installed Node.js LTS ({lts_ver}) -> {dest}", f"已安装 Node.js LTS ({lts_ver}) -> {dest}"))
        return dest

    def _install_frontend(self, ctx: Context) -> None:
        missing = self._frontend_missing_parts(ctx)
        if not missing:
            ctx.log.skip(ctx.t("Frontend toolchain already ready", "前端工具链已就绪"))
            return
        if ctx.dry_run:
            ctx.log.dry(f"install frontend toolchain components: {', '.join(missing)}")
            return

        home = ctx.env.home
        node_dir = home / ".local" / "node"
        if "node" in missing:
            self._install_node_lts(ctx)

        extra_path_dirs = [str(ctx.env.local_bin), str(home / ".npm-global" / "bin")]
        if (node_dir / "bin").is_dir():
            extra_path_dirs.insert(0, str(node_dir / "bin"))
        env_extra = {"PATH": ":".join(extra_path_dirs + [os.environ.get("PATH", "")])}

        npm_bin = self._find_bin("npm", (node_dir / "bin" / "npm",))
        corepack_bin = self._find_bin("corepack", (node_dir / "bin" / "corepack",))
        npm_prefix = home / ".npm-global"

        if "pnpm" in missing:
            ctx.log.info(ctx.t("Enabling pnpm & yarn ...", "正在启用 pnpm 与 yarn ..."))
            ctx.env.local_bin.mkdir(parents=True, exist_ok=True)
            if corepack_bin:
                ctx.run_cmd(
                    [corepack_bin, "enable", "--install-directory", str(ctx.env.local_bin), "pnpm", "yarn"],
                    env_extra=env_extra,
                )
                ctx.log.ok(
                    ctx.t(
                        f"Enabled pnpm & yarn via corepack -> {ctx.env.local_bin}",
                        f"已通过 corepack 启用 pnpm 与 yarn -> {ctx.env.local_bin}",
                    )
                )
            elif npm_bin:
                npm_prefix.mkdir(parents=True, exist_ok=True)
                ctx.run_cmd([npm_bin, "install", "-g", "--prefix", str(npm_prefix), "pnpm"], env_extra=env_extra)
                ctx.log.ok(ctx.t(f"Installed pnpm -> {npm_prefix / 'bin'}", f"已安装 pnpm -> {npm_prefix / 'bin'}"))
            else:
                ctx.warn(ctx.t("Neither corepack nor npm found; cannot install pnpm", "未找到 corepack 或 npm，无法安装 pnpm"))

        if "tsc" in missing:
            if npm_bin:
                ctx.log.info(ctx.t("Installing TypeScript (tsc) via npm ...", "正在通过 npm 安装 TypeScript (tsc) ..."))
                npm_prefix.mkdir(parents=True, exist_ok=True)
                ctx.run_cmd([npm_bin, "install", "-g", "--prefix", str(npm_prefix), "typescript"], env_extra=env_extra)
                ctx.log.ok(
                    ctx.t(
                        f"Installed TypeScript (tsc) -> {npm_prefix / 'bin'}",
                        f"已安装 TypeScript (tsc) -> {npm_prefix / 'bin'}",
                    )
                )
            else:
                ctx.warn(ctx.t("npm not found; cannot install typescript", "未找到 npm，无法安装 typescript"))

    def apply(self, ctx: Context) -> None:
        """Install all opted-in missing toolchains into user-space directories.

        Args:
            ctx: Shared execution context.
        """
        if os.environ.get("DOTFILES_SKIP_NETWORK") == "1":
            ctx.log.skip(
                ctx.t(
                    "DOTFILES_SKIP_NETWORK=1, skipping online toolchain installs",
                    "DOTFILES_SKIP_NETWORK=1，跳过开发工具链在线安装",
                )
            )
            return

        if not self._decisions:
            self.prepare(ctx)

        installers = {
            "rust": self._install_rust,
            "go": self._install_go,
            "uv": self._install_uv,
            "frontend": self._install_frontend,
        }

        for key, pref_key, label_en, label_zh in self.ITEMS:
            if self._is_installed(ctx, key):
                ctx.log.skip(ctx.t(f"Toolchain already ready: {key}", f"工具链已就绪: {key}"))
                continue
            if not self._decisions.get(key, False):
                if ctx.get_pref(pref_key) is False:
                    ctx.log.skip(
                        ctx.t(
                            f"{key} skipped by host preference (use --reconfigure to enable)",
                            f"已按本机偏好跳过 {key}（可用 --reconfigure 重新开启）",
                        )
                    )
                else:
                    ctx.log.skip(
                        ctx.t(
                            f"Skipped optional toolchain: {label_en}",
                            f"已跳过可选工具链: {label_zh}",
                        )
                    )
                continue
            try:
                installers[key](ctx)
            except Exception as exc:
                ctx.warn(
                    ctx.t(
                        f"Failed to install {key}: {exc}",
                        f"安装 {key} 失败: {exc}",
                    )
                )
