#!/bin/bash
# Idempotently set hid_apple fnmode=2 so F1-F12 act as standard function keys.
#
# Usage:
#   sudo change_keyboard_fn.sh

set -e

FNMODE_FILE="/sys/module/hid_apple/parameters/fnmode"
if [ -f "$FNMODE_FILE" ]; then
    # 幂等设为 2（F1-F12 默认功能键），避免与 /etc/modprobe.d/hid_apple.conf 冲突被反向切回 1
    echo 2 > "$FNMODE_FILE"
fi

