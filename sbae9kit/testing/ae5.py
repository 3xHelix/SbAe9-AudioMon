# SPDX-License-Identifier: GPL-2.0-only
"""The AE-5 / AE-5 Plus on our driver, for tests (kit 0.7.3; 0.7.5: rc1).

The driver runs the AE-5 from 0.15.0, opt-in (ae5=1); boards.MODELS["ae5"]
is supported (kit 0.7.6) and provisional. Show the card's own name:
Card.name / Card.short ("Sound BlasterX AE-5 Plus" / "AE-5 Plus" on an AE-5
Plus). Snapshots of an AE-5 Plus on driver
0.15.0-rc1 (e00ad74, 2026-12-20; tools/snapshot_card.py --card AE5):

    fixtures/ae5_controls.json    CONTROLS: all 76 mixer controls, idle, DSP
                                  mode, SBX off (FakeAe5Mixer())
    fixtures/pw_ae5_live.json     LIVE: PipeWire with the AE-5's profile set
                                  (creative-ae5.conf): the device and its four
                                  nodes, Analog Out (hw:AE5,0), Optical Out
                                  (4), the rear Mic In (0) and What U Hear (2),
                                  with their params (formats, rates, volumes)
    fixtures/pw_ae5_fallback.json FALLBACK: PipeWire without the profile set
                                  (an earlier build, ae5-port 6999f7d): its
                                  generic "stereo-fallback" sink and source
    fixtures/ae5_card.json        card_info(): driver, module options, PCMs

The controls are the AE-9's driver's, without the head unit (PCM Bit Depth,
Head Unit Display / Auto Switch / jacks / Phantom Power), plus Headphone
Gain (Low / Normal / High), four "Card ... Plugged" jacks and Noise
Reduction Capture Volume. The driver's Direct Mode / SBX rule is the same,
so FakeAe5Mixer keeps FakeMixer's driver rules.

PipeWire offers the nodes' rates as ranges (EnumFormat): Analog Out and
Optical Out 44.1-96 kHz, Mic In 16-96, What U Hear 44.1-48. Direct Mode's
higher rates aren't in PipeWire's range; the driver's own lists are the
model's rate features.
"""

import json
import os

# the fake mixer (and so sbae9kit.mixer, libasound) loads only for
# FakeAe5Mixer / controls(): a listen-only app can use pw_objects() and
# card_info() without it (kit 0.7.7)

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures")
CONTROLS = "ae5_controls.json"
LIVE = "pw_ae5_live.json"
FALLBACK = "pw_ae5_fallback.json"
BUILD = "0.15.0-rc1 e00ad74"   # the driver build CONTROLS and LIVE come from
NAME, PLUS_NAME = "Sound BlasterX AE-5", "Sound BlasterX AE-5 Plus"

SINK = "alsa_output.pci-0000_05_00.0.analog-stereo"            # hw:AE5,0
OPTICAL_OUT = "alsa_output.pci-0000_05_00.0.optical_out"       # hw:AE5,4
MIC = "alsa_input.pci-0000_05_00.0.analog-stereo"              # hw:AE5,0
WHAT_U_HEAR = "alsa_input.pci-0000_05_00.0.what_u_hear"        # hw:AE5,2
FALLBACK_SINK = "alsa_output.pci-0000_05_00.0.stereo-fallback"
FALLBACK_SOURCE = "alsa_input.pci-0000_05_00.0.stereo-fallback"


def _load(name):
    with open(os.path.join(FIXTURES, name)) as f:
        return json.load(f)


def controls(plus=True):
    """The control specs (FakeMixer's spec=). `plus`: Card Model reads
    "Sound BlasterX AE-5 Plus" (the snapshot's card), else "... AE-5"."""
    from .mixer import load_controls
    specs = load_controls(CONTROLS)
    if not plus:
        for s in specs:
            if s["name"] == "Card Model":
                s["items"] = [NAME]
    return specs


def card_info():
    """The snapshot's driver facts: {"card_id", "driver", "longname",
    "version", "srcversion", "params", "pcms", "build"}."""
    return _load("ae5_card.json")


def __getattr__(name):
    """FakeAe5Mixer, a FakeMixer subclass, made on first use (see above)."""
    if name != "FakeAe5Mixer":
        raise AttributeError(name)
    from .mixer import FakeMixer

    class FakeAe5Mixer(FakeMixer):
        """FakeMixer with the AE-5's controls (CONTROLS). `plus`: as controls()."""

        def __init__(self, idx=0, plus=True, **kw):
            super().__init__(idx, spec=controls(plus), **kw)

    globals()["FakeAe5Mixer"] = FakeAe5Mixer
    return FakeAe5Mixer


def _card(objs, index, pci, plus):
    """Copies of snapshot objects, made card `index` at `pci`; `plus`: the
    AE-5 Plus (the snapshot's card) or a plain AE-5."""
    text = json.dumps(objs)
    if pci != "0000_05_00.0":
        text = text.replace("0000_05_00.0", pci).replace("0000:05:00.0", pci.replace("_", ":"))
    if not plus:
        text = text.replace(PLUS_NAME, NAME)
    out = json.loads(text)
    for o in out:
        props = (o.get("info") or {}).get("props") or {}
        for k in ("alsa.card", "api.alsa.card", "api.alsa.pcm.card"):
            if k in props:
                props[k] = index
        path = str(props.get("api.alsa.path", ""))
        if path.startswith("hw:"):
            dev = path.partition(",")[2]
            props["api.alsa.path"] = f"hw:{index},{dev}" if dev else f"hw:{index}"
    return out


def pw_objects(profile=True, index=0, pci="0000_05_00.0", plus=True):
    """The AE-5's PipeWire device and nodes, for FakePipeWire.add_card_objects().
    `profile`: the profile set's four nodes (LIVE, driver 0.15.0-rc1);
    False: the stereo-fallback pair (no profile set installed).
    `index`: the ALSA card number; `pci`: its slot as PipeWire spells it."""
    objs = _load(LIVE if profile else FALLBACK)
    keep = [o for o in objs if o["type"] in ("PipeWire:Interface:Device",
                                              "PipeWire:Interface:Node")]
    return _card(keep, index, pci, plus)
