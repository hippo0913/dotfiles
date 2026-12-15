#!/usr/bin/env bash
# Configure Google Chrome Classic Dark mode and system-aligned web fonts.
#
# Usage:
#   apply-chrome-theme.sh [--restore]

set -euo pipefail

PREFS="${HOME}/.config/google-chrome/Default/Preferences"
BACKUP="${HOME}/.local/share/desktop-theme-backup-20261203-121350/chrome-Preferences.bak"

# Check whether the user's main Google Chrome profile is currently running.
# Arguments:
#   None
# Returns:
#   0 if the default Chrome profile is running, 1 otherwise.
check_chrome_running() {
  # Only match user's default Chrome profile (ignore MCP isolated profile)
  if pgrep -af '/opt/google/chrome/chrome' | grep -v 'type=' | grep -qv 'chrome-mcp-profile'; then
    return 0
  fi
  return 1
}

if [[ "${1:-}" == "--restore" ]]; then
  if check_chrome_running; then
    echo "Please close Google Chrome first, then re-run: $0 --restore" >&2
    exit 1
  fi
  cp "$BACKUP" "$PREFS"
  echo "Restored Chrome Preferences from $BACKUP"
  exit 0
fi

if [[ ! -f "$PREFS" ]]; then
  echo "Chrome Preferences not found: $PREFS" >&2
  exit 1
fi

if check_chrome_running; then
  echo "Google Chrome is currently running. Please close Chrome first so Preferences won't be overwritten, then run:"
  echo "  $0"
  exit 1
fi

mkdir -p "$(dirname "$BACKUP")"
cp -n "$PREFS" "$BACKUP"

python3 - "$PREFS" <<'PY'
import json, sys

path = sys.argv[1]
with open(path, "r", encoding="utf-8") as f:
    data = json.load(f)

# 1. Use Chrome Classic Dark (system_theme: 0=Classic, NOT 1=GTK) & Dark color scheme (2=Dark)
# Avoids GTK3 semi-transparent headerbar (e.g. Fluent-round-Dark) turning inactive tab text low-contrast
data.setdefault("extensions", {}).setdefault("theme", {})["system_theme"] = 0
data.setdefault("browser", {}).setdefault("theme", {})["color_scheme"] = 2
data["browser"]["theme"]["color_scheme2"] = 2

# 2. Align web fonts with system Inter + HarmonyOS Sans SC + Sarasa Term SC Nerd
fonts = data.setdefault("webkit", {}).setdefault("webprefs", {}).setdefault("fonts", {})
fonts.setdefault("standard", {})["Zyyy"] = "Inter"
fonts["standard"]["Hans"] = "HarmonyOS Sans SC"
fonts.setdefault("sansserif", {})["Zyyy"] = "Inter"
fonts["sansserif"]["Hans"] = "HarmonyOS Sans SC"
fonts.setdefault("fixed", {})["Zyyy"] = "Sarasa Term SC Nerd"
fonts["fixed"]["Hans"] = "Sarasa Term SC Nerd"

with open(path, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, separators=(",", ":"))

print("Updated Chrome Preferences OK: Classic Dark mode (no GTK tint bug) + Inter / HarmonyOS Sans SC / Sarasa Term SC Nerd")
PY
