#!/usr/bin/env python3
"""Core infrastructure for ~/dotfiles (Python >= 3.8, standard library only).

Provides:
- EnvInfo: OS / distro / version / arch / desktop / D-Bus capability detection
- strip_jsonc / load_jsonc / deep_merge_dict: safe JSONC parsing & key-level merge
- SecretScanner: static guard against keys, tokens, and private IPs
- BackupManager: timestamped backups + generated one-click restore.sh
- FileOps: idempotent symlink, template render, JSONC merge, marker block inject
- CmdRunner: consistent logging, dry-run, optional sudo, clean error handling
- ModuleBase: plugin contract (check / apply / verify / snapshot)
"""

import abc
import datetime
import json
import os
import platform
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tarfile
import time
import unicodedata
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


REPO_ROOT = Path(__file__).resolve().parent.parent


def detect_lang(explicit: Optional[str] = None) -> str:
    """Resolve UI output language using precedence rules.

    Precedence order: explicit CLI ``--lang`` > ``DOTFILES_LANG`` >
    ``LC_ALL`` > ``LC_MESSAGES`` > ``LANG`` > fallback ``"en"``.

    Args:
        explicit: Optional language code passed via ``--lang``.

    Returns:
        Normalized language identifier, either ``"en"`` or ``"zh"``.
    """
    candidates = [
        explicit,
        os.environ.get("DOTFILES_LANG"),
        os.environ.get("LC_ALL"),
        os.environ.get("LC_MESSAGES"),
        os.environ.get("LANG"),
    ]
    for raw in candidates:
        if not raw:
            continue
        low = raw.strip().lower()
        if low in ("en", "zh"):
            return low
        if low.startswith("zh"):
            return "zh"
        if low.startswith(("en", "c", "posix")):
            return "en"
    return "en"


def tr(lang: str, en: str, zh: str) -> str:
    """Select localized text according to the active language code.

    Args:
        lang: Active language identifier (``"zh"`` or ``"en"``).
        en: English text variant.
        zh: Simplified Chinese text variant.

    Returns:
        The matching localized string.
    """
    return zh if lang == "zh" else en


class Colors:
    """ANSI escape constants and TTY color capability check."""

    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN = "\033[36m"

    @classmethod
    def enabled(cls) -> bool:
        """Return True when stdout is a TTY and ``NO_COLOR`` is unset."""
        return sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def colorize(text: str, code: str) -> str:
    """Wrap text in an ANSI color sequence when terminal colors are enabled.

    Args:
        text: Plain text to format.
        code: ANSI prefix sequence (e.g., ``Colors.GREEN``).

    Returns:
        Colored text on interactive TTYs, or unmodified text otherwise.
    """
    if not Colors.enabled():
        return text
    return f"{code}{text}{Colors.RESET}"


_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def display_width(text: str) -> int:
    """Compute monospace terminal column width of a string.

    Strips ANSI color escapes, skips combining marks, and counts East Asian
    wide/fullwidth characters as 2 columns.

    Args:
        text: String that may contain CJK characters or ANSI escapes.

    Returns:
        Visible column count in a monospace terminal.
    """
    plain = _ANSI_RE.sub("", text)
    width = 0
    for ch in plain:
        if unicodedata.combining(ch):
            continue
        width += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return width


def pad_display(text: str, width: int) -> str:
    """Right-pad text with ASCII spaces to reach a target display column width.

    Args:
        text: Input string (may include CJK characters or ANSI sequences).
        width: Desired minimum terminal column width.

    Returns:
        Padded string whose display width is at least ``width``.
    """
    gap = width - display_width(text)
    return text + (" " * gap if gap > 0 else "")


class Logger:
    """Structured console logger with ANSI level badges and immediate flush."""

    def __init__(self, verbose: bool = False) -> None:
        """Initialize the logger.

        Args:
            verbose: If True, emit ``[DBG]`` diagnostic messages.
        """
        self.verbose = verbose

    def header(self, msg: str) -> None:
        print(f"\n{colorize('==>', Colors.BLUE + Colors.BOLD)} {colorize(msg, Colors.BOLD)}", flush=True)

    def info(self, msg: str) -> None:
        print(f"  {colorize('[INFO]', Colors.CYAN)} {msg}", flush=True)

    def ok(self, msg: str) -> None:
        print(f"  {colorize('[OK]', Colors.GREEN)}   {msg}", flush=True)

    def skip(self, msg: str) -> None:
        print(f"  {colorize('[SKIP]', Colors.DIM)} {msg}", flush=True)

    def dry(self, msg: str) -> None:
        print(f"  {colorize('[DRY]', Colors.MAGENTA)}  {msg}", flush=True)

    def warn(self, msg: str) -> None:
        print(f"  {colorize('[WARN]', Colors.YELLOW)} {msg}", flush=True)

    def err(self, msg: str) -> None:
        print(f"  {colorize('[ERR]', Colors.RED)}  {msg}", file=sys.stderr, flush=True)

    def debug(self, msg: str) -> None:
        if self.verbose:
            print(f"  {colorize('[DBG]', Colors.DIM)}  {msg}", flush=True)


class EnvInfo:
    """Detect runtime OS, distro, arch, package manager, desktop & D-Bus capabilities."""

    def __init__(self) -> None:
        self.home = Path.home()
        self.xdg_config = Path(os.environ.get("XDG_CONFIG_HOME", str(self.home / ".config")))
        self.xdg_data = Path(os.environ.get("XDG_DATA_HOME", str(self.home / ".local" / "share")))
        self.local_bin = self.home / ".local" / "bin"

        self.os_name = platform.system().lower()  # linux, darwin, freebsd
        self.arch = self._normalize_arch(platform.machine())
        self.distro_id = ""
        self.distro_version = ""
        self.distro_codename = ""
        self._load_os_release()

        self.pkg_manager = self._detect_pkg_manager()
        self.gnome_major = self._detect_gnome_major()
        self.dbus_address = self._detect_dbus_address()

    @staticmethod
    def _normalize_arch(raw: str) -> str:
        low = raw.lower()
        if low in ("x86_64", "amd64"):
            return "x86_64"
        if low in ("aarch64", "arm64"):
            return "arm64"
        return low

    def _load_os_release(self) -> None:
        if self.os_name != "linux":
            self.distro_id = self.os_name
            self.distro_version = platform.mac_ver()[0] if self.os_name == "darwin" else platform.release()
            return
        os_release = Path(os.environ.get("DOTFILES_OS_RELEASE", "/etc/os-release"))
        if not os_release.is_file():
            return
        try:
            for line in os_release.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                v = v.strip().strip('"').strip("'")
                if k == "ID":
                    self.distro_id = v.lower()
                elif k == "VERSION_ID":
                    self.distro_version = v
                elif k == "VERSION_CODENAME":
                    self.distro_codename = v.lower()
        except OSError:
            pass

    @staticmethod
    def _detect_pkg_manager() -> str:
        for mgr in ("apt-get", "dnf", "pacman", "apk", "brew", "pkg"):
            if shutil.which(mgr):
                return mgr
        return ""

    @staticmethod
    def _detect_gnome_major() -> Optional[int]:
        override = os.environ.get("DOTFILES_GNOME_MAJOR")
        if override and override.isdigit():
            return int(override)
        gs = shutil.which("gnome-shell")
        if not gs:
            return None
        try:
            res = subprocess.run([gs, "--version"], capture_output=True, text=True, timeout=3)
            m = re.search(r"(\d+)\.", res.stdout)
            if m:
                return int(m.group(1))
        except Exception:
            pass
        return None

    @staticmethod
    def _detect_dbus_address() -> Optional[str]:
        if os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
            return os.environ["DBUS_SESSION_BUS_ADDRESS"]
        if hasattr(os, "getuid"):
            sock = Path(f"/run/user/{os.getuid()}/bus")
            if sock.exists():
                return f"unix:path={sock}"
        return None

    @property
    def is_linux(self) -> bool:
        return self.os_name == "linux"

    @property
    def is_macos(self) -> bool:
        return self.os_name == "darwin"

    @property
    def is_ubuntu_or_debian(self) -> bool:
        return self.distro_id in ("ubuntu", "debian", "pop", "linuxmint")

    @property
    def has_desktop_session(self) -> bool:
        if os.environ.get("DOTFILES_SIMULATE_DESKTOP") == "1":
            return True
        if os.environ.get("DOTFILES_SIMULATE_DESKTOP") == "0":
            return False
        return bool(
            self.dbus_address
            and (
                os.environ.get("DISPLAY")
                or os.environ.get("WAYLAND_DISPLAY")
                or os.environ.get("XDG_CURRENT_DESKTOP")
            )
        )

    def code_user_dir(self, editor: str) -> Path:
        """Return cross-platform VS Code or Cursor User config directory."""
        name = "Code" if editor == "vscode" else "Cursor"
        if self.is_macos:
            return self.home / "Library" / "Application Support" / name / "User"
        return self.xdg_config / name / "User"

    def typora_dir(self) -> Path:
        if self.is_macos:
            return self.home / "Library" / "Application Support" / "abnerworks.Typora"
        return self.xdg_config / "Typora"

    def summary(self) -> str:
        parts = [f"{self.os_name}/{self.arch}"]
        if self.distro_id and self.distro_id != self.os_name:
            parts.append(f"{self.distro_id} {self.distro_version}".strip())
        if self.gnome_major:
            parts.append(f"GNOME {self.gnome_major}")
        if self.pkg_manager:
            parts.append(f"pkg={self.pkg_manager}")
        parts.append(f"HOME={self.home}")
        return ", ".join(parts)


# ---------------------------------------------------------------------------
# JSONC parser (state-machine, string-literal safe) & deep merge
# ---------------------------------------------------------------------------

def strip_jsonc(raw: str) -> str:
    """Strip // comments, /* */ comments, and trailing commas while preserving strings."""
    out: List[str] = []
    i = 0
    n = len(raw)
    in_str = False
    escaped = False

    while i < n:
        ch = raw[i]
        if in_str:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            i += 1
        else:
            if ch == '"':
                in_str = True
                out.append(ch)
                i += 1
            elif ch == "/" and i + 1 < n and raw[i + 1] == "/":
                i += 2
                while i < n and raw[i] != "\n":
                    i += 1
            elif ch == "/" and i + 1 < n and raw[i + 1] == "*":
                i += 2
                while i + 1 < n and not (raw[i] == "*" and raw[i + 1] == "/"):
                    i += 1
                i += 2
            else:
                out.append(ch)
                i += 1

    # Remove trailing commas outside strings
    cleaned = "".join(out)
    result: List[str] = []
    i = 0
    n = len(cleaned)
    in_str = False
    escaped = False
    while i < n:
        ch = cleaned[i]
        if in_str:
            result.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            i += 1
        else:
            if ch == '"':
                in_str = True
                result.append(ch)
                i += 1
            elif ch == ",":
                j = i + 1
                while j < n and cleaned[j] in " \t\r\n":
                    j += 1
                if j < n and cleaned[j] in "}]":
                    i += 1  # drop trailing comma
                else:
                    result.append(ch)
                    i += 1
            else:
                result.append(ch)
                i += 1
    return "".join(result)


def load_jsonc(path: Path) -> Dict[str, Any]:
    """Load a JSON or JSONC file into a Python dictionary.

    Args:
        path: Path to the JSON/JSONC file.

    Returns:
        Parsed top-level JSON object, or an empty dict if the file is blank.

    Raises:
        ValueError: If the top-level JSON value is not an object.
    """
    raw = path.read_text(encoding="utf-8")
    if not raw.strip():
        return {}
    data = json.loads(strip_jsonc(raw))
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return data


def deep_merge_dict(base: Dict[str, Any], overlay: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively merge ``overlay`` keys onto a copy of ``base``.

    Nested dictionaries are merged key-by-key; scalar and list values in
    ``overlay`` replace those in ``base``.

    Args:
        base: Existing configuration dictionary (preserved unmodified).
        overlay: Incoming overrides to apply on top of ``base``.

    Returns:
        A newly allocated merged dictionary.
    """
    merged: Dict[str, Any] = dict(base)
    for k, v in overlay.items():
        if k in merged and isinstance(merged[k], dict) and isinstance(v, dict):
            merged[k] = deep_merge_dict(merged[k], v)
        else:
            merged[k] = v
    return merged


def dict_contains_subset(target: Dict[str, Any], subset: Dict[str, Any]) -> bool:
    """Check whether ``target`` recursively contains every key/value in ``subset``.

    Args:
        target: Candidate full dictionary (e.g., live user settings).
        subset: Required baseline key/value pairs.

    Returns:
        True if all keys and values in ``subset`` match those in ``target``.
    """
    for k, v in subset.items():
        if k not in target:
            return False
        if isinstance(v, dict):
            if not isinstance(target[k], dict) or not dict_contains_subset(target[k], v):
                return False
        elif target[k] != v:
            return False
    return True


# ---------------------------------------------------------------------------
# Archive extraction safety & Secret / private-info static scanner
# ---------------------------------------------------------------------------

def safe_extract_tar(tf: tarfile.TarFile, dest: Path) -> None:
    """Safely extract a tar archive into a destination directory.

    Validates every member path and symbolic/hard link target before extraction
    to block Zip-Slip traversal, and enables ``filter="data"`` on Python 3.12+.

    Args:
        tf: Open ``tarfile.TarFile`` handle.
        dest: Target extraction directory.

    Raises:
        ValueError: If any archive member or link escapes ``dest``.
    """
    dest_resolved = dest.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    for member in tf.getmembers():
        member_path = (dest_resolved / member.name).resolve()
        if member_path != dest_resolved and dest_resolved not in member_path.parents:
            raise ValueError(f"Unsafe tar member path outside target directory: {member.name}")
        if member.issym() or member.islnk():
            link_base = member_path.parent if member.issym() else dest_resolved
            link_target = (link_base / member.linkname).resolve()
            if link_target != dest_resolved and dest_resolved not in link_target.parents:
                raise ValueError(f"Unsafe tar link escaping target directory: {member.name} -> {member.linkname}")
    if sys.version_info >= (3, 12):
        tf.extractall(dest, filter="data")
    else:
        tf.extractall(dest)


class SecretScanner:
    """Detect accidental secrets, tokens, or internal IPs before committing/snapshotting."""

    PATTERNS: Sequence[Tuple[str, re.Pattern]] = (
        ("PEM private key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
        ("OpenAI / Anthropic key", re.compile(r"\b(?:sk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,})\b")),
        ("GitHub token", re.compile(r"\b(?:ghp_|gho_|ghu_|ghs_|github_pat_)[A-Za-z0-9_]{20,}\b")),
        ("Generic secret assignment", re.compile(
            r"(?i)\b(?:ANTHROPIC_AUTH_TOKEN|OPENAI_API_KEY|AWS_SECRET_ACCESS_KEY|CLIENT_SECRET)\s*[:=]\s*['\"]?[A-Za-z0-9._-]{12,}"
        )),
        ("Hardcoded /home/<user> path", re.compile(
            r"(?:^|[\s\"'=:])/home/(?!username/|user/|yourname/|example/|directory/)[a-zA-Z0-9._-]+/"
        )),
        ("RFC1918 / internal IPv4", re.compile(
            r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]|168)\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3})\b"
        )),
    )

    SKIP_DIRS = {".git", "__pycache__", ".pytest_cache"}
    # Files allowed to contain regex examples (scanner itself & unit tests)
    ALLOWLIST_FILES = {
        "core/base.py",
        "tests/test_dotfiles.py",
        ".githooks/pre-commit",
    }

    @classmethod
    def scan_text(cls, text: str, rel_path: str = "<memory>") -> List[str]:
        findings: List[str] = []
        for lineno, line in enumerate(text.splitlines(), 1):
            for label, pat in cls.PATTERNS:
                if pat.search(line):
                    findings.append(f"{rel_path}:{lineno}: [{label}]")
        return findings

    @classmethod
    def scan_directory(cls, root: Path) -> List[str]:
        findings: List[str] = []
        for path in sorted(root.rglob("*")):
            if path.is_dir():
                continue
            rel = path.relative_to(root).as_posix()
            if any(part in cls.SKIP_DIRS for part in path.parts):
                continue
            if rel in cls.ALLOWLIST_FILES:
                continue
            try:
                raw = path.read_bytes()
                if b"\x00" in raw[:4096]:
                    continue  # binary file
                text = raw.decode("utf-8", errors="ignore")
            except OSError:
                continue
            findings.extend(cls.scan_text(text, rel))
        return findings


# ---------------------------------------------------------------------------
# Timestamped Backup + One-Click restore.sh Generator
# ---------------------------------------------------------------------------

class BackupManager:
    """Backs up modified targets into a unique timestamped directory and writes restore.sh."""

    def __init__(self, env: EnvInfo, dry_run: bool, log: Logger) -> None:
        self.env = env
        self.dry_run = dry_run
        self.log = log
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        self.root = env.xdg_data / "dotfiles-backup" / ts
        self._records: List[Tuple[str, str, str]] = []  # (action, target, backup_or_empty)
        self._created = False

    def _ensure_dir(self) -> None:
        if not self._created and not self.dry_run:
            candidate = self.root
            suffix = 1
            while candidate.exists():
                candidate = self.root.parent / f"{self.root.name}-{suffix}"
                suffix += 1
            self.root = candidate
            self.root.mkdir(parents=True, exist_ok=True)
            self._created = True

    def record_created(self, target: Path) -> None:
        """Record a brand-new file/symlink so restore.sh can remove it."""
        self._records.append(("remove", str(target), ""))

    def backup(self, target: Path) -> Optional[Path]:
        """Back up an existing file, symlink, or directory before overwriting."""
        if not target.exists() and not target.is_symlink():
            self.record_created(target)
            return None

        if self.dry_run:
            self.log.dry(f"backup {target} -> {self.root}/...")
            return None

        self._ensure_dir()
        try:
            rel = target.relative_to(self.env.home)
        except ValueError:
            rel = Path("abs") / str(target).lstrip("/")
        dest = self.root / rel
        if dest.exists() or dest.is_symlink():
            # Already backed up in this run — keep the earliest original copy!
            return dest

        dest.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink():
            link_target = os.readlink(target)
            os.symlink(link_target, dest)
        elif target.is_dir():
            shutil.copytree(target, dest, symlinks=True)
        else:
            shutil.copy2(target, dest)

        self._records.append(("restore", str(target), str(dest)))
        return dest

    def write_restore_script(self) -> Optional[Path]:
        if self.dry_run or not self._records:
            return None
        self._ensure_dir()
        script = self.root / "restore.sh"
        lines = [
            "#!/usr/bin/env bash",
            "set -euo pipefail",
            f"# Auto-generated rollback script for backup {self.root}",
            "",
        ]
        # Reverse order so latest changes unwind first
        for action, target, backup_path in reversed(self._records):
            qt = shlex.quote(target)
            if action == "remove":
                lines.append(f"rm -rf {qt}")
            elif action == "restore":
                qb = shlex.quote(backup_path)
                lines.append(f"rm -rf {qt}")
                lines.append(f"mkdir -p \"$(dirname {qt})\"")
                lines.append(f"cp -a {qb} {qt}")
        lines.append('echo "Rollback complete."')
        script.write_text("\n".join(lines) + "\n", encoding="utf-8")
        script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        return script


# ---------------------------------------------------------------------------
# Context & File / Command Helpers
# ---------------------------------------------------------------------------

class Context:
    """Shared execution context passed to every module."""

    def __init__(
        self,
        env: EnvInfo,
        log: Logger,
        dry_run: bool = False,
        no_sudo: bool = False,
        assets_tar: Optional[Path] = None,
        gh_proxy: str = "",
        repo_root: Path = REPO_ROOT,
        lang: Optional[str] = None,
        assume_yes: bool = False,
        reconfigure: bool = False,
        is_update: bool = False,
    ) -> None:
        self.env = env
        self.log = log
        self.dry_run = dry_run
        self.no_sudo = no_sudo
        self.assume_yes = assume_yes
        self.reconfigure = reconfigure
        self.is_update = is_update
        self.assets_tar = assets_tar
        self.gh_proxy = gh_proxy.rstrip("/") if gh_proxy else ""
        self.repo_root = repo_root
        self.configs = repo_root / "configs"
        self.prefs_path = env.xdg_config / "dotfiles" / "prefs.json"
        self.lang = detect_lang(lang)
        self.backup = BackupManager(env, dry_run, log)
        self.warnings: List[str] = []
        self._assets_extracted: Optional[Path] = None
        self._prefs_cache: Optional[Dict[str, Any]] = None
        self._session_prefs: Dict[str, Any] = {}
        self.had_interactive_prompts: bool = False

    def t(self, en: str, zh: str) -> str:
        """Return localized string based on ctx.lang ('en' or 'zh')."""
        return tr(self.lang, en, zh)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)
        self.log.warn(msg)

    def is_interactive(self) -> bool:
        """Return True when stdin is an interactive TTY (or DOTFILES_FORCE_PROMPT=1 in tests)."""
        return sys.stdin.isatty() or os.environ.get("DOTFILES_FORCE_PROMPT") == "1"

    def load_prefs(self) -> Dict[str, Any]:
        """Load per-machine preferences from ~/.config/dotfiles/prefs.json (not tracked in Git)."""
        if self._prefs_cache is not None:
            return dict(self._prefs_cache)
        if not self.prefs_path.is_file():
            self._prefs_cache = {}
            return {}
        try:
            data = json.loads(self.prefs_path.read_text(encoding="utf-8"))
            self._prefs_cache = data if isinstance(data, dict) else {}
        except Exception:
            self._prefs_cache = {}
        return dict(self._prefs_cache)

    def saved_pref_raw(self, key: str) -> Any:
        """Read the persisted value on disk (ignores --reconfigure) for display hints."""
        return self.load_prefs().get(key)

    def get_pref(self, key: str) -> Any:
        """Read a saved per-machine preference (returns None under --reconfigure unless set in this run)."""
        if key in self._session_prefs:
            return self._session_prefs[key]
        if self.reconfigure:
            return None
        return self.load_prefs().get(key)

    def set_pref(self, key: str, value: Any) -> None:
        """Persist a per-machine preference unless running in --dry-run mode."""
        self._session_prefs[key] = value
        prefs = self.load_prefs()
        prefs[key] = value
        self._prefs_cache = prefs
        if self.dry_run:
            return
        self.prefs_path.parent.mkdir(parents=True, exist_ok=True)
        self.prefs_path.write_text(json.dumps(prefs, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def confirm(self, prompt: str, default: bool = False) -> bool:
        """Ask the user for y/N confirmation, re-prompting on typos (returns default when non-interactive)."""
        if self.assume_yes:
            return True
        if not self.is_interactive():
            return default
        suffix = " [Y/n]: " if default else " [y/N]: "
        while True:
            try:
                ans = input(f"  {colorize('[ASK]', Colors.YELLOW)}  {prompt}{suffix}").strip().lower()
            except EOFError:
                print()
                return False
            if not ans:
                return default
            if ans in ("y", "yes"):
                return True
            if ans in ("n", "no"):
                return False
            self.log.warn(
                self.t(
                    f"Invalid input '{ans}'; please enter y or n (Enter = {'y' if default else 'n'}).",
                    f"无效输入 '{ans}'，请输入 y 或 n（直接回车默认 {'y' if default else 'n'}）。",
                )
            )

    def prompt_feature_pref(
        self,
        key: str,
        prompt: str,
        default: bool = False,
        module_tag: str = "",
    ) -> bool:
        """Resolve an optional heavy feature via saved machine pref or interactive y/n/s prompt."""
        saved = self.get_pref(key)
        if isinstance(saved, bool):
            return saved
        if self.assume_yes:
            return True
        if self.dry_run or not self.is_interactive():
            return default

        self.had_interactive_prompts = True
        prefix = f"[{module_tag}] " if module_tag else ""
        hint = ""
        if self.reconfigure:
            prev = self.saved_pref_raw(key)
            if prev is True:
                hint = self.t(" (current: install)", "（当前已记住: 安装）")
            elif prev is False:
                hint = self.t(" (current: always skip)", "（当前已记住: 永久跳过）")
        choices = self.t(
            "[y=install & remember / n=skip once / s=always skip on this host] (default n): ",
            "[y=安装并记住 / n=仅本次跳过 / s=本机永久跳过] (默认 n): ",
        )
        print(f"  {colorize('[ASK]', Colors.YELLOW)}  {prefix}{prompt}{hint}", flush=True)
        while True:
            try:
                ans = input(f"         {choices}").strip().lower()
            except EOFError:
                print()
                return False
            if not ans or ans in ("n", "no"):
                return False
            if ans in ("y", "yes"):
                self.set_pref(key, True)
                return True
            if ans in ("s", "skip", "never"):
                self.set_pref(key, False)
                return False
            self.log.warn(
                self.t(
                    f"Invalid input '{ans}'; please enter y, n, or s.",
                    f"无效输入 '{ans}'，请输入 y / n / s。",
                )
            )

    # --- File operations --------------------------------------------------

    def is_linked_to(self, target: Path, source: Path) -> bool:
        if not target.is_symlink():
            return False
        try:
            return target.resolve() == source.resolve()
        except (OSError, RuntimeError):
            return False

    def ensure_symlink(self, source: Path, target: Path) -> bool:
        """Idempotently symlink ``target`` to ``source`` with automatic backup.

        Args:
            source: Source file or directory inside the dotfiles repository.
            target: Destination symlink path on the host.

        Returns:
            True if the symlink was created/updated (or would be in dry-run),
            False if it already points to ``source``.

        Raises:
            FileNotFoundError: If ``source`` does not exist.
        """
        source = source.resolve()
        if not source.exists():
            raise FileNotFoundError(f"Missing dotfiles source: {source}")
        if self.is_linked_to(target, source):
            self.log.skip(f"symlink already OK: {target}")
            return False

        if self.dry_run:
            self.log.dry(f"symlink {target} -> {source}")
            return True

        self.backup.backup(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink() or target.is_file():
            target.unlink()
        elif target.is_dir():
            shutil.rmtree(target)
        os.symlink(source, target)
        self.log.ok(f"symlink {target} -> {source}")
        return True

    def ensure_copy(self, source: Path, target: Path, executable: bool = False) -> bool:
        """Idempotently copy a file when content differs (safe for rename-overwriting apps)."""
        if not source.exists():
            raise FileNotFoundError(f"Missing dotfiles source: {source}")
        src_bytes = source.read_bytes()
        if target.is_file() and not target.is_symlink() and target.read_bytes() == src_bytes:
            self.log.skip(f"file up-to-date: {target}")
            return False

        if self.dry_run:
            self.log.dry(f"copy {source} -> {target}")
            return True

        self.backup.backup(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink():
            target.unlink()
        shutil.copy2(source, target)
        if executable:
            target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        self.log.ok(f"copied {target}")
        return True

    def ensure_template(self, template: Path, target: Path, variables: Dict[str, str]) -> bool:
        """Render {{KEY}} placeholders from template and write to target idempotently."""
        if not template.exists():
            raise FileNotFoundError(f"Missing template: {template}")
        rendered = template.read_text(encoding="utf-8")
        for k, v in variables.items():
            rendered = rendered.replace("{{" + k + "}}", v)

        if target.is_file() and not target.is_symlink():
            if target.read_text(encoding="utf-8", errors="ignore") == rendered:
                self.log.skip(f"rendered file up-to-date: {target}")
                return False

        if self.dry_run:
            self.log.dry(f"render {template.name} -> {target}")
            return True

        self.backup.backup(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink():
            target.unlink()
        target.write_text(rendered, encoding="utf-8")
        self.log.ok(f"rendered {target}")
        return True

    def ensure_jsonc_merge(self, overlay_path: Path, target: Path) -> bool:
        """Deep-merge JSON overlay into target JSONC/JSON file, preserving machine-local keys."""
        overlay = load_jsonc(overlay_path)
        existing: Dict[str, Any] = {}
        if target.is_file():
            try:
                existing = load_jsonc(target)
            except Exception as exc:
                raise RuntimeError(f"Failed to parse existing JSONC at {target}: {exc}") from exc

        if target.is_file() and not target.is_symlink() and dict_contains_subset(existing, overlay):
            self.log.skip(f"JSON settings already contain all base keys: {target}")
            return False

        merged = deep_merge_dict(existing, overlay)
        if self.dry_run:
            self.log.dry(f"deep-merge {overlay_path.name} ({len(overlay)} keys) -> {target}")
            return True

        self.backup.backup(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink():
            target.unlink()
        target.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.log.ok(f"merged {len(overlay)} keys -> {target}")
        return True

    def ensure_stub_file(self, target: Path, default_content: str) -> bool:
        """Create a machine-local file only if it does not already exist."""
        if target.exists() or target.is_symlink():
            return False
        if self.dry_run:
            self.log.dry(f"create stub {target}")
            return True
        self.backup.record_created(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(default_content, encoding="utf-8")
        self.log.ok(f"created local stub {target}")
        return True

    # --- Command execution ------------------------------------------------

    def run_cmd(
        self,
        cmd: Sequence[str],
        sudo: bool = False,
        check: bool = True,
        env_extra: Optional[Dict[str, str]] = None,
        input_text: Optional[str] = None,
        capture: bool = False,
        cwd: Optional[Path] = None,
    ) -> Optional[subprocess.CompletedProcess]:
        """Execute an external command with dry-run, optional sudo, and logging.

        Args:
            cmd: Command and arguments sequence.
            sudo: If True, prepend ``sudo`` unless ``self.no_sudo`` is active.
            check: If True, raise ``CalledProcessError`` on non-zero exit.
            env_extra: Optional environment variable overrides for the child.
            input_text: Optional stdin string passed to the subprocess.
            capture: If True, capture stdout and stderr instead of streaming.
            cwd: Optional working directory for the subprocess.

        Returns:
            Completed subprocess result, or ``None`` when skipped via
            ``--dry-run`` or ``--no-sudo``.
        """
        full_cmd = list(cmd)
        if sudo:
            if self.no_sudo:
                self.log.skip(f"(--no-sudo) skipping privileged cmd: {' '.join(full_cmd)}")
                return None
            full_cmd = ["sudo"] + full_cmd

        if self.dry_run:
            self.log.dry(f"cmd: {' '.join(shlex.quote(c) for c in full_cmd)}")
            return None

        run_env = os.environ.copy()
        if env_extra:
            run_env.update(env_extra)
        self.log.debug(f"exec: {' '.join(full_cmd)}")
        return subprocess.run(
            full_cmd,
            check=check,
            text=True,
            input=input_text,
            capture_output=capture,
            env=run_env,
            cwd=str(cwd) if cwd else None,
        )

    def dbus_env(self) -> Dict[str, str]:
        if self.env.dbus_address:
            return {"DBUS_SESSION_BUS_ADDRESS": self.env.dbus_address}
        return {}

    def download_url(self, url: str) -> str:
        if self.gh_proxy and url.startswith("https://github.com/"):
            return f"{self.gh_proxy}/{url}"
        return url

    def extract_assets_tar(self, tmp_dir: Path) -> Optional[Path]:
        """Extract --assets-tar bundle once into a temp directory for offline installs."""
        if not self.assets_tar:
            return None
        if self._assets_extracted and self._assets_extracted.exists():
            return self._assets_extracted
        if not self.assets_tar.is_file():
            raise FileNotFoundError(f"Offline assets tar not found: {self.assets_tar}")
        dest = tmp_dir / "assets_bundle"
        dest.mkdir(parents=True, exist_ok=True)
        with tarfile.open(self.assets_tar, "r:*") as tf:
            safe_extract_tar(tf, dest)
        self._assets_extracted = dest
        return dest

    def fetch_file(self, url: str, dest: Path, timeout: int = 30, label: Optional[str] = None) -> None:
        """Download a URL to ``dest`` with live progress output on TTYs.

        Args:
            url: Source HTTP(S) URL (rewritten via ``gh_proxy`` if applicable).
            dest: Local file path to write.
            timeout: Socket timeout in seconds.
            label: Optional display label for the progress bar (defaults to
                ``dest.name``).
        """
        final_url = self.download_url(url)
        if self.dry_run:
            self.log.dry(f"download {final_url} -> {dest}")
            return
        dest.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(final_url, headers={"User-Agent": "dotfiles-installer/1.0"})
        show_progress = sys.stdout.isatty()
        name = label or dest.name
        with urllib.request.urlopen(req, timeout=timeout) as resp, open(dest, "wb") as out:
            raw_len = resp.headers.get("Content-Length")
            total = int(raw_len) if raw_len and raw_len.isdigit() else 0
            downloaded = 0
            start = time.monotonic()
            last_draw = 0.0
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out.write(chunk)
                downloaded += len(chunk)
                if show_progress:
                    now = time.monotonic()
                    if now - last_draw >= 0.12 or (total and downloaded >= total):
                        last_draw = now
                        elapsed = max(now - start, 0.001)
                        speed_mb = (downloaded / (1024 * 1024)) / elapsed
                        if total > 0:
                            pct = min(100, int(downloaded * 100 / total))
                            filled = int(pct / 5)
                            bar = "=" * filled + ("-" * (20 - filled))
                            if total < 1024 * 1024:
                                size_str = f"{downloaded / 1024:.0f}/{total / 1024:.0f} KB"
                            else:
                                size_str = f"{downloaded / (1024 * 1024):.1f}/{total / (1024 * 1024):.1f} MB"
                            line = f"\r  {colorize('[DL]', Colors.CYAN)}   {name} [{bar}] {pct:3d}% ({size_str}) {speed_mb:.1f} MB/s"
                        else:
                            size_str = f"{downloaded / 1024:.0f} KB" if downloaded < 1024 * 1024 else f"{downloaded / (1024 * 1024):.1f} MB"
                            line = f"\r  {colorize('[DL]', Colors.CYAN)}   {name} {size_str} ({speed_mb:.1f} MB/s)"
                        sys.stdout.write(line + "\033[K")
                        sys.stdout.flush()
            if show_progress and downloaded > 0:
                sys.stdout.write("\n")
                sys.stdout.flush()


# ---------------------------------------------------------------------------
# Plugin Base Class (inspired by fishros/install BaseTool + check/verify/snapshot)
# ---------------------------------------------------------------------------

class ModuleBase(abc.ABC):
    id: str = ""
    name: str = ""
    name_en: str = ""
    category: str = "core"  # core | desktop | packages | system
    order: int = 50
    deps: Sequence[str] = ()
    description: str = ""
    description_en: str = ""

    def display_name(self, lang: str = "en") -> str:
        if lang == "zh":
            return self.name or self.name_en or self.id
        return self.name_en or self.name or self.id

    def display_description(self, lang: str = "en") -> str:
        if lang == "zh":
            return self.description or self.description_en
        return self.description_en or self.description

    def is_applicable(self, ctx: Context) -> Tuple[bool, str]:
        """Return (applicable, reason). Override for OS/desktop specific modules."""
        return True, ""

    def prepare(self, ctx: Context) -> None:
        """Optional pre-apply hook to collect per-machine preferences before execution."""
        return None

    def plan_summary(self, ctx: Context) -> Optional[str]:
        """Optional extra action note shown in the pre-apply plan (e.g. network downloads)."""
        return None

    @abc.abstractmethod
    def check(self, ctx: Context) -> Tuple[bool, str]:
        """Read-only check: return (is_synced, detail)."""

    @abc.abstractmethod
    def apply(self, ctx: Context) -> None:
        """Idempotently apply this module."""

    def verify(self, ctx: Context) -> Tuple[bool, str]:
        """Post-apply self-verification; defaults to check()."""
        return self.check(ctx)

    def snapshot(self, ctx: Context) -> List[str]:
        """Optional reverse-export from current host into configs/. Return list of updated files."""
        return []
