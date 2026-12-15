# SPDX-License-Identifier: GPL-2.0-only
"""Fixes from the 0.5.1 code review: command-line options stay out of the
saved settings, a view rebuild starts with clear dropout badges, the SILENT
line logs the output's real level, and the link worker ends with its view."""

import json
import os
import unittest
from unittest import mock

import support
support.setup()
from audiomon import core, eventlog, monitor, pipewire
from audiomon.window import MainWindow
from test_ae9_monitor import MonitorTest, app, process, wait_until  # noqa: F401

Linker = support.REAL.get("Linker", pipewire.Linker)


def saved():
    with open(core.CONFIG_PATH) as f:
        return json.load(f)


class RunOnly(unittest.TestCase):
    """--keep-awake, --always-capture, --manual, --frame and -c are for one run."""

    def setUp(self):
        core.save_config(core.load_config())        # the defaults, saved

    def test_option_not_saved(self):
        cfg = core.load_config()
        core.run_only(cfg, "let_idle", False)       # --keep-awake
        core.run_only(cfg, "meters", [dict(m, channels=8) for m in cfg["meters"]])   # -c 8
        cfg["palette"] = "wololo"                   # something else changed in the app
        core.save_config(cfg)
        self.assertTrue(saved()["let_idle"])
        self.assertEqual([m["channels"] for m in saved()["meters"]], [2, 2])
        self.assertEqual(saved()["palette"], "wololo")
        self.assertNotIn(core.RUN_ONLY, saved())
        self.assertFalse(cfg["let_idle"])           # this run still uses it

    def test_changed_in_the_app_is_saved(self):
        cfg = core.load_config()
        core.run_only(cfg, "always_capture", True)  # --always-capture
        cfg["always_capture"] = False               # turned off in Settings...
        core.save_config(cfg)
        cfg["always_capture"] = True                # ...then on again: now the user's choice
        core.save_config(cfg)
        self.assertTrue(saved()["always_capture"])

    def test_page_click_keeps_the_saved_let_idle(self):
        cfg = core.load_config()
        core.run_only(cfg, "let_idle", False)       # --keep-awake
        win = MainWindow(cfg, eventlog.EventLog(os.path.join(os.environ["XDG_STATE_HOME"], "runonly.log")))
        try:
            win.show()
            process(200)
            win.nav_buttons[1].click()              # any save_config
            process(100)
            self.assertTrue(saved()["let_idle"])
            self.assertTrue(core.load_config()["let_idle"])   # the next plain launch lets the card idle
        finally:
            win.stop()
            win.timer.stop()
            win.close()


class BadgesAfterRebuild(MonitorTest):
    def test_silent_badge_cleared(self):
        self.pw.silent_restart = True
        self.pw.add_stream("mpv", "tone.flac", -12)
        self.assertTrue(wait_until(lambda: self.view.silence.active, 5))
        self.assertTrue(self.win.silent_lbl.isVisibleTo(self.win))
        self.win.settings.capture_cb.click()        # Always capture inputs: the view is rebuilt
        self.pw.silent_restart = False
        process(300)
        self.assertFalse(self.win.silent_lbl.isVisibleTo(self.win))
        self.assertNotIn("Dropouts: 1", self.win.dropouts_lbl.text())


class SilentLogLevel(unittest.TestCase):
    def test_full_scale_output_is_logged_as_0_dbfs(self):
        lines = []
        det = monitor.SilenceDetector(lines.append, lambda: None)
        t = 0.0
        while not det.active and t < 5:
            det.update(t, 0.0, -100.0, -10.0, "running")    # a full-scale output, What U Hear quiet
            t += 0.02
        self.assertTrue(det.active)
        self.assertIn("output monitor 0.0 dBFS", lines[0])

    def test_tick_without_a_block_logs_the_last_level(self):
        lines = []
        det = monitor.SilenceDetector(lines.append, lambda: None)
        t = 0.0
        while t < monitor.SILENT_AFTER:
            det.update(t, -12.0, -100.0, -10.0, "running")
            t += 0.02
        while not det.active and t < 5:
            det.update(t, None, -100.0, -10.0, "running")   # no monitor block this tick
            t += 0.02
        self.assertTrue(det.active)
        self.assertIn("output monitor -12.0 dBFS", lines[0])


class LinkerStops(unittest.TestCase):
    def test_worker_ends_after_queued_commands(self):
        ran = []

        def run(cmd, **_):
            ran.append(cmd)
            return mock.Mock(returncode=0, stderr="")
        with mock.patch.object(pipewire, "has_option", return_value=False), \
                mock.patch.object(pipewire.subprocess, "run", side_effect=run):
            linker = Linker()
            linker.unlink(7)
            linker.stop()
            linker.thread.join(2)
        self.assertFalse(linker.thread.is_alive())
        self.assertEqual(ran, [["pw-link", "--disconnect", "7"]])     # what was asked still ran


if __name__ == "__main__":
    unittest.main()
