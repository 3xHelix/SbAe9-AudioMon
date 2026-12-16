# SPDX-License-Identifier: GPL-2.0-only
"""SILENT on a 5.1 output: it compares only the channels What U Hear carries.

Run: python3 -m unittest discover -s tests
"""

import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import support  # noqa: E402

support.setup()

from sbae9kit.testing import SINK  # noqa: E402

from audiomon import core  # noqa: E402
from test_ae9_monitor import MonitorTest, process, wait_until  # noqa: E402

WUH51 = "alsa_input.pci-0000_06_00.0.what_u_hear_51"


class Silent51(MonitorTest):
    """A 5.1 sink. The fake meters every channel alike, so the output meter's
    capture is made to hear only the channels a test names."""

    def five_one_sink(self):
        sink = self.pw.node(SINK)["id"]
        for ch in ("FC", "LFE", "RL", "RR"):          # the 5.1 profile's extra monitor ports
            self.pw._port(sink, "out", f"monitor_{ch}", ch, monitor=True)
        self.pw._bump()

    def play_only(self, channels, wuh_channels=2):
        self.pw.add_stream("speaker-test", "5.1", -12)
        mon, wuh = self.view.fixed["monitor"], self.view.fixed["wuh"]
        self.assertTrue(wait_until(lambda: mon.channels == 6 and wuh.channels == wuh_channels
                                   and self.wired("wuh")))
        process(200)
        names = core.CHANNEL_MAPS[6]
        cap = mon.capture

        def take(orig=cap.take):
            peak, ss, frames, last = orig()
            if frames:
                only = np.array([0.25 if n in channels else 0.0 for n in names])
                return only, only ** 2 / 2 * frames, frames, last
            return peak, ss, frames, last
        cap.take = take
        self.pw.silent_restart = True                 # What U Hear hears nothing

    def test_centre_only_is_not_silent(self):
        """Dialogue on the centre alone: a stereo What U Hear doesn't carry it."""
        self.five_one_sink()
        self.play_only({"FC"})
        self.assertFalse(wait_until(lambda: self.view.silence.active, 2.5))
        self.assertEqual(self.view.silence.count, 0)

    def test_surround_only_is_not_silent(self):
        self.five_one_sink()
        self.play_only({"RL", "RR", "LFE"})
        self.assertFalse(wait_until(lambda: self.view.silence.active, 2.5))

    def test_front_pair_dropout_still_silent(self):
        """The real thing on 5.1: the front pair plays, What U Hear is quiet."""
        self.five_one_sink()
        self.play_only({"FL", "FR", "FC"})
        self.assertTrue(wait_until(lambda: self.view.silence.active, 4))

    def test_six_channel_what_u_hear_hears_the_centre(self):
        """The 5.1 duplex profile's What U Hear has all six: centre-only
        content that goes quiet there is a dropout."""
        self.pw.card_present(False)
        self.pw.card_present(True, what_u_hear=False)
        nid = self.pw._node({"node.name": WUH51, "node.description": "AE-9 What U Hear",
                             "media.class": "Audio/Source", "api.alsa.path": "hw:AE9,2"})
        self.pw._card_nodes.append(nid)
        for ch in core.CHANNEL_MAPS[6]:
            self.pw._port(nid, "out", f"capture_{ch}", ch)
        self.five_one_sink()
        self.assertTrue(wait_until(lambda: self.view.present.get("wuh") == nid))
        self.play_only({"FC"}, wuh_channels=6)
        self.assertTrue(wait_until(lambda: self.view.silence.active, 4))


if __name__ == "__main__":
    unittest.main()
