#!/usr/bin/env python3
"""Pack local heavy binary assets (CLI binaries, fonts, themes, icons) into an offline tar.gz.

Run on an already-configured machine:
  ./pack_assets.py -o /tmp/dotfiles-assets.tar.gz

Then transfer to a new machine and install offline:
  ./run.py --profile desktop --assets-tar /tmp/dotfiles-assets.tar.gz
"""

import argparse
import platform
import tarfile
from pathlib import Path
from typing import List, Tuple


CLI_BINARIES = ("delta", "eza", "fd", "fzf", "zoxide", "fastfetch", "bat", "glow", "gh")
FONT_DIRS = ("Inter", "HarmonyOS-Sans-SC", "Sarasa-Term-SC-Nerd")
THEMES = ("Fluent-round-Dark",)
ICONS = ("Colloid-Dark", "Bibata-Modern-Ice")
RIME_SKIP_PARTS = {".git", "build", "sync", "installation.yaml", "user.yaml"}


def _rime_tar_filter(tarinfo: tarfile.TarInfo):
    """Filter out user-specific Rime state and custom patches when packing.

    Args:
        tarinfo: Candidate tar archive entry under the Rime data directory.

    Returns:
        ``tarinfo`` to include in the bundle, or ``None`` to exclude.
    """
    parts = Path(tarinfo.name).parts
    if any(p in RIME_SKIP_PARTS or p.endswith(".userdb") for p in parts):
        return None
    if tarinfo.isfile() and (tarinfo.name.endswith(".custom.yaml") or tarinfo.name.endswith(".log")):
        return None
    return tarinfo


def collect_items(home: Path) -> List[Tuple[Path, str]]:
    """Collect locally installed offline assets under ``home``.

    Args:
        home: User home directory to scan for CLI binaries, fonts, themes,
            icons, and upstream Rime Ice schemas.

    Returns:
        List of ``(source_path, archive_relative_name)`` pairs.
    """
    items: List[Tuple[Path, str]] = []
    local_bin = home / ".local" / "bin"
    for b in CLI_BINARIES:
        p = local_bin / b
        if p.is_file():
            items.append((p, f"bin/{b}"))

    fonts_root = home / ".local" / "share" / "fonts"
    for fdir in FONT_DIRS:
        p = fonts_root / fdir
        if p.is_dir():
            items.append((p, f"fonts/{fdir}"))

    for tname in THEMES:
        for base in (home / ".themes", home / ".local" / "share" / "themes"):
            p = base / tname
            if p.is_dir():
                items.append((p, f"themes/{tname}"))
                break

    for iname in ICONS:
        for base in (home / ".local" / "share" / "icons", home / ".icons"):
            p = base / iname
            if p.is_dir():
                items.append((p, f"icons/{iname}"))
                break

    rime_dir = home / ".local" / "share" / "fcitx5" / "rime"
    if (rime_dir / "rime_ice.schema.yaml").is_file():
        items.append((rime_dir, "rime-ice"))
    return items


def main() -> int:
    """Parse CLI arguments and package local assets into a ``.tar.gz`` bundle.

    Returns:
        ``0`` on success, ``1`` if no packable assets were found.
    """
    parser = argparse.ArgumentParser(description="Pack local heavy assets into offline tar.gz")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path(f"/tmp/dotfiles-assets-{platform.machine()}.tar.gz"),
        help="Output tar.gz path",
    )
    args = parser.parse_args()

    home = Path.home()
    items = collect_items(home)
    if not items:
        print("No local assets found to pack.")
        return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(args.output, "w:gz") as tf:
        for src, arcname in items:
            print(f"  + {arcname} ({src})")
            tf.add(src, arcname=arcname, filter=_rime_tar_filter if arcname == "rime-ice" else None)
    size_mb = args.output.stat().st_size / (1024 * 1024)
    print(f"Packed {len(items)} asset entries -> {args.output} ({size_mb:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
