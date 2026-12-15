#!/usr/bin/env python3
"""Personal dotfiles orchestrator (Python >= 3.8, standard library only).

Usage:
  ./run.py                         # Interactive menu (fishros style)
  ./run.py --profile cli           # Core cross-Unix CLI + shell + tmux + vim + git
  ./run.py --profile desktop       # Core + IDE + desktop apps + GNOME + curated packages
  ./run.py --only vim,tmux,git     # Specific modules (dependencies resolved automatically)
  ./run.py --check                 # Read-only status audit against current environment
  ./run.py --update                # Re-apply matching profile (cli/desktop) from local repo (never runs git pull)
  ./run.py --pull                  # Fast-forward git pull this repo only (dirty-tree guarded)
  ./run.py --pull --update         # Explicitly pull latest repo first, then re-apply matching profile
  ./run.py --dry-run --profile cli # Preview every action with zero disk writes
  ./run.py --snapshot              # Export live IDE/GNOME lists & dconf into configs/ + secret scan
  ./run.py --scan-secrets          # Run static secret/IP/path hygiene scan on repo
"""

import argparse
import importlib
import inspect
import os
import pkgutil
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set

REPO_ROOT = Path(__file__).resolve().parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.base import (
    Colors,
    Context,
    EnvInfo,
    Logger,
    ModuleBase,
    SecretScanner,
    colorize,
    detect_lang,
    pad_display,
    tr,
)


PROFILES: Dict[str, Sequence[str]] = {
    "cli": ("core", "packages"),
    "desktop": ("core", "desktop", "packages"),
    "all": ("core", "desktop", "packages", "system"),
}

CATEGORY_LABELS = {
    "core": ("Core (Cross-Platform Linux/Unix)", "核心层 (跨 Linux/Unix 通用)"),
    "desktop": ("Desktop & IDE (Linux Desktop)", "桌面 & IDE 层 (Linux 桌面)"),
    "packages": ("Curated Packages (On-Demand)", "软件清单层 (按需安装)"),
    "system": ("System Helpers (Requires sudo, Opt-In)", "系统底层 (需 sudo，默认跳过)"),
}


def discover_modules() -> List[ModuleBase]:
    """Dynamically discover and instantiate all ``ModuleBase`` plugins.

    Scans ``modules/`` via ``pkgutil`` and sorts discovered modules by
    ``(order, id)`` so execution order stays deterministic.

    Returns:
        Ordered list of instantiated module objects.
    """
    import modules  # type: ignore

    found: List[ModuleBase] = []
    for _, mod_name, _ in sorted(pkgutil.iter_modules(modules.__path__)):
        if mod_name.startswith("_"):
            continue
        mod = importlib.import_module(f"modules.{mod_name}")
        for _, obj in inspect.getmembers(mod, inspect.isclass):
            if issubclass(obj, ModuleBase) and obj is not ModuleBase and obj.id:
                found.append(obj())
    found.sort(key=lambda m: (m.order, m.id))
    return found


def is_desktop_host(env: EnvInfo) -> bool:
    """Return True when running on a Linux/macOS desktop workstation rather than a headless server."""
    return env.has_desktop_session or (
        bool(env.gnome_major) and os.environ.get("DOTFILES_SIMULATE_DESKTOP") != "0"
    )


def resolve_selection(
    all_modules: Sequence[ModuleBase],
    requested_ids: Sequence[str],
    include_deps: bool = True,
) -> List[ModuleBase]:
    """Resolve requested module IDs into a topologically sorted execution list.

    Args:
        all_modules: Full catalog of discovered modules.
        requested_ids: User-selected module IDs.
        include_deps: If True, recursively include each module's ``deps``.

    Returns:
        Deduplicated list of modules with dependencies ordered first.

    Raises:
        ValueError: If any requested ID does not exist.
        RuntimeError: If a dependency is missing or forms a cycle.
    """
    by_id: Dict[str, ModuleBase] = {m.id: m for m in all_modules}
    unknown = [mid for mid in requested_ids if mid not in by_id]
    if unknown:
        raise ValueError(f"Unknown module(s): {', '.join(unknown)}. Available: {', '.join(by_id)}")

    ordered: List[ModuleBase] = []
    visiting: Set[str] = set()
    visited: Set[str] = set()

    def visit(mid: str) -> None:
        if mid in visited:
            return
        if mid in visiting:
            raise RuntimeError(f"Circular module dependency involving '{mid}'")
        visiting.add(mid)
        mod = by_id[mid]
        if include_deps:
            for dep in mod.deps:
                if dep not in by_id:
                    raise RuntimeError(f"Module '{mid}' depends on missing module '{dep}'")
                visit(dep)
        visiting.remove(mid)
        visited.add(mid)
        ordered.append(mod)

    for mid in requested_ids:
        visit(mid)
    return ordered


def interactive_select(all_modules: Sequence[ModuleBase], ctx: Context) -> Optional[List[str]]:
    """Render a clean numbered interactive menu inspired by fishros/install."""
    print(colorize("\n╔══════════════════════════════════════════════════════════╗", Colors.CYAN))
    print(colorize("║        Personal Dotfiles & Environment Manager          ║", Colors.CYAN + Colors.BOLD))
    print(colorize("╚══════════════════════════════════════════════════════════╝", Colors.CYAN))
    print(f"{ctx.t('Environment', '环境探测')}: {colorize(ctx.env.summary(), Colors.DIM)}\n")

    print(colorize(ctx.t("Quick Profiles:", "快捷方案:"), Colors.BOLD))
    print(ctx.t(
        "  [c]  CLI Core Suite   (shell / cli / tmux / vim / git / toolchains / packages)",
        "  [c]  CLI 核心套件   (shell / cli / tmux / vim / git / 工具链 / 基础软件包)",
    ))
    print(ctx.t(
        "  [d]  Full Desktop     (core + IDE + desktop apps + GNOME + curated packages)",
        "  [d]  完整桌面套件   (核心 + IDE + 桌面应用 + GNOME 美化 + 软件清单)",
    ))
    print(ctx.t(
        "  [k]  Status Check     (read-only audit against current host, zero writes)",
        "  [k]  只读状态体检   (检查当前机器与仓库差异，不改任何文件)",
    ))
    print(ctx.t(
        "  [s]  Reverse Snapshot (export extensions & sanitized dconf + secret scan)",
        "  [s]  反向快照       (导出扩展清单 & 精选 dconf 并做脱敏扫描)",
    ))
    print()

    idx_map: Dict[str, str] = {}
    counter = 1
    desktop_host = is_desktop_host(ctx.env)
    for cat in ("core", "desktop", "packages", "system"):
        cat_mods = [m for m in all_modules if m.category == cat]
        if not cat_mods:
            continue
        en_lbl, zh_lbl = CATEGORY_LABELS.get(cat, (cat, cat))
        print(colorize(f"── {ctx.t(en_lbl, zh_lbl)} ──", Colors.BLUE + Colors.BOLD))
        for m in cat_mods:
            if cat == "desktop" and not desktop_host:
                badge = colorize(ctx.t("DESKTOP", "仅桌面"), Colors.DIM)
            else:
                ok, _ = m.check(ctx)
                badge = colorize("OK", Colors.GREEN) if ok else colorize(ctx.t("PENDING", "待同步"), Colors.YELLOW)
            deps_note = ctx.t(f" (deps: {','.join(m.deps)})", f" (依赖: {','.join(m.deps)})") if m.deps else ""
            m_name = pad_display(m.display_name(ctx.lang), 22)
            m_desc = m.display_description(ctx.lang)
            print(f"  [{counter:2d}] {m.id:<10} {m_name} [{pad_display(badge, 7)}] {m_desc}{deps_note}")
            idx_map[str(counter)] = m.id
            counter += 1
        print()

    prompt_msg = ctx.t(
        "Select option (e.g. c / d / k / s / 1,3,4 / q to quit): ",
        "请输入选项（如 c / d / k / s / 1,3,4 / q 退出）: ",
    )
    while True:
        try:
            raw = input(prompt_msg).strip().lower()
        except EOFError:
            print()
            return None
        if not raw or raw == "q":
            return None
        if raw == "c":
            return [m.id for m in all_modules if m.category in PROFILES["cli"]]
        if raw == "d":
            return [m.id for m in all_modules if m.category in PROFILES["desktop"]]
        if raw == "k":
            return ["__CHECK__"]
        if raw == "s":
            return ["__SNAPSHOT__"]

        chosen: List[str] = []
        invalid: List[str] = []
        for token in raw.replace(" ", ",").split(","):
            token = token.strip()
            if not token:
                continue
            if token in idx_map:
                chosen.append(idx_map[token])
            elif any(m.id == token for m in all_modules):
                chosen.append(token)
            else:
                invalid.append(token)
        if invalid or not chosen:
            bad = ", ".join(invalid) if invalid else raw
            ctx.log.warn(
                ctx.t(
                    f"Invalid option(s): {bad}. Try c / d / k / s / 1..{counter - 1} / q.",
                    f"无效选项: {bad}。请输入 c / d / k / s / 1..{counter - 1} 或 q 退出。",
                )
            )
            continue
        return chosen


def run_check(selected: Sequence[ModuleBase], ctx: Context) -> int:
    """Run read-only status checks across selected modules.

    Args:
        selected: Modules to audit.
        ctx: Shared execution context.

    Returns:
        Process exit code (``0`` on completed audit).
    """
    ctx.log.header(f"{ctx.t('Read-Only Status Check', '只读状态体检')} ({ctx.env.summary()})")
    unsynced = 0
    for mod in selected:
        m_name = mod.display_name(ctx.lang)
        applicable, reason = mod.is_applicable(ctx)
        if not applicable:
            ctx.log.skip(f"{mod.id:<10} ({m_name}) — {reason}")
            continue
        ok, detail = mod.check(ctx)
        if ok:
            ctx.log.ok(f"{mod.id:<10} ({m_name}) — {detail}")
        else:
            unsynced += 1
            ctx.log.warn(f"{mod.id:<10} ({m_name}) — {detail}")
    print()
    if unsynced == 0:
        ctx.log.ok(ctx.t("All selected modules are synced.", "所有选中模块均已对齐。"))
    else:
        ctx.log.info(
            ctx.t(
                f"{unsynced} module(s) pending sync (read-only check; no files modified).",
                f"共 {unsynced} 个模块待同步（只读检查，未修改任何文件）。",
            )
        )
    return 0


def run_apply(selected: Sequence[ModuleBase], ctx: Context) -> int:
    """Execute Plan-and-Apply across selected modules with rollback generation.

    Phase 1 runs ``check()`` and ``prepare()`` across all modules to gather any
    undecided per-host preferences and preview pending actions before touching
    disk. Phase 2 applies changes, runs ``verify()``, and writes ``restore.sh``
    whenever backups were created.

    Args:
        selected: Ordered modules to apply.
        ctx: Shared execution context.

    Returns:
        ``0`` on success (or user cancellation), ``1`` if any module failed.
    """
    # Phase 1: Plan & collect any undecided per-machine preferences BEFORE touching disk
    planned_items: List[tuple] = []
    for mod in selected:
        applicable, _ = mod.is_applicable(ctx)
        if not applicable:
            continue
        synced, detail = mod.check(ctx)
        mod.prepare(ctx)
        extra = mod.plan_summary(ctx)
        if not synced or extra:
            parts = []
            if not synced:
                parts.append(detail)
            if extra:
                parts.append(extra)
            planned_items.append((mod.id, mod.display_name(ctx.lang), "; ".join(parts)))

    if planned_items and not ctx.dry_run:
        ctx.log.header(
            ctx.t(
                f"Execution Plan ({len(planned_items)} module(s) with pending actions)",
                f"变更计划预览（共 {len(planned_items)} 个模块有待执行项）",
            )
        )
        for mid, mname, note in planned_items:
            ctx.log.info(f"{mid:<10} ({mname}) — {note}")
        need_confirm = (not ctx.is_update) or ctx.had_interactive_prompts or ctx.reconfigure
        if need_confirm and ctx.is_interactive() and not ctx.assume_yes:
            if not ctx.confirm(ctx.t("Proceed with these changes?", "确认执行以上变更？"), default=True):
                ctx.log.info(ctx.t("Cancelled by user (no files modified).", "已取消执行（未修改任何文件）。"))
                return 0

    mode = ctx.t("DRY-RUN Preview", "DRY-RUN 预览") if ctx.dry_run else ctx.t("Applying Configuration", "应用配置")
    ctx.log.header(f"{mode} ({ctx.env.summary()})")

    failures: List[str] = []
    for mod in selected:
        ctx.log.header(f"[{mod.id}] {mod.display_name(ctx.lang)}")
        applicable, reason = mod.is_applicable(ctx)
        if not applicable:
            ctx.log.skip(reason)
            continue
        try:
            mod.apply(ctx)
            if not ctx.dry_run:
                ok, detail = mod.verify(ctx)
                if ok:
                    ctx.log.ok(f"verify: {detail}")
                else:
                    ctx.warn(ctx.t(f"[{mod.id}] verify incomplete: {detail}", f"[{mod.id}] verify 未完全满足: {detail}"))
        except Exception as exc:
            ctx.log.err(ctx.t(f"[{mod.id}] failed: {exc}", f"[{mod.id}] 执行失败: {exc}"))
            failures.append(f"{mod.id}: {exc}")

    restore_script = ctx.backup.write_restore_script()
    print()
    ctx.log.header(ctx.t("Summary", "执行摘要"))
    if restore_script:
        ctx.log.info(f"{ctx.t('Backup directory', '本次备份目录')}: {ctx.backup.root}")
        ctx.log.info(f"{ctx.t('Rollback script', '一键回滚脚本')}: {restore_script}")
    if ctx.warnings:
        ctx.log.warn(ctx.t(f"{len(ctx.warnings)} non-blocking warning(s):", f"共 {len(ctx.warnings)} 条非阻断警告:"))
        for w in ctx.warnings:
            print(f"    - {w}")
    if failures:
        ctx.log.err(ctx.t(f"{len(failures)} module(s) failed:", f"共 {len(failures)} 个模块失败:"))
        for f in failures:
            print(f"    - {f}")
        return 1
    ctx.log.ok(ctx.t("All done.", "全部完成。"))
    return 0


def run_snapshot(selected: Sequence[ModuleBase], ctx: Context) -> int:
    """Reverse-export live host configs into ``configs/`` and run secret audit.

    Args:
        selected: Modules whose ``snapshot()`` hooks should run.
        ctx: Shared execution context.

    Returns:
        ``0`` if the post-snapshot secret scan is clean, ``2`` on findings.
    """
    ctx.log.header(ctx.t("Reverse Snapshot: Export Live Configs", "反向快照：从当前环境导出配置清单"))
    updated: List[str] = []
    for mod in selected:
        try:
            files = mod.snapshot(ctx)
            for f in files:
                updated.append(f)
                ctx.log.ok(f"[{mod.id}] updated {f}")
        except Exception as exc:
            ctx.warn(ctx.t(f"[{mod.id}] snapshot skipped: {exc}", f"[{mod.id}] snapshot 跳过: {exc}"))

    ctx.log.header(ctx.t("Secret & Hardcoded-Path Audit", "敏感信息与硬编码路径自检"))
    findings = SecretScanner.scan_directory(ctx.repo_root)
    if findings:
        ctx.log.err(
            ctx.t(
                f"Found {len(findings)} potential secret(s) or hardcoded path(s); clean up before committing:",
                f"发现 {len(findings)} 处疑似敏感信息或硬编码路径，请清理后再提交:",
            )
        )
        for item in findings:
            print(f"    - {item}")
        return 2
    ctx.log.ok(
        ctx.t(
            f"Scan passed ({len(updated)} item(s) updated, 0 leaks).",
            f"扫描通过（本次快照更新 {len(updated)} 项，0 敏感信息泄漏）。",
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser for ``run.py``.

    Returns:
        Configured ``argparse.ArgumentParser`` instance.
    """
    p = argparse.ArgumentParser(
        description="Personal dotfiles & environment manager (zero-dependency Python 3)"
    )
    p.add_argument("--profile", choices=tuple(PROFILES.keys()), help="Install profile: cli | desktop | all")
    p.add_argument("--only", help="Comma-separated module IDs (e.g. shell,tmux,vim)")
    p.add_argument("--skip-deps", action="store_true", help="Do not auto-include module dependencies")
    p.add_argument("--with-system", action="store_true", help="Include privileged system/ modules")
    p.add_argument("--pull", action="store_true", help="Explicitly run git pull --ff-only on this repo before applying (or standalone)")
    p.add_argument("--update", action="store_true", help="Re-apply matching profile (cli/desktop) from current local repo without running git pull")
    p.add_argument("--check", action="store_true", help="Read-only status check")
    p.add_argument("--dry-run", action="store_true", help="Preview changes without modifying anything")
    p.add_argument("--snapshot", action="store_true", help="Export live lists/dconf back to configs/")
    p.add_argument("--scan-secrets", action="store_true", help="Scan repo for secrets/private IPs/hardcoded paths")
    p.add_argument("--no-sudo", action="store_true", help="Skip all commands requiring sudo")
    p.add_argument("-y", "--yes", action="store_true", help="Auto-confirm prompts and optional installs")
    p.add_argument("--reconfigure", action="store_true", help="Re-prompt saved per-machine preferences (~/.config/dotfiles/prefs.json)")
    p.add_argument("--assets-tar", type=Path, help="Offline tar.gz bundle for fonts/themes/CLI binaries")
    p.add_argument("--gh-proxy", default=os.environ.get("GH_PROXY", ""), help="Optional GitHub mirror prefix")
    p.add_argument("--lang", choices=("en", "zh"), default=None, help="Output language: en | zh (auto-detected by default)")
    p.add_argument("--list", action="store_true", help="List all discovered modules")
    p.add_argument("-v", "--verbose", action="store_true", help="Verbose debug logging")
    return p


def run_git_pull(ctx: Context, orig_argv: Optional[Sequence[str]], should_reexec: bool) -> int:
    """Fast-forward pull the repository and optionally re-exec ``run.py``.

    Refuses to pull when the working tree has uncommitted changes. When
    ``HEAD`` advances and ``should_reexec`` is True, replaces the current
    process via ``os.execve`` so newly pulled code executes immediately.

    Args:
        ctx: Shared execution context.
        orig_argv: Original CLI arguments (used when re-executing).
        should_reexec: Whether to re-exec into the updated ``run.py``.

    Returns:
        ``0`` on success or clean dry-run, ``1`` on git error or dirty tree.
    """
    if os.environ.get("DOTFILES_PULLED") == "1":
        return 0
    if not shutil.which("git"):
        ctx.log.err(ctx.t("git not found; cannot run --pull.", "未找到 git，无法执行 --pull。"))
        return 1
    if not (REPO_ROOT / ".git").exists():
        ctx.log.err(ctx.t(f"Not a git repository: {REPO_ROOT}", f"当前目录不是 git 仓库: {REPO_ROOT}"))
        return 1

    ctx.log.header(ctx.t("Pulling Dotfiles Repository", "拉取 Dotfiles 仓库更新"))
    st = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "status", "--porcelain"],
        capture_output=True,
        text=True,
    )
    if st.returncode != 0:
        ctx.log.err(st.stderr.strip() or "git status failed")
        return 1
    if st.stdout.strip():
        ctx.log.err(
            ctx.t(
                "Working tree has uncommitted changes; commit or stash them before running --pull.",
                "仓库存在未提交的本地修改，请先 commit 或 stash 后再执行 --pull。",
            )
        )
        return 1

    if ctx.dry_run:
        ctx.log.dry(f"git -C {REPO_ROOT} pull --ff-only")
        return 0

    old_head = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
    ).stdout.strip()

    pull = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "pull", "--ff-only"],
        capture_output=True,
        text=True,
    )
    if pull.returncode != 0:
        ctx.log.err(
            ctx.t(
                f"git pull --ff-only failed:\n{(pull.stderr or pull.stdout).strip()}",
                f"git pull --ff-only 失败:\n{(pull.stderr or pull.stdout).strip()}",
            )
        )
        return 1

    new_head = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
    ).stdout.strip()

    if new_head and new_head != old_head:
        ctx.log.ok(ctx.t(f"Updated {old_head[:7]} -> {new_head[:7]}", f"已更新 {old_head[:7]} -> {new_head[:7]}"))
        log_out = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "log", "--oneline", f"{old_head}..{new_head}"],
            capture_output=True,
            text=True,
        ).stdout.strip()
        if log_out:
            for line in log_out.splitlines()[:10]:
                print(f"    {line}")
        if should_reexec:
            sys.stdout.flush()
            sys.stderr.flush()
            reexec_env = os.environ.copy()
            reexec_env["DOTFILES_PULLED"] = "1"
            reexec_args = list(orig_argv) if orig_argv is not None else sys.argv[1:]
            os.execve(sys.executable, [sys.executable, str(REPO_ROOT / "run.py")] + reexec_args, reexec_env)
    else:
        ctx.log.skip(ctx.t(f"Repository already up to date ({old_head[:7]})", f"仓库已是最新版本 ({old_head[:7]})"))
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entrypoint for the dotfiles manager.

    Args:
        argv: Optional argument list; defaults to ``sys.argv[1:]``.

    Returns:
        Process exit status code.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    lang = detect_lang(args.lang)

    # Guard against accidental `sudo ./run.py` which corrupts $HOME ownership & D-Bus
    if hasattr(os, "geteuid") and os.geteuid() == 0 and os.environ.get("DOTFILES_ALLOW_ROOT") != "1":
        print(
            tr(
                lang,
                "[ERR] Do not run run.py with sudo (it corrupts $HOME ownership and breaks D-Bus). "
                "Run ./run.py as a normal user; privileged steps invoke sudo internally.",
                "[ERR] 禁止使用 sudo 运行 run.py（会导致 $HOME 属主错乱和 D-Bus 失效）。"
                "请直接以普通用户运行 ./run.py，必要步骤内部会自动调用 sudo。",
            ),
            file=sys.stderr,
        )
        return 1

    log = Logger(verbose=args.verbose)
    env = EnvInfo()
    ctx = Context(
        env=env,
        log=log,
        dry_run=args.dry_run,
        no_sudo=args.no_sudo,
        assets_tar=args.assets_tar,
        gh_proxy=args.gh_proxy,
        repo_root=REPO_ROOT,
        lang=lang,
        assume_yes=args.yes,
        reconfigure=args.reconfigure,
        is_update=args.update,
    )

    if args.scan_secrets:
        findings = SecretScanner.scan_directory(REPO_ROOT)
        if findings:
            log.err(
                ctx.t(
                    f"Found {len(findings)} potential secret(s) or hardcoded path(s):",
                    f"发现 {len(findings)} 处疑似敏感信息或硬编码路径:",
                )
            )
            for item in findings:
                print(f"  - {item}")
            return 2
        log.ok(ctx.t("Secret & hardcoded-path scan passed (0 issues).", "仓库脱敏扫描通过（0 风险）。"))
        return 0

    if args.pull:
        has_followup = bool(args.update or args.only or args.profile or args.check or args.snapshot or args.list)
        rc = run_git_pull(ctx, argv, should_reexec=has_followup)
        if rc != 0 or not has_followup:
            return rc

    all_modules = discover_modules()

    if args.list:
        for m in all_modules:
            m_name = pad_display(m.display_name(ctx.lang), 22)
            print(f"{m.id:<10} [{m.category:<8}] {m_name} deps={','.join(m.deps) or '-'}")
        return 0

    if args.only:
        req = [x.strip() for x in args.only.split(",") if x.strip()]
        selected = resolve_selection(all_modules, req, include_deps=not args.skip_deps)
    elif args.profile:
        cats = set(PROFILES[args.profile])
        if args.with_system:
            cats.add("system")
        req = [m.id for m in all_modules if m.category in cats]
        selected = resolve_selection(all_modules, req, include_deps=not args.skip_deps)
    elif args.update and not (args.check or args.snapshot):
        auto_prof = "desktop" if is_desktop_host(env) else "cli"
        log.info(
            ctx.t(
                f"--update auto-selected profile: {auto_prof}",
                f"--update 自动选择同步方案: {auto_prof}",
            )
        )
        cats = set(PROFILES[auto_prof])
        if args.with_system:
            cats.add("system")
        req = [m.id for m in all_modules if m.category in cats]
        selected = resolve_selection(all_modules, req, include_deps=not args.skip_deps)
    elif args.check:
        auto_prof = "desktop" if is_desktop_host(env) else "cli"
        cats = set(PROFILES[auto_prof])
        if args.with_system:
            cats.add("system")
        selected = [m for m in all_modules if m.category in cats]
    elif args.snapshot:
        cats = {"core", "desktop", "packages"}
        if args.with_system:
            cats.add("system")
        selected = [m for m in all_modules if m.category in cats]
    else:
        if not sys.stdin.isatty():
            parser.print_help()
            return 0
        choice = interactive_select(all_modules, ctx)
        if not choice:
            return 0
        if choice == ["__CHECK__"]:
            auto_prof = "desktop" if is_desktop_host(env) else "cli"
            cats = set(PROFILES[auto_prof])
            return run_check([m for m in all_modules if m.category in cats], ctx)
        if choice == ["__SNAPSHOT__"]:
            return run_snapshot(all_modules, ctx)
        selected = resolve_selection(all_modules, choice, include_deps=not args.skip_deps)

    if args.check:
        return run_check(selected, ctx)
    if args.snapshot:
        return run_snapshot(selected, ctx)
    return run_apply(selected, ctx)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print()
        print(
            colorize(
                tr(detect_lang(), "Aborted by user (Ctrl+C).", "已由用户中断 (Ctrl+C)。"),
                Colors.YELLOW,
            ),
            file=sys.stderr,
        )
        sys.exit(130)
