# SPDX-License-Identifier: GPL-2.0-only
"""0.5.9: a real PipeWire restart on the kit's fake (new ids, captures and
links gone, app streams back), the driver-tool notices with which=, and
the AE-5 notice for missing firmware."""

import unittest
from unittest import mock

import support
support.setup()
from audiomon import monitor  # noqa: E402
from test_ae9_monitor import MonitorTest, process, wait_until  # noqa: E402


def ours(pw):
    """{node id: node name} of AudioMon's own meter nodes."""
    return {o["id"]: o["info"]["props"]["node.name"] for o in pw.objects.values()
            if o["type"].endswith("Node")
            and o["info"]["props"].get("application.name") == monitor.core.APP_NAME}


class RealRestart(MonitorTest):
    """FakePipeWire.restart(): every id changes, our meters' nodes and links
    go, the app stream reconnects by itself. AudioMon names it, rewires the
    same meters to the new ids, and links nothing else."""

    def links_into_ours(self):
        mine = set(ours(self.pw))
        ports = {pid for pid, o in self.pw.objects.items()
                 if o["type"].endswith("Port") and o["info"]["props"]["node.id"] in mine}
        return [l for l in self.pw.links() if l["info"]["input-port-id"] in ports]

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


class FirmwareNotice(unittest.TestCase):
    """Kit 0.9.2's "firmware" state (driver 0.15.2: opt-in on, DSP firmware
    missing): the kit's sentence and command, without the AE-5's notes about
    the kernel's driver and where ae-ae5-enable comes from."""

    def test_ae5_firmware_has_no_kernel_notes(self):
        info = ("The AE-5's DSP firmware is missing.", "sudo ae-get-firmware <installer>", True)
        with mock.patch.object(monitor.ae9, "waiting_info", return_value=info):
            text = monitor.waiting_notice("ae5", "firmware", which=lambda n: None)
        self.assertTrue(text.endswith("The AE-5's DSP firmware is missing. "
                                      "Run in a terminal: sudo ae-get-firmware <installer>, then reboot."), text)
        self.assertNotIn("only on SbAe9-Drv", text)
        self.assertNotIn("comes with SbAe9-Drv", text)


if __name__ == "__main__":
    unittest.main()
