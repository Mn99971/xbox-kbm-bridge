"""Unit tests for xbox-kbm-bridge core logic (runs without ViGEmBus)."""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

from controller_bridge import (
    MouseLookProcessor,
    XboxKbmBridge,
    apply_curve_and_deadzone,
    clamp_radial,
    compute_gamepad_state,
    format_binding_display,
    get_bindings_for_target,
    load_config,
    normalize_key_name,
    ramp_value,
)


class FakeKeyChar:
    def __init__(self, char: str) -> None:
        self.char = char


class FakeKeyName:
    def __init__(self, name: str) -> None:
        self.name = name


class TestBridgeMath(unittest.TestCase):
    def test_clamp_radial_unit_circle(self) -> None:
        x, y = clamp_radial(1.0, 1.0, 1.0)
        self.assertAlmostEqual(math.hypot(x, y), 1.0, places=5)
        self.assertAlmostEqual(x, y, places=5)

    def test_curve_and_deadzone_direction(self) -> None:
        rx, ry = apply_curve_and_deadzone(10, -10, sensitivity=0.02, curve_exponent=1.2, deadzone=0.1)
        self.assertGreater(rx, 0.0)
        self.assertGreater(ry, 0.0)
        self.assertLessEqual(math.hypot(rx, ry), 1.0)

    def test_mouse_look_processor_decays_to_zero(self) -> None:
        proc = MouseLookProcessor(sensitivity=0.03, smoothing=0.2, deadzone=0.08, decay_rate=0.2)
        rx, ry = proc.update(25.0, 0.0)
        self.assertGreater(rx, 0.2)
        self.assertAlmostEqual(ry, 0.0, places=5)
        for _ in range(12):
            rx, ry = proc.update(0.0, 0.0)
        self.assertEqual(rx, 0.0)
        self.assertEqual(ry, 0.0)

    def test_ramp_value_smooth_steering(self) -> None:
        cur = 0.0
        cur = ramp_value(cur, 1.0, dt=0.05, ramp_speed=6.0, return_speed=10.0)
        self.assertAlmostEqual(cur, 0.3, places=5)
        cur = ramp_value(cur, 0.0, dt=0.05, ramp_speed=6.0, return_speed=10.0)
        self.assertEqual(cur, 0.0)

    def test_normalize_keys(self) -> None:
        self.assertEqual(normalize_key_name(FakeKeyChar("W")), "w")
        self.assertEqual(normalize_key_name(FakeKeyChar("\t")), "tab")
        self.assertEqual(normalize_key_name(FakeKeyName("shift_l")), "shift")
        self.assertEqual(normalize_key_name(FakeKeyName("ctrl_r")), "ctrl")
        self.assertEqual(normalize_key_name(FakeKeyName("escape")), "esc")

    def test_format_binding_display(self) -> None:
        self.assertEqual(format_binding_display("key", "space"), "SPACE")
        self.assertEqual(format_binding_display("mouse", "x1"), "Mouse Back (X1)")
        self.assertEqual(format_binding_display("mouse", "right"), "Mouse Right")


class TestProfilesAndRemapping(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = load_config()

    def test_on_foot_movement_and_combat(self) -> None:
        prof = self.cfg["profiles"]["gta_on_foot"]
        state = compute_gamepad_state(
            pressed_keys={"w", "d", "shift", "space"},
            pressed_mouse_buttons={"left", "right"},
            profile=prof,
            mouse_stick=(0.5, -0.2),
        )
        self.assertGreater(state.lx, 0.5)
        self.assertGreater(state.ly, 0.5)
        self.assertAlmostEqual(math.hypot(state.lx, state.ly), 1.0, places=5)
        self.assertEqual(state.rt, 1.0)
        self.assertEqual(state.lt, 1.0)
        self.assertIn("A", state.buttons)
        self.assertIn("X", state.buttons)
        self.assertAlmostEqual(state.rx, 0.5, places=5)
        self.assertAlmostEqual(state.ry, -0.2, places=5)

    def test_driving_profile_triggers_and_smooth_steering(self) -> None:
        prof = self.cfg["profiles"]["gta_driving"]
        state = compute_gamepad_state(
            pressed_keys={"w", "a", "space"},
            pressed_mouse_buttons=set(),
            profile=prof,
            mouse_stick=(0.0, 0.0),
            prev_lx=0.0,
            dt=0.05,
            smooth_steering=True,
            steering_cfg=self.cfg["steering"],
        )
        self.assertEqual(state.rt, 1.0)
        self.assertEqual(state.lt, 0.0)
        self.assertIn("RB", state.buttons)
        self.assertLess(state.lx, 0.0)
        self.assertGreater(state.lx, -1.0)

    def test_interactive_remapping_and_profiles(self) -> None:
        bridge = XboxKbmBridge(dry_run=True, start_active=False)
        pid = bridge.create_profile("My Shooter", clone_from="gta_on_foot")
        self.assertIn(pid, [p for p, _ in bridge.list_profiles()])

        bridge.set_binding(pid, "RB", "mouse", "x2")
        prof = bridge.config["profiles"][pid]
        bindings = get_bindings_for_target(prof, "RB")
        self.assertIn(("mouse", "x2"), bindings)

        bridge.clear_target_bindings(pid, "RB")
        self.assertEqual(get_bindings_for_target(bridge.config["profiles"][pid], "RB"), [])

        bridge.set_global_hotkey("toggle_key", "f9")
        self.assertEqual(bridge.config["toggle_key"], "f9")

        self.assertTrue(bridge.delete_profile(pid))
        self.assertNotIn(pid, [p for p, _ in bridge.list_profiles()])
        bridge.stop()

    def test_save_and_import_config(self) -> None:
        bridge = XboxKbmBridge(dry_run=True, start_active=False)
        bridge.update_mouse_settings(sensitivity=0.042, invert_y=True)
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "exported.json"
            bridge.save_settings(out_path)
            bridge.update_mouse_settings(sensitivity=0.010, invert_y=False)
            bridge.load_settings_from(out_path)
            self.assertAlmostEqual(bridge.mouse_processor.sensitivity, 0.042, places=5)
            self.assertTrue(bridge.mouse_processor.invert_y)
        bridge.stop()

    def test_bridge_dry_run_lifecycle(self) -> None:
        bridge = XboxKbmBridge(dry_run=True, start_active=False)
        self.assertFalse(bridge.is_active)
        bridge.set_profile("gta_driving")
        self.assertEqual(bridge.profile_id, "gta_driving")
        bridge.toggle_active()
        self.assertTrue(bridge.is_active)
        snap = bridge.snapshot()
        self.assertTrue(snap.active)
        self.assertEqual(snap.profile_id, "gta_driving")
        bridge.stop()


if __name__ == "__main__":
    unittest.main()
