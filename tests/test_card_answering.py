# SPDX-License-Identifier: GPL-2.0-only
"""ControlWatcher lets go of the card when "Card Answering" goes off (driver
0.12.9+) and opens it again only after the driver has been reloaded."""

import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

import support
from audiomon import driverstate
from sbae9kit import ae9, testing

support.setup()     # the fake card: detection never reads the host's /sys, even run alone
ControlWatcher = support.REAL.get("ControlWatcher", driverstate.ControlWatcher)

EVENTS = ["event add: numid=70,iface=MIXER,name='Card Answering'\n",
          "event value: numid=70,iface=MIXER,name='Card Answering'\n",
          "event value: numid=12,iface=MIXER,name='SBX Switch'\n"]    # never read: already let go


class FakeProc:
    def __init__(self, lines, block=None):
        self.lines, self.block = lines, block
        self.terminated = False

    @property
    def stdout(self):
        yield from self.lines
        if self.block:
            self.block.wait(5)

    def terminate(self):
        self.terminated = True
        if self.block:
            self.block.set()

    def wait(self):
        return 0

    def poll(self):
        return 0 if self.terminated else None


def wait_for(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


class CardAnswering(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.paths = tuple(os.path.join(self.tmp, n) for n in ("module", "card"))
        for p in self.paths:
            os.mkdir(p)
        self.procs = [FakeProc(EVENTS), FakeProc([], block=threading.Event())]
        self.cgets = []
        values = iter(["on", "off"])

        def cget(_self, numid):
            self.cgets.append(numid)
            return next(values)

        self.notice = os.path.join(self.tmp, "ae9-reload")
        for target, attr, new in ((driverstate, "RELOAD_PATHS", self.paths),
                                  (driverstate, "RELOAD_NOTICE", self.notice),
                                  (driverstate.subprocess, "Popen",
                                   mock.Mock(side_effect=lambda *a, **k: self.procs.pop(0))),
                                  (ControlWatcher, "_cget", cget),
                                  (driverstate, "child_cmd", lambda cmd: cmd)):
            p = mock.patch.object(target, attr, new)
            p.start()
            self.addCleanup(p.stop)
        self.popen = driverstate.subprocess.Popen
        driverstate.LET_GO.clear()
        self.addCleanup(driverstate.LET_GO.clear)

    def test_lets_go_until_the_driver_reloads(self):
        first = self.procs[0]
        w = ControlWatcher()
        self.addCleanup(w.stop)
        self.assertTrue(wait_for(lambda: w.released))
        self.assertTrue(first.terminated)
        self.assertEqual(self.cgets, [70, 70])          # the SBX event after it isn't read
        seen = w.poll()
        self.assertEqual(seen, [("Card Answering", "on"), ("Card Answering", "off")])
        time.sleep(1.0)
        self.assertEqual(self.popen.call_count, 1)      # not opened again while it's the same card
        os.rmdir(self.paths[1])                         # modprobe -r: the card goes away...
        time.sleep(0.8)
        self.assertEqual(self.popen.call_count, 1)
        os.mkdir(self.paths[1])                         # ...and modprobe brings a new one
        self.assertTrue(wait_for(lambda: self.popen.call_count == 2))
        self.assertFalse(w.released)

    def test_a_new_watcher_stays_off_a_card_let_go(self):
        """A view rebuild (a setting, a palette) makes a new watcher: it must not
        open the card the old one let go of, until the driver reloads."""
        self.procs.append(FakeProc([], block=threading.Event()))
        w = ControlWatcher()
        self.assertTrue(wait_for(lambda: w.released))
        w.stop()
        w2 = ControlWatcher()
        self.addCleanup(w2.stop)
        self.assertEqual(w2.poll(), [("Card Answering", "off")])    # the new view shows the notice
        time.sleep(1.0)
        self.assertEqual(self.popen.call_count, 1)                   # not opened again
        self.assertEqual(self.cgets, [70, 70])
        os.rmdir(self.paths[1])                                      # the driver reloads
        time.sleep(0.8)
        os.mkdir(self.paths[1])
        self.assertTrue(wait_for(lambda: self.popen.call_count == 2))
        self.assertFalse(w2.released)
        self.assertEqual(driverstate.LET_GO, {})

    def test_lets_go_while_ae9_reload_runs(self):
        self.procs[0] = FakeProc([], block=threading.Event())     # a healthy card: no events
        first = self.procs[0]
        w = ControlWatcher()
        self.addCleanup(w.stop)
        self.assertTrue(wait_for(lambda: self.popen.call_count == 1))
        testing.write_reload_notice(self.notice)                   # ae9-reload starts
        self.assertTrue(wait_for(lambda: first.terminated, 2.0))   # within 0.5 s or so
        self.assertIn(("ae9-reload", "released"), w.poll())
        os.rmdir(self.paths[1])                                    # unload...
        os.mkdir(self.paths[1])                                    # ...and load
        time.sleep(1.0)
        self.assertEqual(self.popen.call_count, 1)                 # not while the notice is there
        os.remove(self.notice)                                     # ae9-reload is done
        self.assertTrue(wait_for(lambda: self.popen.call_count == 2))
        self.assertIn(("ae9-reload", "reopened"), w.poll())
        self.assertFalse(w.released)


    def test_a_fast_reload_after_the_card_stopped_answering(self):
        """Card Answering off, then ae-reload unloads and loads the driver
        between two looks: its notice says a reload ran (0.5.6 review)."""
        self.procs.append(FakeProc([], block=threading.Event()))
        w = ControlWatcher()
        self.addCleanup(w.stop)
        self.assertTrue(wait_for(lambda: w.released))
        testing.write_reload_notice(self.notice)       # ae-reload starts; the card never looks gone
        time.sleep(1.0)
        self.assertEqual(self.popen.call_count, 1)     # not while it runs
        os.remove(self.notice)                         # done
        self.assertTrue(wait_for(lambda: self.popen.call_count == 2))
        self.assertFalse(w.released)
        self.assertEqual(driverstate.LET_GO, {})

    def test_stop_while_amixer_starts(self):
        """stop() between Popen and the watcher keeping the process: the new
        amixer must still be ended, or it holds the card's control device
        open for good and blocks modprobe -r (0.5.6 review)."""
        block = threading.Event()
        started = FakeProc(EVENTS[:1], block=block)
        holder = []

        def popen(*a, **k):
            holder[0].stop()                # lands while amixer starts
            return started

        self.popen.side_effect = popen
        w = ControlWatcher.__new__(ControlWatcher)
        holder.append(w)
        with mock.patch.object(driverstate.threading, "Thread") as thread:
            ControlWatcher.__init__(w)      # no threads yet: run the loop here
        self.assertEqual(thread.call_count, 3)
        done = threading.Thread(target=w._run, daemon=True)
        done.start()
        done.join(3)
        self.assertFalse(done.is_alive())
        self.assertTrue(started.terminated)
        self.assertEqual(self.cgets, [])    # its events aren't read

    def test_let_go_is_cleared_before_the_cards_are_looked_up_again(self):
        """A card list that changed at the reload rebuilds the view right away:
        the new view's watcher must not start let go, or it waits for an unload
        that never comes (0.5.3 review)."""
        seen = []

        def redetect():
            seen.append((dict(driverstate.LET_GO), w.released))
            if len(seen) == 1:              # the card-change rebuild, at its worst moment
                w2 = ControlWatcher()
                self.addCleanup(w2.stop)
                seen.append(("new watcher released", w2.released))

        self.procs.append(FakeProc([], block=threading.Event()))
        self.procs.append(FakeProc([], block=threading.Event()))
        with mock.patch.object(driverstate.core, "redetect", redetect):
            w = ControlWatcher()
            self.addCleanup(w.stop)
            self.assertTrue(wait_for(lambda: w.released))
            os.rmdir(self.paths[1])                 # the driver reloads
            time.sleep(0.8)
            os.mkdir(self.paths[1])
            self.assertTrue(wait_for(lambda: len(seen) >= 2))
        self.assertEqual(seen[0], ({}, False))
        self.assertEqual(seen[1], ("new watcher released", False))

    def test_let_go_waits_out_a_health_read(self):
        """A Driver Health read that started just before the let-go is over
        when the let-go returns: nothing of ours has the card open after it
        (0.5.6 review)."""
        self.procs[0] = FakeProc([], block=threading.Event())     # a healthy card
        started, gate = threading.Event(), threading.Event()

        def cget(_self, numid):
            started.set()
            gate.wait(3)            # the read is slow...
            return "1,2,3"
        with mock.patch.object(driverstate, "HEALTH_POLL", 0.05), \
                mock.patch.object(ControlWatcher, "_cget", cget):
            w = ControlWatcher()
            self.addCleanup(w.stop)
            self.assertTrue(wait_for(lambda: self.popen.call_count == 1))
            w._health = (12, "0")
            self.assertTrue(started.wait(2))
            done = threading.Event()
            threading.Thread(target=lambda: (w._release_for_reload(), done.set()),
                             daemon=True).start()
            self.assertFalse(done.wait(0.3))    # ...and the let-go waits for it
            gate.set()
            self.assertTrue(done.wait(2))
            self.assertTrue(w.released)


class Notice(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.path = os.path.join(self.tmp, "ae9-reload")
        self.n = driverstate.ReloadNotice(self.path)

    def test_missing(self):
        self.assertFalse(self.n.active())

    def test_live_and_dead_pid(self):
        testing.write_reload_notice(self.path)
        self.assertTrue(self.n.active())
        testing.write_reload_notice(self.path, pid=testing.dead_pid())   # a killed reload left it behind
        self.assertFalse(self.n.active())

    def test_empty_counts_for_a_while(self):
        testing.write_reload_notice(self.path, pid="")
        self.assertTrue(self.n.active())
        testing.write_reload_notice(self.path, pid="", age_s=ae9.RELOAD_NOTICE_MAX_S - 5)
        self.assertTrue(self.n.active())
        testing.write_reload_notice(self.path, pid="", age_s=ae9.RELOAD_NOTICE_MAX_S + 5)
        self.assertFalse(self.n.active())                        # stale: ignored
        os.remove(self.path)
        self.assertFalse(self.n.active())

    def test_default_path_is_the_kits(self):
        self.assertEqual(driverstate.RELOAD_NOTICE, ae9.reload_notice_path())


if __name__ == "__main__":
    unittest.main()
