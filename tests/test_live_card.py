# SPDX-License-Identifier: GPL-2.0-only
"""AudioMon on the kit's snapshot of the whole card as the driver has it today
(testing.LIVE_FIXTURE, driver testing.DRIVER_VERSION): the card profile's six
nodes, with the profile's names for Optical In, What U Hear and Rear RCA In."""

import unittest

import support  # noqa: E402

support.setup()

from sbae9kit import testing  # noqa: E402
from test_ae9_monitor import SINK, MonitorTest, process, wait_until  # noqa: E402

LIVE_NODES = {"monitor": SINK, "optical_out": testing.OPTICAL_OUT, "wuh": testing.LIVE_WHAT_U_HEAR,
              "mic": testing.MIC, "optical": testing.LIVE_OPTICAL, "rear_rca": testing.LIVE_REAR_RCA}


class LiveCard(MonitorTest):
    card = dict(fixture=testing.LIVE_FIXTURE)
    always_capture = True     # wire the inputs without playing anything

    def test_finds_every_node(self):
        process(300)
        log = self.log_text()
        for key, name in LIVE_NODES.items():
            self.assertRegex(log, rf": found {name} \(id \d+\)", key)
        self.assertNotIn("not found", log)

    def test_wires_every_meter(self):
        self.assertTrue(wait_until(lambda: all(self.wired(k) for k in LIVE_NODES)))

    def test_driver_in_the_log(self):
        self.assertIn(f"snd_hda_codec_creative_ae9 {testing.DRIVER_VERSION} ", support.FAKE_DRIVER)
        self.assertIn(support.FAKE_DRIVER, self.log_text())


if __name__ == "__main__":
    unittest.main()
