# SPDX-License-Identifier: GPL-2.0-only
"""Links AudioMon made from a tap's old source node, and reused node ids.

Run: python3 -m unittest discover -s tests
"""

import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import support  # noqa: E402

support.setup()

from test_ae9_monitor import MonitorTest, process, wait_until  # noqa: E402

LEGACY = "alsa_input.ae9_what_u_hear"                    # the old hand-installed conf's name
PROFILE = "alsa_input.pci-0000_06_00.0.what_u_hear"     # the driver's card profile


class TapMovesToAnotherNode(MonitorTest):
    """What U Hear's tap moves to a new node while the old one stays."""
    card = dict(what_u_hear=False)

    def _add(self, name, nid=None):
        saved = self.pw._next_id
        if nid is not None:
            self.pw._next_id = nid - 1        # PipeWire hands out freed (lower) ids again
        nid = self.pw._node({"node.name": name, "node.description": "AE-9 What U Hear",
                             "media.class": "Audio/Source", "api.alsa.path": "hw:AE9,2"})
        self.pw._card_nodes.append(nid)
        for ch in ("FL", "FR"):
            self.pw._port(nid, "out", f"capture_{ch}", ch)
        self.pw._next_id = max(saved, self.pw._next_id)
        self.pw._bump()
        return nid

    def meter_ports(self):
        meter = self.pw.node("sbae9-audiomon.ae9.wuh")
        return {p["info"]["props"]["port.name"]: p["id"] for p in self.pw.ports(meter["id"])
                if p["info"]["direction"] == "input"}

    def links_from(self, src_nid):
        mports = set(self.meter_ports().values())
        return [l for l in self.pw.links() if l["info"]["input-port-id"] in mports
                and l["info"]["output-node-id"] == src_nid]

    def move(self):
        a = self._add(PROFILE)
        self.sid = self.pw.add_stream("mpv", "song.flac", -12)
        self.assertTrue(wait_until(lambda: self.view.present.get("wuh") == a and self.wired("wuh")))
        b = self._add(LEGACY, nid=1500)               # a node with a lower id appears
        self.assertTrue(wait_until(lambda: self.view.present.get("wuh") == b and self.wired("wuh")))
        return a, b

    def test_old_links_are_removed(self):
        a, b = self.move()
        self.assertTrue(wait_until(lambda: not self.links_from(a)), "links from the old node stay")
        self.assertEqual(len(self.links_from(b)), 2)
        self.pw.stop_stream(self.sid)                 # let_idle: the card must be free to idle
        self.assertTrue(wait_until(lambda: not self.wired("wuh")))
        process(800)
        self.assertEqual(self.links_from(a), [])
        self.assertNotEqual(self.pw.state(PROFILE), "running")

    def test_hand_made_link_from_the_old_node_stays(self):
        a, b = self.move()
        self.assertTrue(wait_until(lambda: not self.links_from(a)))
        out = [p["id"] for p in self.pw.ports(a) if p["info"]["props"]["audio.channel"] == "FL"][0]
        lid = self.pw.link_external(out, self.meter_ports()["input_FR"])   # not one AudioMon makes
        process(1500)
        self.assertIn(lid, self.pw.objects)
        self.assertNotIn(("unlink", lid), self.pw.calls)

    def test_hand_link_on_a_reused_port_id_stays(self):
        """Our What U Hear node goes; PipeWire gives its freed port id to another
        node, which is linked into our meter by hand. That link isn't ours."""
        a = self._add(PROFILE)
        self.pw.add_stream("mpv", "song.flac", -12)
        self.assertTrue(wait_until(lambda: self.view.present.get("wuh") == a and self.wired("wuh")))
        fl = [p["id"] for p in self.pw.ports(a) if p["info"]["props"]["audio.channel"] == "FL"][0]
        self.pw._remove_node(a)
        self.pw._bump()
        self.assertTrue(wait_until(lambda: self.view.present.get("wuh") is None))
        process(500)
        saved = self.pw._next_id
        self.pw._next_id = a - 1                      # the freed ids handed out again
        x = self.pw._node({"node.name": "some.other.source", "media.class": "Audio/Source"})
        xp = self.pw._port(x, "out", "capture_FL", "FL")
        self.pw._next_id = saved
        self.assertEqual(xp, fl)
        lid = self.pw.link_external(xp, self.meter_ports()["input_FL"])     # by hand
        b = self._add(LEGACY)                         # What U Hear comes back
        self.assertTrue(wait_until(lambda: self.view.present.get("wuh") == b and self.wired("wuh")))
        process(1500)
        self.assertIn(lid, self.pw.objects, "a hand-made link was removed")

    def test_a_late_link_from_the_old_node_is_still_removed(self):
        """The link worker runs one pw-link at a time (up to 5 s each): a link
        asked for before the move can appear after it, and is still ours."""
        a, b = self.move()
        self.assertTrue(wait_until(lambda: not self.links_from(a)))
        made = self.view.made["sbae9-audiomon.ae9.wuh"]
        pair = ([p["id"] for p in self.pw.ports(a) if p["info"]["props"]["audio.channel"] == "FL"][0],
                self.meter_ports()["input_FL"])
        made.add(pair)                                # asked for 5 s ago, not made yet
        self.view.pending[pair] = time.monotonic() - 5.0
        process(600)
        self.assertIn(pair, made, "forgotten while the link worker may still make it")
        self.pw.link_external(*pair)                  # the slow pw-link lands now
        self.assertTrue(wait_until(lambda: not self.links_from(a)), "the late link stays")


class StreamIdReused(MonitorTest):
    def _stream(self, serial):
        sid = self.pw.add_stream("mpv", "song.flac", -12)
        self.pw.props(sid)["object.serial"] = serial
        self.pw._bump()
        return sid

    def test_a_new_stream_on_an_old_id_is_a_new_stream(self):
        sid = self._stream(100)
        self.assertTrue(wait_until(lambda: sid in self.view.streams))
        old = self.view.streams[sid][0]
        # mpv stops and Rhythmbox gets its node id between two looks at the graph
        props = self.pw.props(sid)
        props.update({"application.name": "Rhythmbox", "media.name": "track.ogg", "object.serial": 101,
                      "node.name": "rhythmbox"})
        self.pw._bump()
        self.assertTrue(wait_until(lambda: self.view.streams.get(sid, (old,))[0] is not old))
        self.assertEqual(self.view.streams[sid][2], "Rhythmbox — track.ogg")
        log = self.log_text()
        self.assertIn("App stream ended: mpv — song.flac", log)
        self.assertIn("App stream started: Rhythmbox — track.ogg", log)
        panel = self.view.streams[sid][0]
        self.assertEqual(panel.node_name, f"sbae9-audiomon.stream.{sid}.101")
        self.assertTrue(wait_until(lambda: self.links_into(panel.node_name, sid) == 2))

    def links_into(self, meter_name, src_nid):
        meter = self.pw.node(meter_name)
        return meter is not None and sum(1 for l in self.pw.links()
                                         if l["info"]["input-node-id"] == meter["id"]
                                         and l["info"]["output-node-id"] == src_nid)

    def test_same_serial_keeps_its_panel(self):
        sid = self._stream(100)
        self.assertTrue(wait_until(lambda: sid in self.view.streams))
        panel = self.view.streams[sid][0]
        process(800)
        self.assertIs(self.view.streams[sid][0], panel)
        self.assertEqual(self.log_text().count("App stream started"), 1)


class PendingIsPruned(MonitorTest):
    def test_old_requests_are_dropped(self):
        self.view.pending[("rm", 999999)] = time.monotonic() - 60
        self.pw._bump()
        self.assertTrue(wait_until(lambda: ("rm", 999999) not in self.view.pending))


if __name__ == "__main__":
    unittest.main()
