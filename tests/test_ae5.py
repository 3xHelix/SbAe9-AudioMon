# SPDX-License-Identifier: GPL-2.0-only
"""The AE-5 / AE-5 Plus on our driver (0.15.0, opt-in; kit 0.7.6): detected,
named by the card ("AE-5 Plus"), and given only the meters its PCMs allow,
wired to its real PipeWire nodes (testing.ae5, from driver 0.15.0-rc1)."""

import unittest

import support
support.setup()
from sbae9kit import testing  # noqa: E402
from sbae9kit.testing import ae5  # noqa: E402
from audiomon import core, monitor
from test_ae9_monitor import MonitorTest, wait_until

AE5_TAPS = ["monitor", "optical_out", "wuh", "mic"]     # no optical in, rear RCA in or head unit


class Detection(unittest.TestCase):
    def tearDown(self):
        support.sound_tree(testing.AE9_CARD)

    def test_ae5_plus(self):
        support.sound_tree(testing.AE5_PLUS_CARD)
        self.assertEqual(core.card().id, "AE5")
        self.assertEqual(core.card_short(), "AE-5 Plus")
        self.assertEqual(core.card_name(), "Sound BlasterX AE-5 Plus")
        self.assertEqual(core.cards_label(), "AE-5 Plus")
        taps = {k: t for k, t, _, _ in monitor.card_taps(core.card())}
        self.assertEqual(list(taps), AE5_TAPS)
        self.assertEqual(taps["monitor"], "AE-5 Plus Output (monitor)")
        self.assertEqual(taps["mic"], "AE-5 Plus Mic / Aux")

    def test_ae5(self):
        support.sound_tree(testing.AE5_CARD)
        self.assertEqual(core.card_short(), "AE-5")
        self.assertEqual(core.card_name(), "Sound BlasterX AE-5")

    def test_beside_an_ae9(self):
        support.sound_tree(testing.AE9_CARD, testing.AE5_PLUS_CARD)
        self.assertEqual(core.cards_label(), "AE-9 + AE-5 Plus")
        self.assertEqual(core.card_short(), "AE-9")                 # the first is metered

    def test_hover_text(self):
        support.sound_tree(testing.AE5_PLUS_CARD)
        card = core.card()
        self.assertIn("hw:AE5,4", monitor.details("optical_out", card))
        self.assertIn("the AE-5 Plus's main output (hw:AE5,0)", monitor.details("monitor", card))
        self.assertIn("The AE-5 Plus's mic", monitor.details("mic", card))
        for key in AE5_TAPS:
            self.assertNotIn("AE-9", monitor.details(key, card), key)


class OnAnAE5Plus(MonitorTest):
    card = dict(card=False)             # no AE-9 nodes: the AE-5 Plus's real ones instead
    cards = (testing.AE5_PLUS_CARD,)

    def prepare_pipewire(self):
        self.pw.add_card_objects(ae5.pw_objects())

    def tearDown(self):
        super().tearDown()
        support.sound_tree(testing.AE9_CARD)

    def test_meters_wired_to_its_nodes(self):
        self.assertEqual(list(self.view.fixed), AE5_TAPS)
        # the sink idles and Let idle is on: the passive outputs wire, the inputs wait
        self.assertTrue(wait_until(lambda: self.view.wired.get("monitor") and self.view.wired.get("optical_out")))
        log = self.log_text()
        for node in (ae5.SINK, ae5.OPTICAL_OUT, ae5.WHAT_U_HEAR, ae5.MIC):
            self.assertIn(f"found {node}", log)
        self.assertEqual(self.view.fixed["wuh"].note, "unwired (AE-5 Plus idle)")

    def test_every_name_says_ae5_plus(self):
        w, s = self.win, self.win.settings
        self.assertEqual(w.title_bar.device_lbl.text(), "AE-5 Plus")
        self.assertEqual(w.side_caption.text(), "AE-5 Plus Monitoring")
        self.assertEqual(w.logo_lbl.text(), "AE-5 Plus")
        self.assertEqual(s.auto_cb.text(), "Auto-wire AE-5 Plus")
        self.assertIn("hw:AE5,0", s.idle_cb.hint_lbl.text())
        self.assertNotIn("DSD", s.idle_cb.hint_lbl.text())      # the AE-5 has none
        for t in (s.auto_cb.hint_lbl.text(), s.idle_cb.hint_lbl.text(), s.capture_cb.hint_lbl.text(),
                  w.q_auto.toolTip(), w.q_idle.toolTip(), w.monitor.off_lbl.text(), w.windowTitle()):
            self.assertNotIn("AE-9", t)
            self.assertNotIn("Rear RCA", t)
        self.assertIn("AE-5 Plus mode started", self.log_text())
