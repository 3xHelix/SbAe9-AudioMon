# SPDX-License-Identifier: GPL-2.0-only
"""SbAe9-AudioMon against the fake AE-9 (tests/fakeae9.py).

Run: python3 -m unittest discover -s tests
"""

import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import support  # noqa: E402

support.setup()

from sbae9kit import desktop, testing  # noqa: E402
from sbae9kit.testing import MIC, OPTICAL, SINK, WHAT_U_HEAR  # noqa: E402

from audiomon import core, eventlog, monitor  # noqa: E402
from audiomon import theme as T  # noqa: E402
from audiomon.window import MainWindow  # noqa: E402

from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

app = QApplication.instance() or QApplication([])



def process(ms):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def wait_until(pred, timeout=4.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.005)
    return pred()


class MonitorTest(unittest.TestCase):
    let_idle = True
    always_capture = False
    card = dict()
    cards = None        # the fake cards detection sees (None: the AE-9)

    def setUp(self):
        self.pw = support.reset(**self.card)
        self.prepare_pipewire()
        if self.cards is not None:
            support.sound_tree(*self.cards)
        self.cfg = core.load_config()
        self.cfg.update(mode="ae9", let_idle=self.let_idle, always_capture=self.always_capture,
                        page=0, frameless=False, glass=False, glass_opacity=70)
        self.log_path = os.path.join(os.environ["XDG_STATE_HOME"], f"{self.id()}.log")
        self.win = MainWindow(self.cfg, eventlog.EventLog(self.log_path))
        self.win.show()
        process(300)

    def prepare_pipewire(self):
        """Change the fake PipeWire before the window opens."""

    def tearDown(self):
        self.win.stop()
        self.win.timer.stop()
        self.win.close()
        self.win.deleteLater()
        process(20)

    # helpers
    @property
    def view(self):
        return self.win.monitor.view

    def wired(self, key):
        return self.view.wired.get(key, False)

    def log_text(self):
        with open(self.log_path) as f:
            return f.read()

    def assert_listen_only(self):
        """Every link the app made goes from AE-9 / stream ports into our own meters."""
        for call in self.pw.calls:
            if call[0] == "link":
                in_port = call[2]
                port = self.pw.objects.get(in_port)
                if port:
                    self.assertEqual(self.pw.props(port["info"]["props"]["node.id"]).get("application.name"),
                                     core.APP_NAME,
                                    f"linked into a node that isn't ours: {call}")


class IdleCard(MonitorTest):
    card = dict(fixture=testing.LIVE_FIXTURE)     # the whole card as it is today
    def test_finds_the_card(self):
        log = self.log_text()
        for name in (SINK, testing.LIVE_WHAT_U_HEAR, MIC, testing.LIVE_OPTICAL):
            self.assertIn(f"found {name}", log)
        self.assertIn(support.FAKE_DRIVER, log)

    def test_nothing_playing_lets_the_card_suspend(self):
        process(600)
        self.assertEqual(self.pw.state(SINK), "suspended")
        for name in (testing.LIVE_WHAT_U_HEAR, MIC, testing.LIVE_OPTICAL):
            self.assertEqual(self.pw.state(name), "suspended", name)
        self.assertTrue(self.wired("monitor"))
        for key in ("wuh", "mic", "optical"):
            self.assertFalse(self.wired(key), key)
        self.assertEqual(self.view.fixed["wuh"].note, "unwired (AE-9 idle)")
        self.assertEqual(self.win.state_lbl.text(), "Suspended")
        self.assert_listen_only()

    def test_monitor_and_stream_meters_are_passive(self):
        self.assertTrue(self.view.fixed["monitor"].capture.passive)
        for key in ("wuh", "mic", "optical"):
            self.assertFalse(self.view.fixed[key].capture.passive, key)


class Captions(MonitorTest):
    def test_short_names_on_screen_jacks_on_hover(self):
        mic = self.view.fixed["mic"]
        self.assertEqual(mic.title_lbl.text(), "Mic / Aux")
        tip = mic.title_lbl.toolTip()
        for detail in ("AE-9 Head Unit Mic / Aux", "XLR/TRS jack", "3.5 mm mic jack", "sbae9-audiomon.ae9.mic"):
            self.assertIn(detail, tip)
        self.assertIn("RCA out", self.view.fixed["monitor"].title_lbl.toolTip())
        self.assertIn("optical in jack", self.view.fixed["optical"].title_lbl.toolTip())
        self.assertEqual(mic.capture.label, "AE-9 Head Unit Mic / Aux")   # the node keeps the full name
        # log lines keep the full names (they're matched against the kernel log)
        self.assertIn("AE-9 Head Unit Mic / Aux: found", self.log_text())


class Playback(MonitorTest):
    def test_stream_gets_a_meter_and_inputs_wire_while_running(self):
        sid = self.pw.add_stream("Firefox", "YouTube", -14)
        self.assertTrue(wait_until(lambda: sid in self.view.streams))
        panel = self.view.streams[sid][0]
        self.assertTrue(panel.capture.passive)
        self.assertTrue(wait_until(lambda: self.wired("wuh") and self.wired("mic")))
        self.assertEqual(self.pw.state(SINK), "running")
        process(400)
        self.assertTrue(panel.live)
        self.assertAlmostEqual(panel.tick_peak_db, -14, delta=0.5)
        self.assertAlmostEqual(self.view.fixed["wuh"].tick_peak_db, -14, delta=0.5)   # level-exact
        self.assertEqual(self.view.silence.count, 0)

        self.pw.stop_stream(sid)
        self.assertTrue(wait_until(lambda: sid not in self.view.streams))
        self.assertTrue(wait_until(lambda: not self.wired("wuh")))
        self.assertTrue(wait_until(lambda: "idle → suspended" in self.log_text()))
        log = self.log_text()
        self.assertIn("App stream started: Firefox — YouTube", log)
        self.assertIn("App stream ended: Firefox — YouTube", log)
        self.assertIn("AE-9 sink state: running → idle", log)
        self.assertIn("AE-9 sink state: idle → suspended", log)
        self.assert_listen_only()

    def test_silent_restart_is_flagged_and_logged(self):
        self.pw.silent_restart = True
        self.pw.add_stream("mpv", "tone.flac", -12)
        self.assertTrue(wait_until(lambda: self.view.silence.active, 5))
        self.assertTrue(self.win.silent_lbl.isVisibleTo(self.win))
        self.assertEqual(self.win.dropouts_lbl.text(), "Dropouts: 1")
        self.assertTrue(self.view.fixed["wuh"].alert)
        log = self.log_text()
        self.assertIn("SILENT #1 start: output monitor -12.0 dBFS, What U Hear -inf dBFS", log)
        self.assertIn(support.FAKE_DRIVER, log.split("SILENT #1 start")[1])

        self.pw.silent_restart = False        # the card comes back
        self.assertTrue(wait_until(lambda: not self.view.silence.active))
        self.assertIn("SILENT #1 end", self.log_text())
        self.assertIn("What U Hear back at", self.log_text())
        self.assertFalse(self.win.silent_lbl.isVisibleTo(self.win))

    def test_no_silent_while_nothing_plays(self):
        self.pw.silent_restart = True
        process(1200)
        self.assertEqual(self.view.silence.count, 0)

    def test_hand_made_links_are_left_alone(self):
        """A link into our meter made in Helvum isn't removed."""
        meter = self.pw.node("sbae9-audiomon.ae9.optical")
        sid = self.pw.add_stream("Helvum test", "x", -20)
        out = [p for p in self.pw.ports(sid) if p["info"]["direction"] == "output"][0]["id"]
        inp = [p for p in self.pw.ports(meter["id"]) if p["info"]["direction"] == "input"][0]["id"]
        lid = self.pw.link_external(out, inp)
        process(800)
        self.assertIn(lid, self.pw.objects)
        self.assertNotIn(("unlink", lid), self.pw.calls)


class CardComesAndGoes(MonitorTest):
    def test_card_drop_and_return(self):
        self.pw.card_present(False)
        self.assertTrue(wait_until(lambda: self.view.fixed["wuh"].note == "not found"))
        log = self.log_text()
        for title in ("AE-9 Output (monitor)", "AE-9 What U Hear", "AE-9 Head Unit Mic / Aux"):
            self.assertIn(f"{title}: disappeared", log)
        self.assertEqual(self.win.state_lbl.text(), "Not found")

        self.pw.card_present(True)
        self.assertTrue(wait_until(lambda: self.wired("monitor")))
        log = self.log_text()
        self.assertIn(f"AE-9 Output (monitor): appeared {SINK}", log)
        self.assertIn(support.FAKE_DRIVER, log.split("appeared " + SINK)[1].splitlines()[0])

        sid = self.pw.add_stream("Firefox", "after reload", -14)   # rewires after the return
        self.assertTrue(wait_until(lambda: self.wired("wuh") and sid in self.view.streams))


class PipeWireRestart(MonitorTest):
    """A PipeWire restart (SBC's What U Hear rate picker does one) isn't the
    silent-restart bug: it's logged as a restart and SILENT is held off."""

    def test_restart_is_named_and_not_flagged(self):
        # a longer grace than the app's 3 s, so the check below has room either side
        # of it on a loaded machine (rewired and past What U Hear's grace: ~1.4 s)
        self.enterContext(mock.patch.object(monitor, "PW_RESTART_GRACE", 5.0))
        self.pw.add_stream("Music Player", "song.flac", -12)
        self.assertTrue(wait_until(lambda: self.wired("wuh")))
        self.pw.silent_restart = True         # an active SILENT when PipeWire goes
        self.assertTrue(wait_until(lambda: self.view.silence.active, 5))

        self.pw.down_since = time.monotonic()  # what Graph reports when pw-dump loses PipeWire
        self.assertTrue(wait_until(lambda: not self.view.silence.active))
        process(800)                            # loud output, silent What U Hear: still held off
        self.assertEqual(self.view.silence.count, 1)
        log = self.log_text()
        self.assertIn("PipeWire went away", log)
        self.assertIn("SILENT #1 end", log)
        self.assertIn("(PipeWire restarted)", log)

        self.pw.down_since, self.pw.restarts = None, 1
        self.assertTrue(wait_until(lambda: "PipeWire restarted: rewiring" in self.log_text()))
        self.assertIn(support.FAKE_DRIVER, self.log_text().split("PipeWire restarted: rewiring")[1])
        process(2500)                           # inside the grace, past rewiring and its own grace
        self.assertEqual(self.view.silence.count, 1)
        # after it, a What U Hear that's still silent is the bug again
        self.assertTrue(wait_until(lambda: self.view.silence.active, 8))
        self.assertEqual(self.view.silence.count, 2)


class VirtualAe9Nodes(MonitorTest):
    """A WebRTC echo-cancel pair named after the card ("ae9_voice" source,
    "ae9_voice_ref" sink) is never taken for the AE-9, even with the card gone."""

    def test_voice_nodes_are_not_the_card(self):
        for name, cls in (("ae9_voice", "Audio/Source"), ("ae9_voice_ref", "Audio/Sink")):
            self.pw._node({"node.name": name, "media.class": cls, "node.virtual": True,
                           "node.description": "AE-9 Voice (WebRTC)"}, state="running")
        self.pw._bump()
        process(400)
        self.assertEqual(self.view.present["monitor"], self.pw.node(SINK)["id"])
        self.pw.card_present(False)
        self.assertTrue(wait_until(lambda: self.view.fixed["monitor"].note == "not found"))
        self.assertIsNone(self.view.present["mic"])
        self.assertNotIn("ae9_voice", self.log_text())


class DriverStateInTheLog(MonitorTest):
    """The watched controls and the stream's format go into the log, and a
    dropout line names the driver change just before it."""

    STREAM = ("access: RW_INTERLEAVED\nformat: {fmt}\nsubformat: STD\nchannels: 2\n"
              "rate: 48000 (48000/1)\nperiod_size: 1024\nbuffer_size: 4096\n")

    def tearDown(self):
        support.set_stream("closed")
        super().tearDown()

    def test_changes_logged_and_named_on_silent(self):
        log = self.log_text()
        self.assertIn("Driver state: Headphone Profile Off, PCM Bit Depth 24-bit, Direct Mode on, "
                      "Head Unit Output Headphones, SBX off, Speaker Config 2.1, Surround on, "
                      "Bass Redirect off, Front L level +0 dB, Front R level +0 dB, "
                      "Front L distance 0 cm, Front R distance 0 cm", log)

        support.set_stream(self.STREAM.format(fmt="S24_LE"))
        self.pw.add_stream("Music Player", "song.flac", -12)
        self.assertTrue(wait_until(lambda: "AE-9 stream: S24_LE, 2 ch, 48000 Hz" in self.log_text()))

        support.CONTROLS.set("PCM Bit Depth", "32-bit")
        support.set_stream(self.STREAM.format(fmt="S32_LE"))
        self.assertTrue(wait_until(lambda: "AE-9 stream changed: S32_LE" in self.log_text()))
        self.assertIn("Driver: PCM Bit Depth 24-bit → 32-bit", self.log_text())

        self.pw.silent_restart = True
        self.assertTrue(wait_until(lambda: self.view.silence.active, 5))
        start = self.log_text().split("SILENT #1 start")[1].splitlines()[0]
        self.assertIn("| after: stream S24_LE, 2 ch, 48000 Hz, period 1024, buffer 4096 → S32_LE", start)


class DirectModeSwitch(MonitorTest):
    """Switching Direct Mode restarts the running stream on purpose (an xrun):
    like a PipeWire restart, it ends SILENT and holds it off for a moment."""

    def test_switch_holds_silent(self):
        self.pw.silent_restart = True
        self.pw.add_stream("mpv", "tone.flac", -12)
        self.assertTrue(wait_until(lambda: self.view.silence.active, 5))
        support.CONTROLS.set("Direct Mode Switch", "off")
        self.assertTrue(wait_until(lambda: not self.view.silence.active))
        self.assertIn("SILENT #1 end", self.log_text())
        self.assertIn("(Direct Mode switched off)", self.log_text())
        process(250)                                    # inside the settle: held
        self.assertEqual(self.view.silence.count, 1)
        self.assertTrue(wait_until(lambda: self.view.silence.active, 5))   # still silent after it
        self.assertEqual(self.view.silence.count, 2)
        self.assertIn("after: Direct Mode on → off", self.log_text().split("SILENT #2 start")[1])


class OneSidedInTheWindow(MonitorTest):
    """The fake meters have no samples, so the test feeds the two meters a
    recording where What U Hear's right side goes silent."""

    def test_badge_count_and_log(self):
        self.pw.add_stream("Music Player", "song.flac", -12)
        self.assertTrue(wait_until(lambda: self.wired("wuh")))
        self._feed_r_silent()
        self.assertTrue(wait_until(lambda: self.view.onesided.active, 5))
        self._check_flagged()

    def _feed_r_silent(self):
        import numpy as np
        from audiomon import onesided
        rng = np.random.default_rng(3)
        n, lag = int(onesided.KEEP * core.RATE), 1776
        mon = np.repeat(np.convolve(rng.standard_normal(n + lag), np.ones(8) / 8, "same")[:, None] * 0.3, 2, 1)
        mon[:, 1] = np.roll(mon[:, 1], 7)           # a little stereo
        wuh = mon[:n].copy()
        wuh[:, 1] = 0
        mon = mon[lag:]
        for key, data in (("monitor", mon), ("wuh", wuh)):
            self.view.fixed[key].capture.recent = lambda frames, d=data: (d[-frames:], time.monotonic())

    def _check_flagged(self):
        self.assertTrue(self.win.onesided_lbl.isVisibleTo(self.win))
        self.assertEqual(self.win.onesided_lbl.text(), "ONE-SIDED R")
        self.assertEqual(self.win.dropouts_lbl.text(), "Dropouts: 0 · One-sided: 1")
        self.assertTrue(self.view.fixed["wuh"].alert)
        log = self.log_text()
        self.assertIn("ONE-SIDED R #1 start: What U Hear R went silent", log)
        self.assertIn("saved the last 3 s", log)

        self.pw.stop_stream(next(iter(self.pw.streams)))
        self.assertTrue(wait_until(lambda: not self.view.onesided.active, 5))
        self.assertIn("ONE-SIDED R #1 end", self.log_text())
        self.assertFalse(self.win.onesided_lbl.isVisibleTo(self.win))

    def test_not_judged_on_a_multichannel_stream(self):
        self.pw.add_stream("mpv", "film.mkv", -12)
        self.assertTrue(wait_until(lambda: self.wired("wuh")))
        support.set_stream("format: S32_LE\nchannels: 6\nrate: 48000 (48000/1)\n")
        self._feed_r_silent()
        process(1500)
        support.set_stream("closed")
        self.assertFalse(self.view.onesided.active)
        self.assertEqual(self.view.onesided.count, 0)


class GatedInTheWindow(MonitorTest):
    """What U Hear plays in 64-frame bursts (the 0.10.x half-speed fault)."""

    def _feed_gated(self):
        import numpy as np
        from audiomon import gated, onesided
        rng = np.random.default_rng(5)
        n, lag = int(onesided.KEEP * core.RATE), 1776
        mon = np.repeat(np.convolve(rng.standard_normal(n + lag), np.ones(8) / 8, "same")[:, None] * 0.3, 2, 1)
        mon[:, 1] = np.roll(mon[:, 1], 7)
        on = (np.arange(n) // (gated.PERIOD // 2)) % 2 == 0
        wuh = mon[:n] * on[:, None]
        mon = mon[lag:]
        for key, data in (("monitor", mon), ("wuh", wuh)):
            self.view.fixed[key].capture.recent = lambda frames, d=data: (d[-frames:], time.monotonic())

    def test_badge_count_and_log(self):
        self.pw.add_stream("Music Player", "song.flac", -12)
        self.assertTrue(wait_until(lambda: self.wired("wuh")))
        self._feed_gated()
        self.assertTrue(wait_until(lambda: self.view.gated.active, 5))
        self.assertTrue(self.win.gated_lbl.isVisibleTo(self.win))
        self.assertEqual(self.win.dropouts_lbl.text(), "Dropouts: 0 · Gated: 1")
        self.assertTrue(self.view.fixed["wuh"].alert)
        log = self.log_text()
        self.assertIn("GATED #1 start: What U Hear plays in 64-frame bursts", log)
        self.assertIn("saved the last 3 s", log)
        process(1000)
        self.assertEqual(self.view.onesided.count, 0)   # not blamed on one side

        self.pw.stop_stream(next(iter(self.pw.streams)))
        self.assertTrue(wait_until(lambda: not self.view.gated.active, 5))
        self.assertIn("GATED #1 end", self.log_text())
        self.assertFalse(self.win.gated_lbl.isVisibleTo(self.win))


class WithOpticalOut(MonitorTest):
    """Driver 0.12.0's second sink, Optical Out, comes first in pw-dump; the
    Output meter still takes the main sink, and Optical Out gets its own."""

    def test_output_meter_on_the_main_sink(self):
        self.assertTrue(wait_until(lambda: self.view.present.get("monitor") is not None))
        self.assertEqual(self.view.present["monitor"], self.pw.node(SINK)["id"])
        self.assertEqual(self.view.present["optical_out"], self.pw.node(support.OPTICAL_OUT)["id"])

    def test_main_sink_without_analog_in_its_name(self):
        from audiomon import pipewire
        objs = [{"id": i, "type": "PipeWire:Interface:Node",
                 "info": {"state": "idle", "props": dict(p, **{"media.class": "Audio/Sink"})}}
                for i, p in ((30, {"node.name": "alsa_output.pci-0000_06_00.0.optical_out",
                                   "node.description": "AE-9 Optical Out", "api.alsa.path": "hw:AE9,4"}),
                             (31, {"node.name": "alsa_output.pci-0000_06_00.0.speakers",
                                   "node.description": "AE-9", "api.alsa.path": "hw:AE9,0"}))]
        self.assertEqual(pipewire.find_ae9(pipewire.Snapshot(objs))["monitor"].id, 31)


class Driver0122(MonitorTest):
    """Driver 0.12.2: Voice Clarity, Mic Monitor, headphone mode and Line Out
    Virtualization, all read from the controls."""

    def tearDown(self):
        support.set_mic_stream("closed")
        super().tearDown()

    def test_output_shows_the_jack(self):
        out = self.view.fixed["monitor"]
        self.assertTrue(wait_until(lambda: out.fmt_lbl.text().endswith("→ headphones")))
        support.CONTROLS.set("Line Out Virtualization Switch", "on")    # needs Direct Mode off
        process(300)
        self.assertTrue(out.fmt_lbl.text().endswith("→ headphones"))
        support.CONTROLS.set("Direct Mode Switch", "off")
        self.assertTrue(wait_until(lambda: out.fmt_lbl.text().endswith("→ RCA out (headphone mix)")))
        support.CONTROLS.set("Head Unit Output", "Speakers")
        self.assertTrue(wait_until(lambda: out.fmt_lbl.text().endswith("→ RCA out")))

    def test_voice_clarity_on_the_mic_while_routed(self):
        mic = self.view.fixed["mic"]
        support.CONTROLS.set("Voice Clarity Capture Switch", "on")      # master alone: nothing routed
        process(300)
        self.assertNotIn("Voice Clarity", mic.fmt_lbl.text())
        support.CONTROLS.set("Noise Reduction Capture Switch", "on")
        process(300)
        self.assertNotIn("Voice Clarity", mic.fmt_lbl.text())          # no recording running
        support.set_mic_stream("format: S32_LE\nchannels: 2\nrate: 48000 (48000/1)\n")
        self.assertTrue(wait_until(lambda: "Voice Clarity (8 kHz)" in mic.fmt_lbl.text()))
        self.assertIn("Driver: Noise reduction off → on", self.log_text())

    def test_voice_clarity_broken_after_mic_monitor(self):
        mic = self.view.fixed["mic"]
        support.CONTROLS.set("Voice Clarity Capture Switch", "on")
        support.CONTROLS.set("Noise Reduction Capture Switch", "on")
        support.CONTROLS.set("Mic Monitor Used Since Power-up", "on")
        process(300)
        self.assertNotIn("broken", mic.fmt_lbl.text())                  # no recording running
        support.set_mic_stream("format: S32_LE\nchannels: 2\nrate: 48000 (48000/1)\n")
        self.assertTrue(wait_until(lambda: "⚠ broken: Mic Monitor used" in mic.fmt_lbl.text()))
        self.assertIn("Driver: Mic Monitor used since power-up off → on", self.log_text())
        support.CONTROLS.set("Mic Monitor Used Since Power-up", "off")  # power cycle
        self.assertTrue(wait_until(lambda: "broken" not in mic.fmt_lbl.text()))
        self.assertIn("Voice Clarity (8 kHz)", mic.fmt_lbl.text())

    def test_card_stops_answering(self):
        notice = self.view.card_notice
        process(300)
        self.assertTrue(notice.isHidden())
        support.CONTROLS.set("Card Answering", "off")
        self.assertTrue(wait_until(lambda: not notice.isHidden()))
        self.assertIn("AE-9 stopped answering: AudioMon has let go of the card", self.log_text())
        support.CONTROLS.set("Card Answering", "on")       # the driver was reloaded
        self.assertTrue(wait_until(lambda: notice.isHidden()))
        self.assertIn("AE-9 answering again", self.log_text())

    def test_stopped_notice_names_the_installed_reload(self):
        """ae-reload from driver 0.15.1 (ae9-reload stays as a link), ae9-reload before."""
        from sbae9kit import boards
        for installed, name in (({"ae-reload", "ae9-reload"}, "ae-reload"), ({"ae9-reload"}, "ae9-reload")):
            with mock.patch.object(boards.shutil, "which",
                                   lambda n, i=installed: f"/usr/bin/{n}" if n in i else None):
                self.assertIn(f"Reload the driver with: {name} (in a terminal)", monitor.stopped_notice())
        with mock.patch.object(boards.shutil, "which", lambda name: None):
            self.assertIn("SbAe9-SBC shows the steps", monitor.stopped_notice())

    def test_driver_health(self):
        lbl = self.view.health_lbl
        self.assertTrue(wait_until(lambda: lbl.text().startswith("Driver health: OK")))
        self.assertIn("late replies 96 (max 5 µs) · free router slots 86", lbl.text())
        self.assertIn("Driver health: verb timeouts 0, lost replies 0", self.log_text())
        self.assertIn("RIRB replies that never landed: 0", lbl.toolTip())
        support.CONTROLS.set("Driver Health", "0, 2, 0, 0, 0, 120, 6, 86")
        self.assertTrue(wait_until(lambda: lbl.text().startswith("Driver health: 2 lost replies")))
        self.assertEqual(lbl.objectName(), "healthProblem")
        self.assertIn("Driver health: lost replies 0 → 2 (should stay 0)", self.log_text())
        support.CONTROLS.set("Driver Health", "0, 2, 0, 0, 0, 130, 6, 7")
        self.assertTrue(wait_until(lambda: "7 free router slots (low)" in lbl.text()))
        self.assertIn("free router slots down to 7", self.log_text())
        self.assertNotIn("lost replies 2 → 2", self.log_text())
        self.assertIn("late DAC I2C NACKs: DAC writes the chip didn't acknowledge: n/a", lbl.toolTip())

    def test_driver_health_ninth_counter(self):
        # driver 0.12.17 (planned): a 9th value, late DAC I2C NACKs
        lbl = self.view.health_lbl
        support.CONTROLS.set("Driver Health", "0, 0, 0, 0, 0, 96, 5, 86, 0")
        self.assertTrue(wait_until(lambda: "acknowledge: 0" in lbl.toolTip()))
        self.assertTrue(lbl.text().startswith("Driver health: OK"))
        support.CONTROLS.set("Driver Health", "0, 0, 0, 0, 0, 97, 5, 86, 3")
        self.assertTrue(wait_until(lambda: lbl.text().startswith("Driver health: 3 late DAC I2C NACKs")))
        self.assertIn("Driver health: late DAC I2C NACKs 0 → 3 (should stay 0)", self.log_text())

    def test_ae9_reload_logged(self):
        support.CONTROLS.set("ae9-reload", "released")
        self.assertTrue(wait_until(lambda: "ae9-reload: card released (reload notice)" in self.log_text()))
        support.CONTROLS.set("ae9-reload", "reopened")
        self.assertTrue(wait_until(lambda: "ae9-reload done: card reopened" in self.log_text()))

    def test_mic_monitor_holds_one_sided(self):
        support.CONTROLS.set("Mic Monitor Playback Switch", "on")
        self.pw.add_stream("Music Player", "song.flac", -12)
        self.assertTrue(wait_until(lambda: self.wired("wuh")))
        self.assertTrue(wait_until(lambda: "Mic Monitor on" in self.view.fixed["mic"].fmt_lbl.text()))
        OneSidedInTheWindow._feed_r_silent(self)
        process(1500)
        self.assertEqual(self.view.onesided.count, 0)


class KeepsItsSize(MonitorTest):
    """The window keeps the size it was given: more channels, app streams
    coming and going (a card reload) or a notice never resize it."""

    def test_window_size_holds(self):
        self.win.resize(900, 640)
        process(300)
        size = self.win.size()
        self.assertEqual(size.width(), 900)          # six meters no longer force a wide window
        for p in self.view.fixed.values():          # speakers 2.0 -> 5.1 / 7.1
            p.start(8)
        ids = [self.pw.add_stream(f"Player {i}", "song.flac", -12) for i in range(4)]
        support.CONTROLS.set("Card Answering", "off")
        self.view.fixed["monitor"].set_format("IEC958 AC3 passthrough · 48 kHz · 24-bit · "
                                              "→ RCA out (headphone mix) · Voice Clarity (8 kHz)")
        process(800)
        self.assertEqual(self.win.size(), size)
        for nid in ids:                              # the card reloads: streams go...
            self.pw.stop_stream(nid)
        for p in self.view.fixed.values():
            p.start(2)
        support.CONTROLS.set("Card Answering", "on")
        process(800)
        self.assertEqual(self.win.size(), size)      # ...and the window doesn't shrink
        self.win.go(self.win.stack.indexOf(self.win.manual))    # the Manual Meters page
        process(300)
        for p in self.win.manual.view.panels:
            p.start(8)
        process(300)
        self.assertEqual(self.win.size(), size)


class OpticalWithoutLight(MonitorTest):
    let_idle = False

    def test_optical_reads_no_signal(self):
        self.assertTrue(wait_until(lambda: self.wired("optical")))
        process(800)
        optical = self.view.fixed["optical"]
        self.assertTrue(optical.live)                 # the dark jack still sends (silent) data...
        self.assertEqual(optical.note, "no signal")  # ...which reads as no signal
        self.pw.optical_db = -20                      # light on the jack
        self.assertTrue(wait_until(lambda: optical.note is None))
        self.assertAlmostEqual(optical.tick_peak_db, -20, delta=0.5)
        self.pw.optical_db = None                     # and dark again
        self.assertTrue(wait_until(lambda: optical.note == "no signal"))


class KeepAwake(MonitorTest):
    card = dict(fixture=testing.LIVE_FIXTURE)     # the whole card as it is today
    let_idle = False

    def test_everything_wired_and_card_kept_running(self):
        self.assertTrue(wait_until(lambda: all(self.wired(k) for k in ("monitor", "wuh", "mic", "optical"))))
        process(600)
        self.assertEqual(self.pw.state(SINK), "running")
        self.assertEqual(self.pw.state(testing.LIVE_WHAT_U_HEAR), "running")
        self.assertFalse(self.view.fixed["monitor"].capture.passive)


class AlwaysCapture(MonitorTest):
    card = dict(fixture=testing.LIVE_FIXTURE)     # the whole card as it is today
    always_capture = True

    def test_inputs_wired_but_sink_can_suspend(self):
        self.assertTrue(wait_until(lambda: self.wired("wuh") and self.wired("mic")))
        process(600)
        self.assertEqual(self.pw.state(SINK), "suspended")
        self.assertEqual(self.pw.state(testing.LIVE_WHAT_U_HEAR), "running")


class NoExtraSources(MonitorTest):
    card = dict(what_u_hear=False, optical=False)

    def test_older_driver_without_what_u_hear(self):
        process(400)
        self.assertEqual(self.view.fixed["wuh"].note, "not found")
        self.assertEqual(self.view.fixed["optical"].note, "no signal")
        self.assertIn("AE-9 What U Hear: not found", self.log_text())
        self.pw.add_stream("Firefox", "YouTube", -14)
        process(1200)
        self.assertEqual(self.view.silence.count, 0)   # can't judge without What U Hear


class WhatUHear51(MonitorTest):
    """Driver 0.12.1's 5.1 duplex profile: What U Hear as what_u_hear_51, six channels."""
    card = dict(what_u_hear=False)
    WUH51 = "alsa_input.pci-0000_06_00.0.what_u_hear_51"

    def _add(self, name, channels):
        nid = self.pw._node({"node.name": name, "node.description": "AE-9 What U Hear",
                             "media.class": "Audio/Source", "api.alsa.path": "hw:AE9,2"})
        self.pw._card_nodes.append(nid)
        for ch in channels:
            self.pw._port(nid, "out", f"capture_{ch}", ch)
        self.pw._bump()
        return nid

    def test_six_channels_metered(self):
        nid = self._add(self.WUH51, core.CHANNEL_MAPS[6])
        self.assertTrue(wait_until(lambda: self.view.present.get("wuh") == nid))
        self.pw.add_stream("mpv", "film.mkv", -12)
        self.assertTrue(wait_until(lambda: self.wired("wuh")))
        self.assertEqual(self.view.fixed["wuh"].channels, 6)

    def test_stereo_preferred_when_both(self):
        self._add(self.WUH51, core.CHANNEL_MAPS[6])
        stereo = self._add("alsa_input.pci-0000_06_00.0.what_u_hear", core.CHANNEL_MAPS[2])
        self.assertTrue(wait_until(lambda: self.view.present.get("wuh") == stereo))


class RearRcaIn(MonitorTest):
    """Driver 0.10.1's Rear RCA In (the head unit's rear RCA jacks): its own
    meter, wired like Mic / Aux only while the AE-9 plays."""
    card = dict(fixture=testing.LIVE_FIXTURE)     # the whole card as it is today

    def test_metered_while_playing_and_let_idle(self):
        rca = self.view.fixed["rear_rca"]
        self.assertEqual(rca.title_lbl.text(), "Rear RCA In")
        self.assertIn("rear RCA", rca.title_lbl.toolTip())
        self.assertIn(f"AE-9 Rear RCA In: found {testing.LIVE_REAR_RCA}", self.log_text())
        self.assertFalse(self.wired("rear_rca"))             # card idle: not wired
        self.pw.rear_rca_db = -20
        sid = self.pw.add_stream("Firefox", "YouTube", -14)
        self.assertTrue(wait_until(lambda: self.wired("rear_rca")))
        process(400)
        self.assertAlmostEqual(rca.tick_peak_db, -20, delta=0.5)
        self.assertIsNot(self.view.fixed["mic"].capture, rca.capture)
        self.pw.stop_stream(sid)
        self.assertTrue(wait_until(lambda: not self.wired("rear_rca")))
        self.assert_listen_only()


class WithoutRearRca(MonitorTest):
    card = dict(rear_rca=False)

    def test_older_driver_or_no_config(self):
        process(400)
        self.assertEqual(self.view.fixed["rear_rca"].note, "not found")
        self.assertIn("AE-9 Rear RCA In: not found", self.log_text())
        self.assertEqual(self.view.present["mic"], self.pw.node(MIC)["id"])


class QuickToggles(MonitorTest):
    def test_let_idle_names_direct_hw_players(self):
        # driver 0.12.15 turns native DSD on: mpd opening hw:AE9,0 needs Let idle on
        self.assertIn("hw:AE9,0 directly", self.win.q_idle.toolTip())
        hints = [w.text() for w in self.win.settings.findChildren(QLabel)]
        self.assertTrue(any("hw:AE9,0 directly" in h for h in hints))

    def test_bottom_bar_and_settings_stay_in_step(self):
        self.win.q_auto.click()
        self.assertFalse(self.win.settings.auto_cb.isChecked())
        self.assertIsNone(self.view)
        self.assertFalse(self.win.q_idle.isEnabled())
        self.win.settings.auto_cb.click()
        self.assertTrue(self.win.q_auto.isChecked())
        self.assertIsNotNone(self.view)
        self.win.q_idle.click()
        self.assertFalse(self.win.settings.idle_cb.isChecked())
        self.assertFalse(self.win.q_capture.isEnabled())
        self.win.go(3)
        self.assertFalse(self.win.quick.isVisibleTo(self.win))


class Glass(MonitorTest):
    def tearDown(self):
        super().tearDown()
        T.GLASS = False
        T.GLASS_OPACITY = 0.70
        app.setStyleSheet("")

    def test_xwayland_only_for_glass_on_wayland(self):
        env = {"WAYLAND_DISPLAY": "wayland-1", "DISPLAY": ":0"}
        desktop.use_xwayland(core.APP_ID, False, env)
        self.assertNotIn("QT_QPA_PLATFORM", env)
        desktop.use_xwayland(core.APP_ID, True, env)
        self.assertEqual(env.get("QT_QPA_PLATFORM"), "xcb" if desktop.xcb_available() else None)
        desktop.use_xwayland(core.APP_ID, False, env)            # the next launch, Glass off: back to Wayland
        self.assertNotIn("QT_QPA_PLATFORM", env)
        mine = {"WAYLAND_DISPLAY": "wayland-1", "DISPLAY": ":0", "QT_QPA_PLATFORM": "wayland"}
        desktop.use_xwayland(core.APP_ID, True, mine)            # one the user set is left alone
        self.assertEqual(mine["QT_QPA_PLATFORM"], "wayland")
        x11 = {"DISPLAY": ":0"}
        desktop.use_xwayland(core.APP_ID, True, x11)             # plain X11 session: nothing to do
        self.assertNotIn("QT_QPA_PLATFORM", x11)

    def test_surfaces_go_see_through_and_opacity_is_live(self):
        self.assertNotIn("rgba(18,15,33", T.stylesheet())   # title bar solid without Glass
        T.GLASS = True
        T.GLASS_OPACITY = 0.7
        self.assertIn("#titleBar { background: rgba(18,15,33,0.7);", T.stylesheet())
        self.assertIn("#root { background: transparent; }", T.stylesheet())
        self.assertAlmostEqual(T.surface_q(T.GRAPH_BG, 0.85).alphaF(), 0.595, places=2)
        self.cfg["glass"] = True
        self.win.settings.sync()
        self.win.settings.opacity.setValue(50)       # keyboard-style change applies at once
        self.assertEqual(self.cfg["glass_opacity"], 50)
        self.assertEqual(T.GLASS_OPACITY, 0.5)
        self.assertIn("rgba(18,15,33,0.5)", app.styleSheet())
        self.assertEqual(self.win.settings.opacity_lbl.text(), "50%")

    def test_toggling_glass_reopens_the_app(self):
        calls = []
        self.win.restart = lambda drop=(): calls.append(drop)
        self.assertFalse(self.win.settings.opacity.isEnabled())
        self.win.settings.glass_cb.click()
        self.assertEqual(calls, [("--glass", "--no-glass")])
        self.assertTrue(self.cfg["glass"])
        self.assertTrue(self.win.settings.opacity.isEnabled())
        self.assertIn("Glass turned on; reopening the window", self.log_text())



class OpticalOut(MonitorTest):
    """The separate optical output gets its own meter, next to the main one."""

    def test_meter_found_and_wired(self):
        panel = self.view.fixed["optical_out"]
        self.assertEqual(panel.title_lbl.text(), "Optical Out")
        self.assertIn("hw:AE9,4", panel.title_lbl.toolTip())
        self.assertIn("carries the main output", panel.title_lbl.toolTip())
        self.assertTrue(wait_until(lambda: panel.note == "idle: silent"))      # 0.12.1: mirror off
        support.CONTROLS.set("Optical Out Mirror Switch", "on")
        self.assertTrue(wait_until(lambda: panel.note == "idle: jack carries Output"))
        self.assertTrue(wait_until(lambda: self.wired("optical_out")))
        self.assertIn(support.OPTICAL_OUT, self.log_text())

    def test_older_driver_always_mirrors(self):
        panel = self.view.fixed["optical_out"]
        self.assertTrue(wait_until(lambda: panel.note == "idle: silent"))
        del self.view.driver_state["Optical Out Mirror Switch"]     # 0.9-0.12.0 have no switch
        self.assertTrue(wait_until(lambda: panel.note == "idle: jack carries Output"))

    def test_meter_reads_what_pipewire_sends_to_it(self):
        self.pw.optical_out_db = -18
        self.pw.add_stream("mpv", "movie.mkv", -6)      # the main sink playing too
        panel = self.view.fixed["optical_out"]
        self.assertTrue(wait_until(lambda: panel.tick_peak_db is not None
                                   and panel.tick_peak_db > -20))
        self.assertAlmostEqual(panel.tick_peak_db, -18, delta=0.5)
        self.assert_listen_only()


class Formats(MonitorTest):
    """Every meter shows the stream's rate and bit depth under its stats."""
    card = dict(fixture=testing.LIVE_FIXTURE)     # the whole card as it is today

    def test_every_meter_shows_rate_and_bits(self):
        for key in ("monitor", "optical_out", "wuh", "mic", "optical", "rear_rca"):
            panel = self.view.fixed[key]
            self.assertTrue(wait_until(lambda p=panel: "kHz" in p.fmt_lbl.text()), key)
            self.assertIn("-bit", panel.fmt_lbl.text(), key)
        # playback at the card's PCM Bit Depth, optical 24-bit on the wire, capture at cap_bits
        self.assertEqual(self.view.fixed["monitor"].fmt_lbl.text(), "48 kHz · 24-bit · → headphones")
        self.assertEqual(self.view.fixed["optical_out"].fmt_lbl.text(), "48 kHz · 24-bit")
        self.assertEqual(self.view.fixed["wuh"].fmt_lbl.text(), "96 kHz · 24-bit")
        self.assertEqual(self.view.fixed["rear_rca"].fmt_lbl.text(), "48 kHz · 24-bit")

    def test_output_follows_pcm_bit_depth(self):
        panel = self.view.fixed["monitor"]
        self.assertTrue(wait_until(lambda: panel.fmt_lbl.text() == "48 kHz · 24-bit · → headphones"))
        support.CONTROLS.set("PCM Bit Depth", "32-bit")
        self.assertTrue(wait_until(lambda: panel.fmt_lbl.text() == "48 kHz · 32-bit · → headphones"))

    def test_optical_bits_on_the_wire(self):
        panel = self.view.fixed["optical_out"]
        support.set_optical_stream("access: RW_INTERLEAVED\nformat: S16_LE\nchannels: 2\nrate: 48000 (48000/1)\n")
        self.addCleanup(support.set_optical_stream, "closed")
        self.assertTrue(wait_until(lambda: panel.fmt_lbl.text() == "48 kHz · 16-bit"))
        support.CONTROLS.set("PCM Bit Depth", "32-bit")     # the main output's depth doesn't apply
        support.set_optical_stream("format: S32_LE\nchannels: 2\nrate: 96000 (96000/1)\n")
        self.assertTrue(wait_until(lambda: panel.fmt_lbl.text() == "48 kHz · 24-bit"))

    def test_passthrough_shows_the_codec(self):
        panel = self.view.fixed["optical_out"]
        node = self.pw.node(support.OPTICAL_OUT)
        node["info"]["params"] = {"Format": [{"mediaType": "audio", "mediaSubtype": "iec958",
                                              "iec958Codec": "AC3", "rate": 48000}]}
        self.pw._bump()
        self.assertTrue(wait_until(lambda: panel.fmt_lbl.text() == "48 kHz · AC3 passthrough"))

    def test_app_stream_shows_its_format(self):
        sid = self.pw.add_stream("Firefox", "YouTube", -14)
        self.assertTrue(wait_until(lambda: sid in self.view.streams))
        panel = self.view.streams[sid][0]
        self.pw.objects[sid]["info"]["params"] = {"Format": [
            {"mediaType": "audio", "mediaSubtype": "raw", "format": "F32LE", "rate": 48000,
             "channels": 2, "position": ["FL", "FR"]}]}
        self.pw._bump()
        self.assertTrue(wait_until(lambda: "48 kHz" in panel.fmt_lbl.text()))
        self.assertIn("32-bit", panel.fmt_lbl.text())


if __name__ == "__main__":
    unittest.main()
