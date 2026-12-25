# SPDX-License-Identifier: GPL-2.0-only
"""Fixes from the 0.5.1 code review: command-line options stay out of the
saved settings, a view rebuild starts with clear dropout badges, the SILENT
line logs the output's real level, and the link worker ends with its view."""

import json
import os
import unittest
from unittest import mock

import support
support.setup()
from audiomon import core, eventlog, monitor, pipewire
from audiomon.window import MainWindow
from sbae9kit import testing
from test_ae9_monitor import MonitorTest, app, process, wait_until  # noqa: F401

Linker = support.REAL.get("Linker", pipewire.Linker)


def saved():
    with open(core.CONFIG_PATH) as f:
        return json.load(f)


class RunOnly(unittest.TestCase):
    """--keep-awake, --always-capture, --manual, --frame and -c are for one run."""

    def setUp(self):
        core.save_config(core.load_config())        # the defaults, saved

    def test_option_not_saved(self):
        cfg = core.load_config()
        core.run_only(cfg, "let_idle", False)       # --keep-awake
        core.run_only(cfg, "meters", [dict(m, channels=8) for m in cfg["meters"]])   # -c 8
        cfg["palette"] = "wololo"                   # something else changed in the app
        core.save_config(cfg)
        self.assertTrue(saved()["let_idle"])
        self.assertEqual([m["channels"] for m in saved()["meters"]], [2, 2])
        self.assertEqual(saved()["palette"], "wololo")
        self.assertNotIn(core.RUN_ONLY, saved())
        self.assertFalse(cfg["let_idle"])           # this run still uses it

    def test_changed_in_the_app_is_saved(self):
        cfg = core.load_config()
        core.run_only(cfg, "always_capture", True)  # --always-capture
        cfg["always_capture"] = False               # turned off in Settings...
        core.save_config(cfg)
        cfg["always_capture"] = True                # ...then on again: now the user's choice
        core.save_config(cfg)
        self.assertTrue(saved()["always_capture"])

    def test_page_click_keeps_the_saved_let_idle(self):
        cfg = core.load_config()
        core.run_only(cfg, "let_idle", False)       # --keep-awake
        win = MainWindow(cfg, eventlog.EventLog(os.path.join(os.environ["XDG_STATE_HOME"], "runonly.log")))
        try:
            win.show()
            process(200)
            win.nav_buttons[1].click()              # any save_config
            process(100)
            self.assertTrue(saved()["let_idle"])
            self.assertTrue(core.load_config()["let_idle"])   # the next plain launch lets the card idle
        finally:
            win.stop()
            win.timer.stop()
            win.close()


class BadgesAfterRebuild(MonitorTest):
    def test_silent_badge_cleared(self):
        self.pw.silent_restart = True
        self.pw.add_stream("mpv", "tone.flac", -12)
        self.assertTrue(wait_until(lambda: self.view.silence.active, 5))
        self.assertTrue(self.win.silent_lbl.isVisibleTo(self.win))
        self.win.settings.capture_cb.click()        # Always capture inputs: the view is rebuilt
        self.pw.silent_restart = False
        process(300)
        self.assertFalse(self.win.silent_lbl.isVisibleTo(self.win))
        self.assertNotIn("Dropouts: 1", self.win.dropouts_lbl.text())


class SilentLogLevel(unittest.TestCase):
    def test_full_scale_output_is_logged_as_0_dbfs(self):
        lines = []
        det = monitor.SilenceDetector(lines.append, lambda: None)
        t = 0.0
        while not det.active and t < 5:
            det.update(t, 0.0, -100.0, -10.0, "running")    # a full-scale output, What U Hear quiet
            t += 0.02
        self.assertTrue(det.active)
        self.assertIn("output monitor 0.0 dBFS", lines[0])

    def test_tick_without_a_block_logs_the_last_level(self):
        lines = []
        det = monitor.SilenceDetector(lines.append, lambda: None)
        t = 0.0
        while t < monitor.SILENT_AFTER:
            det.update(t, -12.0, -100.0, -10.0, "running")
            t += 0.02
        while not det.active and t < 5:
            det.update(t, None, -100.0, -10.0, "running")   # no monitor block this tick
            t += 0.02
        self.assertTrue(det.active)
        self.assertIn("output monitor -12.0 dBFS", lines[0])


class LinkerStops(unittest.TestCase):
    def test_worker_ends_after_queued_commands(self):
        ran = []

        def run(cmd, **_):
            ran.append(cmd)
            return mock.Mock(returncode=0, stderr="")
        with mock.patch.object(pipewire, "has_option", return_value=False), \
                mock.patch.object(pipewire.subprocess, "run", side_effect=run):
            linker = Linker()
            linker.unlink(7)
            linker.stop()
            linker.thread.join(2)
        self.assertFalse(linker.thread.is_alive())
        self.assertEqual(ran, [["pw-link", "--disconnect", "7"]])     # what was asked still ran



def node(nid, name, **props):
    return {"id": nid, "type": "PipeWire:Interface:Node",
            "info": {"props": {"node.name": name, **props}, "state": "running"}}


def port(pid, nid, name, direction):
    return {"id": pid, "type": "PipeWire:Interface:Port",
            "info": {"direction": direction, "props": {"node.id": nid, "port.name": name}}}


def link(lid, out_port, in_port):
    return {"id": lid, "type": "PipeWire:Interface:Link",
            "info": {"output-port-id": out_port, "input-port-id": in_port}}


class FakeGraph:
    def __init__(self, objects):
        self.objects = objects

    def snapshot(self):
        return 1, list(self.objects)


GRAPH = [node(1, "alsa_output.ae9"), port(5, 1, "monitor_FL", "output"),
         node(2, "sbae9-audiomon.ae9.wuh", **{"application.name": core.APP_NAME}),
         port(10, 2, "input_FL", "input"),
         node(3, "Firefox"), port(20, 3, "input_FL", "input"),       # an app's own input
         link(30, 5, 10), link(31, 5, 20)]


class LinkerNamesOurPorts(unittest.TestCase):
    """pw-link names our meter's input port, never a bare id that PipeWire may
    have handed to another program by the time it runs (0.5.6 review)."""

    def run_linker(self, *calls, graph=GRAPH):
        ran = []

        def run(cmd, **_):
            ran.append(cmd)
            return mock.Mock(returncode=0, stderr="")
        with mock.patch.object(pipewire, "has_option", return_value=False), \
                mock.patch.object(pipewire.subprocess, "run", side_effect=run):
            linker = Linker(FakeGraph(graph))
            for name, arg in calls:
                getattr(linker, name)(*arg)
            linker.stop()
            linker.thread.join(2)
        failures = []
        while not linker.failures.empty():
            failures.append(linker.failures.get())
        return ran, failures

    def test_link_and_unlink_by_our_port_name(self):
        ran, failures = self.run_linker(("link", (5, 10)), ("unlink", (30,)))
        self.assertEqual(ran, [["pw-link", "5", "sbae9-audiomon.ae9.wuh:input_FL"],
                               ["pw-link", "--disconnect", "5", "sbae9-audiomon.ae9.wuh:input_FL"]])
        self.assertEqual(failures, [])

    def test_an_apps_port_is_never_touched(self):
        """The id now belongs to Firefox's input: refused, and said so."""
        ran, failures = self.run_linker(("link", (5, 20)), ("unlink", (31,)))
        self.assertEqual(ran, [])
        self.assertEqual(len(failures), 2)
        self.assertIn("not one of our meters' inputs", failures[0])
        self.assertIn("left alone", failures[1])

    def test_gone_already_is_skipped_quietly(self):
        ran, failures = self.run_linker(("link", (5, 99)), ("unlink", (98,)))
        self.assertEqual((ran, failures), ([], []))

    def test_drop_queued_after_a_pipewire_restart(self):
        import threading
        import time
        ran, gate = [], threading.Event()

        def run(cmd, **_):
            ran.append(cmd)
            gate.wait(2)            # the first command is still running...
            return mock.Mock(returncode=0, stderr="")
        with mock.patch.object(pipewire, "has_option", return_value=False), \
                mock.patch.object(pipewire.subprocess, "run", side_effect=run):
            linker = Linker(FakeGraph(GRAPH))
            linker.link(5, 10)
            end = time.monotonic() + 2
            while not ran and time.monotonic() < end:
                time.sleep(0.01)
            linker.unlink(30)       # ...while these wait in the queue
            linker.drop_queued()    # PipeWire restarted
            linker.link(5, 10)      # asked for after it: runs
            gate.set()
            linker.stop()
            linker.thread.join(3)
        self.assertEqual(len(ran), 2)
        self.assertNotIn("--disconnect", ran[1])

    def test_same_command_queued_once(self):
        """A backed-up queue: the wiring pass asks for the same link again
        after 3 s. It's queued once, not run twice into "File exists"."""
        import threading
        import time
        ran, gate = [], threading.Event()

        def run(cmd, **_):
            ran.append(cmd)
            gate.wait(2)
            return mock.Mock(returncode=0, stderr="")
        with mock.patch.object(pipewire, "has_option", return_value=False), \
                mock.patch.object(pipewire.subprocess, "run", side_effect=run):
            linker = Linker(FakeGraph(GRAPH))
            linker.unlink(30)           # running, slowly
            end = time.monotonic() + 2
            while not ran and time.monotonic() < end:
                time.sleep(0.01)
            linker.link(5, 10)
            linker.link(5, 10)          # asked again while the first waits
            linker.unlink(30)           # and again while it runs
            gate.set()
            linker.stop()
            linker.thread.join(3)
        self.assertEqual([c[1] for c in ran], ["--disconnect", "5"])

    def test_link_there_already_is_not_a_failure(self):
        def run(cmd, **_):
            return mock.Mock(returncode=1, stderr="failed to link ports: File exists")
        with mock.patch.object(pipewire, "has_option", return_value=False), \
                mock.patch.object(pipewire.subprocess, "run", side_effect=run):
            linker = Linker(FakeGraph(GRAPH))
            linker.link(5, 10)
            linker.stop()
            linker.thread.join(2)
        self.assertTrue(linker.failures.empty())


class GraphStopsWhileStarting(unittest.TestCase):
    def test_stop_while_pw_dump_starts(self):
        """stop() between Popen and the graph keeping the process: the new
        pw-dump is still ended (0.5.6 review)."""
        import threading
        Graph = support.REAL["Graph"]
        ended = threading.Event()
        proc = mock.Mock()
        proc.stdout.fileno.return_value = -1
        proc.terminate.side_effect = ended.set
        holder = []

        def popen(*a, **k):
            holder[0].stop()        # lands while pw-dump starts
            return proc

        def read(fd, n):
            ended.wait(3)           # pw-dump's output: nothing until it's ended
            return b""
        with mock.patch.object(pipewire.threading, "Thread"):
            g = Graph()
        holder.append(g)
        with mock.patch.object(pipewire.subprocess, "Popen", side_effect=popen), \
                mock.patch.object(pipewire.os, "read", side_effect=read):
            t = threading.Thread(target=g._run, daemon=True)
            t.start()
            t.join(2)
        self.assertFalse(t.is_alive())
        self.assertTrue(proc.terminate.called)


class SinkStateAfterRebuild(MonitorTest):
    def test_no_sink_after_a_rebuild_shows_not_found(self):
        """The old view saw the sink running; the new one finds none and never
        reports a change, so the status bar must not keep "Running" (0.5.6 review)."""
        self.pw.add_stream("mpv", "song.flac", -12)
        self.assertTrue(wait_until(lambda: self.win.state_lbl.text() == "Running"))
        self.pw.card_present(False)
        self.win.monitor.rebuild()      # before the old view saw the card go
        process(500)
        self.assertEqual(self.win.state_lbl.text(), "Not found")


class MetersOnlyTheDetectedCard(MonitorTest):
    # the AE-9, and a card on the driver detection doesn't recognise (an id
    # and subsystem no model has)
    cards = (testing.AE9_CARD, ("AEZ", "Sound Blaster", "Creative Labs card at 0xfc008000 irq 46",
                                (0x1102, 0x0f00), "snd-hda-codec-creative-ae9", ("0p", "0c")))

    def tearDown(self):
        super().tearDown()
        support.reset()

    def test_a_second_unrecognised_card_never_matches(self):
        """One card detected: another card on the driver (one detection didn't
        recognise) is still not metered, even with lower node ids."""
        self.assertEqual(len(core.cards()), 1)
        self.assertIs(self.view.match_card, self.view.card)
        drv = {"alsa.driver_name": "snd_hda_codec_creative_ae9", "media.class": "Audio/Sink"}
        snap = pipewire.Snapshot([
            node(4, "alsa_output.stray", **drv, **{"alsa.id": "AE7"}),
            node(9, "alsa_output.ae9", **drv, **{"alsa.id": "AE9"})])
        self.assertEqual(pipewire.find_ae9(snap, self.view.match_card)["monitor"].id, 9)


class PcmsChanged(MonitorTest):
    """A driver update applied with ae-reload can add or drop a PCM while the
    card keeps its id and number: the meters follow (0.5.6 review)."""

    def tearDown(self):
        super().tearDown()
        support.reset()

    def test_a_pcm_gone_rebuilds_the_meters(self):
        import os
        import shutil
        self.assertIn("optical_out", self.view.fixed)
        old = self.view
        shutil.rmtree(os.path.join(old.card.proc, "pcm4p"))
        self.assertTrue(wait_until(lambda: self.view is not old, 5.0))
        self.assertNotIn("optical_out", self.view.fixed)
        self.assertIn("The driver's PCMs changed (now: AE-9 (card", self.log_text())

    def test_not_while_the_card_is_let_go(self):
        import os
        import shutil
        old = self.view
        with mock.patch.dict(monitor.driverstate.LET_GO, {"reload": True, "gone": False}):
            shutil.rmtree(os.path.join(old.card.proc, "pcm4p"))
            process(2600)
            self.assertIs(self.view, old)


class OneAtATime(unittest.TestCase):
    def test_second_copy_is_refused_until_the_first_quits(self):
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), "run", "sbae9-audiomon.lock")
        first = core.instance_lock(path)
        self.assertIsNotNone(first)
        self.assertIsNone(core.instance_lock(path))
        core.release_lock(first)
        second = core.instance_lock(path)
        self.assertIsNotNone(second)
        core.release_lock(second)

    def test_a_restarts_new_copy_waits_for_the_old(self):
        import tempfile
        import threading
        path = os.path.join(tempfile.mkdtemp(), "sbae9-audiomon.lock")
        old = core.instance_lock(path)
        threading.Timer(0.3, core.release_lock, (old,)).start()
        new = core.instance_lock(path, wait=3.0)
        self.assertIsNotNone(new)
        core.release_lock(new)

    def test_default_path_is_in_the_runtime_dir(self):
        self.assertTrue(core.LOCK_PATH.endswith("sbae9-audiomon.lock"))


class UnreadablePwDumpUpdate(unittest.TestCase):
    def test_skipped_not_stalled(self):
        """One update pw-dump can't have meant (nan isn't JSON) is skipped, and
        the next one is read, not waited behind for 64 MiB."""
        bad = b'[\n  { "id": 3, "info": { "volume": nan } }\n]\n'
        good = b'[\n  { "id": 1, "type": "PipeWire:Interface:Node", "info": { "props": {} } }\n]\n'
        reads = [bad + good, b""]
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
        self.assertEqual(g.skipped, 1)
        self.assertIn(1, g.objects)
        self.assertNotIn(3, g.objects)


class BadMeterEntries(unittest.TestCase):
    def test_wrong_types_keep_the_defaults(self):
        os.makedirs(os.path.dirname(core.CONFIG_PATH), exist_ok=True)
        self.addCleanup(core.save_config, core.load_config())
        with open(core.CONFIG_PATH, "w") as f:
            json.dump({"meters": [{"name": 5, "label": None, "channels": 3}, "junk"]}, f)
        cfg = core.load_config()
        self.assertEqual(cfg["meters"][0]["name"], "sbae9-audiomon.in")
        self.assertEqual(cfg["meters"][0]["label"], "AudioMon In")
        self.assertEqual(cfg["meters"][0]["channels"], 2)
        self.assertEqual(cfg["meters"][1]["name"], "sbae9-audiomon.out")


class AnsweringAgainOnlyAfterOff(MonitorTest):
    def test_amixer_restart_resending_on_isnt_logged(self):
        support.CONTROLS.set("Card Answering", "on")    # an amixer restart sends it again
        process(400)
        self.assertNotIn("answering again", self.log_text())
        support.CONTROLS.set("Card Answering", "off")
        support.CONTROLS.set("Card Answering", "on")
        self.assertTrue(wait_until(lambda: "answering again" in self.log_text()))

if __name__ == "__main__":
    unittest.main()
