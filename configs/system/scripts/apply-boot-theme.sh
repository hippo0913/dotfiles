#!/usr/bin/env bash
# Apply or restore the Tela Sunset GRUB theme and BGRT Plymouth boot splash.
#
# Usage:
#   sudo apply-boot-theme.sh [--apply|--keep-plymouth|--restore]

set -euo pipefail

USER_HOME="${SUDO_USER:+$(getent passwd "$SUDO_USER" | cut -d: -f6)}"
USER_HOME="${USER_HOME:-$HOME}"
SRC_THEME_DIR="${USER_HOME}/.local/share/grub-tela-sunset/tela"
DST_THEME_DIR="/boot/grub/themes/tela-sunset"
BACKUP_DIR="/usr/local/share/boot-theme-backup"
GRUB_CFG="/etc/default/grub"

# Install the Tela Sunset GRUB theme and optionally switch Plymouth to BGRT.
# Globals:
#   SRC_THEME_DIR, DST_THEME_DIR, BACKUP_DIR, GRUB_CFG
# Arguments:
#   $1 - "true" to keep the existing Plymouth splash, "false" to switch to BGRT.
# Outputs:
#   Writes status and rollback instructions to STDOUT/STDERR.
apply_boot() {
  local keep_plymouth="${1:-false}"

  if [[ $EUID -ne 0 ]]; then
    echo "Please run with sudo: sudo $0 [--keep-plymouth]" >&2
    exit 1
  fi

  if [[ ! -f "${SRC_THEME_DIR}/theme.txt" ]]; then
    echo "ERROR: Pre-built GRUB theme not found: ${SRC_THEME_DIR}/theme.txt" >&2
    exit 1
  fi

  mkdir -p "$BACKUP_DIR"
  if [[ ! -f "${BACKUP_DIR}/grub.orig" ]]; then
    cp "$GRUB_CFG" "${BACKUP_DIR}/grub.orig"
  fi
  if [[ ! -f "${BACKUP_DIR}/plymouth.orig" ]]; then
    readlink -f /etc/alternatives/default.plymouth > "${BACKUP_DIR}/plymouth.orig" 2>/dev/null || true
  fi

  # 1. Install Tela Sunset GRUB theme into /boot/grub/themes/tela-sunset
  mkdir -p /boot/grub/themes
  rm -rf "$DST_THEME_DIR"
  cp -a "$SRC_THEME_DIR" "$DST_THEME_DIR"
  chmod -R a+rX "$DST_THEME_DIR"

  # 2. Update /etc/default/grub safely
  python3 - "$GRUB_CFG" "$DST_THEME_DIR/theme.txt" <<'PY'
import re, sys

cfg_path, theme_txt = sys.argv[1], sys.argv[2]
text = open(cfg_path, encoding="utf-8").read()

updates = {
    "GRUB_THEME": f'"{theme_txt}"',
    "GRUB_GFXMODE": "1920x1080",
    "GRUB_TIMEOUT_STYLE": "menu",
    "GRUB_TIMEOUT": "3",
}

for key, val in updates.items():
    pat = re.compile(rf"^#?\s*{re.escape(key)}=.*$", re.M)
    if pat.search(text):
        text = pat.sub(f"{key}={val}", text, count=1)
    else:
        text = text.rstrip("\n") + f"\n{key}={val}\n"

with open(cfg_path, "w", encoding="utf-8") as f:
    f.write(text)
PY

  update-grub

  # 3. Switch Plymouth to clean dark native BGRT theme (unless --keep-plymouth)
  if [[ "$keep_plymouth" != "true" ]]; then
    if [[ -f /usr/share/plymouth/themes/bgrt/bgrt.plymouth ]]; then
      update-alternatives --set default.plymouth /usr/share/plymouth/themes/bgrt/bgrt.plymouth
      update-initramfs -u
    fi
  fi

  echo "Done! GRUB (Tela Sunset 1080p) and Plymouth updated."
  echo "To revert anytime: sudo $0 --restore"
}

# Restore the original /etc/default/grub and Plymouth alternative from backup.
# Globals:
#   BACKUP_DIR, GRUB_CFG, DST_THEME_DIR
# Arguments:
#   None
# Outputs:
#   Writes restoration status to STDOUT/STDERR.
restore_boot() {
  if [[ $EUID -ne 0 ]]; then
    echo "Please run with sudo: sudo $0 --restore" >&2
    exit 1
  fi

  if [[ -f "${BACKUP_DIR}/grub.orig" ]]; then
    cp "${BACKUP_DIR}/grub.orig" "$GRUB_CFG"
    rm -rf "$DST_THEME_DIR"
    update-grub
    echo "Restored /etc/default/grub and ran update-grub."
  else
    echo "No backup found at ${BACKUP_DIR}/grub.orig" >&2
  fi

  if [[ -f "${BACKUP_DIR}/plymouth.orig" ]]; then
    local orig_ply
    orig_ply=$(cat "${BACKUP_DIR}/plymouth.orig")
    if [[ -n "$orig_ply" && -f "$orig_ply" ]]; then
      update-alternatives --set default.plymouth "$orig_ply"
      update-initramfs -u
      echo "Restored Plymouth to: $orig_ply"
    fi
  fi
}

case "${1:-}" in
  ""|--apply)
    apply_boot false
    ;;
  --keep-plymouth)
    apply_boot true
    ;;
  --restore)
    restore_boot
    ;;
  *)
    echo "Usage: $0 [--apply|--keep-plymouth|--restore]" >&2
    exit 1
    ;;
esac
