import ctypes as C
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import native as n
from controls import (ALT, CTRL, SHIFT, DEFAULT_KEYS, Chord, Engine, Mouse, Settings,
                      key_code, valid_delay, valid_rate)


class KeyboardTests(unittest.TestCase):
    def test_alt_z_and_repeat(self):
        matcher = Chord(DEFAULT_KEYS)
        self.assertEqual(matcher.feed(56, ALT, True), (False, None))
        self.assertEqual(matcher.feed(44, 44, True), (True, "toggle"))
        self.assertEqual(matcher.feed(44, 44, True), (True, None))
        self.assertEqual(matcher.feed(44, 44, False), (True, None))
        self.assertEqual(matcher.feed(44, 44, True), (True, "toggle"))

    def test_layout_and_case(self):
        # Binding uses the hardware position even when the reported VK changes.
        self.assertEqual(key_code(0x5A, 0x2C, False), key_code(0xDF, 0x2C, False))
        for shifted in (False, True):
            for caps_pressed in (False, True):
                matcher = Chord(DEFAULT_KEYS)
                if caps_pressed:
                    matcher.feed(58, 58, True)
                    matcher.feed(58, 58, False)
                if shifted:
                    matcher.feed(42, SHIFT, True)
                matcher.feed(56, ALT, True)
                self.assertEqual(matcher.feed(44, 44, True), (True, "toggle"))

    def test_record_single_modifier_and_arbitrary_chords(self):
        for keys in [(65,), (CTRL,), (36, 37), (ALT, CTRL, 45), (SHIFT, 36, 37)]:
            matcher = Chord(DEFAULT_KEYS)
            matcher.record()
            for key in keys:
                self.assertEqual(matcher.feed(key, key, True), (True, "preview"))
            for i, key in enumerate(keys):
                self.assertEqual(matcher.feed(key, key, False),
                                 (True, "bound" if i == len(keys)-1 else None))
            self.assertEqual(set(matcher.binding), set(keys))
            for key in keys[:-1]:
                self.assertIsNone(matcher.feed(key, key, True)[1])
            self.assertEqual(matcher.feed(keys[-1], keys[-1], True), (True, "toggle"))

    def test_editing_and_unrelated_modifiers(self):
        matcher = Chord((2,))
        self.assertEqual(matcher.feed(2, 2, True, True), (False, None))
        matcher.feed(2, 2, False)
        matcher.feed(29, CTRL, True)
        self.assertEqual(matcher.feed(2, 2, True), (False, None))


class DataTests(unittest.TestCase):
    def test_saved_settings_survive_restart_and_corrupt_file(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
            settings = Settings()
            settings.theme, settings.mode, settings.rate, settings.binding = "rose", "both", 2500., (65,)
            settings.delay_ms = 25.5
            settings.save()
            restored = Settings()
            self.assertEqual((restored.theme, restored.mode, restored.rate, restored.delay_ms, restored.binding),
                             ("rose", "both", 2500., 25.5, (65,)))
            restored.path.write_text("{", encoding="utf-8")
            self.assertEqual(Settings().binding, DEFAULT_KEYS)
            restored.path.write_text(json.dumps({"rate": "nan", "binding": [False],
                                                 "theme": "", "mode": []}), encoding="utf-8")
            self.assertEqual(Settings().rate, 20.)
            self.assertEqual(list(Path(tmp).rglob("*.tmp")), [])

    def test_existing_speed_is_preserved_when_upgrading(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"LOCALAPPDATA": tmp}):
            path = Path(tmp) / "PulseClick" / "settings.json"
            path.parent.mkdir()
            path.write_text('{"rate": 2500}', encoding="utf-8")
            restored = Settings()
            self.assertEqual((restored.rate, restored.delay_ms), (2500, 0))

    def test_finite_rates(self):
        for rate in (0.25, 1000, 1001, 2000, 123456789, 1e100):
            self.assertTrue(valid_rate(rate))
        for value in (0, -50, float("nan"), float("inf"), "x", None, 1e-320):
            self.assertFalse(valid_rate(value))
        for value in (0, 0.4, 2500, "25.5"):
            self.assertTrue(valid_delay(value))
        for value in (-1, float("nan"), float("inf"), "x", None):
            self.assertFalse(valid_delay(value))


class OutputTests(unittest.TestCase):
    def test_mouse_packets_and_own_window(self):
        seen = []
        def capture(count, packets, size):
            self.assertEqual(size, 40)
            seen.append([packets[i].mouse.flags for i in range(count)])
            return count
        mouse = Mouse(99)
        with patch.object(n, "GetCursorPos", return_value=True), \
                patch.object(n, "WindowFromPoint", return_value=10), \
                patch.object(n, "GetAncestor", return_value=10), patch.object(n, "SendInput", capture):
            for mode in ("left", "right", "both"):
                self.assertTrue(mouse(mode, 2))
            with patch.object(n, "GetAncestor", return_value=99):
                self.assertTrue(mouse("left", 64))
        self.assertEqual(seen, [[2, 4, 2, 4], [8, 16, 8, 16], [10, 20, 10, 20]])

    def test_partial_send_releases_button(self):
        calls = []
        def partial(count, packets, size):
            calls.append(packets[0].mouse.flags)
            return 1
        with patch.object(n, "GetCursorPos", return_value=True), \
                patch.object(n, "WindowFromPoint", return_value=10), \
                patch.object(n, "GetAncestor", return_value=10), patch.object(n, "SendInput", partial):
            self.assertFalse(Mouse(99)("right", 2))
        self.assertEqual(calls, [8, 16])

    def test_timer_idle_turbo_stop_and_interrupt_long_interval(self):
        first = threading.Event()
        errors, samples = [], []
        def receive(mode, count):
            samples.append((mode, count))
            first.set()
            return True
        engine = Engine(receive, lambda: errors.append(True))
        try:
            time.sleep(.025)
            self.assertFalse(samples)
            engine.set(True, .001, 0, "left")
            self.assertTrue(first.wait(1))
            time.sleep(.025)
            self.assertEqual(samples, [("left", 1)])
            first.clear()
            engine.set(True, 2500, 0, "both")
            self.assertTrue(first.wait(1))
            time.sleep(.15)
            engine.set(False, 2500, 0, "both")
            stopped = len(samples)
            time.sleep(.03)
            self.assertEqual(len(samples), stopped)
            self.assertGreater(sum(c for m, c in samples if m == "both"), 10)
            self.assertIn(("both", 3), samples)
            self.assertEqual(errors, [])
        finally:
            engine.close()

    def test_rejected_input_stops_worker(self):
        error = threading.Event()
        engine = Engine(lambda mode, count: False, error.set)
        try:
            engine.set(True, 1000, 0, "left")
            self.assertTrue(error.wait(1))
            self.assertFalse(engine.active)
        finally:
            engine.close()

    def test_delay_adds_to_the_base_period(self):
        second = threading.Event()
        samples = []

        def receive(mode, count):
            samples.append((time.perf_counter(), count))
            if len(samples) >= 2:
                second.set()
            return True

        engine = Engine(receive, lambda: None)
        try:
            engine.set(True, 25, 50, "left")  # 40 ms base period + 50 ms delay
            self.assertTrue(second.wait(2))
            self.assertGreaterEqual(samples[1][0] - samples[0][0], .085)
            self.assertEqual([samples[0][1], samples[1][1]], [1, 1])
        finally:
            engine.close()


if __name__ == "__main__":
    unittest.main()
