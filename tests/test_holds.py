# SPDX-License-Identifier: GPL-2.0-only
"""Holds the dropout checks rely on, and which rules ONE-SIDED applies: a
stream Direct Mode was switched off under stays direct (driver 0.14.1)."""

import time
import unittest
from unittest import mock

import support
support.setup()
from audiomon import driverstate, monitor
from sbae9kit import testing
from test_ae9_monitor import MonitorTest, process, wait_until

S44 = "S32_LE, 2 ch, 44100 Hz, period 1024, buffer 4096"
S48 = "S32_LE, 2 ch, 48000 Hz, period 1024, buffer 4096"
S88 = "S32_LE, 2 ch, 88200 Hz, period 1024, buffer 4096"
S192 = "S32_LE, 2 ch, 192000 Hz, period 1024, buffer 4096"
HW = ("access: RW_INTERLEAVED\nformat: S32_LE\nsubformat: STD\nchannels: 2\n"
      "rate: {rate} ({rate}/1)\nperiod_size: 1024\nbuffer_size: 4096\n")


class Rate(unittest.TestCase):
    def test_rate(self):
        self.assertEqual(driverstate.rate(S44), 44100)
        self.assertIsNone(driverstate.rate(None))

    def test_output_jack_follows_the_stream(self):
        ds = {"Head Unit Output": "Headphones", "Line Out Virtualization Switch": "on",
              "Direct Mode Switch": "off"}
        self.assertEqual(driverstate.output_jack(ds), "RCA out (headphone mix)")
        self.assertEqual(driverstate.output_jack(ds, dsp=False), "headphones")   # still direct


class RecordingStartBlank(unittest.TestCase):
    """Driver 0.15.1 starts every What U Hear and mic recording with 5 ms of
    exact zeros (the mic had 3 ms before). AudioMon ignores What U Hear for
    WIRE_GRACE after wiring it, and SILENT needs SILENT_AFTER of quiet: the
    blank can't be a dropout."""

    def run_detector(self, blank_s, step=0.005, length=3.0):
        lines = []
        det = monitor.SilenceDetector(lines.append, lambda: None)
        t, ready = 100.0, 100.0         # What U Hear wired as playback starts
        while t < ready + length:
            wuh = monitor.FLOOR_DB if t - ready < blank_s else -12.0
            det.update(t, -12.0, wuh, ready, "running")
            t += step
        return det, lines

    def test_five_ms_blank_is_not_silent(self):
        det, lines = self.run_detector(0.005)
        self.assertEqual((det.count, det.active), (0, False))
        self.assertEqual(lines, [])

    def test_a_blank_past_the_grace_still_counts(self):
        """The hold isn't blind: quiet past the grace and SILENT_AFTER is flagged."""
        det, _ = self.run_detector(monitor.WIRE_GRACE + monitor.SILENT_AFTER + 0.5)
        self.assertEqual(det.count, 1)

class DirectStreamOnAnAE9(MonitorTest):
    def dsp(self, direct, fmt):
        self.view.driver_state["Direct Mode Switch"] = "on" if direct else "off"
        self.view.stream_format = fmt
        return self.view._dsp_active()

    def test_dsp_only_at_rates_the_dsp_takes(self):
        self.assertFalse(self.dsp(True, S48))          # Direct Mode on
        self.assertTrue(self.dsp(False, S48))
        self.assertTrue(self.dsp(False, None))         # no stream open: Direct Mode off means DSP
        self.assertFalse(self.dsp(False, S44))         # switched off under a 44.1 kHz stream
        self.assertFalse(self.dsp(False, S192))

    def test_multichannel_stream_goes_direct_on_an_ae9(self):
        """Only the AE-7 keeps a stream in the DSP after Direct Mode goes on."""
        self.addCleanup(support.set_stream, "closed")
        support.CONTROLS.set("Direct Mode Switch", "off")
        self.assertTrue(wait_until(lambda: self.view.driver_state.get("Direct Mode Switch") == "off"))
        self.pw.add_stream("mpv", "film.mkv", -12)
        support.set_stream(HW.replace("channels: 2", "channels: 6").format(rate=48000))
        self.assertTrue(wait_until(lambda: "6 ch" in (self.view.stream_format or "")))
        support.CONTROLS.set("Direct Mode Switch", "on")
        self.assertTrue(wait_until(lambda: self.view.driver_state.get("Direct Mode Switch") == "on"))
        self.assertFalse(self.view._dsp_active())

    def test_onesided_uses_direct_rules(self):
        """SBX and the speaker setup don't apply to a stream still playing direct."""
        self.addCleanup(support.set_stream, "closed")
        calls = []
        real = self.view.onesided.update
        self.view.onesided.update = lambda *a, **k: (calls.append(k), real(*a, **k))[1]
        support.CONTROLS.set("SBX Switch", "on")
        support.CONTROLS.set("Head Unit Output", "Speakers")
        support.CONTROLS.set("Direct Mode Switch", "off")
        self.pw.add_stream("mpv", "song.flac", -12)
        support.set_stream(HW.format(rate=44100))       # switched off under a 44.1 kHz stream
        self.assertTrue(wait_until(lambda: self.view.stream_format and "44100" in self.view.stream_format))
        process(200)
        self.assertNotIn("sbx", calls[-1])
        support.set_stream(HW.format(rate=48000))       # the next stream: through the DSP
        self.assertTrue(wait_until(lambda: "48000" in self.view.stream_format))
        process(200)
        self.assertTrue(calls[-1]["sbx"])


class DirectStreamOnAnAE7(MonitorTest):
    cards = (testing.AE7_CARD,)

    def tearDown(self):
        super().tearDown()
        support.sound_tree(testing.AE9_CARD)

    def test_ae7_dsp_rates(self):
        self.view.driver_state["Direct Mode Switch"] = "off"
        for fmt, dsp in ((S44, True), (S88, True), (S48, True), (S192, False)):
            self.view.stream_format = fmt
            self.assertEqual(self.view._dsp_active(), dsp, fmt)

    def switch_on_under(self, channels):
        """A stream plays with Direct Mode off; Direct Mode is switched on."""
        self.addCleanup(support.set_stream, "closed")
        support.CONTROLS.set("Direct Mode Switch", "off")
        self.assertTrue(wait_until(lambda: self.view.driver_state.get("Direct Mode Switch") == "off"))
        self.pw.add_stream("mpv", "film.mkv", -12)
        support.set_stream(HW.replace("channels: 2", f"channels: {channels}").format(rate=48000))
        self.assertTrue(wait_until(lambda: f"{channels} ch" in (self.view.stream_format or "")))
        self.assertTrue(self.view._dsp_active())
        support.CONTROLS.set("Direct Mode Switch", "on")
        self.assertTrue(wait_until(lambda: self.view.driver_state.get("Direct Mode Switch") == "on"))

    def test_multichannel_stream_stays_in_the_dsp(self):
        """Direct Mode switched on under a 6-channel stream: the AE-7 keeps it
        in the DSP until it stops (driver 0.14.1)."""
        self.switch_on_under(6)
        self.assertTrue(self.view._dsp_active())
        self.assertIn("AE-7: the 6-channel stream stays in the DSP until it stops", self.log_text())
        support.set_stream(HW.format(rate=48000))        # the next stream opens direct
        self.assertTrue(wait_until(lambda: "2 ch" in self.view.stream_format))
        self.assertFalse(self.view._dsp_active())

    def test_stereo_stream_goes_direct(self):
        self.switch_on_under(2)
        self.assertFalse(self.view._dsp_active())

    def test_multichannel_stream_stays_in_the_dsp_across_a_rebuild(self):
        """A settings change rebuilds the view while the stream plays: the new
        view never saw Direct Mode switch, and still counts it as in the DSP
        (0.5.3 review)."""
        self.switch_on_under(6)
        old = self.view
        self.win.monitor.rebuild()
        self.assertIsNot(self.view, old)
        self.assertTrue(wait_until(lambda: "6 ch" in (self.view.stream_format or "")))
        self.assertEqual(self.view.driver_state.get("Direct Mode Switch"), "on")
        self.assertTrue(self.view._dsp_active())

    def test_multichannel_stream_restarted_quickly_stays_in_the_dsp(self):
        """A player reopens the same 6-channel format between files: it can
        only have opened in the DSP, so it still counts as in it."""
        self.switch_on_under(6)
        support.set_stream("closed")
        support.set_stream(HW.replace("channels: 2", "channels: 6").format(rate=48000))
        self.assertTrue(wait_until(lambda: "6 ch" in (self.view.stream_format or "")))
        self.assertTrue(self.view._dsp_active())


class SilentWiringGrace(unittest.TestCase):
    def test_no_silent_until_what_u_hear_has_had_its_grace(self):
        det = monitor.SilenceDetector(lambda line: None, lambda: None)
        t, first = 0.0, None
        while t < 3 and first is None:
            det.update(t, -12.0, -100.0, 0.0, "running")      # What U Hear wired at t=0, silent
            if det.active:
                first = t
            t += 0.01
        self.assertIsNotNone(first)
        self.assertGreaterEqual(first, monitor.WIRE_GRACE + monitor.SILENT_AFTER)


class SilentHolds(MonitorTest):
    def test_gated_held_while_silent(self):
        calls = []
        real = self.view.gated.update
        self.view.gated.update = lambda *a: (calls.append(a), real(*a))[1]
        self.pw.silent_restart = True
        self.pw.add_stream("mpv", "tone.flac", -12)
        self.assertTrue(wait_until(lambda: self.view.silence.active, 5))
        process(200)
        self.assertEqual(calls[-1][3:], (False, "SILENT"))

    def test_held_while_the_stream_moves_into_the_dsp(self):
        self.enterContext(mock.patch.object(monitor, "SETTLE", 2.0))   # longer than SILENT takes
        support.CONTROLS.set("Direct Mode Switch", "off")
        self.assertTrue(wait_until(lambda: self.view.driver_state.get("Direct Mode Switch") == "off"))
        self.view.settle.clear()                            # not the switch's own hold
        self.pw.silent_restart = True
        self.pw.add_stream("mpv", "tone.flac", -12)
        self.assertTrue(wait_until(lambda: self.view.sink_state == "running"))
        self.assertEqual(self.view._settling(time.monotonic(), "both"), "stream moving into the DSP")
        process(1200)                                       # well past SILENT's own wait
        self.assertFalse(self.view.silence.active)
        self.assertTrue(wait_until(lambda: self.view.silence.active, 5))   # after the hold


if __name__ == "__main__":
    unittest.main()
