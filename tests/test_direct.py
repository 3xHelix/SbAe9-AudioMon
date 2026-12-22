# SPDX-License-Identifier: GPL-2.0-only
"""Playback outside PipeWire: a player on hw:<card>,0 while the sink is
suspended (Let idle), maybe native DSD64 (driver 0.14.2: the AE-9, and the
AE-7 with ae7_dsd=1). Read from hw_params only; shown, logged, never metered."""

import unittest
from unittest import mock

import support
support.setup()
from audiomon import driverstate
from sbae9kit import testing
from test_ae9_monitor import MonitorTest, process, wait_until

# What the driver shows while native DSD64 plays (SbAe9-Drv, both cards)
DSD64 = ("access: RW_INTERLEAVED\nformat: DSD_U32_BE\nsubformat: STD\nchannels: 2\n"
         "rate: 88200 (88200/1)\nperiod_size: 2048\nbuffer_size: 8192\n")
PCM88 = DSD64.replace("DSD_U32_BE", "S32_LE")


def fields(fmt, rate):
    return {"format": fmt, "rate": str(rate), "channels": "2"}


class DsdNames(unittest.TestCase):
    def test_dsd_rate_from_format_and_frames(self):
        self.assertEqual(driverstate.dsd_name(fields("DSD_U32_BE", 88200)), "DSD64")
        self.assertEqual(driverstate.dsd_name(fields("DSD_U32_LE", 176400)), "DSD128")
        self.assertEqual(driverstate.dsd_name(fields("DSD_U16_BE", 176400)), "DSD64")
        self.assertEqual(driverstate.dsd_name(fields("DSD_U8", 352800)), "DSD64")
        self.assertEqual(driverstate.dsd_name(fields("DSD_U32_BE", 96000)), "DSD")    # 48k family
        self.assertEqual(driverstate.dsd_name({"format": "DSD_U32_BE"}), "DSD")

    def test_88200_pcm_is_not_dsd(self):
        """Only the format line says DSD: 88.2 kHz PCM has the same rate."""
        self.assertIsNone(driverstate.dsd_name(fields("S32_LE", 88200)))
        self.assertIsNone(driverstate.dsd_name(None))

    def test_labels(self):
        support.set_stream(DSD64)
        self.addCleanup(support.set_stream, "closed")
        self.assertEqual(driverstate.direct_stream(driverstate.read_stream()),
                         ("Native DSD64", "DSD_U32_BE, 2 ch, 88200 Hz, period 2048, buffer 8192"))
        support.set_stream(PCM88)
        self.assertEqual(driverstate.direct_stream(driverstate.read_stream())[0], "Direct playback")
        support.set_stream("closed\n")
        self.assertIsNone(driverstate.read_stream())


class OutsidePipeWireOnAnAE9(MonitorTest):
    short = "AE-9"

    def setUp(self):
        super().setUp()
        self.addCleanup(support.set_stream, "closed")

    def test_native_dsd_shown_logged_and_cleared(self):
        self.assertEqual(self.view.sink_state, "suspended")
        support.set_stream(DSD64)
        self.assertTrue(wait_until(lambda: self.view.direct is not None))
        self.assertEqual(self.view.direct[0], "Native DSD64")
        self.assertEqual(self.win.state_lbl.text(), "Native DSD64")
        self.assertIn("outside PipeWire", self.win.state_lbl.toolTip())
        self.assertIn(f"{self.short} playing outside PipeWire: Native DSD64 (DSD_U32_BE, 2 ch, 88200 Hz",
                      self.log_text())
        self.assertTrue(wait_until(
            lambda: self.view.fixed["monitor"].note == "Native DSD64 outside PipeWire: not metered"))
        self.assertEqual(self.view.silence.count, 0)

        support.set_stream("closed\n")
        self.assertTrue(wait_until(lambda: self.view.direct is None))
        self.assertEqual(self.win.state_lbl.text(), "Suspended")
        self.assertIn(f"{self.short}: playback outside PipeWire ended (Native DSD64)", self.log_text())
        self.assertTrue(wait_until(lambda: "outside PipeWire" not in (self.view.fixed["monitor"].note or "")))

    def test_pcm_player_outside_pipewire(self):
        support.set_stream(PCM88)
        self.assertTrue(wait_until(lambda: self.view.direct is not None))
        self.assertEqual(self.win.state_lbl.text(), "Direct playback")

    def test_pipewires_own_stream_is_not_counted(self):
        """While the sink runs (or idles) the open PCM is PipeWire's."""
        self.pw.add_stream("mpv", "song.flac", -12)
        self.assertTrue(wait_until(lambda: self.view.sink_state == "running"))
        support.set_stream(PCM88)
        process(600)
        self.assertIsNone(self.view.direct)
        self.assertNotIn("outside PipeWire", self.log_text())

    def test_not_read_while_the_card_is_let_go(self):
        """Let go (card not answering, ae9-reload): stay off the card's files."""
        with mock.patch.dict(driverstate.LET_GO, {"reload": True, "gone": False}), \
                mock.patch.object(driverstate, "read_stream", wraps=driverstate.read_stream) as read:
            support.set_stream(DSD64)
            process(600)
        self.assertEqual(read.call_count, 0)
        self.assertIsNone(self.view.direct)

    def test_a_rebuild_forgets_it(self):
        support.set_stream(DSD64)
        self.assertTrue(wait_until(lambda: self.view.direct is not None))
        support.set_stream("closed\n")
        old = self.view
        self.win.monitor.rebuild()
        self.assertIsNot(self.view, old)
        self.assertIsNone(self.win._direct)
        self.assertNotEqual(self.win.state_lbl.text(), "Native DSD64")


class OutsidePipeWireOnAnAE7(OutsidePipeWireOnAnAE9):
    """The AE-7's native DSD64 (ae7_dsd=1): the same format, named by the card."""
    cards = (testing.AE7_CARD,)
    short = "AE-7"

    def tearDown(self):
        super().tearDown()
        support.sound_tree(testing.AE9_CARD)


if __name__ == "__main__":
    unittest.main()
