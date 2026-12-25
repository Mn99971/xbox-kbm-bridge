"""Core keyboard & mouse to virtual Xbox 360 controller bridge.

Uses ViGEmBus via `vgamepad` on Windows to expose a real virtual XInput
gamepad that works with the native Xbox app (Xbox Remote Play / Cloud Gaming).
Includes a dry-run backend for testing without ViGEmBus.
"""

from __future__ import annotations

import copy
import ctypes
import json
import math
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

IS_WINDOWS = platform.system() == "Windows"

try:
    import vgamepad as vg  # type: ignore[import-untyped]
except Exception:
    vg = None

try:
    from pynput import keyboard, mouse  # type: ignore[import-untyped]
except Exception:
    keyboard = None
    mouse = None

if IS_WINDOWS:
    try:
        import winsound
    except Exception:
        winsound = None  # type: ignore[assignment]
else:
    winsound = None  # type: ignore[assignment]


APP_NAME = "XboxKBMBridge"


def get_bundle_dir() -> Path:
    """Return directory containing bundled read-only resources (PyInstaller or source)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent


def get_user_config_path() -> Path:
    """Return writable config path next to exe/script, falling back to %APPDATA%."""
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidate = exe_dir / "config.json"
        if candidate.exists() and os.access(candidate, os.W_OK):
            return candidate
        try:
            test_file = exe_dir / ".write_test"
            test_file.write_text("", encoding="utf-8")
            test_file.unlink(missing_ok=True)
            return candidate
        except OSError:
            appdata = Path(os.environ.get("APPDATA", Path.home())) / APP_NAME
            appdata.mkdir(parents=True, exist_ok=True)
            return appdata / "config.json"
    return Path(__file__).resolve().parent / "config.json"


DEFAULT_CONFIG_PATH = get_user_config_path()
BUNDLED_CONFIG_PATH = get_bundle_dir() / "config.json"

DIGITAL_BUTTONS = {
    "A",
    "B",
    "X",
    "Y",
    "LB",
    "RB",
    "BACK",
    "START",
    "LS_CLICK",
    "RS_CLICK",
    "DPAD_UP",
    "DPAD_DOWN",
    "DPAD_LEFT",
    "DPAD_RIGHT",
    "GUIDE",
}

ALL_CONTROL_TARGETS: list[tuple[str, str, str]] = [
    # (target_id, display_label, category)
    ("LS_UP", "Left Stick Up", "Movement"),
    ("LS_DOWN", "Left Stick Down", "Movement"),
    ("LS_LEFT", "Left Stick Left", "Movement"),
    ("LS_RIGHT", "Left Stick Right", "Movement"),
    ("LS_CLICK", "Left Stick Click (L3)", "Movement"),
    ("RS_UP", "Right Stick Up", "Camera"),
    ("RS_DOWN", "Right Stick Down", "Camera"),
    ("RS_LEFT", "Right Stick Left", "Camera"),
    ("RS_RIGHT", "Right Stick Right", "Camera"),
    ("RS_CLICK", "Right Stick Click (R3)", "Camera"),
    ("RT", "Right Trigger (RT)", "Triggers & Bumpers"),
    ("LT", "Left Trigger (LT)", "Triggers & Bumpers"),
    ("RB", "Right Bumper (RB)", "Triggers & Bumpers"),
    ("LB", "Left Bumper (LB)", "Triggers & Bumpers"),
    ("A", "A Button", "Face Buttons"),
    ("B", "B Button", "Face Buttons"),
    ("X", "X Button", "Face Buttons"),
    ("Y", "Y Button", "Face Buttons"),
    ("DPAD_UP", "D-Pad Up", "D-Pad & Menu"),
    ("DPAD_DOWN", "D-Pad Down", "D-Pad & Menu"),
    ("DPAD_LEFT", "D-Pad Left", "D-Pad & Menu"),
    ("DPAD_RIGHT", "D-Pad Right", "D-Pad & Menu"),
    ("START", "Menu / Start", "D-Pad & Menu"),
    ("BACK", "View / Back", "D-Pad & Menu"),
]

MOUSE_BUTTON_NAMES = {"left", "right", "middle", "x1", "x2"}


@dataclass
class GamepadState:
    lx: float = 0.0
    ly: float = 0.0
    rx: float = 0.0
    ry: float = 0.0
    lt: float = 0.0
    rt: float = 0.0
    buttons: set[str] = field(default_factory=set)


@dataclass
class BridgeSnapshot:
    active: bool
    profile_id: str
    profile_label: str
    backend_name: str
    driver_ok: bool
    lx: float
    ly: float
    rx: float
    ry: float
    lt: float
    rt: float
    buttons: list[str]
    pressed_keys: list[str]
    loop_hz: float
    mouse_dx: float
    mouse_dy: float


def check_vigembus_installed() -> bool:
    """Return True if ViGEmBus driver appears installed on Windows."""
    if not IS_WINDOWS:
        return False
    try:
        proc = subprocess.run(
            ["sc", "query", "ViGEmBus"],
            capture_output=True,
            text=True,
            timeout=3,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return proc.returncode == 0
    except Exception:
        return False


def play_sound_cue(kind: str, enabled: bool = True) -> None:
    """Play a gentle non-blocking beep cue on Windows."""
    if not enabled or not IS_WINDOWS or winsound is None:
        return

    def _beep() -> None:
        try:
            if kind == "activate":
                winsound.Beep(880, 70)
                winsound.Beep(1175, 90)
            elif kind == "pause":
                winsound.Beep(740, 70)
                winsound.Beep(523, 90)
            elif kind == "profile":
                winsound.Beep(988, 65)
            elif kind == "error":
                winsound.Beep(330, 180)
        except Exception:
            pass

    threading.Thread(target=_beep, daemon=True).start()


def ensure_config_exists(path: Path | str = DEFAULT_CONFIG_PATH) -> Path:
    target = Path(path)
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        if BUNDLED_CONFIG_PATH.exists():
            shutil.copy2(BUNDLED_CONFIG_PATH, target)
        else:
            save_config(default_config_dict(), target)
    return target


def default_config_dict() -> dict[str, Any]:
    if BUNDLED_CONFIG_PATH.exists():
        with BUNDLED_CONFIG_PATH.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    return {
        "active_profile": "gta_on_foot",
        "toggle_key": "f8",
        "quit_key": "f10",
        "sound_cues": True,
        "always_on_top": False,
        "profile_keys": {"f1": "gta_on_foot", "f2": "gta_driving"},
        "update_hz": 120,
        "mouse": {
            "sensitivity": 0.018,
            "smoothing": 0.35,
            "curve_exponent": 1.35,
            "deadzone": 0.08,
            "invert_y": False,
            "decay_rate": 0.18,
            "max_stick": 1.0,
        },
        "steering": {"ramp_speed": 6.0, "return_speed": 10.0},
        "profiles": {
            "gta_on_foot": {
                "label": "GTA On-Foot",
                "description": "WASD move, Mouse camera/aim, LMB shoot (RT), RMB aim (LT)",
                "smooth_steering": False,
                "keys": {
                    "w": "LS_UP",
                    "s": "LS_DOWN",
                    "a": "LS_LEFT",
                    "d": "LS_RIGHT",
                    "space": "X",
                    "shift": "A",
                    "ctrl": "LS_CLICK",
                    "c": "RS_CLICK",
                    "e": "DPAD_RIGHT",
                    "f": "Y",
                    "r": "B",
                    "q": "RB",
                    "tab": "LB",
                    "g": "DPAD_LEFT",
                    "enter": "START",
                    "m": "BACK",
                },
                "mouse_buttons": {"left": "RT", "right": "LT", "middle": "RS_CLICK"},
            },
            "gta_driving": {
                "label": "GTA Driving",
                "description": "W gas (RT), S brake/reverse (LT), A/D smooth steer, Space handbrake (RB)",
                "smooth_steering": True,
                "keys": {
                    "w": "RT",
                    "s": "LT",
                    "a": "LS_LEFT",
                    "d": "LS_RIGHT",
                    "space": "RB",
                    "f": "Y",
                    "q": "LB",
                    "e": "LS_CLICK",
                    "h": "LS_CLICK",
                    "c": "BACK",
                    "r": "X",
                    "enter": "START",
                    "m": "BACK",
                },
                "mouse_buttons": {"left": "X", "right": "LB", "middle": "RS_CLICK"},
            },
        },
    }


def load_config(path: Path | str = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    target = ensure_config_exists(path)
    with target.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    # Merge any newly added top-level keys seamlessly
    defaults = default_config_dict()
    for key, val in defaults.items():
        if key not in data:
            data[key] = copy.deepcopy(val)
    return data


def save_config(config: dict[str, Any], path: Path | str = DEFAULT_CONFIG_PATH) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as fh:
        json.dump(config, fh, indent=2)
        fh.write("\n")


def clamp(value: float, low: float = -1.0, high: float = 1.0) -> float:
    if value < low:
        return low
    if value > high:
        return high
    return value


def clamp_radial(x: float, y: float, max_mag: float = 1.0) -> tuple[float, float]:
    mag = math.hypot(x, y)
    if mag > max_mag and mag > 0.0:
        scale = max_mag / mag
        return x * scale, y * scale
    return x, y


def apply_curve_and_deadzone(
    dx: float,
    dy: float,
    sensitivity: float,
    curve_exponent: float,
    deadzone: float,
    max_stick: float = 1.0,
) -> tuple[float, float]:
    """Map raw mouse delta (pixels) to right-stick vector with curve & anti-deadzone."""
    if dx == 0.0 and dy == 0.0:
        return 0.0, 0.0

    raw_x = dx * sensitivity
    raw_y = -dy * sensitivity
    mag = math.hypot(raw_x, raw_y)
    if mag < 1e-6:
        return 0.0, 0.0

    nx = raw_x / mag
    ny = raw_y / mag

    curved = min(mag, 1.0) ** max(curve_exponent, 0.2)
    dz = clamp(deadzone, 0.0, 0.6)
    out_mag = min(dz + (max_stick - dz) * curved, max_stick)
    return nx * out_mag, ny * out_mag


class MouseLookProcessor:
    """Converts per-tick mouse pixel deltas into smooth analog stick deflection."""

    def __init__(
        self,
        sensitivity: float = 0.018,
        smoothing: float = 0.35,
        curve_exponent: float = 1.35,
        deadzone: float = 0.08,
        invert_y: bool = False,
        decay_rate: float = 0.18,
        max_stick: float = 1.0,
    ) -> None:
        self.sensitivity = sensitivity
        self.smoothing = smoothing
        self.curve_exponent = curve_exponent
        self.deadzone = deadzone
        self.invert_y = invert_y
        self.decay_rate = decay_rate
        self.max_stick = max_stick
        self._sx = 0.0
        self._sy = 0.0

    def reset(self) -> None:
        self._sx = 0.0
        self._sy = 0.0

    def update(self, dx: float, dy: float) -> tuple[float, float]:
        if self.invert_y:
            dy = -dy

        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            decay = clamp(self.decay_rate, 0.0, 0.99)
            self._sx *= decay
            self._sy *= decay
            if math.hypot(self._sx, self._sy) < 0.015:
                self._sx = 0.0
                self._sy = 0.0
            return self._sx, self._sy

        tx, ty = apply_curve_and_deadzone(
            dx=dx,
            dy=dy,
            sensitivity=self.sensitivity,
            curve_exponent=self.curve_exponent,
            deadzone=self.deadzone,
            max_stick=self.max_stick,
        )

        alpha = 1.0 - clamp(self.smoothing, 0.0, 0.95)
        self._sx = self._sx + (tx - self._sx) * alpha
        self._sy = self._sy + (ty - self._sy) * alpha
        self._sx, self._sy = clamp_radial(self._sx, self._sy, self.max_stick)
        return self._sx, self._sy


def ramp_value(current: float, target: float, dt: float, ramp_speed: float, return_speed: float) -> float:
    """Smoothly ramp an axis toward target (used for keyboard steering)."""
    if abs(target) < 1e-6:
        speed = return_speed
    elif (current > 0 and target < 0) or (current < 0 and target > 0):
        speed = max(ramp_speed, return_speed) * 1.4
    else:
        speed = ramp_speed

    step = speed * dt
    diff = target - current
    if abs(diff) <= step:
        return target
    return current + math.copysign(step, diff)


def normalize_key_name(key: Any) -> str | None:
    """Convert a pynput key object into a canonical lowercase name."""
    if key is None:
        return None
    if hasattr(key, "char") and key.char is not None:
        ch = key.char.lower()
        if len(ch) == 1 and ord(ch) < 32:
            if ch in ("\r", "\n"):
                return "enter"
            if ch == "\t":
                return "tab"
            if ch == "\x1b":
                return "esc"
            return None
        return ch
    if hasattr(key, "name") and key.name:
        name = str(key.name).lower()
        aliases = {
            "ctrl_l": "ctrl",
            "ctrl_r": "ctrl",
            "shift_l": "shift",
            "shift_r": "shift",
            "alt_l": "alt",
            "alt_r": "alt",
            "alt_gr": "alt",
            "cmd": "win",
            "cmd_l": "win",
            "cmd_r": "win",
            "escape": "esc",
            "return": "enter",
        }
        return aliases.get(name, name)
    return None


def normalize_mouse_button(button: Any) -> str | None:
    if button is None:
        return None
    name = getattr(button, "name", None)
    if name:
        return str(name).lower()
    text = str(button).lower()
    for candidate in ("left", "right", "middle", "x1", "x2"):
        if candidate in text:
            return candidate
    return None


def format_binding_display(source: str, name: str) -> str:
    if source == "mouse":
        labels = {
            "left": "Mouse Left",
            "right": "Mouse Right",
            "middle": "Mouse Mid",
            "x1": "Mouse Back (X1)",
            "x2": "Mouse Fwd (X2)",
        }
        return labels.get(name, f"Mouse {name.upper()}")
    return name.upper()


def get_bindings_for_target(profile: dict[str, Any], target_id: str) -> list[tuple[str, str]]:
    """Return all (source, input_name) bound to a controller target."""
    result: list[tuple[str, str]] = []
    for k, v in profile.get("keys", {}).items():
        if str(v).upper() == target_id:
            result.append(("key", str(k).lower()))
    for m, v in profile.get("mouse_buttons", {}).items():
        if str(v).upper() == target_id:
            result.append(("mouse", str(m).lower()))
    return result


class DryRunGamepad:
    """No-op virtual gamepad backend used for testing or when ViGEmBus is unavailable."""

    def __init__(self, label: str = "Dry-Run (no ViGEmBus)") -> None:
        self.name = label
        self.last_state = GamepadState()

    def apply(self, state: GamepadState) -> None:
        self.last_state = GamepadState(
            lx=state.lx,
            ly=state.ly,
            rx=state.rx,
            ry=state.ry,
            lt=state.lt,
            rt=state.rt,
            buttons=set(state.buttons),
        )

    def reset(self) -> None:
        self.last_state = GamepadState()

    def close(self) -> None:
        self.reset()


class VigemGamepadBackend:
    """Real Xbox 360 virtual controller powered by ViGEmBus via `vgamepad`."""

    name = "ViGEmBus Xbox 360"

    def __init__(self) -> None:
        if vg is None:
            raise RuntimeError(
                "vgamepad is not installed. Run `pip install -r requirements.txt` "
                "and install the ViGEmBus driver on Windows."
            )
        self._pad = vg.VX360Gamepad()
        self._button_map = {
            "A": vg.XUSB_BUTTON.XUSB_GAMEPAD_A,
            "B": vg.XUSB_BUTTON.XUSB_GAMEPAD_B,
            "X": vg.XUSB_BUTTON.XUSB_GAMEPAD_X,
            "Y": vg.XUSB_BUTTON.XUSB_GAMEPAD_Y,
            "LB": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER,
            "RB": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER,
            "BACK": vg.XUSB_BUTTON.XUSB_GAMEPAD_BACK,
            "START": vg.XUSB_BUTTON.XUSB_GAMEPAD_START,
            "LS_CLICK": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_THUMB,
            "RS_CLICK": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_THUMB,
            "DPAD_UP": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP,
            "DPAD_DOWN": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN,
            "DPAD_LEFT": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_LEFT,
            "DPAD_RIGHT": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT,
            "GUIDE": vg.XUSB_BUTTON.XUSB_GAMEPAD_GUIDE,
        }
        self._pressed: set[str] = set()

    def apply(self, state: GamepadState) -> None:
        for btn in self._pressed - state.buttons:
            xbtn = self._button_map.get(btn)
            if xbtn is not None:
                self._pad.release_button(button=xbtn)

        for btn in state.buttons - self._pressed:
            xbtn = self._button_map.get(btn)
            if xbtn is not None:
                self._pad.press_button(button=xbtn)

        self._pressed = set(state.buttons)

        self._pad.left_trigger_float(value_float=clamp(state.lt, 0.0, 1.0))
        self._pad.right_trigger_float(value_float=clamp(state.rt, 0.0, 1.0))
        self._pad.left_joystick_float(
            x_value_float=clamp(state.lx, -1.0, 1.0),
            y_value_float=clamp(state.ly, -1.0, 1.0),
        )
        self._pad.right_joystick_float(
            x_value_float=clamp(state.rx, -1.0, 1.0),
            y_value_float=clamp(state.ry, -1.0, 1.0),
        )
        self._pad.update()

    def reset(self) -> None:
        self._pressed.clear()
        self._pad.reset()
        self._pad.update()

    def close(self) -> None:
        self.reset()


class WindowsCursorLocker:
    """Recenters cursor to screen center on Windows for true mouse-look camera control."""

    def __init__(self) -> None:
        self._enabled = False
        self._center_x = 0
        self._center_y = 0
        self._user32 = ctypes.windll.user32 if IS_WINDOWS else None

    def _compute_center(self) -> tuple[int, int]:
        if not self._user32:
            return 0, 0
        width = int(self._user32.GetSystemMetrics(0))
        height = int(self._user32.GetSystemMetrics(1))
        return width // 2, height // 2

    def lock(self) -> None:
        if not self._user32:
            return
        self._center_x, self._center_y = self._compute_center()
        self._user32.SetCursorPos(self._center_x, self._center_y)
        self._enabled = True

    def unlock(self) -> None:
        self._enabled = False

    def poll_delta(self) -> tuple[float, float]:
        if not self._enabled or not self._user32:
            return 0.0, 0.0

        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        pt = POINT()
        self._user32.GetCursorPos(ctypes.byref(pt))
        dx = float(pt.x - self._center_x)
        dy = float(pt.y - self._center_y)
        if dx != 0.0 or dy != 0.0:
            self._user32.SetCursorPos(self._center_x, self._center_y)
        return dx, dy


def compute_gamepad_state(
    pressed_keys: set[str],
    pressed_mouse_buttons: set[str],
    profile: dict[str, Any],
    mouse_stick: tuple[float, float],
    prev_lx: float = 0.0,
    dt: float = 1.0 / 120.0,
    smooth_steering: bool = False,
    steering_cfg: dict[str, Any] | None = None,
) -> GamepadState:
    """Compute a complete virtual Xbox 360 state from currently held inputs."""
    state = GamepadState()
    targets: list[str] = []

    key_map = profile.get("keys", {})
    for key in pressed_keys:
        target = key_map.get(key)
        if target:
            targets.append(str(target).upper())

    mouse_map = profile.get("mouse_buttons", {})
    for btn in pressed_mouse_buttons:
        target = mouse_map.get(btn)
        if target:
            targets.append(str(target).upper())

    ls_x = 0.0
    ls_y = 0.0
    rs_x = 0.0
    rs_y = 0.0

    for target in targets:
        if target in DIGITAL_BUTTONS:
            state.buttons.add(target)
        elif target == "LT":
            state.lt = 1.0
        elif target == "RT":
            state.rt = 1.0
        elif target == "LS_UP":
            ls_y += 1.0
        elif target == "LS_DOWN":
            ls_y -= 1.0
        elif target == "LS_LEFT":
            ls_x -= 1.0
        elif target == "LS_RIGHT":
            ls_x += 1.0
        elif target == "RS_UP":
            rs_y += 1.0
        elif target == "RS_DOWN":
            rs_y -= 1.0
        elif target == "RS_LEFT":
            rs_x -= 1.0
        elif target == "RS_RIGHT":
            rs_x += 1.0

    if smooth_steering:
        sc = steering_cfg or {}
        ramp_speed = float(sc.get("ramp_speed", 6.0))
        return_speed = float(sc.get("return_speed", 10.0))
        ls_x = ramp_value(prev_lx, clamp(ls_x), dt, ramp_speed, return_speed)

    state.lx, state.ly = clamp_radial(ls_x, ls_y, 1.0)

    mx, my = mouse_stick
    if abs(rs_x) > 0.0 or abs(rs_y) > 0.0:
        state.rx, state.ry = clamp_radial(rs_x + mx, rs_y + my, 1.0)
    else:
        state.rx, state.ry = clamp_radial(mx, my, 1.0)

    return state


class XboxKbmBridge:
    """Main runtime orchestrator connecting listeners, remapping API, and ViGEmBus."""

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        config_path: Path | str = DEFAULT_CONFIG_PATH,
        dry_run: bool = False,
        start_active: bool = False,
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        self.config_path = Path(config_path)
        self.config = copy.deepcopy(config) if config is not None else load_config(self.config_path)
        self.on_status = on_status

        self.driver_ok = False
        self.backend: VigemGamepadBackend | DryRunGamepad
        if dry_run or not IS_WINDOWS or vg is None:
            self.backend = DryRunGamepad()
        else:
            try:
                self.backend = VigemGamepadBackend()
                self.driver_ok = True
            except Exception as exc:
                self.backend = DryRunGamepad("Driver Missing (Install ViGEmBus)")
                self._emit(f"ViGEmBus unavailable ({exc}) — running in preview mode.")

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._kb_listener: Any = None
        self._mouse_listener: Any = None
        self._cursor_locker = WindowsCursorLocker()

        self._active = start_active
        self._capture_callback: Callable[[str, str], None] | None = None
        self._profile_id = str(self.config.get("active_profile", "gta_on_foot"))
        if self._profile_id not in self.config.get("profiles", {}):
            self._profile_id = next(iter(self.config["profiles"].keys()))

        self._pressed_keys: set[str] = set()
        self._pressed_mouse_buttons: set[str] = set()
        self._pending_mouse_dx = 0.0
        self._pending_mouse_dy = 0.0
        self._last_mouse_pos: tuple[float, float] | None = None
        self._prev_lx = 0.0
        self._last_dx = 0.0
        self._last_dy = 0.0
        self._measured_hz = 0.0
        self._state = GamepadState()

        mcfg = self.config.get("mouse", {})
        self.mouse_processor = MouseLookProcessor(
            sensitivity=float(mcfg.get("sensitivity", 0.018)),
            smoothing=float(mcfg.get("smoothing", 0.35)),
            curve_exponent=float(mcfg.get("curve_exponent", 1.35)),
            deadzone=float(mcfg.get("deadzone", 0.08)),
            invert_y=bool(mcfg.get("invert_y", False)),
            decay_rate=float(mcfg.get("decay_rate", 0.18)),
            max_stick=float(mcfg.get("max_stick", 1.0)),
        )

    def _emit(self, message: str) -> None:
        if self.on_status:
            self.on_status(message)

    def try_connect_driver(self) -> bool:
        """Attempt to reconnect to ViGEmBus after the user installs it."""
        if not IS_WINDOWS or vg is None:
            return False
        try:
            new_backend = VigemGamepadBackend()
            old = self.backend
            with self._lock:
                self.backend = new_backend
                self.driver_ok = True
            old.close()
            self._emit("Connected to ViGEmBus Xbox 360 virtual controller!")
            return True
        except Exception as exc:
            self._emit(f"Still unable to connect to ViGEmBus: {exc}")
            return False

    @property
    def is_active(self) -> bool:
        with self._lock:
            return self._active

    @property
    def profile_id(self) -> str:
        with self._lock:
            return self._profile_id

    @property
    def sound_cues(self) -> bool:
        return bool(self.config.get("sound_cues", True))

    def set_sound_cues(self, enabled: bool) -> None:
        with self._lock:
            self.config["sound_cues"] = bool(enabled)

    def begin_input_capture(self, callback: Callable[[str, str], None]) -> None:
        """Capture the next key or mouse click for interactive remapping."""
        if self.is_active:
            self.set_active(False)
        with self._lock:
            self._capture_callback = callback

    def cancel_input_capture(self) -> None:
        with self._lock:
            self._capture_callback = None

    def set_active(self, active: bool) -> None:
        with self._lock:
            self._active = active
            self._pending_mouse_dx = 0.0
            self._pending_mouse_dy = 0.0
            self._last_mouse_pos = None
            self.mouse_processor.reset()
            if not active:
                self._pressed_keys.clear()
                self._pressed_mouse_buttons.clear()
                self._prev_lx = 0.0
                self._state = GamepadState()
        if active:
            self._cursor_locker.lock()
            play_sound_cue("activate", self.sound_cues)
            self._emit(f"ACTIVE — Profile: {self.current_profile_label()} ({self.config.get('toggle_key', 'F8').upper()} to pause)")
        else:
            self._cursor_locker.unlock()
            self.backend.reset()
            play_sound_cue("pause", self.sound_cues)
            self._emit(f"PAUSED — cursor unlocked ({self.config.get('toggle_key', 'F8').upper()} to resume)")

    def toggle_active(self) -> bool:
        new_state = not self.is_active
        self.set_active(new_state)
        return new_state

    def list_profiles(self) -> list[tuple[str, str]]:
        with self._lock:
            profiles = self.config.get("profiles", {})
            return [(pid, str(pdata.get("label", pid))) for pid, pdata in profiles.items()]

    def set_profile(self, profile_id: str) -> None:
        with self._lock:
            if profile_id not in self.config.get("profiles", {}):
                return
            changed = profile_id != self._profile_id
            self._profile_id = profile_id
            self.config["active_profile"] = profile_id
            self._prev_lx = 0.0
            self.mouse_processor.reset()
        if changed:
            play_sound_cue("profile", self.sound_cues)
            self._emit(f"Switched profile → {self.current_profile_label()}")

    def create_profile(self, label: str, clone_from: str | None = None) -> str:
        slug = "".join(ch.lower() if ch.isalnum() else "_" for ch in label).strip("_") or "custom_profile"
        with self._lock:
            profiles = self.config.setdefault("profiles", {})
            pid = slug
            idx = 2
            while pid in profiles:
                pid = f"{slug}_{idx}"
                idx += 1
            if clone_from and clone_from in profiles:
                new_prof = copy.deepcopy(profiles[clone_from])
                new_prof["label"] = label.strip() or pid
                new_prof["description"] = f"Custom profile cloned from {profiles[clone_from].get('label', clone_from)}"
            else:
                new_prof = {
                    "label": label.strip() or pid,
                    "description": "Custom keyboard & mouse mapping",
                    "smooth_steering": False,
                    "keys": {},
                    "mouse_buttons": {},
                }
            profiles[pid] = new_prof
        self._emit(f"Created profile → {new_prof['label']}")
        return pid

    def delete_profile(self, profile_id: str) -> bool:
        with self._lock:
            profiles = self.config.get("profiles", {})
            if len(profiles) <= 1 or profile_id not in profiles:
                return False
            del profiles[profile_id]
            # Remove hotkey references
            pk = self.config.get("profile_keys", {})
            self.config["profile_keys"] = {k: v for k, v in pk.items() if v != profile_id}
            if self._profile_id == profile_id:
                self._profile_id = next(iter(profiles.keys()))
                self.config["active_profile"] = self._profile_id
        self._emit(f"Deleted profile '{profile_id}'.")
        return True

    def set_binding(self, profile_id: str, target_id: str, source: str, input_name: str) -> None:
        """Bind a keyboard key or mouse button to a controller target in the profile."""
        norm_input = input_name.lower()
        target_upper = target_id.upper()
        with self._lock:
            prof = self.config.get("profiles", {}).get(profile_id)
            if not prof:
                return
            map_key = "mouse_buttons" if source == "mouse" else "keys"
            mapping = prof.setdefault(map_key, {})
            # Replace existing binding for this exact physical input
            mapping[norm_input] = target_upper

    def clear_target_bindings(self, profile_id: str, target_id: str) -> None:
        target_upper = target_id.upper()
        with self._lock:
            prof = self.config.get("profiles", {}).get(profile_id)
            if not prof:
                return
            prof["keys"] = {k: v for k, v in prof.get("keys", {}).items() if str(v).upper() != target_upper}
            prof["mouse_buttons"] = {
                k: v for k, v in prof.get("mouse_buttons", {}).items() if str(v).upper() != target_upper
            }

    def set_profile_smooth_steering(self, profile_id: str, enabled: bool) -> None:
        with self._lock:
            prof = self.config.get("profiles", {}).get(profile_id)
            if prof is not None:
                prof["smooth_steering"] = bool(enabled)

    def reset_profile_to_default(self, profile_id: str) -> bool:
        defaults = default_config_dict().get("profiles", {})
        if profile_id not in defaults:
            return False
        with self._lock:
            self.config.setdefault("profiles", {})[profile_id] = copy.deepcopy(defaults[profile_id])
        self._emit(f"Reset profile '{profile_id}' to defaults.")
        return True

    def set_global_hotkey(self, role: str, key_name: str) -> None:
        norm = key_name.lower()
        with self._lock:
            if role in ("toggle_key", "quit_key"):
                self.config[role] = norm
            elif role.startswith("profile:"):
                pid = role.split(":", 1)[1]
                pk = self.config.setdefault("profile_keys", {})
                # Remove old hotkey pointing to this profile
                pk = {k: v for k, v in pk.items() if v != pid}
                pk[norm] = pid
                self.config["profile_keys"] = pk

    def current_profile_label(self) -> str:
        profiles = self.config.get("profiles", {})
        return str(profiles.get(self._profile_id, {}).get("label", self._profile_id))

    def update_mouse_settings(
        self,
        *,
        sensitivity: float | None = None,
        smoothing: float | None = None,
        curve_exponent: float | None = None,
        deadzone: float | None = None,
        decay_rate: float | None = None,
        invert_y: bool | None = None,
    ) -> None:
        with self._lock:
            mcfg = self.config.setdefault("mouse", {})
            if sensitivity is not None:
                self.mouse_processor.sensitivity = float(sensitivity)
                mcfg["sensitivity"] = float(sensitivity)
            if smoothing is not None:
                self.mouse_processor.smoothing = float(smoothing)
                mcfg["smoothing"] = float(smoothing)
            if curve_exponent is not None:
                self.mouse_processor.curve_exponent = float(curve_exponent)
                mcfg["curve_exponent"] = float(curve_exponent)
            if deadzone is not None:
                self.mouse_processor.deadzone = float(deadzone)
                mcfg["deadzone"] = float(deadzone)
            if decay_rate is not None:
                self.mouse_processor.decay_rate = float(decay_rate)
                mcfg["decay_rate"] = float(decay_rate)
            if invert_y is not None:
                self.mouse_processor.invert_y = bool(invert_y)
                mcfg["invert_y"] = bool(invert_y)

    def update_steering_settings(self, *, ramp_speed: float | None = None, return_speed: float | None = None) -> None:
        with self._lock:
            scfg = self.config.setdefault("steering", {})
            if ramp_speed is not None:
                scfg["ramp_speed"] = float(ramp_speed)
            if return_speed is not None:
                scfg["return_speed"] = float(return_speed)

    def save_settings(self, path: Path | str | None = None) -> None:
        target = Path(path) if path else self.config_path
        with self._lock:
            data = copy.deepcopy(self.config)
        save_config(data, target)
        self._emit(f"Saved settings to {target.name}")

    def load_settings_from(self, path: Path | str) -> None:
        data = load_config(path)
        with self._lock:
            self.config = data
            if self._profile_id not in data.get("profiles", {}):
                self._profile_id = next(iter(data["profiles"].keys()))
            mcfg = data.get("mouse", {})
            self.mouse_processor.sensitivity = float(mcfg.get("sensitivity", 0.018))
            self.mouse_processor.smoothing = float(mcfg.get("smoothing", 0.35))
            self.mouse_processor.curve_exponent = float(mcfg.get("curve_exponent", 1.35))
            self.mouse_processor.deadzone = float(mcfg.get("deadzone", 0.08))
            self.mouse_processor.decay_rate = float(mcfg.get("decay_rate", 0.18))
            self.mouse_processor.invert_y = bool(mcfg.get("invert_y", False))
        self._emit(f"Imported settings from {Path(path).name}")

    def snapshot(self) -> BridgeSnapshot:
        with self._lock:
            profiles = self.config.get("profiles", {})
            label = str(profiles.get(self._profile_id, {}).get("label", self._profile_id))
            return BridgeSnapshot(
                active=self._active,
                profile_id=self._profile_id,
                profile_label=label,
                backend_name=self.backend.name,
                driver_ok=self.driver_ok,
                lx=self._state.lx,
                ly=self._state.ly,
                rx=self._state.rx,
                ry=self._state.ry,
                lt=self._state.lt,
                rt=self._state.rt,
                buttons=sorted(self._state.buttons),
                pressed_keys=sorted(self._pressed_keys),
                loop_hz=self._measured_hz,
                mouse_dx=self._last_dx,
                mouse_dy=self._last_dy,
            )

    def _on_key_press(self, key: Any) -> None:
        name = normalize_key_name(key)
        if not name:
            return

        with self._lock:
            cb = self._capture_callback
            if cb is not None:
                self._capture_callback = None
        if cb is not None:
            cb("key", name)
            return

        toggle_key = str(self.config.get("toggle_key", "f8")).lower()
        quit_key = str(self.config.get("quit_key", "f10")).lower()
        profile_keys = {str(k).lower(): str(v) for k, v in self.config.get("profile_keys", {}).items()}

        if name == toggle_key:
            self.toggle_active()
            return
        if name == quit_key:
            self._emit("Quit key pressed — stopping bridge...")
            self._stop_event.set()
            return
        if name in profile_keys:
            self.set_profile(profile_keys[name])
            return

        with self._lock:
            if self._active:
                self._pressed_keys.add(name)

    def _on_key_release(self, key: Any) -> None:
        name = normalize_key_name(key)
        if not name:
            return
        with self._lock:
            self._pressed_keys.discard(name)

    def _on_mouse_click(self, _x: int, _y: int, button: Any, pressed: bool) -> None:
        bname = normalize_mouse_button(button)
        if not bname:
            return
        if pressed:
            with self._lock:
                cb = self._capture_callback
                if cb is not None:
                    self._capture_callback = None
            if cb is not None:
                cb("mouse", bname)
                return

        with self._lock:
            if not self._active:
                self._pressed_mouse_buttons.discard(bname)
                return
            if pressed:
                self._pressed_mouse_buttons.add(bname)
            else:
                self._pressed_mouse_buttons.discard(bname)

    def _on_mouse_move(self, x: int, y: int) -> None:
        if IS_WINDOWS and self._cursor_locker._enabled:
            return
        with self._lock:
            if not self._active:
                self._last_mouse_pos = None
                return
            if self._last_mouse_pos is not None:
                self._pending_mouse_dx += float(x) - self._last_mouse_pos[0]
                self._pending_mouse_dy += float(y) - self._last_mouse_pos[1]
            self._last_mouse_pos = (float(x), float(y))

    def _loop(self) -> None:
        update_hz = max(30.0, float(self.config.get("update_hz", 120)))
        target_dt = 1.0 / update_hz
        last_time = time.perf_counter()

        while not self._stop_event.is_set():
            now = time.perf_counter()
            dt = max(1e-4, now - last_time)
            last_time = now

            with self._lock:
                active = self._active
                profile_id = self._profile_id
                profile = self.config.get("profiles", {}).get(profile_id, {})
                pressed_keys = set(self._pressed_keys)
                pressed_mouse = set(self._pressed_mouse_buttons)
                dx = self._pending_mouse_dx
                dy = self._pending_mouse_dy
                self._pending_mouse_dx = 0.0
                self._pending_mouse_dy = 0.0
                steering_cfg = self.config.get("steering", {})

            if active:
                if IS_WINDOWS:
                    ldx, ldy = self._cursor_locker.poll_delta()
                    dx += ldx
                    dy += ldy

                mouse_stick = self.mouse_processor.update(dx, dy)
                smooth_steering = bool(profile.get("smooth_steering", profile_id == "gta_driving"))
                state = compute_gamepad_state(
                    pressed_keys=pressed_keys,
                    pressed_mouse_buttons=pressed_mouse,
                    profile=profile,
                    mouse_stick=mouse_stick,
                    prev_lx=self._prev_lx,
                    dt=dt,
                    smooth_steering=smooth_steering,
                    steering_cfg=steering_cfg,
                )
                self._prev_lx = state.lx
                self.backend.apply(state)

                with self._lock:
                    self._state = state
                    self._last_dx = dx
                    self._last_dy = dy
                    self._measured_hz = 0.9 * self._measured_hz + 0.1 * (1.0 / dt)
            else:
                with self._lock:
                    self._measured_hz = 0.9 * self._measured_hz + 0.1 * (1.0 / dt)

            elapsed = time.perf_counter() - now
            remaining = target_dt - elapsed
            if remaining > 0:
                time.sleep(remaining)

        self._cursor_locker.unlock()
        self.backend.close()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()

        if keyboard is not None and mouse is not None:
            self._kb_listener = keyboard.Listener(
                on_press=self._on_key_press,
                on_release=self._on_key_release,
            )
            self._mouse_listener = mouse.Listener(
                on_move=self._on_mouse_move,
                on_click=self._on_mouse_click,
            )
            self._kb_listener.daemon = True
            self._mouse_listener.daemon = True
            self._kb_listener.start()
            self._mouse_listener.start()
        else:
            self._emit("Warning: pynput not available; input listeners disabled.")

        if self._active:
            self._cursor_locker.lock()

        self._thread = threading.Thread(target=self._loop, name="XboxKbmBridgeLoop", daemon=True)
        self._thread.start()
        self._emit(
            f"Ready ({self.backend.name}). Press {self.config.get('toggle_key', 'F8').upper()} "
            f"to toggle active mode, {self.config.get('quit_key', 'F10').upper()} to quit."
        )

    def wait(self) -> None:
        try:
            while not self._stop_event.is_set():
                time.sleep(0.1)
        except KeyboardInterrupt:
            self.stop()

    def stop(self) -> None:
        self._stop_event.set()
        self._cursor_locker.unlock()
        if self._kb_listener is not None:
            try:
                self._kb_listener.stop()
            except Exception:
                pass
            self._kb_listener = None
        if self._mouse_listener is not None:
            try:
                self._mouse_listener.stop()
            except Exception:
                pass
            self._mouse_listener = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        self.backend.close()
        self._emit("Bridge stopped cleanly.")
