# SPDX-License-Identifier: GPL-2.0-only
"""0.5.9: a real PipeWire restart on the kit's fake (new ids, captures and
links gone, app streams back), the driver-tool notices with which=, the
"firmware" waiting state (kit 0.9.2, driver 0.15.2) and the live AE-7 fake."""

import unittest

import support
support.setup()
from audiomon import core, monitor  # noqa: E402
from sbae9kit import testing  # noqa: E402
from sbae9kit.testing import ae7  # noqa: E402
from test_058 import ae5_option, fake_ae5_pci  # noqa: E402
from test_ae9_monitor import MonitorTest, process, wait_until  # noqa: E402


def ours(pw):
    """{node id: node name} of AudioMon's own meter nodes."""
    return {o["id"]: o["info"]["props"]["node.name"] for o in pw.objects.values()
            if o["type"].endswith("Node")
            and o["info"]["props"].get("application.name") == monitor.core.APP_NAME}


def links_into_ours(pw):
    """The links into AudioMon's meter nodes."""
    mine = set(ours(pw))
    ports = {pid for pid, o in pw.objects.items()
             if o["type"].endswith("Port") and o["info"]["props"]["node.id"] in mine}
    return [l for l in pw.links() if l["info"]["input-port-id"] in ports]


class RealRestart(MonitorTest):
    """FakePipeWire.restart(): every id changes, our meters' nodes and links
    go, the app stream reconnects by itself. AudioMon names it, rewires the
    same meters to the new ids, and links nothing else."""

    def links_into_ours(self):
        return links_into_ours(self.pw)

    def test_rewires_after_a_restart(self):
        self.pw.add_stream("Music Player", "song.flac", -12)
        self.assertTrue(wait_until(lambda: self.wired("wuh") and self.view.streams))
        process(500)
        wired = {k for k, v in self.view.wired.items() if v}
        before_ids = set(self.pw.objects)
        before_links = len(self.links_into_ours())
        self.assertGreater(before_links, 0)

        self.pw.restart()
        self.assertEqual(self.pw.restarts, 1)
        self.assertTrue(wait_until(lambda: "PipeWire restarted: rewiring the meters" in self.log_text()))
        # the same meters wired again, on the new ids only
        self.assertTrue(wait_until(
            lambda: {k for k, v in self.view.wired.items() if v} >= wired
            and len(self.links_into_ours()) >= before_links, 8))
        process(500)
        links = self.links_into_ours()
        self.assertEqual(len(links), before_links, "a link made twice, or one missing")
        for l in links:
            self.assertNotIn(l["info"]["output-port-id"], before_ids, "a link from an old id")
        self.assertEqual(len(ours(self.pw)), len(set(ours(self.pw).values())), "a meter node twice")
        self.assert_listen_only()
        # the reconnected app stream has its meter again, at its new id
        self.assertTrue(wait_until(lambda: any(sid not in before_ids for sid in self.view.streams)))


class NoticesTakeWhich(unittest.TestCase):
    """The notices name the driver's commands through which=, so their tests
    don't patch shutil.which for the whole process."""

    def test_stopped_notice(self):
        for installed, name in (({"ae-reload", "ae9-reload"}, "ae-reload"), ({"ae9-reload"}, "ae9-reload")):
            text = monitor.stopped_notice(which=lambda n, i=installed: f"/usr/bin/{n}" if n in i else None)
            self.assertIn(f"Reload the driver with: {name} (in a terminal)", text)
        self.assertIn("SbAe9-SBC shows the steps", monitor.stopped_notice(which=lambda n: None))

    def test_waiting_notice(self):
        text = monitor.waiting_notice("ae7", "kernel", which=lambda n: f"/usr/bin/{n}")
        self.assertTrue(text.endswith("Run in a terminal: sudo ae-ae7-enable, then reboot."), text)
        text = monitor.ae7_notice("kernel", which=lambda n: None)
        self.assertTrue(text.endswith("Run in a terminal: sudo ae9-ae7-enable, then reboot."), text)


class FirmwareWaiting(unittest.TestCase):
    """Kit 0.9.2's "firmware" state (driver 0.15.2: the opt-in is on, the DSP
    firmware isn't installed, so the kernel's driver keeps the card): the
    kit's sentence and the firmware command, without the AE-5's notes about
    the kernel's driver and where ae-ae5-enable comes from."""

    def setUp(self):
        support.reset()

    def tearDown(self):
        for key in ("ae7", "ae5"):
            testing.fake_opt_in(support.SOUND_ROOT, key, on=False, firmware=False)
        ae5_option(False)
        support.reset()

    def test_ae7(self):
        testing.fake_ae7_pci(support.SOUND_ROOT, driver="snd_hda_intel")
        self.assertEqual(monitor.card_waiting(), ("ae7", "kernel"))      # opt-in off
        testing.fake_opt_in(support.SOUND_ROOT, "ae7", on=True, firmware=False)
        self.assertEqual(monitor.card_waiting(), ("ae7", "firmware"))
        text = monitor.waiting_notice("ae7", "firmware", which=lambda n: f"/usr/bin/{n}")
        self.assertTrue(text.startswith("Sound Blaster AE-7 found. The driver's AE-7 support is on, "
                                        "but its DSP firmware isn't installed"), text)
        self.assertTrue(text.endswith("Run in a terminal: sudo ae-get-firmware "
                                      "<Creative's AE-9 installer .exe>, then reboot."), text)
        testing.fake_opt_in(support.SOUND_ROOT, "ae7", on=True, firmware=True)
        self.assertEqual(monitor.card_waiting(), ("ae7", "kernel"))

    def test_ae5_has_no_kernel_notes(self):
        fake_ae5_pci()
        ae5_option()
        testing.fake_opt_in(support.SOUND_ROOT, "ae5", on=True, firmware=False)
        self.assertEqual(monitor.card_waiting(), ("ae5", "firmware"))
        text = monitor.waiting_notice("ae5", "firmware", which=lambda n: None)     # no tools installed
        self.assertIn("The driver's AE-5 support is on, but its DSP firmware isn't installed", text)
        self.assertTrue(text.endswith("Run in a terminal: sudo ae9-get-firmware "
                                      "<Creative's AE-9 installer .exe>, then reboot."), text)
        self.assertNotIn("only on SbAe9-Drv", text)
        self.assertNotIn("comes with SbAe9-Drv", text)


class OnALiveAE7(MonitorTest):
    """The kit's live AE-7 (driver 0.15.1 snapshot, kit 0.9.2): its own four
    nodes, found and metered by the AE-7's names, listen-only."""
    card = dict(card=False)             # no AE-9 nodes: the AE-7's real ones instead
    cards = (testing.AE7_CARD,)

    def prepare_pipewire(self):
        self.pw.add_card_objects(ae7.pw_objects())

    def tearDown(self):
        super().tearDown()
        support.sound_tree(testing.AE9_CARD)

    def test_meters_wired_to_its_nodes(self):
        self.assertEqual(core.card_short(), "AE-7")
        self.assertEqual(list(self.view.fixed), ["monitor", "optical_out", "wuh", "mic"])
        # the sink idles and Let idle is on: the passive outputs wire, the inputs wait
        self.assertTrue(wait_until(lambda: self.view.wired.get("monitor") and self.view.wired.get("optical_out")))
        log = self.log_text()
        for node in (ae7.SINK, ae7.OPTICAL_OUT, ae7.WHAT_U_HEAR, ae7.MIC):
            self.assertIn(f"found {node}", log)
        self.assertEqual(self.view.fixed["wuh"].note, "unwired (AE-7 idle)")
        self.assertNotIn("AE-9", self.win.windowTitle())
        self.assert_listen_only()

    def test_restart_rewires_it(self):
        self.assertTrue(wait_until(lambda: self.view.wired.get("monitor") and self.view.wired.get("optical_out")))
        process(300)
        before_ids, before = set(self.pw.objects), len(links_into_ours(self.pw))
        self.assertGreater(before, 0)
        self.pw.restart()
        self.assertTrue(wait_until(lambda: "PipeWire restarted: rewiring the meters" in self.log_text()))
        self.assertTrue(wait_until(lambda: len(links_into_ours(self.pw)) == before, 8))
        for l in links_into_ours(self.pw):
            self.assertNotIn(l["info"]["output-port-id"], before_ids, "a link from an old id")
        self.assert_listen_only()


if __name__ == "__main__":
    unittest.main()
