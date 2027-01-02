#!/usr/bin/env python3
"""Isolated unit & E2E test suite for ~/dotfiles.

GUARANTEE: Every test runs inside a temporary isolated HOME / XDG_CONFIG_HOME / XDG_DATA_HOME
under /tmp and NEVER touches the real host user environment.
"""

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from core.base import (
    SecretScanner,
    deep_merge_dict,
    detect_lang,
    dict_contains_subset,
    load_jsonc,
    strip_jsonc,
)
import run as runner


def run_cli(args, env_override, input_text=None):
    env = os.environ.copy()
    for k in ("TERMINATOR_BG_IMAGE", "DOTFILES_LANG", "GH_PROXY"):
        env.pop(k, None)
    env.update(env_override)
    kwargs = {
        "env": env,
        "capture_output": True,
        "text": True,
        "cwd": str(REPO_ROOT),
    }
    if input_text is not None:
        kwargs["input"] = input_text
    else:
        kwargs["stdin"] = subprocess.DEVNULL
    return subprocess.run(
        [sys.executable, str(REPO_ROOT / "run.py")] + list(args),
        **kwargs,
    )


class TestCoreUtilities(unittest.TestCase):
    def test_strip_jsonc_preserves_urls_and_strips_comments_and_trailing_commas(self):
        raw = """
        // header comment
        {
          "url": "https://example.com//keep/this/*not-comment*/", /* inline comment */
          "list": [1, 2, 3,],
          "nested": {
            "a": "ok, // still string", // eol comment
          },
        }
        """
        parsed = json.loads(strip_jsonc(raw))
        self.assertEqual(parsed["url"], "https://example.com//keep/this/*not-comment*/")
        self.assertEqual(parsed["list"], [1, 2, 3])
        self.assertEqual(parsed["nested"]["a"], "ok, // still string")

    def test_repo_json_configs_parse_cleanly(self):
        for rel in (
            "configs/core/cli/cli-tools.json",
            "configs/core/shell/omz-plugins.json",
            "configs/core/vim/coc-settings.json",
            "configs/desktop/ide/vscode-base.json",
            "configs/desktop/ide/cursor-base.json",
            "configs/desktop/apps/typora-base.json",
            "configs/desktop/packages/lang-tools.json",
        ):
            data = load_jsonc(REPO_ROOT / rel)
            self.assertIsInstance(data, dict, f"Failed to parse {rel}")

    def test_deep_merge_preserves_local_keys(self):
        existing = {
            "workbench.colorTheme": "Default Dark+",
            "background.fullscreen": {"images": ["file:///local/wall.jpg"]},
            "workbench.colorCustomizations": {
                "[Catppuccin Mocha]": {"editor.lineHighlightBackground": "#000000"},
                "[Other Theme]": {"statusBar.background": "#111111"},
            },
        }
        overlay = {
            "workbench.colorTheme": "Catppuccin Mocha",
            "workbench.colorCustomizations": {
                "[Catppuccin Mocha]": {"editor.lineHighlightBackground": "#31324488"},
            },
        }
        merged = deep_merge_dict(existing, overlay)
        self.assertEqual(merged["workbench.colorTheme"], "Catppuccin Mocha")
        self.assertEqual(merged["background.fullscreen"], {"images": ["file:///local/wall.jpg"]})
        self.assertEqual(merged["workbench.colorCustomizations"]["[Other Theme]"], {"statusBar.background": "#111111"})
        self.assertEqual(
            merged["workbench.colorCustomizations"]["[Catppuccin Mocha]"]["editor.lineHighlightBackground"],
            "#31324488",
        )
        self.assertTrue(dict_contains_subset(merged, overlay))

    def test_secret_scanner_catches_leaks_and_passes_clean_repo(self):
        sample = "\n".join([
            "-----BEGIN RSA PRIVATE KEY-----",
            "token = sk-ant-api03-1234567890abcdef1234567890",
            "gh = ghp_1234567890abcdefghij1234567890",
            "ip = 192.168.99.99",
            "path = /home/alice/secret/file",
        ])
        findings = SecretScanner.scan_text(sample, "leak.txt")
        self.assertGreaterEqual(len(findings), 5)

        repo_findings = SecretScanner.scan_directory(REPO_ROOT)
        self.assertEqual(repo_findings, [], f"Repo has secret/path leaks: {repo_findings}")

    def test_dependency_resolution(self):
        mods = runner.discover_modules()
        resolved = runner.resolve_selection(mods, ["git"], include_deps=True)
        ids = [m.id for m in resolved]
        self.assertEqual(ids, ["cli", "git"])


class TestIsolatedHomeE2E(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dotfiles-e2e-"))
        self.fake_home = self.tmp / "home"
        self.fake_home.mkdir()
        self.base_env = {
            "HOME": str(self.fake_home),
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "XDG_CONFIG_HOME": str(self.fake_home / ".config"),
            "XDG_DATA_HOME": str(self.fake_home / ".local" / "share"),
            "DOTFILES_SKIP_NETWORK": "1",
            "DOTFILES_SIMULATE_DESKTOP": "0",
            "DOTFILES_OS_RELEASE": str(self.tmp / "os-release"),
            "DOTFILES_GTKSOURCEVIEW": "4",
            "DOTFILES_SYSTEM_GO_BIN": "",
        }
        (self.tmp / "os-release").write_text(
            'ID=ubuntu\nVERSION_ID="22.04"\nVERSION_CODENAME=jammy\n',
            encoding="utf-8",
        )

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_offline_bundle(self) -> Path:
        bundle_src = self.tmp / "bundle_src"
        (bundle_src / "bin").mkdir(parents=True)
        (bundle_src / "fonts" / "Inter").mkdir(parents=True)
        (bundle_src / "rime-ice").mkdir(parents=True)
        for tool in ("delta", "eza", "fd", "fzf", "zoxide", "fastfetch", "bat", "glow"):
            p = bundle_src / "bin" / tool
            p.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
            p.chmod(0o755)
        (bundle_src / "fonts" / "Inter" / "Inter-Regular.ttf").write_bytes(b"FAKEFONT")
        (bundle_src / "rime-ice" / "rime_ice.schema.yaml").write_text(
            "schema:\n  schema_id: rime_ice\n", encoding="utf-8"
        )
        tar_path = self.tmp / "assets.tar.gz"
        with tarfile.open(tar_path, "w:gz") as tf:
            for item in bundle_src.iterdir():
                tf.add(item, arcname=item.name)
        return tar_path

    def test_dry_run_writes_nothing(self):
        res = run_cli(["--dry-run", "--profile", "all", "--no-sudo"], self.base_env)
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        self.assertEqual(list(self.fake_home.iterdir()), [])

    def test_full_apply_idempotency_and_rollback(self):
        # Seed pre-existing user files (including commented JSONC with machine-local keys!)
        orig_zshrc = "# old custom zshrc\nexport FOO=bar\n"
        orig_tmux = "# old tmux\n"
        orig_vscode = (
            "// user comment\n"
            "{\n"
            '  "workbench.colorTheme": "Old Theme",\n'
            '  "my.local.path": "/opt/custom/sdk",\n'
            "}\n"
        )
        (self.fake_home / ".zshrc").write_text(orig_zshrc, encoding="utf-8")
        (self.fake_home / ".tmux.conf").write_text(orig_tmux, encoding="utf-8")
        vscode_settings = self.fake_home / ".config" / "Code" / "User" / "settings.json"
        vscode_settings.parent.mkdir(parents=True, exist_ok=True)
        vscode_settings.write_text(orig_vscode, encoding="utf-8")

        bundle = self._make_offline_bundle()

        # 1st apply
        res1 = run_cli(
            ["--profile", "all", "--no-sudo", "--assets-tar", str(bundle)],
            self.base_env,
        )
        self.assertEqual(res1.returncode, 0, res1.stderr + res1.stdout)

        # Verify symlinks, stubs, offline CLI, JSONC merge, templates, system scripts
        self.assertTrue((self.fake_home / ".zshrc").is_symlink())
        self.assertTrue((self.fake_home / ".zshrc.local").is_file())
        self.assertTrue((self.fake_home / ".gitconfig.local").is_file())
        self.assertTrue((self.fake_home / ".tmux.conf").is_symlink())
        self.assertTrue((self.fake_home / ".vimrc").is_symlink())
        self.assertTrue((self.fake_home / ".vimrc.custom.config").is_symlink())
        self.assertTrue((self.fake_home / ".vim" / "coc-settings.json").is_symlink())
        self.assertTrue((self.fake_home / ".vim" / "autoload" / "plug.vim").is_symlink())
        self.assertTrue((self.fake_home / ".vim" / "colors" / "onedark.vim").is_symlink())
        self.assertTrue((self.fake_home / ".local" / "bin" / "delta").is_file())
        self.assertTrue((self.fake_home / ".local" / "share" / "fonts" / "Inter" / "Inter-Regular.ttf").is_file())
        self.assertTrue((self.fake_home / ".config" / "fcitx5" / "config").is_file())
        self.assertTrue((self.fake_home / ".config" / "fcitx5" / "profile").is_file())
        self.assertTrue((self.fake_home / ".config" / "fcitx5" / "conf" / "classicui.conf").is_file())
        self.assertTrue((self.fake_home / ".config" / "fcitx5" / "conf" / "rime.conf").is_file())
        self.assertTrue(
            (self.fake_home / ".local" / "share" / "fcitx5" / "themes" / "macOS-dark" / "theme.conf").is_file()
        )
        self.assertTrue((self.fake_home / ".local" / "share" / "fcitx5" / "rime" / "rime_ice.schema.yaml").is_file())
        self.assertTrue((self.fake_home / ".local" / "share" / "fcitx5" / "rime" / "default.custom.yaml").is_file())
        self.assertTrue((self.fake_home / ".local" / "share" / "fcitx5" / "rime" / "rime_ice.custom.yaml").is_file())
        rime_lua_path = self.fake_home / ".local" / "share" / "fcitx5" / "rime" / "rime.lua"
        self.assertTrue(rime_lua_path.is_file())
        rime_lua_text = rime_lua_path.read_text(encoding="utf-8")
        rime_custom_text = (self.fake_home / ".local" / "share" / "fcitx5" / "rime" / "rime_ice.custom.yaml").read_text(
            encoding="utf-8"
        )
        self.assertIn("switches/@0/reset: 1", rime_custom_text)
        for line in rime_custom_text.splitlines():
            stripped = line.strip()
            if stripped.startswith("- lua_") and "@" in stripped:
                mod = stripped.split("@", 1)[1].split("@", 1)[0].strip()
                if not mod.startswith("*"):
                    self.assertIn(f"{mod} = require(", rime_lua_text)
        fcitx_cfg_text = (self.fake_home / ".config" / "fcitx5" / "config").read_text(encoding="utf-8")
        self.assertIn("ShowInputMethodInformation=False", fcitx_cfg_text)
        self.assertIn("0=notifications", fcitx_cfg_text)
        self.assertTrue((self.fake_home / "bin" / "apply-boot-theme.sh").is_file())

        merged_vscode = json.loads(vscode_settings.read_text(encoding="utf-8"))
        self.assertEqual(merged_vscode["workbench.colorTheme"], "Catppuccin Mocha")
        self.assertEqual(merged_vscode["my.local.path"], "/opt/custom/sdk")

        # Qt5ct rendered with isolated HOME (zero host home leak)
        qt_conf = (self.fake_home / ".config" / "qt5ct" / "qt5ct.conf").read_text(encoding="utf-8")
        self.assertIn(str(self.fake_home), qt_conf)
        self.assertNotIn("{{HOME}}", qt_conf)

        # Terminator falls back to solid dark when wallpaper is absent
        term_conf = (self.fake_home / ".config" / "terminator" / "config").read_text(encoding="utf-8")
        self.assertIn("background_type = solid", term_conf)
        self.assertIn('edit_window_title = ""', term_conf)
        self.assertIn('edit_tab_title = ""', term_conf)
        self.assertNotIn("= None", term_conf)

        # Headless or no-dconf session skips dconf gracefully
        self.assertTrue(
            any(
                phrase in res1.stdout
                for phrase in ("跳过 dconf", "跳过 GNOME dconf", "skipped dconf", "skipping GNOME dconf")
            ),
            res1.stdout,
        )

        # 2nd apply must be strictly idempotent (zero new backups created)
        backup_base = self.fake_home / ".local" / "share" / "dotfiles-backup"
        backups_before = sorted(backup_base.iterdir())
        self.assertEqual(len(backups_before), 1)
        restore_script = backups_before[0] / "restore.sh"
        self.assertTrue(restore_script.is_file())

        # Put fake local bin into PATH so cli check finds our bundled tools
        env2 = dict(self.base_env)
        env2["PATH"] = f"{self.fake_home / '.local' / 'bin'}:/usr/local/bin:/usr/bin:/bin"
        res2 = run_cli(["--profile", "all", "--no-sudo"], env2)
        self.assertEqual(res2.returncode, 0, res2.stderr + res2.stdout)
        self.assertNotIn("restore.sh", res2.stdout)  # nothing changed on 2nd run

        # Execute generated restore.sh and verify full byte-for-byte rollback!
        rb = subprocess.run(["bash", str(restore_script)], capture_output=True, text=True, check=True)
        self.assertIn("Rollback complete", rb.stdout)
        self.assertFalse((self.fake_home / ".zshrc").is_symlink())
        self.assertEqual((self.fake_home / ".zshrc").read_text(encoding="utf-8"), orig_zshrc)
        self.assertEqual((self.fake_home / ".tmux.conf").read_text(encoding="utf-8"), orig_tmux)
        self.assertEqual(vscode_settings.read_text(encoding="utf-8"), orig_vscode)
        self.assertFalse((self.fake_home / ".vimrc").exists())
        self.assertFalse((self.fake_home / ".vimrc.custom.config").exists())
        self.assertFalse((self.fake_home / ".vim" / "coc-settings.json").exists())
        self.assertFalse((self.fake_home / ".zshrc.local").exists())

    def test_ubuntu_22_vs_24_gtksourceview_detection(self):
        # Ubuntu 22.04 simulation (GtkSourceView 4)
        r22 = run_cli(["--only", "apps", "--no-sudo"], self.base_env)
        self.assertEqual(r22.returncode, 0, r22.stderr + r22.stdout)
        v4 = self.fake_home / ".local" / "share" / "gtksourceview-4" / "styles" / "catppuccin-mocha.xml"
        self.assertTrue(v4.is_file())
        self.assertIn('version="1.0"', v4.read_text(encoding="utf-8"))

        # Ubuntu 24.04 simulation (libgedit-gtksourceview-300 + gtksourceview-5)
        env24 = dict(self.base_env)
        env24["DOTFILES_GNOME_MAJOR"] = "46"
        env24["DOTFILES_GTKSOURCEVIEW"] = "300,5"
        r24 = run_cli(["--only", "apps", "--no-sudo"], env24)
        self.assertEqual(r24.returncode, 0, r24.stderr + r24.stdout)
        v300 = self.fake_home / ".local" / "share" / "libgedit-gtksourceview-300" / "styles" / "catppuccin-mocha.xml"
        v5 = self.fake_home / ".local" / "share" / "gtksourceview-5" / "styles" / "catppuccin-mocha.xml"
        self.assertTrue(v300.is_file())
        self.assertTrue(v5.is_file())
        self.assertIn('kind="dark"', v5.read_text(encoding="utf-8"))

    def test_mocked_dbus_dconf_apply_and_gedit_snapshot_sanitization(self):
        # Create fake bin dir with mock dconf that records loads and dumps dirty gedit history
        mock_bin = self.tmp / "mock_bin"
        mock_bin.mkdir()
        log_file = self.tmp / "dconf_calls.log"
        mock_dconf = mock_bin / "dconf"
        mock_dconf.write_text(
            f"""#!/usr/bin/env python3
import sys
cmd = sys.argv[1]
path = sys.argv[2]
with open({str(log_file)!r}, "a") as f:
    f.write(cmd + " " + path + "\\n")
if cmd == "load":
    _ = sys.stdin.read()
""",
            encoding="utf-8",
        )
        mock_dconf.chmod(mock_dconf.stat().st_mode | stat.S_IXUSR)

        env_desk = dict(self.base_env)
        env_desk["DOTFILES_SIMULATE_DESKTOP"] = "1"
        env_desk["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/tmp/fake-bus"
        env_desk["PATH"] = f"{mock_bin}:/usr/local/bin:/usr/bin:/bin"

        res = run_cli(["--only", "gnome", "--no-sudo"], env_desk)
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        calls = log_file.read_text(encoding="utf-8").splitlines()
        self.assertIn("load /org/gnome/desktop/interface/", calls)
        self.assertIn("load /org/gnome/shell/extensions/blur-my-shell/", calls)
        self.assertIn("load /org/gnome/gedit/", calls)
        self.assertIn("load /apps/guake/", calls)

    def test_snapshot_sanitizes_gedit_history_in_isolated_repo_copy(self):
        # Copy repo to temp dir so snapshot test never mutates real ~/dotfiles
        tmp_repo = self.tmp / "repo"
        shutil.copytree(REPO_ROOT, tmp_repo, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        mock_bin = self.tmp / "mock_snap_bin"
        mock_bin.mkdir()
        mock_dconf = mock_bin / "dconf"
        mock_dconf.write_text(
            """#!/usr/bin/env python3
import sys
if sys.argv[1] == "dump" and sys.argv[2] == "/org/gnome/gedit/":
    print("[plugins]\\nactive-plugins=['git']\\n")
    print("[plugins/filebrowser]\\nvirtual-root='file:///home/alice/secret'\\n")
    print("[preferences/editor]\\nscheme='catppuccin-mocha'\\n")
    print("[state/history-entry]\\nsearch-for-entry=['192.168.99.99', '10.254.0.1']\\n")
""",
            encoding="utf-8",
        )
        mock_dconf.chmod(mock_dconf.stat().st_mode | stat.S_IXUSR)

        env_snap = dict(self.base_env)
        env_snap["DOTFILES_SIMULATE_DESKTOP"] = "1"
        env_snap["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/tmp/fake-bus"
        env_snap["PATH"] = f"{mock_bin}:/usr/local/bin:/usr/bin:/bin"

        res = subprocess.run(
            [sys.executable, str(tmp_repo / "run.py"), "--only", "gnome", "--snapshot"],
            env=env_snap,
            capture_output=True,
            text=True,
            cwd=str(tmp_repo),
        )
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        gedit_out = (tmp_repo / "configs/desktop/gnome/dconf/gedit.dconf").read_text(encoding="utf-8")
        self.assertIn("catppuccin-mocha", gedit_out)
        self.assertNotIn("192.168.99.99", gedit_out)
        self.assertNotIn("filebrowser", gedit_out)

    def test_detect_lang_and_bilingual_cli_en_and_zh(self):
        # 1. Explicit & environment detection priority
        orig_env = {k: os.environ.get(k) for k in ("DOTFILES_LANG", "LC_ALL", "LC_MESSAGES", "LANG")}
        try:
            for k in orig_env:
                os.environ.pop(k, None)
            os.environ["LANG"] = "zh_CN.UTF-8"
            self.assertEqual(detect_lang(None), "zh")
            self.assertEqual(detect_lang("en"), "en")
            os.environ["DOTFILES_LANG"] = "en"
            self.assertEqual(detect_lang(None), "en")
            os.environ.pop("DOTFILES_LANG", None)
            os.environ["LANG"] = "en_US.UTF-8"
            self.assertEqual(detect_lang(None), "en")
        finally:
            for k, v in orig_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

        # 2. --lang en outputs pure English (zero CJK characters)
        cjk_re = re.compile(r"[\u4e00-\u9fff]")
        for cli_args in (
            ["--list", "--lang", "en"],
            ["--check", "--lang", "en"],
            ["--dry-run", "--profile", "all", "--no-sudo", "--lang", "en"],
            ["--scan-secrets", "--lang", "en"],
        ):
            r = run_cli(cli_args, self.base_env)
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
            self.assertIsNone(cjk_re.search(r.stdout), f"Unexpected CJK in --lang en for {cli_args}:\n{r.stdout}")

        # 3. --lang zh outputs Chinese labels cleanly
        r_zh_list = run_cli(["--list", "--lang", "zh"], self.base_env)
        self.assertEqual(r_zh_list.returncode, 0)
        self.assertIn("现代 CLI 工具链", r_zh_list.stdout)

        r_zh_check = run_cli(["--check", "--lang", "zh"], self.base_env)
        self.assertEqual(r_zh_check.returncode, 0)
        self.assertIn("只读状态体检", r_zh_check.stdout)

    def test_shell_switches_default_login_shell_to_zsh(self):
        mock_bin = self.tmp / "mock_shell_bin"
        mock_bin.mkdir()
        call_log = self.tmp / "sudo_chsh.log"

        for name in ("zsh", "chsh"):
            p = mock_bin / name
            p.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            p.chmod(0o755)

        mock_sudo = mock_bin / "sudo"
        mock_sudo.write_text(
            f"""#!/usr/bin/env python3
import sys
with open({str(call_log)!r}, "a", encoding="utf-8") as f:
    f.write(" ".join(sys.argv[1:]) + "\\n")
""",
            encoding="utf-8",
        )
        mock_sudo.chmod(0o755)

        env = dict(self.base_env)
        env["PATH"] = f"{mock_bin}:/usr/local/bin:/usr/bin:/bin"
        env["DOTFILES_CURRENT_SHELL"] = "/bin/bash"

        # 1. --no-sudo skips chsh gracefully
        r_nosudo = run_cli(["--only", "shell", "--no-sudo", "--lang", "en"], env)
        self.assertEqual(r_nosudo.returncode, 0, r_nosudo.stderr + r_nosudo.stdout)
        self.assertFalse(call_log.exists())

        # 2. Normal apply switches default login shell via sudo chsh
        r_apply = run_cli(["--only", "shell", "--lang", "en"], env)
        self.assertEqual(r_apply.returncode, 0, r_apply.stderr + r_apply.stdout)
        calls = call_log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].startswith("chsh -s "), calls[0])
        self.assertIn("exec zsh", r_apply.stdout)

        # 3. Already zsh -> idempotent skip (no extra chsh call)
        env_zsh = dict(env)
        env_zsh["DOTFILES_CURRENT_SHELL"] = "/usr/bin/zsh"
        r_idem = run_cli(["--only", "shell", "--lang", "en"], env_zsh)
        self.assertEqual(r_idem.returncode, 0, r_idem.stderr + r_idem.stdout)
        self.assertEqual(len(call_log.read_text(encoding="utf-8").splitlines()), 1)

    def test_shell_generates_missing_utf8_locales(self):
        mock_bin = self.tmp / "mock_locale_bin"
        mock_bin.mkdir()
        call_log = self.tmp / "sudo_locale.log"

        for name in ("locale-gen", "zsh", "chsh"):
            p = mock_bin / name
            p.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            p.chmod(0o755)

        mock_sudo = mock_bin / "sudo"
        mock_sudo.write_text(
            f"""#!/usr/bin/env python3
import sys
with open({str(call_log)!r}, "a", encoding="utf-8") as f:
    f.write(" ".join(sys.argv[1:]) + "\\n")
""",
            encoding="utf-8",
        )
        mock_sudo.chmod(0o755)

        env = dict(self.base_env)
        env["PATH"] = f"{mock_bin}:/usr/local/bin:/usr/bin:/bin"
        env["DOTFILES_CURRENT_SHELL"] = "/usr/bin/zsh"
        env["DOTFILES_AVAILABLE_LOCALES"] = "C\nC.utf8\nen_US.utf8\nPOSIX\n"

        # 1. --no-sudo skips locale-gen cleanly
        r_nosudo = run_cli(["--only", "shell", "--no-sudo", "--lang", "en"], env)
        self.assertEqual(r_nosudo.returncode, 0, r_nosudo.stderr + r_nosudo.stdout)
        self.assertFalse(call_log.exists())

        # 2. Normal apply generates only missing zh_CN.UTF-8
        r_apply = run_cli(["--only", "shell", "--lang", "en"], env)
        self.assertEqual(r_apply.returncode, 0, r_apply.stderr + r_apply.stdout)
        calls = call_log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(calls, [f"{mock_bin / 'locale-gen'} zh_CN.UTF-8"])

        # 3. Already present -> idempotent skip
        env_ready = dict(env)
        env_ready["DOTFILES_AVAILABLE_LOCALES"] = "C\nen_US.utf8\nzh_CN.utf8\n"
        r_idem = run_cli(["--only", "shell", "--lang", "en"], env_ready)
        self.assertEqual(r_idem.returncode, 0, r_idem.stderr + r_idem.stdout)
        self.assertEqual(call_log.read_text(encoding="utf-8").splitlines(), [f"{mock_bin / 'locale-gen'} zh_CN.UTF-8"])

    def test_update_flag_pulls_reexecs_and_guards_dirty_tree(self):
        # Create an isolated bare origin + working clone in /tmp
        seed = self.tmp / "seed_repo"
        bare = self.tmp / "origin.git"
        work = self.tmp / "work_clone"
        shutil.copytree(REPO_ROOT, seed, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        git_env = dict(os.environ)
        git_env.update({
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
        })
        subprocess.run(["git", "init", "-q", str(seed)], check=True, env=git_env)
        subprocess.run(["git", "-C", str(seed), "add", "-A"], check=True, env=git_env)
        subprocess.run(["git", "-C", str(seed), "commit", "-q", "-m", "init"], check=True, env=git_env)
        subprocess.run(["git", "clone", "-q", "--bare", str(seed), str(bare)], check=True, env=git_env)
        subprocess.run(["git", "clone", "-q", str(bare), str(work)], check=True, env=git_env)

        # Advance bare origin by 1 commit from seed
        (seed / "UPDATE_MARKER.txt").write_text("v2\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(seed), "add", "UPDATE_MARKER.txt"], check=True, env=git_env)
        subprocess.run(["git", "-C", str(seed), "commit", "-q", "-m", "v2"], check=True, env=git_env)
        subprocess.run(["git", "-C", str(seed), "push", "-q", str(bare), "HEAD"], check=True, env=git_env)

        env = dict(self.base_env)
        env["DOTFILES_CURRENT_SHELL"] = "/usr/bin/zsh"
        env["DOTFILES_AVAILABLE_LOCALES"] = "C\nen_US.utf8\nzh_CN.utf8\n"

        # 1. --update alone must NEVER run git pull (strictly local apply)
        r_local = subprocess.run(
            [sys.executable, str(work / "run.py"), "--update", "--dry-run", "--no-sudo", "--lang", "en"],
            env=env,
            capture_output=True,
            text=True,
            cwd=str(work),
        )
        self.assertEqual(r_local.returncode, 0, r_local.stderr + r_local.stdout)
        self.assertFalse((work / "UPDATE_MARKER.txt").exists())
        self.assertNotIn("git -C", r_local.stdout)

        # 2. --pull --dry-run previews git pull without pulling or writing
        r_dry = subprocess.run(
            [sys.executable, str(work / "run.py"), "--pull", "--dry-run", "--no-sudo", "--lang", "en"],
            env=env,
            capture_output=True,
            text=True,
            cwd=str(work),
        )
        self.assertEqual(r_dry.returncode, 0, r_dry.stderr + r_dry.stdout)
        self.assertFalse((work / "UPDATE_MARKER.txt").exists())
        self.assertIn("pull --ff-only", r_dry.stdout)

        # 3. Dirty working tree must refuse --pull
        (work / "DIRTY.tmp").write_text("dirty\n", encoding="utf-8")
        r_dirty = subprocess.run(
            [sys.executable, str(work / "run.py"), "--pull", "--no-sudo", "--lang", "en"],
            env=env,
            capture_output=True,
            text=True,
            cwd=str(work),
        )
        self.assertNotEqual(r_dirty.returncode, 0)
        (work / "DIRTY.tmp").unlink()

        # 4. Clean --pull --update pulls new commit, prints commit summary, re-execs, and auto-selects cli
        r_upd = subprocess.run(
            [sys.executable, str(work / "run.py"), "--pull", "--update", "--no-sudo", "--lang", "en"],
            env=env,
            capture_output=True,
            text=True,
            cwd=str(work),
        )
        self.assertEqual(r_upd.returncode, 0, r_upd.stderr + r_upd.stdout)
        self.assertTrue((work / "UPDATE_MARKER.txt").is_file())
        self.assertIn("v2", r_upd.stdout)
        self.assertIn("auto-selected profile: cli", r_upd.stdout)
        self.assertTrue((self.fake_home / ".zshrc").is_symlink())
        self.assertTrue((self.fake_home / ".tmux.conf").is_symlink())

    def test_vim_migrates_legacy_vimplus_symlinks_and_runs_plug_install(self):
        # 1. Seed a legacy ~/.vimplus directory-symlink layout
        vimplus = self.fake_home / ".vimplus"
        (vimplus / "autoload").mkdir(parents=True)
        (vimplus / "colors").mkdir(parents=True)
        (vimplus / ".vimrc").write_text("\" old vimplus vimrc\n", encoding="utf-8")
        (vimplus / "autoload" / "plug.vim").write_text("\" old plug.vim\n", encoding="utf-8")
        (vimplus / "colors" / "onedark.vim").write_text("\" old onedark\n", encoding="utf-8")

        (self.fake_home / ".vim").mkdir(parents=True)
        os.symlink(vimplus / ".vimrc", self.fake_home / ".vimrc")
        os.symlink(vimplus / "autoload", self.fake_home / ".vim" / "autoload")
        os.symlink(vimplus / "colors", self.fake_home / ".vim" / "colors")

        # 2. Provide a mock vim that records args and materializes plugged dirs
        from modules.m04_vim import VimModule

        expected_plugins = VimModule._expected_plugin_names(REPO_ROOT / "configs" / "core" / "vim")
        self.assertIn("coc.nvim", expected_plugins)
        self.assertIn("catppuccin", expected_plugins)

        mock_bin = self.tmp / "vim_mock_bin"
        mock_bin.mkdir(parents=True)
        call_log = self.tmp / "vim_calls.log"
        mock_vim = mock_bin / "vim"
        mock_vim.write_text(
            f"""#!/usr/bin/env python3
import os, pathlib, sys
with open({str(call_log)!r}, "a", encoding="utf-8") as f:
    f.write(" ".join(sys.argv[1:]) + "\\n")
plugged = pathlib.Path(os.environ["HOME"]) / ".vim" / "plugged"
for name in {expected_plugins!r}:
    (plugged / name).mkdir(parents=True, exist_ok=True)
""",
            encoding="utf-8",
        )
        mock_vim.chmod(0o755)
        mock_git = mock_bin / "git"
        mock_git.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        mock_git.chmod(0o755)

        env = dict(self.base_env)
        env.pop("DOTFILES_SKIP_NETWORK", None)
        env["PATH"] = f"{mock_bin}:/usr/local/bin:/usr/bin:/bin"

        # 2a. Interactive Plan-and-Apply cancelled at confirmation -> ZERO files modified
        prompt_env = dict(env)
        prompt_env["DOTFILES_FORCE_PROMPT"] = "1"
        res_cancel = run_cli(["--only", "vim", "--no-sudo", "--lang", "en"], prompt_env, input_text="n\nn\n")
        self.assertEqual(res_cancel.returncode, 0, res_cancel.stderr + res_cancel.stdout)
        self.assertIn("Cancelled by user", res_cancel.stdout)
        self.assertTrue((self.fake_home / ".vim" / "autoload").is_symlink(), "Cancelled run must not touch files")
        self.assertFalse(call_log.exists())

        # 2b. Non-interactive apply WITHOUT --yes: migrates legacy symlink dirs, links all 7 files, SKIPS :PlugInstall
        res1 = run_cli(["--only", "vim", "--no-sudo", "--lang", "en"], env)
        self.assertEqual(res1.returncode, 0, res1.stderr + res1.stdout)
        self.assertFalse((self.fake_home / ".vim" / "autoload").is_symlink())
        self.assertFalse((self.fake_home / ".vim" / "colors").is_symlink())
        self.assertTrue((self.fake_home / ".vimrc").is_symlink())
        self.assertTrue((self.fake_home / ".vim" / "coc-settings.json").is_symlink())
        self.assertTrue((self.fake_home / ".vim" / "autoload" / "plug.vim").is_symlink())
        self.assertTrue((self.fake_home / ".vim" / "colors" / "onedark.vim").is_symlink())
        # Legacy ~/.vimplus files must remain completely untouched
        self.assertEqual((vimplus / "autoload" / "plug.vim").read_text(encoding="utf-8"), "\" old plug.vim\n")
        self.assertEqual((vimplus / "colors" / "onedark.vim").read_text(encoding="utf-8"), "\" old onedark\n")
        self.assertFalse(call_log.exists(), "Non-interactive run without --yes must not auto-install plugins")
        self.assertIn("Skipped Vim :PlugInstall", res1.stdout)

        # 2c. Interactive prompt answered 's' (always skip on this host): persists pref & never asks again
        prefs_file = Path(env["XDG_CONFIG_HOME"]) / "dotfiles" / "prefs.json"
        res_skip_forever = run_cli(["--only", "vim", "--no-sudo", "--lang", "en"], prompt_env, input_text="s\n")
        self.assertEqual(res_skip_forever.returncode, 0, res_skip_forever.stderr + res_skip_forever.stdout)
        self.assertFalse(call_log.exists())
        self.assertTrue(prefs_file.is_file())
        self.assertEqual(json.loads(prefs_file.read_text(encoding="utf-8")).get("vim.install_plugins"), False)

        # Follow-up interactive run reads saved False pref without prompting (EOF stdin succeeds cleanly)
        res_quiet = run_cli(["--only", "vim", "--no-sudo", "--lang", "en"], prompt_env, input_text="")
        self.assertEqual(res_quiet.returncode, 0, res_quiet.stderr + res_quiet.stdout)
        self.assertIn("skipped by host preference", res_quiet.stdout)
        self.assertFalse(call_log.exists())

        # 2d. --reconfigure overrides saved pref; answering 'y' (:PlugInstall), 's' (skip coc exts), 'y' (confirm)
        res_yes = run_cli(
            ["--only", "vim", "--no-sudo", "--reconfigure", "--lang", "en"],
            prompt_env,
            input_text="y\ns\ny\n",
        )
        self.assertEqual(res_yes.returncode, 0, res_yes.stderr + res_yes.stdout)
        self.assertEqual(json.loads(prefs_file.read_text(encoding="utf-8")).get("vim.install_plugins"), True)
        calls = call_log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(calls), 1)
        self.assertIn("+PlugInstall --sync", calls[0])
        self.assertIn("+qall", calls[0])

        # 2e. Second apply with --yes: completely idempotent, vim is not invoked again
        res2 = run_cli(["--only", "vim", "--no-sudo", "--yes", "--lang", "en"], env)
        self.assertEqual(res2.returncode, 0, res2.stderr + res2.stdout)
        self.assertEqual(len(call_log.read_text(encoding="utf-8").splitlines()), 1)

        # Rollback restores legacy directory symlinks cleanly
        backup_root = self.fake_home / ".local" / "share" / "dotfiles-backup"
        restore_scripts = sorted(backup_root.glob("*/restore.sh"))
        self.assertTrue(restore_scripts)
        rb = subprocess.run(["bash", str(restore_scripts[0])], capture_output=True, text=True, check=True)
        self.assertIn("Rollback complete", rb.stdout)
        self.assertTrue((self.fake_home / ".vim" / "autoload").is_symlink())
        self.assertEqual(os.readlink(self.fake_home / ".vim" / "autoload"), str(vimplus / "autoload"))
        self.assertTrue((self.fake_home / ".vim" / "colors").is_symlink())
        self.assertEqual(os.readlink(self.fake_home / ".vim" / "colors"), str(vimplus / "colors"))

    def test_toolchains_prefs_detection_and_opt_in_flow(self):
        # Use a clean empty PATH directory so host binaries do not leak into detection
        empty_bin = self.tmp / "empty_bin"
        empty_bin.mkdir()
        env = dict(self.base_env)
        env.pop("DOTFILES_SKIP_NETWORK", None)
        env["PATH"] = str(empty_bin)

        # 1. Undecided host: --check reports OK with optional list
        r_chk = run_cli(["--only", "toolchains", "--check", "--lang", "en"], env)
        self.assertEqual(r_chk.returncode, 0, r_chk.stderr + r_chk.stdout)
        self.assertIn("optional: rust, go, uv, frontend", r_chk.stdout)

        # 2. Pre-install fake rust & go in user-space -> detected automatically (no prompt for them)
        for rel in (".cargo/bin/cargo", ".cargo/bin/rustc", ".local/go/bin/go"):
            p = self.fake_home / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            p.chmod(0o755)

        r_chk2 = run_cli(["--only", "toolchains", "--check", "--lang", "en"], env)
        self.assertEqual(r_chk2.returncode, 0, r_chk2.stderr + r_chk2.stdout)
        self.assertIn("installed: rust, go", r_chk2.stdout)
        self.assertIn("optional: uv, frontend", r_chk2.stdout)

        # 3. Single multi-select prompt lists installed (rust, go) and asks ONLY for missing (1=uv, 2=frontend):
        #    send an invalid typo first ('99') -> must warn & re-prompt; then pick '1' (uv=True, frontend=False)
        #    and cancel plan confirmation ('n') so zero network calls run.
        prompt_env = dict(env)
        prompt_env["DOTFILES_FORCE_PROMPT"] = "1"
        r_prompt = run_cli(["--only", "toolchains", "--lang", "en"], prompt_env, input_text="99\n1\nn\n")
        self.assertEqual(r_prompt.returncode, 0, r_prompt.stderr + r_prompt.stdout)
        self.assertIn("Invalid option(s): 99", r_prompt.stdout)
        self.assertIn("Cancelled by user", r_prompt.stdout)
        prefs_file = Path(env["XDG_CONFIG_HOME"]) / "dotfiles" / "prefs.json"
        prefs = json.loads(prefs_file.read_text(encoding="utf-8"))
        self.assertEqual(prefs.get("toolchains.uv"), True)
        self.assertEqual(prefs.get("toolchains.frontend"), False)
        self.assertNotIn("toolchains.rust", prefs)
        self.assertNotIn("toolchains.go", prefs)

        # 4. Opted-in uv (pref=True) while missing -> --check flags WARN
        r_chk3 = run_cli(["--only", "toolchains", "--check", "--lang", "en"], env)
        self.assertEqual(r_chk3.returncode, 0, r_chk3.stderr + r_chk3.stdout)
        self.assertIn("Opted-in toolchain(s) not installed: uv", r_chk3.stdout)

        # 5. --reconfigure shows current saved hints and accepts 's' to skip all missing
        r_reconf = run_cli(["--only", "toolchains", "--reconfigure", "--lang", "en"], prompt_env, input_text="s\n")
        self.assertEqual(r_reconf.returncode, 0, r_reconf.stderr + r_reconf.stdout)
        self.assertIn("(current: install)", r_reconf.stdout)
        self.assertIn("(current: skip)", r_reconf.stdout)
        prefs2 = json.loads(prefs_file.read_text(encoding="utf-8"))
        self.assertEqual(prefs2.get("toolchains.uv"), False)
        self.assertEqual(prefs2.get("toolchains.frontend"), False)

    def test_packages_separate_apt_and_lang_tools_host_prefs(self):
        mock_bin = self.tmp / "pkg_mock_bin"
        mock_bin.mkdir()
        sudo_log = self.tmp / "pkg_sudo.log"
        npm_log = self.tmp / "pkg_npm.log"

        # dpkg-query reports clangd missing, everything else installed
        (mock_bin / "dpkg-query").write_text(
            f"#!{sys.executable}\n"
            "import sys\n"
            "pkg = sys.argv[-1]\n"
            "if pkg == 'clangd':\n"
            "    sys.exit(1)\n"
            "print('install ok installed')\n",
            encoding="utf-8",
        )
        (mock_bin / "dpkg-query").chmod(0o755)
        (mock_bin / "apt-get").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        (mock_bin / "apt-get").chmod(0o755)
        (mock_bin / "sudo").write_text(
            f"#!{sys.executable}\nimport sys\n"
            f"open({str(sudo_log)!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n",
            encoding="utf-8",
        )
        (mock_bin / "sudo").chmod(0o755)
        (mock_bin / "npm").write_text(
            f"#!{sys.executable}\nimport sys\n"
            f"open({str(npm_log)!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n",
            encoding="utf-8",
        )
        (mock_bin / "npm").chmod(0o755)

        env = dict(self.base_env)
        env.pop("DOTFILES_SKIP_NETWORK", None)
        env["DOTFILES_FORCE_PROMPT"] = "1"
        env["PATH"] = str(mock_bin)

        # Answer: y (install missing apt clangd), s (always skip hexo-cli/n), y (confirm plan)
        res = run_cli(["--only", "packages", "--lang", "en"], env, input_text="y\ns\ny\n")
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        sudo_calls = sudo_log.read_text(encoding="utf-8").splitlines()
        self.assertTrue(any("apt-get install -y clangd" in c for c in sudo_calls), sudo_calls)
        self.assertFalse(npm_log.exists(), "Skipped lang_tools must not invoke npm")

        prefs_file = Path(env["XDG_CONFIG_HOME"]) / "dotfiles" / "prefs.json"
        prefs = json.loads(prefs_file.read_text(encoding="utf-8"))
        self.assertEqual(prefs.get("packages.apt_manifest"), True)
        self.assertEqual(prefs.get("packages.lang_tools"), False)

        # If APT manifest is permanently skipped, --check reports OK cleanly
        prefs["packages.apt_manifest"] = False
        prefs_file.write_text(json.dumps(prefs), encoding="utf-8")
        r_chk = run_cli(["--only", "packages", "--check", "--lang", "en"], env)
        self.assertEqual(r_chk.returncode, 0, r_chk.stderr + r_chk.stdout)
        self.assertIn("skipped by host preference", r_chk.stdout)

    def test_keyboard_interrupt_propagates_from_prompts(self) -> None:
        """Ctrl+C in confirm() / prompt_feature_pref() must abort instead of returning False."""
        from unittest import mock

        sys.path.insert(0, str(REPO_ROOT))
        from core.base import Context, EnvInfo, Logger

        with mock.patch.dict(
            os.environ,
            {"HOME": self.base_env["HOME"], "XDG_CONFIG_HOME": self.base_env["XDG_CONFIG_HOME"]},
        ):
            env = EnvInfo()
        ctx = Context(
            env=env,
            log=Logger(verbose=False),
            dry_run=False,
            assume_yes=False,
            repo_root=REPO_ROOT,
            lang="en",
        )
        with mock.patch.object(Context, "is_interactive", return_value=True):
            with mock.patch("builtins.input", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    ctx.confirm("Proceed?")
                with self.assertRaises(KeyboardInterrupt):
                    ctx.prompt_feature_pref("toolchains.rust", "Install Rust?")
            with mock.patch("builtins.input", side_effect=EOFError):
                self.assertFalse(ctx.confirm("Proceed?"))
                self.assertFalse(ctx.prompt_feature_pref("toolchains.rust", "Install Rust?"))

    def test_vim_coc_extensions_interactive_match_vs_all_and_prefs(self) -> None:
        from modules.m04_vim import VimModule

        # Pre-populate all vim-plug plugins so :PlugInstall is already satisfied
        plugged = self.fake_home / ".vim" / "plugged"
        for name in VimModule._expected_plugin_names(REPO_ROOT / "configs" / "core" / "vim"):
            (plugged / name).mkdir(parents=True, exist_ok=True)
        self.assertIn("typescript-vim", VimModule._expected_plugin_names(REPO_ROOT / "configs" / "core" / "vim"))
        self.assertIn("vim-jsx-pretty", VimModule._expected_plugin_names(REPO_ROOT / "configs" / "core" / "vim"))
        self.assertIn("vim-vue", VimModule._expected_plugin_names(REPO_ROOT / "configs" / "core" / "vim"))

        # Isolated PATH containing ONLY mock node + mock npm (no clangd, no python3) + user-space cargo & go
        mock_bin = self.tmp / "coc_mock_bin"
        mock_bin.mkdir()
        npm_log = self.tmp / "coc_npm.log"
        for tool in ("node", "vim", "git"):
            p = mock_bin / tool
            p.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            p.chmod(0o755)
        for rel in (".cargo/bin/cargo", ".cargo/bin/rustc", ".local/go/bin/go"):
            p = self.fake_home / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            p.chmod(0o755)

        (mock_bin / "npm").write_text(
            f"#!{sys.executable}\n"
            "import json, pathlib, sys\n"
            "args = sys.argv[1:]\n"
            f"open({str(npm_log)!r}, 'a', encoding='utf-8').write(' '.join(args) + '\\n')\n"
            "exts = [a for a in args if a.startswith('coc-')]\n"
            "cwd = pathlib.Path.cwd()\n"
            "pkg = cwd / 'package.json'\n"
            "data = json.loads(pkg.read_text(encoding='utf-8')) if pkg.is_file() else {'dependencies': {}}\n"
            "for e in exts:\n"
            "    data.setdefault('dependencies', {})[e] = '1.0.0'\n"
            "    (cwd / 'node_modules' / e).mkdir(parents=True, exist_ok=True)\n"
            "pkg.write_text(json.dumps(data, indent=2), encoding='utf-8')\n",
            encoding="utf-8",
        )
        (mock_bin / "npm").chmod(0o755)

        env = dict(self.base_env)
        env.pop("DOTFILES_SKIP_NETWORK", None)
        env["DOTFILES_FORCE_PROMPT"] = "1"
        env["PATH"] = str(mock_bin)

        # 1. Interactive prompt shows BOTH [m] matched scope and [a] all 10; choose 'm' + confirm 'y'
        r_match = run_cli(["--only", "vim", "--no-sudo", "--lang", "en"], env, input_text="m\ny\n")
        self.assertEqual(r_match.returncode, 0, r_match.stderr + r_match.stdout)
        self.assertIn("[m] Match host languages", r_match.stdout)
        self.assertIn("[a] Install all 10", r_match.stdout)
        self.assertIn("[1/3] Installing Rust coc.nvim extension(s): coc-rust-analyzer", r_match.stdout)
        self.assertIn("[3/3] Installing Frontend coc.nvim extension(s):", r_match.stdout)

        prefs_file = Path(env["XDG_CONFIG_HOME"]) / "dotfiles" / "prefs.json"
        self.assertEqual(json.loads(prefs_file.read_text(encoding="utf-8")).get("vim.coc_extensions"), "match")

        ext_dir = Path(env["XDG_CONFIG_HOME"]) / "coc" / "extensions"
        self.assertTrue((ext_dir / "node_modules" / "coc-rust-analyzer").is_dir())
        self.assertTrue((ext_dir / "node_modules" / "coc-go").is_dir())
        self.assertTrue((ext_dir / "node_modules" / "coc-tsserver").is_dir())
        self.assertTrue((ext_dir / "node_modules" / "coc-prettier").is_dir())
        self.assertFalse((ext_dir / "node_modules" / "coc-clangd").exists())
        self.assertFalse((ext_dir / "node_modules" / "coc-pyright").exists())

        calls_after_match = npm_log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(calls_after_match), 3)

        # 2. Second run with saved 'match' pref is 100% idempotent (no prompts, 0 extra npm calls)
        r_idem = run_cli(["--only", "vim", "--no-sudo", "--lang", "en"], env, input_text="")
        self.assertEqual(r_idem.returncode, 0, r_idem.stderr + r_idem.stdout)
        self.assertEqual(len(npm_log.read_text(encoding="utf-8").splitlines()), 3)

        # 3. --reconfigure choosing 'a' installs only the remaining missing groups (cpp + python)
        r_all = run_cli(["--only", "vim", "--no-sudo", "--reconfigure", "--lang", "en"], env, input_text="a\ny\n")
        self.assertEqual(r_all.returncode, 0, r_all.stderr + r_all.stdout)
        self.assertEqual(json.loads(prefs_file.read_text(encoding="utf-8")).get("vim.coc_extensions"), "all")
        self.assertTrue((ext_dir / "node_modules" / "coc-clangd").is_dir())
        self.assertTrue((ext_dir / "node_modules" / "coc-pyright").is_dir())
        self.assertEqual(len(npm_log.read_text(encoding="utf-8").splitlines()), 5)

    def test_safe_extract_tar_blocks_traversal_and_escaping_symlink(self) -> None:
        import io
        from core.base import safe_extract_tar

        # 1. Valid archive extracts cleanly
        good_tar = self.tmp / "good.tar.gz"
        with tarfile.open(good_tar, "w:gz") as tf:
            info = tarfile.TarInfo("dir/hello.txt")
            payload = b"hello\n"
            info.size = len(payload)
            tf.addfile(info, io.BytesIO(payload))
        good_dest = self.tmp / "good_out"
        with tarfile.open(good_tar, "r:gz") as tf:
            safe_extract_tar(tf, good_dest)
        self.assertEqual((good_dest / "dir" / "hello.txt").read_bytes(), payload)

        # 2. Path traversal member ../escape.txt must raise ValueError
        bad_tar = self.tmp / "bad.tar"
        with tarfile.open(bad_tar, "w") as tf:
            info = tarfile.TarInfo("../escape.txt")
            payload = b"pwn"
            info.size = len(payload)
            tf.addfile(info, io.BytesIO(payload))
        with tarfile.open(bad_tar, "r") as tf:
            with self.assertRaises(ValueError):
                safe_extract_tar(tf, self.tmp / "bad_out")

        # 3. Escaping symlink must raise ValueError
        sym_tar = self.tmp / "sym.tar"
        with tarfile.open(sym_tar, "w") as tf:
            info = tarfile.TarInfo("link")
            info.type = tarfile.SYMTYPE
            info.linkname = "../../etc/passwd"
            tf.addfile(info)
        with tarfile.open(sym_tar, "r") as tf:
            with self.assertRaises(ValueError):
                safe_extract_tar(tf, self.tmp / "sym_out")

    def test_reconfigure_session_prefs_symlink_loop_and_backup_collision(self) -> None:
        from unittest import mock
        from core.base import BackupManager, Context, EnvInfo, Logger

        with mock.patch.dict(os.environ, self.base_env):
            env = EnvInfo()
        ctx = Context(env=env, log=Logger(), repo_root=REPO_ROOT, reconfigure=True)

        # Before set_pref, reconfigure returns None even if disk has True
        prefs_file = env.xdg_config / "dotfiles" / "prefs.json"
        prefs_file.parent.mkdir(parents=True, exist_ok=True)
        prefs_file.write_text('{"toolchains.rust": true}\n', encoding="utf-8")
        self.assertIsNone(ctx.get_pref("toolchains.rust"))

        # After set_pref in same session, downstream modules see fresh value immediately
        ctx.set_pref("toolchains.rust", False)
        self.assertEqual(ctx.get_pref("toolchains.rust"), False)

        # Symlink loop must return False cleanly instead of crashing
        loop_a = self.fake_home / "loop_a"
        loop_b = self.fake_home / "loop_b"
        os.symlink(loop_b, loop_a)
        os.symlink(loop_a, loop_b)
        self.assertFalse(ctx.is_linked_to(loop_a, self.fake_home / "real"))

        # Same-second BackupManager collision gets unique directory and preserves first restore.sh
        f1 = self.fake_home / "file1.txt"
        f2 = self.fake_home / "file2.txt"
        f1.write_text("one", encoding="utf-8")
        f2.write_text("two", encoding="utf-8")
        bm1 = BackupManager(env, dry_run=False, log=Logger())
        bm2 = BackupManager(env, dry_run=False, log=Logger())
        bm2.root = bm1.root  # force identical timestamp
        bm1.backup(f1)
        rs1 = bm1.write_restore_script()
        bm2.backup(f2)
        rs2 = bm2.write_restore_script()
        self.assertIsNotNone(rs1)
        self.assertIsNotNone(rs2)
        self.assertNotEqual(rs1, rs2)
        self.assertTrue(rs1.is_file() and rs2.is_file())

    def test_headless_check_auto_selects_cli_and_interrupted_rustup_guard(self) -> None:
        empty_bin = self.tmp / "rust_guard_bin"
        empty_bin.mkdir()
        env = dict(self.base_env)
        env["PATH"] = str(empty_bin)

        # 1. Headless --check auto-selects cli (no ide/apps/gnome false-positive warnings)
        r_headless = run_cli(["--check", "--lang", "en"], env)
        self.assertEqual(r_headless.returncode, 0, r_headless.stderr + r_headless.stdout)
        self.assertNotIn("VS Code & Cursor", r_headless.stdout)
        self.assertNotIn("GNOME Desktop", r_headless.stdout)

        # Explicit --profile desktop --check still audits desktop modules
        r_desktop = run_cli(["--profile", "desktop", "--check", "--lang", "en"], env)
        self.assertEqual(r_desktop.returncode, 0, r_desktop.stderr + r_desktop.stdout)
        self.assertIn("VS Code & Cursor", r_desktop.stdout)

        # 2. Interrupted rustup (proxy symlinks exist, ~/.rustup/toolchains empty) -> NOT installed
        cargo_bin = self.fake_home / ".cargo" / "bin"
        cargo_bin.mkdir(parents=True)
        rustup = cargo_bin / "rustup"
        rustup.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        rustup.chmod(0o755)
        os.symlink("rustup", cargo_bin / "rustc")
        os.symlink("rustup", cargo_bin / "cargo")

        r_partial = run_cli(["--only", "toolchains", "--check", "--lang", "en"], env)
        self.assertEqual(r_partial.returncode, 0, r_partial.stderr + r_partial.stdout)
        self.assertIn("optional: rust", r_partial.stdout)

        # Once a toolchain directory exists under ~/.rustup/toolchains, rust is detected as installed
        (self.fake_home / ".rustup" / "toolchains" / "stable-x86_64-unknown-linux-gnu").mkdir(parents=True)
        r_ready = run_cli(["--only", "toolchains", "--check", "--lang", "en"], env)
        self.assertEqual(r_ready.returncode, 0, r_ready.stderr + r_ready.stdout)
        self.assertIn("installed: rust", r_ready.stdout)

    def test_interactive_typo_reprompt_and_cjk_display_width(self) -> None:
        from unittest import mock
        from core.base import Context, EnvInfo, Logger, display_width, pad_display

        # 1. CJK + ANSI display width padding
        self.assertEqual(display_width("多语言工具链"), 12)
        self.assertEqual(display_width("\033[32mOK\033[0m"), 2)
        self.assertEqual(display_width(pad_display("多语言工具链", 22)), 22)

        # 2. confirm() and prompt_feature_pref() re-prompt on typos instead of silently skipping
        with mock.patch.dict(os.environ, self.base_env):
            env = EnvInfo()
        ctx = Context(env=env, log=Logger(), repo_root=REPO_ROOT, lang="en")
        with mock.patch.object(Context, "is_interactive", return_value=True):
            with mock.patch("builtins.input", side_effect=["typo", "y"]):
                self.assertTrue(ctx.confirm("Proceed?", default=False))
            with mock.patch("builtins.input", side_effect=["bad", "s"]):
                self.assertFalse(ctx.prompt_feature_pref("demo.key", "Install?", module_tag="demo"))
            self.assertEqual(ctx.get_pref("demo.key"), False)
            self.assertTrue(ctx.had_interactive_prompts)

    def test_toggle_app_dynamic_sni_destination(self) -> None:
        mock_bin = self.tmp / "toggle_mock_bin"
        mock_bin.mkdir()
        log_file = self.tmp / "gdbus_calls.log"

        def write_stub(name: str, body: str) -> None:
            p = mock_bin / name
            p.write_text("#!/usr/bin/env bash\n" + body, encoding="utf-8")
            p.chmod(0o755)

        write_stub("pgrep", "echo 74958\n")
        write_stub("xdotool", "exit 1\n")
        write_stub("xwininfo", "exit 1\n")
        write_stub("xprop", "exit 1\n")
        write_stub(
            "gdbus",
            f"""if [[ "$*" == *"ListNames"* ]]; then
  echo "(['org.kde.StatusNotifierItem-74958-2', 'org.kde.StatusNotifierItem-74958-15', 'org.kde.StatusNotifierItem-43928-1'],)"
else
  echo "$*" >> "{log_file}"
fi
""",
        )

        env = dict(self.base_env)
        env["USER"] = "testuser"
        env["PATH"] = f"{mock_bin}:/usr/bin:/bin"
        script = REPO_ROOT / "configs" / "system" / "scripts" / "toggle-app.sh"
        res = subprocess.run(["bash", str(script), "wechat"], env=env, capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        calls = log_file.read_text(encoding="utf-8")
        self.assertIn("--dest org.kde.StatusNotifierItem-74958-15", calls)
        self.assertNotIn("org.kde.StatusNotifierItem-74958-1 ", calls)


if __name__ == "__main__":
    unittest.main()
