# SPDX-License-Identifier: GPL-2.0-only
"""The PipeWire graph: watched with `pw-dump --monitor`, changed only with `pw-link`."""

import codecs
import json
import os
import queue
import subprocess
import threading
import time
from types import SimpleNamespace

from sbae9kit import ae9

from .core import APP_NAME, CHANNEL_ORDER, child_cmd, has_option


class Graph:
    """Keeps a live copy of the PipeWire object list from `pw-dump --monitor`."""

    def __init__(self):
        self.lock = threading.Lock()
        self.objects = {}
        self.version = 0
        self.error = None
        self.down_since = None      # monotonic time pw-dump lost PipeWire, None while connected
        self.restarts = 0           # times PipeWire came back after being lost
        self.skipped = 0            # unreadable updates skipped
        self._stopping = False
        self._proc = None
        threading.Thread(target=self._run, daemon=True).start()

    def snapshot(self):
        with self.lock:
            return self.version, list(self.objects.values())

    def _apply(self, arr):
        with self.lock:
            for o in arr if isinstance(arr, list) else [arr]:
                if not isinstance(o, dict) or "id" not in o:
                    continue
                if o.get("info") is None:
                    self.objects.pop(o["id"], None)
                else:
                    self.objects[o["id"]] = o
            if self.down_since is not None and self.objects:
                self.down_since = None
                self.restarts += 1
            self.version += 1

    def _run(self):
        dec = json.JSONDecoder()
        while not self._stopping:
            try:
                proc = subprocess.Popen(child_cmd(["pw-dump", "--monitor", "--no-colors"]),
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            except FileNotFoundError:
                self.error = "pw-dump not found (install pipewire-utils, or pipewire-bin on Debian / Ubuntu)"
                return
            self._proc = proc
            if self._stopping:
                proc.terminate()    # stop() came while pw-dump was starting: it saw the old one
            with self.lock:
                self.objects = {}
                self.version += 1
            utf8 = codecs.getincrementaldecoder("utf-8")("replace")
            buf = ""
            fd = proc.stdout.fileno()
            while True:
                chunk = os.read(fd, 1 << 16)
                if not chunk or self._stopping:
                    break
                buf += utf8.decode(chunk)
                pos = 0
                while True:
                    # newer pw-dump (PipeWire master, 2026) puts a "," line
                    # between updates: a separator, not part of either
                    while pos < len(buf) and (buf[pos].isspace() or buf[pos] == ","):
                        pos += 1
                    if pos >= len(buf):
                        break
                    try:
                        arr, pos = dec.raw_decode(buf, pos)
                    except json.JSONDecodeError:
                        # pw-dump starts each update with "[" at the start of a
                        # line (nested ones are indented): with another update
                        # after it, this one is unreadable, not incomplete
                        nxt = buf.find("\n[", pos + 1)
                        if nxt < 0:
                            break  # incomplete; wait for more
                        self.skipped += 1
                        pos = nxt + 1
                        continue
                    self._apply(arr)
                buf = buf[pos:]
                if len(buf) > 64 << 20:  # garbage we can't parse; start over
                    buf = ""
            proc.wait()
            if not self._stopping:
                # PipeWire went away (restarted or stopped): every meter and
                # link is gone with it. Try again until it's back.
                with self.lock:
                    if self.down_since is None:
                        self.down_since = time.monotonic()
                time.sleep(1.0)

    def stop(self):
        self._stopping = True
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()


class Snapshot:
    """Nodes, ports and links parsed from a Graph snapshot."""

    def __init__(self, objects):
        self.nodes, self.ports, self.links = {}, {}, {}
        for o in objects:
            t = o.get("type", "")
            info = o.get("info") or {}
            # newer pw-dump writes an empty string as null: treat it as unset
            props = {k: v for k, v in (info.get("props") or {}).items() if v is not None}
            if t.endswith(":Node"):
                name = props.get("node.name", "")
                self.nodes[o["id"]] = SimpleNamespace(
                    id=o["id"], name=name, props=props,
                    desc=props.get("node.description") or props.get("node.nick") or name,
                    media_class=props.get("media.class", ""),
                    state=info.get("state", ""), error=info.get("error"),
                    params=info.get("params") or {})
            elif t.endswith(":Port"):
                direction = info.get("direction") or props.get("port.direction") or ""
                self.ports[o["id"]] = SimpleNamespace(
                    id=o["id"], node=props.get("node.id"), name=props.get("port.name", ""),
                    out=direction.startswith("out"), channel=props.get("audio.channel", ""),
                    monitor=bool(props.get("port.monitor")))
            elif t.endswith(":Link"):
                self.links[o["id"]] = SimpleNamespace(
                    id=o["id"], out_node=info.get("output-node-id"), out_port=info.get("output-port-id"),
                    in_node=info.get("input-node-id"), in_port=info.get("input-port-id"))
        self.node_ports = {}
        for p in self.ports.values():
            self.node_ports.setdefault(p.node, []).append(p)

    def by_name(self, name):
        for n in self.nodes.values():
            if n.name == name:
                return n
        return None

    def out_ports(self, node, monitor=False):
        ps = [p for p in self.node_ports.get(node.id, []) if p.out and p.monitor == monitor]
        return sorted(ps, key=lambda p: (CHANNEL_ORDER.index(p.channel)
                                         if p.channel in CHANNEL_ORDER else 99, p.id))


def is_ours(n):
    """One of the AE-9 apps' own nodes (our meters), never the card."""
    return n.props.get("application.name") == APP_NAME or ae9.is_app_node(n.props)


def is_ae9(n, card=None):
    """Shared detection (sbae9kit.ae9): one of our cards' nodes (only `card`'s,
    an sbae9kit Card, when given). Never another driver's."""
    return ae9.is_our_card(n.props, card)


def find_ae9(snap, card=None):
    """Locate the card's nodes (`card`: only that card's, for a machine with
    two of our cards). Returns dict key -> node (or None)."""
    found = {"monitor": None, "optical_out": None, "wuh": None, "mic": None,
             "optical": None, "rear_rca": None}
    for n in sorted(snap.nodes.values(), key=lambda n: n.id):
        if is_ours(n) or not is_ae9(n, card):
            continue
        name = n.name.lower()
        if n.media_class == "Audio/Sink":
            if ae9.output_kind(n.props) == "optical_out":
                found["optical_out"] = found["optical_out"] or n
            elif found["monitor"] is None or ("analog" in name and "analog" not in found["monitor"].name):
                found["monitor"] = n
        elif n.media_class == "Audio/Source":
            kind = ae9.input_kind(n.props)
            if kind == "what_u_hear":
                # the 5.1 duplex profile's what_u_hear_51 (6 ch) only when there's no stereo one
                if found["wuh"] is None or (found["wuh"].name.lower().endswith("_51")
                                            and not name.endswith("_51")):
                    found["wuh"] = n
            elif kind == "optical_in":
                found["optical"] = found["optical"] or n
            elif kind == "rear_rca":
                found["rear_rca"] = found["rear_rca"] or n
            elif found["mic"] is None or ("analog" in name and "analog" not in found["mic"].name):
                found["mic"] = n
    return found


class Linker:
    """Runs pw-link commands on a worker thread so the UI never blocks.

    With the Graph, each command names our own meter's input port when it's
    queued ("sbae9-audiomon.ae9.wuh:input_FL"), not its numeric id: PipeWire
    reuses freed ids, and a command that runs a moment later must never link
    into, or cut, another program's port. A link or unlink whose input isn't
    one of our meters is refused."""

    def __init__(self, graph=None):
        self.graph = graph
        self.q = queue.Queue()
        self.failures = queue.Queue()
        self.gen = 0                # drop_queued() skips commands queued before it
        self._queued = set()        # (gen, cmd) queued or running: asked again, it's skipped
        self._lock = threading.Lock()
        # --wait (PipeWire 1.2+) reports a link that fails after creation; 1.0.x lacks it
        self.wait = ["--wait"] if has_option("pw-link", "--wait") else []
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _snapshot(self):
        return Snapshot(self.graph.snapshot()[1]) if self.graph else None

    @staticmethod
    def our_input(snap, port_id):
        """'<meter node>:<port>' for an input port of one of our meters, else None."""
        port = snap.ports.get(port_id)
        node = snap.nodes.get(port.node) if port else None
        if port and node and not port.out and is_ours(node) and ":" not in node.name:
            return f"{node.name}:{port.name}"
        return None

    def link(self, out_port, in_port):
        target = str(in_port)
        snap = self._snapshot()
        if snap is not None:
            if in_port not in snap.ports:
                return                  # gone already: the next pass wires what's there
            target = self.our_input(snap, in_port)
            if target is None:
                self.failures.put(f"pw-link {out_port} {in_port}: not one of our meters' inputs, not linked")
                return
        self._put(["pw-link", *self.wait, str(out_port), target])

    def unlink(self, link_id):
        snap = self._snapshot()
        if snap is None:
            self._put(["pw-link", "--disconnect", str(link_id)])
            return
        link = snap.links.get(link_id)
        if link is None:
            return                      # gone already
        target = self.our_input(snap, link.in_port)
        if target is None:
            self.failures.put(f"pw-link --disconnect {link_id}: not a link into our meters, left alone")
            return
        self._put(["pw-link", "--disconnect", str(link.out_port), target])

    def _put(self, cmd):
        """Queue a command, unless the same one is still waiting or running (a
        backed-up queue: the wiring pass asks again after 3 s)."""
        key = (self.gen, tuple(cmd))
        with self._lock:
            if key in self._queued:
                return
            self._queued.add(key)
        self.q.put((self.gen, cmd))

    def drop_queued(self):
        """Skip the commands still queued (PipeWire restarted: their ids are stale)."""
        self.gen += 1

    def stop(self):
        """End the worker once the commands already asked for have run."""
        self.q.put(None)

    def _run(self):
        while True:
            item = self.q.get()
            if item is None:
                return
            gen, cmd = item
            try:
                if gen == self.gen:
                    self._exec(cmd)
            finally:
                with self._lock:
                    self._queued.discard((gen, tuple(cmd)))

    WAIT_TIMEOUT = 2.0      # a link made with --wait is there in milliseconds

    def _exec(self, cmd):
        # pw-link --wait waits for a port that's missing: one that went away
        # (a short desktop sound ending) would hold the queue until the timeout
        waits = "--wait" in cmd
        try:
            r = subprocess.run(cmd, capture_output=True, text=True,
                               timeout=self.WAIT_TIMEOUT if waits else 5,
                               env=dict(os.environ, LC_ALL="C"))
            # A port that went away before the link ran (a short desktop sound
            # ending): nothing to do, the next pass wires whatever is there.
            # A link that's there already ("File exists"): what was asked for.
            if r.returncode and not any(ok in r.stderr for ok in
                                        ("No such file or directory", "File exists")):
                self.failures.put(f"{' '.join(cmd)}: {r.stderr.strip() or r.returncode}")
        except subprocess.TimeoutExpired as e:
            if not waits:           # --wait timing out: the port went away, like ENOENT
                self.failures.put(f"{' '.join(cmd)}: {e}")
        except OSError as e:
            self.failures.put(f"{' '.join(cmd)}: {e}")
