#!/usr/bin/env bash
set -euo pipefail

# Opt-in Ubuntu 24.04 workstation & hybrid-GPU laptop tuning script.
# Applies verified, low-risk, hardware-aware system optimizations:
#   1. journald size cap (SystemMaxUse=200M)
#   2. Dev sysctl tuning (inotify watches/instances, swappiness=60, page-cluster=0)
#   3. zram compressed swap via systemd-zram-generator (ram / 2, zstd, prio=100)
#   4. NVIDIA S0ix power management (only when an NVIDIA PCI GPU is detected)
#   5. Realtek r8169 (10ec:8168) runtime PM udev rule (only when detected)
#
# Usage:
#   ./apply-ubuntu-tuning.sh --dry-run
#   sudo ./apply-ubuntu-tuning.sh

DRY_RUN=0
if [[ "${1:-}" == "--dry-run" ]]; then
  DRY_RUN=1
elif [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  sed -n '3,14p' "$0"
  exit 0
fi

if [[ "$DRY_RUN" -eq 0 && "$EUID" -ne 0 ]]; then
  echo "Please run with sudo (or pass --dry-run to preview):" >&2
  echo "  sudo $0" >&2
  exit 1
fi

run_step() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "[dry-run] $*"
  else
    "$@"
  fi
}

write_file_if_changed() {
  local target="$1"
  local content="$2"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "[dry-run] write $target:"
    printf '%s\n' "$content" | sed 's/^/    /'
    return 0
  fi
  mkdir -p "$(dirname "$target")"
  if [[ -f "$target" ]] && diff -q <(printf '%s\n' "$content") "$target" >/dev/null 2>&1; then
    echo "[ok] unchanged: $target"
    return 1
  fi
  printf '%s\n' "$content" > "$target"
  echo "[updated] $target"
  return 0
}

echo "=== 1. journald size cap (200M) ==="
if write_file_if_changed "/etc/systemd/journald.conf.d/99-limit.conf" "[Journal]
SystemMaxUse=200M"; then
  run_step systemctl restart systemd-journald
  run_step journalctl --vacuum-size=200M
fi

echo "=== 2. Dev sysctl tuning ==="
if write_file_if_changed "/etc/sysctl.d/99-dev-tuning.conf" "fs.inotify.max_user_watches=524288
fs.inotify.max_user_instances=1024
vm.swappiness=60
vm.page-cluster=0"; then
  run_step sysctl --system >/dev/null
fi

echo "=== 3. zram compressed swap (systemd-zram-generator) ==="
if ! dpkg -s systemd-zram-generator >/dev/null 2>&1; then
  run_step apt-get update
  run_step apt-get install -y systemd-zram-generator
fi
zram_changed=0
if write_file_if_changed "/etc/systemd/zram-generator.conf" "[zram0]
zram-size = ram / 2
compression-algorithm = zstd
swap-priority = 100"; then
  zram_changed=1
fi
if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "[dry-run] systemctl daemon-reload && systemctl start dev-zram0.swap"
elif [[ "$zram_changed" -eq 1 ]] || ! swapon --show=NAME --noheadings | grep -qx '/dev/zram0'; then
  systemctl daemon-reload
  if [[ -e /sys/block/zram0/reset ]] && ! swapon --show=NAME --noheadings | grep -qx '/dev/zram0'; then
    echo 1 > /sys/block/zram0/reset || true
  fi
  systemctl reset-failed systemd-zram-setup@zram0.service dev-zram0.swap 2>/dev/null || true
  systemctl start dev-zram0.swap
fi

echo "=== 4. NVIDIA S0ix power management (hardware-gated) ==="
if command -v lspci >/dev/null 2>&1 && lspci -nn | grep -qi '\[10de:'; then
  if write_file_if_changed "/etc/modprobe.d/nvidia-s0ix.conf" "options nvidia NVreg_EnableS0ixPowerManagement=1"; then
    run_step update-initramfs -u
    echo "[note] Reboot required for NVIDIA S0ix kernel module option to take effect."
  fi
else
  echo "[skip] No NVIDIA PCI GPU detected."
fi

echo "=== 5. Realtek r8169 (10ec:8168) runtime PM (hardware-gated) ==="
if command -v lspci >/dev/null 2>&1 && lspci -nn | grep -qi '10ec:8168'; then
  if write_file_if_changed "/etc/udev/rules.d/90-r8169-power.rules" 'ACTION=="add|change", SUBSYSTEM=="pci", ATTR{vendor}=="0x10ec", ATTR{device}=="0x8168", ATTR{power/control}="auto", ATTR{power/wakeup}="disabled"'; then
    run_step udevadm control --reload-rules
    run_step udevadm trigger --subsystem-match=pci --attr-match=vendor=0x10ec --attr-match=device=0x8168
  fi
else
  echo "[skip] No Realtek 10ec:8168 NIC detected."
fi

echo "=== Done ==="
if [[ "$DRY_RUN" -eq 0 ]]; then
  zramctl || true
  swapon --show || true
fi
