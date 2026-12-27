# SPDX-License-Identifier: GPL-2.0-only
"""0.5.8: newer PipeWire's pw-dump and pw-link, the AE-5 / AE-7 router-slot
reading, and the card's own names with nothing found."""

import os
import shutil
import subprocess
import unittest
from unittest import mock

import support
support.setup()
from audiomon import driverstate, monitor, pipewire  # noqa: E402
from sbae9kit import ae9, boards, testing  # noqa: E402
from sbae9kit.testing import ae5  # noqa: E402
from test_ae9_monitor import MonitorTest, process, wait_until  # noqa: E402

Linker = support.REAL.get("Linker", pipewire.Linker)


def run_graph(*reads):
    """Graph._run over pw-dump output `reads`; the graph after one run."""
    reads = list(reads) + [b""]
    Graph = support.REAL["Graph"]
    with mock.patch.object(pipewire.threading, "Thread"):
        g = Graph()
    proc = mock.Mock()
    proc.stdout.fileno.return_value = -1

    def popen(*a, **k):
        if not reads:
            raise FileNotFoundError     # ends the loop after one run
        return proc
    with mock.patch.object(pipewire.subprocess, "Popen", side_effect=popen), \
            mock.patch.object(pipewire.os, "read", side_effect=lambda fd, n: reads.pop(0)), \
            mock.patch.object(pipewire.time, "sleep"):
        g._run()
    return g


def node(nid, props):
    return ('{ "id": %d, "type": "PipeWire:Interface:Node", "info": { "props": %s } }'
            % (nid, props))


class NewerPwDump(unittest.TestCase):
    def test_comma_between_updates(self):
        """PipeWire master's pw-dump: "]\\n,\\n[" between updates. Each one is
        read, none counted as unreadable."""
        out = ("[\n  " + node(1, "{}") + "\n]\n,\n[\n  " + node(2, "{}") + "\n]\n"
               ",\n[\n  " + node(3, "{}") + "\n]\n").encode()
        g = run_graph(out[:40], out[40:])       # split mid-update, too
        self.assertEqual(sorted(g.objects), [1, 2, 3])
        self.assertEqual(g.skipped, 0)

    def test_null_prop_is_unset(self):
        """An empty string written as null: the node's name reads as "", and
        nothing chokes on None."""
        g = run_graph(("[\n  " + node(1, '{ "node.name": null, "media.class": null }')
                       + "\n]\n").encode())
        snap = pipewire.Snapshot(g.snapshot()[1])
        self.assertEqual(snap.nodes[1].name, "")
        self.assertEqual(snap.nodes[1].media_class, "")
        self.assertNotIn("node.name", snap.nodes[1].props)


GRAPH = [{"id": 1, "type": "PipeWire:Interface:Node",
          "info": {"props": {"node.name": "alsa_output.ae9"}}},
         {"id": 5, "type": "PipeWire:Interface:Port",
          "info": {"direction": "output", "props": {"node.id": 1, "port.name": "monitor_FL"}}},
         {"id": 2, "type": "PipeWire:Interface:Node",
          "info": {"props": {"node.name": "sbae9-audiomon.ae9.wuh",
                             "application.name": "SbAe9-AudioMon"}}},
         {"id": 10, "type": "PipeWire:Interface:Port",
          "info": {"direction": "input", "props": {"node.id": 2, "port.name": "input_FL"}}}]


class FakeGraph:
    def snapshot(self):
        return 1, list(GRAPH)


class WaitTimeout(unittest.TestCase):
    def linker_run(self, wait, exc):
        timeouts = []

        def run(cmd, timeout=None, **_):
            timeouts.append(timeout)
            raise exc(cmd, timeout)
        with mock.patch.object(pipewire, "has_option", return_value=wait), \
                mock.patch.object(pipewire.subprocess, "run", side_effect=run):
            linker = Linker(FakeGraph())
            linker.link(5, 10)
            linker.stop()
            linker.thread.join(3)
        failures = []
        while not linker.failures.empty():
            failures.append(linker.failures.get())
        return timeouts, failures

    def test_wait_for_a_port_that_went_away_is_quiet_and_short(self):
        timeouts, failures = self.linker_run(True, subprocess.TimeoutExpired)
        self.assertEqual(failures, [])
        self.assertLessEqual(timeouts[0], 2.0)

    def test_without_wait_a_timeout_is_still_a_failure(self):
        timeouts, failures = self.linker_run(False, subprocess.TimeoutExpired)
        self.assertEqual(len(failures), 1)
        self.assertEqual(timeouts[0], 5)


# -- the free router slots on the AE-7 / AE-5 (driver 0.15.1) ---------------

class SlotsText(unittest.TestCase):
    def test_ae9_live(self):
        self.assertIn("free router slots not measured yet",
                      driverstate.health_text([0, 0, 0, 0, 0, 9, 5, -1])[0])
        text, problem = driverstate.health_text([0, 0, 0, 0, 0, 9, 5, 7])
        self.assertTrue(problem)
        self.assertIn("7 free router slots (low)", text)

    def test_ae5_only_a_debug_dump_measures(self):
        text, problem = driverstate.health_text([0, 0, 0, 0, 0, 9, 5, -1], False)
        self.assertIn("free router slots measured only by a debug dump", text)
        self.assertFalse(problem)
        text, problem = driverstate.health_text([0, 0, 0, 0, 0, 9, 5, 7], False)
        self.assertFalse(problem)           # a kept count, maybe old: not flagged
        self.assertIn("free router slots 7 (from the last debug dump, may be old)", text)
        self.assertNotIn("(low)", text)


class SlotsOnAnAE5Plus(MonitorTest):
    card = dict(card=False)
    cards = (testing.AE5_PLUS_CARD,)

    def prepare_pipewire(self):
        self.pw.add_card_objects(ae5.pw_objects())

    def tearDown(self):
        super().tearDown()
        support.sound_tree(testing.AE9_CARD)

    def test_kept_count_not_live(self):
        lbl = self.view.health_lbl
        support.CONTROLS.set("Driver Health", "0, 0, 0, 0, 0, 0, 0, -1, 0")
        self.assertTrue(wait_until(lambda: "measured only by a debug dump" in lbl.text()))
        support.CONTROLS.set("Driver Health", "0, 0, 0, 0, 0, 0, 0, 7, 0")
        self.assertTrue(wait_until(lambda: "may be old" in lbl.text()))
        self.assertEqual(lbl.objectName(), "hint")          # not a problem
        self.assertNotIn("free router slots down to", self.log_text())
        self.assertIn("may be old", lbl.toolTip())


# -- an AE-5 on the kernel's own driver --------------------------------------

AE5_PLUS_CA0132 = ("Creative", "HDA Creative", "HDA Creative at 0xfc504000 irq 44",
                   (0x1102, 0x0191), "snd_hda_intel", ("0p", "0c", "1p", "2c"),
                   ({"name": "Sound BlasterX AE-5", "subsystem": 0x11020191},))


def fake_ae5_pci(driver="snd_hda_intel", subsys=0x0191):
    """The AE-5 (Plus) on the fake PCI bus, for boards.waiting("ae5")."""
    root = support.SOUND_ROOT
    dev = os.path.join(root, "sys", "bus", "pci", "devices", "0000:05:00.0")
    os.makedirs(dev, exist_ok=True)
    for name, val in zip(("vendor", "device", "subsystem_vendor", "subsystem_device"),
                         (0x1102, 0x0012, 0x1102, subsys)):
        with open(os.path.join(dev, name), "w") as f:
            f.write(f"0x{val:04x}\n")
    link = os.path.join(dev, "driver")
    if os.path.lexists(link):
        os.remove(link)
    if driver:
        target = os.path.join(root, "sys", "bus", "pci", "drivers", driver)
        os.makedirs(target, exist_ok=True)
        os.symlink(target, link)
    boards.ROOT = root


def ae5_option(present=True):
    path = os.path.join(support.MODULE_PARAMS, "ae5")
    if present:
        with open(path, "w") as f:
            f.write("0\n")
    elif os.path.exists(path):
        os.remove(path)


def no_tools(name):
    return None


class AE5Waiting(unittest.TestCase):
    def setUp(self):
        support.sound_tree(AE5_PLUS_CA0132)
        fake_ae5_pci()
        ae5_option()

    def tearDown(self):
        ae5_option(False)
        support.reset()

    def test_found_with_a_driver_that_has_the_ae5(self):
        self.assertEqual(monitor.card_waiting(), ("ae5", "kernel"))
        ae5_option(False)                   # a driver before 0.15.0 can't run it
        self.assertIsNone(monitor.card_waiting())

    def test_notice_names_the_card_and_where_the_command_comes_from(self):
        with mock.patch.object(boards.shutil, "which", no_tools):
            text = monitor.waiting_notice("ae5", "kernel")
        self.assertTrue(text.startswith("Sound BlasterX AE-5 Plus found. "
                                        "The AE-5 is on the kernel's own driver"), text)
        self.assertIn("AudioMon meters the AE-5 Plus only on SbAe9-Drv.", text)
        self.assertIn("Run in a terminal: sudo ae9-ae5-enable, then reboot.", text)
        self.assertIn("comes with SbAe9-Drv 0.15.0 or later", text)

    def test_installed_command_by_its_name(self):
        with mock.patch.object(boards.shutil, "which", lambda n: f"/usr/bin/{n}"):
            text = monitor.waiting_notice("ae5", "kernel")
        self.assertTrue(text.endswith("Run in a terminal: sudo ae-ae5-enable, then reboot."), text)

    def test_meters_named_for_the_card(self):
        taps = {k: t for k, t, _, _ in monitor.card_taps(None)}
        self.assertEqual(list(taps), ["monitor", "optical_out", "wuh", "mic"])
        self.assertEqual(taps["monitor"], "AE-5 Plus Output (monitor)")
        self.assertEqual(taps["mic"], "AE-5 Plus Mic / Aux")

    def test_no_waiting_card_keeps_all_six(self):
        shutil.rmtree(os.path.join(support.SOUND_ROOT, "sys", "bus", "pci", "devices"))
        self.assertEqual(len(monitor.card_taps(None)), 6)


class AE5NoticeShown(MonitorTest):
    card = dict(card=False)             # the stock driver's nodes aren't ours: none found
    cards = (AE5_PLUS_CA0132,)

    def setUp(self):
        with mock.patch.object(boards.shutil, "which", no_tools), \
                mock.patch.dict(support.DRIVER_STATE, clear=True):
            super().setUp()

    def prepare_pipewire(self):
        fake_ae5_pci()                  # after reset(), which clears the PCI bus
        ae5_option()

    def tearDown(self):
        super().tearDown()
        ae5_option(False)
        support.reset()

    def test_notice_and_meters(self):
        process(100)
        notice = self.view.card_notice
        self.assertTrue(notice.isVisible())
        self.assertIn("Sound BlasterX AE-5 Plus found.", notice.text())
        self.assertIn("sudo ae9-ae5-enable", notice.text())
        self.assertIn("sudo ae9-ae5-enable", self.log_text())
        self.assertEqual(list(self.view.fixed), ["monitor", "optical_out", "wuh", "mic"])
        self.assertNotIn("Head Unit", self.log_text())
        self.assertNotIn("Rear RCA", self.log_text())


if __name__ == "__main__":
    unittest.main()
