#!/usr/bin/env bash
set -euo pipefail

# Unified X11 desktop app toggle (launch / raise / wake from tray / hide to tray).
# Supports Qt/Electron tray apps via StatusNotifierItem D-Bus + xdotool.
#
# Usage:
#   toggle-app.sh <wechat|feishu>
#
# Suggested GNOME custom shortcuts (Settings -> Keyboard -> Custom Shortcuts):
#   Ctrl+Alt+W  ->  $HOME/bin/toggle-app.sh wechat   (or $HOME/.local/bin/toggle-app.sh)
#   Ctrl+Alt+Q  ->  $HOME/bin/toggle-app.sh feishu

APP="${1:-}"
case "$APP" in
  wechat)
    find_pid() { pgrep -u "$USER" -x wechat | head -n 1 || true; }
    LAUNCH_CMD="/usr/bin/wechat"
    ;;
  feishu)
    find_pid() { pgrep -u "$USER" -f '^/usr/bin/bytedance-feishu-stable' | head -n 1 || true; }
    LAUNCH_CMD="/usr/bin/bytedance-feishu-stable"
    ;;
  *)
    echo "Usage: $0 <wechat|feishu>" >&2
    exit 2
    ;;
esac

find_sni_dest() {
  local pid="$1"
  gdbus call --session \
    --dest org.freedesktop.DBus \
    --object-path /org/freedesktop/DBus \
    --method org.freedesktop.DBus.ListNames 2>/dev/null \
    | grep -oE "org\.kde\.StatusNotifierItem-${pid}-[0-9]+" \
    | sort -t- -k3,3n \
    | tail -n 1 || true
}

tray_activate() {
  local pid="$1" dest
  dest="$(find_sni_dest "$pid")"
  dest="${dest:-org.kde.StatusNotifierItem-${pid}-1}"
  gdbus call --session \
    --dest "$dest" \
    --object-path /StatusNotifierItem \
    --method org.kde.StatusNotifierItem.Activate 0 0 >/dev/null 2>&1 || true
}

find_visible_main_wid() {
  local pid="$1" wid w h map
  while read -r wid; do
    [[ -n "$wid" ]] || continue
    map="$(xwininfo -id "$wid" 2>/dev/null | awk '/Map State:/{print $3}')"
    [[ "$map" == "IsViewable" ]] || continue
    w="$(xwininfo -id "$wid" 2>/dev/null | awk '/Width:/{print $2}')"
    h="$(xwininfo -id "$wid" 2>/dev/null | awk '/Height:/{print $2}')"
    if [[ "${w:-0}" -ge 300 && "${h:-0}" -ge 300 ]]; then
      echo "$wid"
      return 0
    fi
  done < <(xdotool search --pid "$pid" 2>/dev/null || true)
  return 1
}

pid="$(find_pid)"

# 1. Not running -> launch
if [[ -z "$pid" ]]; then
  nohup "$LAUNCH_CMD" >/dev/null 2>&1 &
  exit 0
fi

active_wid="$(xdotool getactivewindow 2>/dev/null || true)"
active_pid=""
if [[ -n "$active_wid" ]]; then
  active_pid="$(xprop -id "$active_wid" _NET_WM_PID 2>/dev/null | awk '{print $NF}' || true)"
fi

visible_wid="$(find_visible_main_wid "$pid" || true)"

# 2. Currently focused -> hide to tray (fallback: minimize)
if [[ -n "$active_wid" && "$active_pid" == "$pid" ]]; then
  tray_activate "$pid"
  sleep 0.12
  if [[ -n "$(find_visible_main_wid "$pid" || true)" ]]; then
    xdotool windowminimize "$active_wid" 2>/dev/null || true
  fi
  exit 0
fi

# 3. Visible behind other windows -> raise & focus
if [[ -n "$visible_wid" ]]; then
  xdotool windowactivate "$visible_wid" 2>/dev/null || true
  exit 0
fi

# 4. Hidden in tray or minimized -> wake via D-Bus tray, then focus
tray_activate "$pid"
for _ in 1 2 3 4 5; do
  sleep 0.08
  w="$(find_visible_main_wid "$pid" || true)"
  if [[ -n "$w" ]]; then
    xdotool windowactivate "$w" 2>/dev/null || true
    exit 0
  fi
done

any_wid="$(xdotool search --pid "$pid" 2>/dev/null | tail -n 1 || true)"
[[ -n "$any_wid" ]] && xdotool windowactivate "$any_wid" 2>/dev/null || true
