#!/usr/bin/python3
"""Automatically switch GNOME built-in display refresh rate on AC vs battery.

Uses GNOME Mutter's ``org.gnome.Mutter.DisplayConfig`` D-Bus API instead of raw
``xrandr`` so display scaling (e.g. 100%), layout, and external monitors remain
untouched across refresh-rate switches on both X11 and Wayland.

Usage:
    auto-refresh-rate.py --status
    auto-refresh-rate.py --once [--ac-rate 240] [--battery-rate 60]
    auto-refresh-rate.py --rate 60
    auto-refresh-rate.py --watch [--ac-rate 240] [--battery-rate 60]
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import signal
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

from gi.repository import Gio, GLib  # type: ignore[import-untyped]

DISPLAY_CONFIG_BUS = "org.gnome.Mutter.DisplayConfig"
DISPLAY_CONFIG_PATH = "/org/gnome/Mutter/DisplayConfig"
UPOWER_BUS = "org.freedesktop.UPower"
UPOWER_PATH = "/org/freedesktop/UPower"
LOGIN1_BUS = "org.freedesktop.login1"
LOGIN1_PATH = "/org/freedesktop/login1"

APPLY_METHOD_TEMPORARY = 1
RATE_TOLERANCE_HZ = 1.5


def log(msg: str) -> None:
    """Write a flushed status line to stdout for journald visibility."""
    print(f"[auto-refresh-rate] {msg}", flush=True)


def is_on_battery(system_bus: Optional[Gio.DBusConnection] = None) -> bool:
    """Return True when the laptop is running on battery power.

    Queries UPower's ``OnBattery`` property first (handles both barrel AC and
    USB-C PD chargers), falling back to ``/sys/class/power_supply``.

    Args:
        system_bus: Optional existing system D-Bus connection.

    Returns:
        True if running on battery, False if any external power source is online.
    """
    try:
        bus = system_bus or Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        res = bus.call_sync(
            UPOWER_BUS,
            UPOWER_PATH,
            "org.freedesktop.DBus.Properties",
            "Get",
            GLib.Variant("(ss)", (UPOWER_BUS, "OnBattery")),
            GLib.VariantType("(v)"),
            Gio.DBusCallFlags.NONE,
            2000,
            None,
        )
        return bool(res.unpack()[0])
    except Exception:
        pass

    ps_root = Path("/sys/class/power_supply")
    if ps_root.is_dir():
        for ps in ps_root.iterdir():
            try:
                ps_type = (ps / "type").read_text(encoding="utf-8").strip()
                if ps_type in ("Mains", "USB"):
                    if (ps / "online").read_text(encoding="utf-8").strip() == "1":
                        return False
            except OSError:
                continue
    return True


def get_display_state(
    session_bus: Gio.DBusConnection,
) -> Tuple[int, List[Any], List[Any], Dict[str, Any]]:
    """Fetch current monitor configuration from GNOME Mutter DisplayConfig."""
    res = session_bus.call_sync(
        DISPLAY_CONFIG_BUS,
        DISPLAY_CONFIG_PATH,
        DISPLAY_CONFIG_BUS,
        "GetCurrentState",
        None,
        None,
        Gio.DBusCallFlags.NONE,
        3000,
        None,
    )
    serial, monitors, logical_monitors, props = res.unpack()
    return int(serial), list(monitors), list(logical_monitors), dict(props)


def pick_builtin_connector(
    monitors: List[Any],
    requested: str,
) -> Optional[str]:
    """Identify the target connector name (explicit or built-in laptop panel)."""
    if requested != "auto":
        for spec, _, _ in monitors:
            if spec[0] == requested:
                return requested
        return None

    for spec, _, m_props in monitors:
        if m_props.get("is-builtin"):
            return str(spec[0])
    for spec, _, _ in monitors:
        if str(spec[0]).startswith("eDP"):
            return str(spec[0])
    return None


def find_current_mode(modes: List[Any]) -> Optional[Tuple[str, int, int, float]]:
    """Return ``(mode_id, width, height, rate)`` for the active mode."""
    for mode in modes:
        mode_id, width, height, rate, _, _, props = mode
        if props.get("is-current"):
            return str(mode_id), int(width), int(height), float(rate)
    return None


def find_target_mode(
    modes: List[Any],
    width: int,
    height: int,
    target_rate: float,
) -> Optional[Tuple[str, float]]:
    """Find the best non-interlaced mode matching resolution and target rate."""
    candidates: List[Tuple[float, str, float]] = []
    for mode in modes:
        mode_id, m_w, m_h, rate, _, _, props = mode
        if int(m_w) != width or int(m_h) != height:
            continue
        if props.get("is-interlaced"):
            continue
        diff = abs(float(rate) - target_rate)
        candidates.append((diff, str(mode_id), float(rate)))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    _, best_id, best_rate = candidates[0]
    return best_id, best_rate


def apply_refresh_rate(
    session_bus: Gio.DBusConnection,
    requested_output: str,
    target_rate: float,
    reason: str = "",
) -> bool:
    """Apply ``target_rate`` to the built-in display while preserving scaling/layout.

    Args:
        session_bus: Active user session D-Bus connection.
        requested_output: Connector name (e.g. ``eDP-1``) or ``auto``.
        target_rate: Desired refresh rate in Hz.
        reason: Optional human-readable trigger description for logs.

    Returns:
        True if state is valid (changed or already matched), False on error.
    """
    serial, monitors, logical_monitors, _ = get_display_state(session_bus)
    target_conn = pick_builtin_connector(monitors, requested_output)
    if not target_conn:
        log(f"target connector '{requested_output}' not found; skipping")
        return False

    modes_by_conn: Dict[str, List[Any]] = {
        str(spec[0]): list(modes) for spec, modes, _ in monitors
    }
    cur_mode = find_current_mode(modes_by_conn[target_conn])
    if not cur_mode:
        log(f"{target_conn} is currently inactive (off); skipping")
        return True

    cur_id, width, height, cur_rate = cur_mode
    if abs(cur_rate - target_rate) <= RATE_TOLERANCE_HZ:
        return True

    best = find_target_mode(modes_by_conn[target_conn], width, height, target_rate)
    if not best:
        log(f"no {width}x{height} mode near {target_rate:.0f}Hz on {target_conn}; skipping")
        return False
    new_mode_id, new_rate = best
    if new_mode_id == cur_id:
        return True

    new_logical: List[Tuple[int, int, float, int, bool, List[Tuple[str, str, Dict[str, Any]]]]] = []
    for x, y, scale, transform, primary, lm_monitors, _ in logical_monitors:
        mon_entries: List[Tuple[str, str, Dict[str, Any]]] = []
        for spec in lm_monitors:
            conn = str(spec[0])
            if conn == target_conn:
                mon_entries.append((conn, new_mode_id, {}))
            else:
                other_cur = find_current_mode(modes_by_conn.get(conn, []))
                if not other_cur:
                    log(f"cannot determine active mode for secondary {conn}; aborting")
                    return False
                mon_entries.append((conn, other_cur[0], {}))
        new_logical.append(
            (int(x), int(y), float(scale), int(transform), bool(primary), mon_entries)
        )

    params = GLib.Variant(
        "(uua(iiduba(ssa{sv}))a{sv})",
        (serial, APPLY_METHOD_TEMPORARY, new_logical, {}),
    )
    session_bus.call_sync(
        DISPLAY_CONFIG_BUS,
        DISPLAY_CONFIG_PATH,
        DISPLAY_CONFIG_BUS,
        "ApplyMonitorsConfig",
        params,
        None,
        Gio.DBusCallFlags.NONE,
        3000,
        None,
    )
    suffix = f" ({reason})" if reason else ""
    log(
        f"{target_conn} {width}x{height}: {cur_rate:.2f}Hz -> {new_rate:.2f}Hz{suffix}"
    )
    return True


def print_status(
    session_bus: Gio.DBusConnection,
    system_bus: Gio.DBusConnection,
    requested_output: str,
) -> int:
    """Print current power state and built-in display mode/scale."""
    on_batt = is_on_battery(system_bus)
    _, monitors, logical_monitors, _ = get_display_state(session_bus)
    conn = pick_builtin_connector(monitors, requested_output)
    power_label = "battery" if on_batt else "AC"
    if not conn:
        print(f"power={power_label} output={requested_output} status=not-found")
        return 1

    modes_by_conn = {str(spec[0]): list(modes) for spec, modes, _ in monitors}
    cur_mode = find_current_mode(modes_by_conn[conn])
    scale = None
    for _, _, lm_scale, _, _, lm_monitors, _ in logical_monitors:
        if any(str(spec[0]) == conn for spec in lm_monitors):
            scale = float(lm_scale)
            break

    if not cur_mode:
        print(f"power={power_label} output={conn} status=inactive")
        return 0

    _, width, height, rate = cur_mode
    scale_str = f"{scale:.2f}" if scale is not None else "unknown"
    print(
        f"power={power_label} output={conn} mode={width}x{height} "
        f"rate={rate:.2f}Hz scale={scale_str}"
    )
    return 0


def watch_loop(
    requested_output: str,
    ac_rate: float,
    battery_rate: float,
) -> int:
    """Run an event-driven GLib loop watching AC/battery and resume signals."""
    system_bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    session_bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    pending_timer: Dict[str, Optional[int]] = {"id": None}

    def reconcile(reason: str) -> bool:
        pending_timer["id"] = None
        on_batt = is_on_battery(system_bus)
        target = battery_rate if on_batt else ac_rate
        power = "battery" if on_batt else "AC"
        try:
            apply_refresh_rate(session_bus, requested_output, target, f"{power}, {reason}")
        except Exception as exc:
            log(f"apply failed ({reason}): {exc}")
        return False

    def schedule_reconcile(delay_ms: int, reason: str) -> None:
        if pending_timer["id"] is not None:
            GLib.source_remove(pending_timer["id"])
        pending_timer["id"] = GLib.timeout_add(delay_ms, reconcile, reason)

    # Wait briefly at login until Mutter DisplayConfig is ready
    for attempt in range(10):
        try:
            reconcile("startup")
            break
        except Exception as exc:
            if attempt == 9:
                log(f"startup apply failed: {exc}")
            time.sleep(1)

    def on_upower_props(
        _conn: Gio.DBusConnection,
        _sender: str,
        _path: str,
        _iface: str,
        _signal: str,
        params: GLib.Variant,
    ) -> None:
        iface_name, changed, _ = params.unpack()
        if iface_name == UPOWER_BUS and "OnBattery" in changed:
            schedule_reconcile(300, "power-change")

    def on_prepare_for_sleep(
        _conn: Gio.DBusConnection,
        _sender: str,
        _path: str,
        _iface: str,
        _signal: str,
        params: GLib.Variant,
    ) -> None:
        (sleeping,) = params.unpack()
        if not sleeping:
            schedule_reconcile(2000, "resume")

    system_bus.signal_subscribe(
        UPOWER_BUS,
        "org.freedesktop.DBus.Properties",
        "PropertiesChanged",
        UPOWER_PATH,
        None,
        Gio.DBusSignalFlags.NONE,
        on_upower_props,
    )
    system_bus.signal_subscribe(
        LOGIN1_BUS,
        "org.freedesktop.login1.Manager",
        "PrepareForSleep",
        LOGIN1_PATH,
        None,
        Gio.DBusSignalFlags.NONE,
        on_prepare_for_sleep,
    )

    loop = GLib.MainLoop()

    def _quit(_signum: Optional[int] = None) -> bool:
        loop.quit()
        return False

    for sig in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, _quit, sig)

    log(
        f"watching power/resume events (output={requested_output}, "
        f"AC={ac_rate:.0f}Hz, battery={battery_rate:.0f}Hz)"
    )
    loop.run()
    return 0


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Auto switch GNOME display refresh rate on AC/battery."
    )
    parser.add_argument(
        "--output",
        default=os.environ.get("AUTO_REFRESH_OUTPUT", "auto"),
        help="Display connector (default: auto-detect built-in panel)",
    )
    parser.add_argument(
        "--ac-rate",
        type=float,
        default=float(os.environ.get("AUTO_REFRESH_AC_RATE", "240")),
        help="Target refresh rate in Hz when plugged in (default: 240)",
    )
    parser.add_argument(
        "--battery-rate",
        type=float,
        default=float(os.environ.get("AUTO_REFRESH_BATTERY_RATE", "60")),
        help="Target refresh rate in Hz on battery (default: 60)",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--watch", action="store_true", help="Run as event-driven daemon")
    mode.add_argument("--once", action="store_true", help="Apply once for current power state")
    mode.add_argument("--status", action="store_true", help="Print current power and display state")
    mode.add_argument("--rate", type=float, help="Manually apply a specific refresh rate (Hz)")
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    """CLI entrypoint."""
    args = parse_args(argv)
    if args.watch:
        return watch_loop(args.output, args.ac_rate, args.battery_rate)

    system_bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    session_bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)

    if args.status:
        return print_status(session_bus, system_bus, args.output)

    if args.rate is not None:
        ok = apply_refresh_rate(session_bus, args.output, args.rate, "manual")
        return 0 if ok else 1

    on_batt = is_on_battery(system_bus)
    target = args.battery_rate if on_batt else args.ac_rate
    power = "battery" if on_batt else "AC"
    ok = apply_refresh_rate(session_bus, args.output, target, f"{power}, once")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
