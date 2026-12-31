# SPDX-License-Identifier: GPL-2.0-only
"""Card detection (sbae9kit's, shared with SbAe9-SBC): AudioMon names and
meters the card it finds, from fake /sys/class/sound trees. An AE-9 looks
exactly as before; an AE-7 gets only the meters its PCMs allow."""

import types
import unittest
from unittest import mock

from PySide6.QtWidgets import QLabel

import support
from sbae9kit import testing
from audiomon import core, driverstate, monitor
from test_ae9_monitor import MonitorTest, process, wait_until

ALL = ["monitor", "optical_out", "wuh", "mic", "optical", "rear_rca"]


class Detection(unittest.TestCase):
    def tearDown(self):
        support.sound_tree(testing.AE9_CARD)

    def taps(self):
        return {key: title for key, title, _, _ in monitor.card_taps(core.card())}

    def test_ae9(self):
        support.sound_tree(testing.HDMI_CARD, testing.AE9_CARD, testing.USB_CARD)
        self.assertEqual(core.card().id, "AE9")
        self.assertEqual(core.card_short(), "AE-9")
        self.assertEqual(monitor.card_taps(core.card()), monitor.FIXED_TAPS)   # as before
        self.assertEqual(driverstate.card_proc(), "/proc/asound/AE9")

    def test_ae7(self):
        support.sound_tree(testing.AE7_CARD)
        self.assertEqual(core.card_short(), "AE-7")
        self.assertEqual(core.card_name(), "Sound Blaster AE-7")
        taps = self.taps()
        self.assertEqual(list(taps), ["monitor", "optical_out", "wuh", "mic"])   # driver 0.14: optical out; no optical / rear RCA in
        self.assertEqual(taps["optical_out"], "AE-7 Optical Out (monitor)")
        self.assertEqual(taps["monitor"], "AE-7 Output (monitor)")
        self.assertEqual(taps["mic"], "AE-7 Mic / Aux")                          # no head unit
        self.assertEqual(driverstate.card_proc(), "/proc/asound/AE7")
        self.assertEqual(driverstate.reload_paths()[1], "/proc/asound/AE7")

    def test_cards_label(self):
        support.sound_tree(testing.HDMI_CARD, testing.AE9_CARD, testing.USB_CARD)
        self.assertEqual(core.cards_label(), "AE-9")         # other makers' cards aren't named
        support.sound_tree(testing.AE7_CARD)
        self.assertEqual(core.cards_label(), "AE-7")
        support.sound_tree(testing.AE7_INTREE)
        self.assertEqual(core.cards_label(), "No card found")   # not on our driver
        two = [types.SimpleNamespace(short="AE-9")] * 2 + [types.SimpleNamespace(short="AE-7")]
        with mock.patch.object(core, "cards", lambda: two):
            self.assertEqual(core.cards_label(), "2× AE-9 + AE-7")

    def test_ae5_hover_text(self):
        ae5 = types.SimpleNamespace(key="ae5", id="AE5", short="AE-5")
        self.assertIn("hw:AE5,4", monitor.details("optical_out", ae5))
        self.assertIn("AE-5's main output", monitor.details("monitor", ae5))
        self.assertNotIn("AE-9", monitor.details("mic", ae5))

    def test_ae7_on_the_in_tree_driver_is_not_ours(self):
        support.sound_tree(testing.AE7_INTREE, testing.HDMI_CARD)
        self.assertIsNone(core.card())
        self.assertEqual(core.card_short(), "Sound Blaster")        # no card: no model named
        self.assertEqual(list(self.taps()), ALL)
        self.assertEqual(driverstate.card_proc(), "/proc/asound/AE9")

    def test_no_card(self):
        support.sound_tree()
        self.assertIsNone(core.card())
        self.assertEqual(core.cards_label(), "No card found")
        from audiomon import window
        for name, text in window.card_texts().items():
            self.assertNotIn("AE-9", text, name)
            self.assertNotIn("AE9", text, name)
        for key in ALL:
            self.assertNotIn("AE-9", monitor.details(key), key)
            self.assertNotIn("AE9", monitor.details(key), key)
        self.assertEqual(list(self.taps()), ALL)
        self.assertEqual(core.card_id(), "AE9")

    def test_two_cards_first_by_number(self):
        support.sound_tree(testing.AE7_CARD, testing.AE9_CARD)
        self.assertEqual(core.card().short, "AE-7")
        self.assertEqual([c.id for c in core.cards()], ["AE7", "AE9"])
        self.assertEqual(core.cards_label(), "AE-7 + AE-9")

    def test_hw_params_follow_the_card(self):
        support.sound_tree(testing.AE7_CARD)
        saved = driverstate.HW_PARAMS
        driverstate.HW_PARAMS = None
        try:
            self.assertEqual(driverstate.hw_params_path(), "/proc/asound/AE7/pcm0p/sub0/hw_params")
        finally:
            driverstate.HW_PARAMS = saved


class Tooltips(unittest.TestCase):
    def tearDown(self):
        support.sound_tree(testing.AE9_CARD)

    def test_ae9_unchanged(self):
        support.sound_tree(testing.AE9_CARD)
        for key in monitor.DETAILS:
            self.assertEqual(monitor.details(key, core.card()), monitor.DETAILS[key])
            self.assertNotIn("AE-9", monitor.details(key))     # no card: names no model (0.5.4)

    def test_ae7(self):
        support.sound_tree(testing.AE7_CARD)
        card = core.card()
        for key in monitor.DETAILS:
            text = monitor.details(key, card)
            self.assertNotIn("AE-9", text, key)
            self.assertNotIn("hw:AE9", text, key)
        self.assertIn("hw:AE7,4", monitor.details("optical_out", card))
        self.assertIn("44.1 or 88.2 kHz", monitor.details("optical_out", card))
        self.assertIn("0.15.2 keeps it playing", monitor.details("optical_out", card))
        self.assertIn("44.1-96 kHz", monitor.details("optical_out", card))     # no 192 on the AE-7
        self.assertIn("Multipurpose Input Select", monitor.details("mic", card))
        self.assertIn("hw:AE7,2", monitor.details("wuh", card))


class OnAnAE9(MonitorTest):
    def test_window_unchanged(self):
        self.assertEqual(self.win.windowTitle(), "SbAe9-AudioMon — AE-9")
        self.assertEqual(list(self.view.fixed), ALL)
        self.assertIsNone(self.view.match_card)
        self.assertIn("AE-9 Rear RCA In: found", self.log_text())


class OnAnAE7(MonitorTest):
    cards = (testing.AE7_CARD,)

    def tearDown(self):
        super().tearDown()
        support.sound_tree(testing.AE9_CARD)

    def test_named_and_metered_as_an_ae7(self):
        process(300)
        self.assertEqual(self.win.windowTitle(), "SbAe9-AudioMon — AE-7")
        self.assertEqual(list(self.view.fixed), ["monitor", "optical_out", "wuh", "mic"])
        self.assertIn("AE-7 Output (monitor): found", self.log_text())
        self.assertIn("AE-7 Optical Out (monitor): found", self.log_text())
        tips = [w.toolTip() for w in self.view.fixed["optical_out"].findChildren(QLabel)]
        self.assertTrue(any("hw:AE7,4" in t for t in tips))
        self.assertNotIn("Rear RCA", self.log_text())

    def test_text_names_the_ae7(self):
        self.assertEqual(self.view.no_streams.text(), "No apps are playing to the AE-7.")
        self.assertEqual(self.win.state_lbl.toolTip(), "AE-7 sink state")
        sid = self.pw.add_stream("mpv", "song.flac", -12)
        self.assertTrue(wait_until(lambda: "AE-7 sink state:" in self.log_text()))
        self.pw.stop_stream(sid)
        self.assertTrue(wait_until(lambda: self.view.fixed["wuh"].note == "unwired (AE-7 idle)", 5))
        self.assertNotIn("AE-9 sink", self.log_text())

    def test_optical_out_idle_without_a_mirror_switch(self):
        panel = self.view.fixed["optical_out"]
        support.CONTROLS.set("Optical Out Mirror Switch", "on")           # 0.14.1: the switch, on
        self.assertTrue(wait_until(lambda: panel.note == "idle: jack carries Output"))
        support.CONTROLS.values.pop("Optical Out Mirror Switch")          # 0.14.0: no switch on the AE-7
        del self.view.driver_state["Optical Out Mirror Switch"]
        self.assertTrue(wait_until(lambda: panel.note == "idle: silent"))


class TwoCards(MonitorTest):
    cards = (testing.AE9_CARD, testing.AE7_CARD)

    def tearDown(self):
        super().tearDown()
        support.sound_tree(testing.AE9_CARD)

    def prepare_pipewire(self):
        """The AE-7's nodes first (lower ids), so only the card filter keeps them out."""
        self.pw.card_present(False)
        for name, kind, cls, dev in (("alsa_output.pci-0000_07_00.0.analog-stereo", "sink", "Audio/Sink", 0),
                                     ("alsa_input.pci-0000_07_00.0.what_u_hear", "source", "Audio/Source", 2)):
            self.pw._add_card_node({"node.name": name, "media.class": cls, "alsa.id": "AE7",
                                    "alsa.card": 1, "api.alsa.path": f"hw:AE7,{dev}",
                                    "alsa.driver_name": "snd_hda_codec_creative_ae9",
                                    "device.api": "alsa"}, kind)
        self.pw.card_present(True)

    def test_header_names_both_cards(self):
        """The top-left names every card found; the status bar the one metered."""
        self.assertEqual(self.win.title_bar.device_lbl.text(), "AE-9 + AE-7")
        self.assertEqual(self.win.logo_lbl.text(), "AE-9")
        titles = [w.text() for w in self.win.title_bar.findChildren(QLabel)]
        self.assertIn("Audio Mon", titles)

    def test_meters_the_first(self):
        self.assertEqual(self.view.card.id, "AE9")
        self.assertEqual(self.view.match_card.id, "AE9")
        self.assertEqual(list(self.view.fixed), ALL)
        process(300)
        self.assertIn("AE-9 Output (monitor): found", self.log_text())
        self.assertNotIn("0000_07_00", self.log_text())          # never the AE-7's nodes


class CardNamesOnAnAE7(MonitorTest):
    """Every card name in the window follows the card found (0.5.4)."""
    cards = (testing.AE7_CARD,)

    def tearDown(self):
        super().tearDown()
        support.sound_tree(testing.AE9_CARD)

    def test_no_ae9_anywhere(self):
        s = self.win.settings
        texts = [s.auto_cb.text(), s.auto_cb.hint_lbl.text(), s.idle_cb.text(), s.idle_cb.hint_lbl.text(),
                 s.capture_cb.hint_lbl.text(), self.win.monitor.off_lbl.text(),
                 self.win.manual.hint_lbl.text(), self.win.q_auto.toolTip(), self.win.q_idle.toolTip(),
                 self.win.side_caption.text(), self.win.title_bar.device_lbl.text(), self.win.logo_lbl.text()]
        for t in texts:
            self.assertNotIn("AE-9", t)
            self.assertNotIn("AE9", t)
        self.assertEqual(s.auto_cb.text(), "Auto-wire AE-7")
        self.assertEqual(s.idle_cb.text(), "Let the AE-7 idle")
        self.assertIn("hw:AE7,0", s.idle_cb.hint_lbl.text())
        self.assertIn("What U Hear / Mic / Aux are only wired", s.idle_cb.hint_lbl.text())
        self.assertNotIn("Rear RCA", s.idle_cb.hint_lbl.text())     # the AE-7 has none
        self.assertIn("native DSD with ae7_dsd=1", s.idle_cb.hint_lbl.text())   # opt-in, driver 0.14.2
        self.assertIn("native DSD with ae7_dsd=1", self.win.q_idle.toolTip())
        self.assertIn("AE-7 mode started", self.log_text())

    def test_texts_follow_a_card_change(self):
        old = self.view
        support.sound_tree(testing.AE9_CARD)
        self.assertTrue(wait_until(lambda: self.view is not old and self.view.card is not None))
        self.assertEqual(self.win.settings.auto_cb.text(), "Auto-wire AE-9")
        self.assertIn("Rear RCA In", self.win.settings.idle_cb.hint_lbl.text())
        self.assertIn("hw:AE9,0", self.win.q_idle.toolTip())


class CardsChangeWhileRunning(MonitorTest):
    """The control watcher looks for the cards again (core.redetect, after a
    driver reload or when none was found): the view follows what it finds."""

    def tearDown(self):
        super().tearDown()
        support.sound_tree(testing.AE9_CARD)

    def test_another_card_rebuilds_the_view(self):
        old = self.view
        self.assertEqual(old.card.id, "AE9")
        support.sound_tree(testing.AE7_CARD)            # the AE-9 swapped for an AE-7
        self.assertTrue(wait_until(lambda: self.view is not old and self.view.card is not None
                                   and self.view.card.id == "AE7"))
        self.assertTrue(old.stopped)
        self.assertEqual(list(self.view.fixed), ["monitor", "optical_out", "wuh", "mic"])
        self.assertEqual(self.win.windowTitle(), "SbAe9-AudioMon — AE-7")
        self.assertEqual(self.win.title_bar.device_lbl.text(), "AE-7")
        self.assertEqual(self.win.logo_lbl.text(), "AE-7")
        self.assertEqual(self.win.side_caption.text(), "AE-7 Monitoring")
        self.assertIn("Cards changed (now: AE-7 (card 0)); rebuilding meters", self.log_text())
        self.assertIn("SbAe9-AudioMon AE-9 mode stopped", self.log_text())    # the view that stopped
        self.assertNotIn("AE-7 mode stopped", self.log_text())

    def test_renumbered_cards_refresh_the_card_filter(self):
        """Two cards, renumbered: the view must not keep the old card's number."""
        support.sound_tree(testing.AE9_CARD, testing.AE7_CARD)
        self.assertTrue(wait_until(lambda: self.view.match_card is not None))
        old = self.view
        self.assertEqual(old.match_card.index, 0)
        support.sound_tree(None, testing.AE9_CARD, testing.AE7_CARD)    # same order, new numbers
        self.assertTrue(wait_until(lambda: self.view is not old))
        self.assertEqual(self.view.card.id, "AE9")
        self.assertEqual(self.view.match_card.index, 1)
        self.assertEqual(self.view.match_card, core.card())

    def test_queued_rebuild_skipped_once_stale(self):
        """The rebuild is queued; if the window stopped or rebuilt first, skip it."""
        old = self.view
        self.win.monitor.rebuild()                    # something else rebuilt first
        new = self.view
        old._rebuild_if_current()
        self.assertIs(self.view, new)
        self.win.stop()                               # the window stopped (a new palette)
        new._rebuild_if_current()
        self.assertIs(self.view, new)

    def test_same_cards_keep_the_view(self):
        """A look that finds the same cards (the usual reload) changes nothing."""
        old = self.view
        core.redetect()
        process(600)
        self.assertIs(self.view, old)
        self.assertNotIn("Cards changed", self.log_text())


if __name__ == "__main__":
    unittest.main()
