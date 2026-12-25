"""CLI / GUI entry point for Xbox KBM Bridge."""

from __future__ import annotations

import argparse
import sys

from controller_bridge import DEFAULT_CONFIG_PATH, XboxKbmBridge


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Use keyboard & mouse as a virtual Xbox 360 controller for Xbox Remote Play."
    )
    parser.add_argument(
        "--config",
        default=str(DEFAULT_CONFIG_PATH),
        help="Path to JSON configuration file (default: config.json).",
    )
    parser.add_argument(
        "--profile",
        default=None,
        help="Initial profile ID (e.g. gta_on_foot or gta_driving).",
    )
    parser.add_argument(
        "--no-gui",
        action="store_true",
        help="Run in console-only mode without the floating HUD window.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Do not connect to ViGEmBus (useful for testing mappings safely).",
    )
    parser.add_argument(
        "--start-active",
        action="store_true",
        help="Start capturing inputs immediately instead of starting paused.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    def print_status(msg: str) -> None:
        print(f"[XboxKBM] {msg}", flush=True)

    try:
        bridge = XboxKbmBridge(
            config_path=args.config,
            dry_run=args.dry_run,
            start_active=args.start_active,
            on_status=print_status,
        )
    except Exception as exc:
        print(f"[XboxKBM] ERROR: {exc}", file=sys.stderr)
        print(
            "[XboxKBM] Tip: On Windows, install the ViGEmBus driver and run setup_windows.bat.",
            file=sys.stderr,
        )
        return 1

    if args.profile:
        bridge.set_profile(args.profile)

    bridge.start()

    if args.no_gui:
        print_status("Running in console mode. Press F8 to toggle, F10 or Ctrl+C to quit.")
        try:
            bridge.wait()
        finally:
            bridge.stop()
        return 0

    try:
        from gui import BridgeHUD

        hud = BridgeHUD(bridge)
        hud.run()
    except Exception as exc:
        print_status(f"GUI unavailable ({exc}) — falling back to console mode.")
        try:
            bridge.wait()
        finally:
            bridge.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
