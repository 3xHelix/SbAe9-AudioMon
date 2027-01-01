# SPDX-License-Identifier: GPL-2.0-only
"""The AE-7 on our driver, for tests (kit 0.9.2).

The driver runs the AE-7 opt-in (ae7=1); boards.MODELS["ae7"] is supported
and provisional. Snapshots of a Sound Blaster AE-7 (subsystem 1102:0081,
ES9018K2M DAC) on driver 0.15.1, taken 2026-12-30 with
tools/snapshot_card.py --card AE7:

    fixtures/ae7_controls.json   CONTROLS: all 78 mixer controls, idle, DSP
                                 mode (Direct Mode off), SBX off, Head Unit
                                 Output = Headphones, Speaker Config 2.0,
                                 Multipurpose Input Select = Microphone,
                                 Headphone Gain High (FakeAe7Mixer())
    fixtures/pw_ae7_live.json    LIVE: PipeWire with the AE-7's profile set
                                 (creative-ae7.conf): the device and its four
                                 nodes, Analog Out (hw:AE7,0), Optical Out
                                 (4), Mic-in (0) and What U Hear (2), with
                                 their params, plus ports
    fixtures/ae7_card.json       card_info(): driver, module options (ae7=1,
                                 hp_custom cleared), PCMs

The controls are the AE-5's (driver 0.15.1) except one jack: the AE-7 keeps
Creative's AE-7 name "Card Headphone Headset-out Plugged" (the AE-5's is
"Card Headphone Plugged"), and it has no "Front Panel Headphone Plugged"
(the AE-5's front header). Against the AE-9: no head unit (PCM Bit Depth,
Head Unit Display / Auto Switch / jacks / Phantom Power), plus Headphone
Gain, Multipurpose Input Select (Microphone / Line-In), Line-In and Noise
Reduction Capture Volume and four "Card ... Plugged" jacks. "Head Unit
Output" is here too: it picks Speakers / Headphones on the card itself.
Headphone virtualization can't be turned off (hp_virt_off=False), as the AE-5.
Driver 0.15.3 (kit 0.10.0): nothing greyed (FakeMixer greys=False, the
default), but SBX stays locked in Direct Mode (sbx_lock=True); greys=True for
0.15.2 and earlier. No control changes from 0.15.1 to 0.15.3.

PipeWire's ranges (EnumFormat): Analog Out and Optical Out 44.1-96 kHz,
What U Hear 44.1-48; Mic-in shows a fixed 48 kHz. The driver's own lists
are the model's rate features. The Optical Out node's description is
"Sound Blaster AE-7 Optical Out" (the others "AE-7 ..."), as the profile
set names it.
"""

import json
import os

# the fake mixer (libasound) loads only for FakeAe7Mixer / controls(), as ae5

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures")
CONTROLS = "ae7_controls.json"
LIVE = "pw_ae7_live.json"
BUILD = "0.15.1"
NAME = "Sound Blaster AE-7"
PCI = "0000_06_00.0"

SINK = f"alsa_output.pci-{PCI}.analog-stereo"           # hw:AE7,0
OPTICAL_OUT = f"alsa_output.pci-{PCI}.optical_out"      # hw:AE7,4
MIC = f"alsa_input.pci-{PCI}.analog-stereo"             # hw:AE7,0
WHAT_U_HEAR = f"alsa_input.pci-{PCI}.what_u_hear"       # hw:AE7,2
JACK = "Card Headphone Headset-out Plugged"             # the AE-7's own jack name


def _load(name):
    with open(os.path.join(FIXTURES, name)) as f:
        return json.load(f)


def controls():
    """The control specs (FakeMixer's spec=)."""
    from .mixer import load_controls
    return load_controls(CONTROLS)


def card_info():
    """The snapshot's driver facts: {"card_id", "driver", "longname",
    "version", "srcversion", "build", "params", "pcms"}."""
    return _load("ae7_card.json")


def __getattr__(name):
    """FakeAe7Mixer, a FakeMixer subclass, made on first use."""
    if name != "FakeAe7Mixer":
        raise AttributeError(name)
    from .mixer import FakeMixer

    class FakeAe7Mixer(FakeMixer):
        """FakeMixer with the AE-7's controls (CONTROLS)."""

        def __init__(self, idx=0, **kw):
            kw.setdefault("hp_virt_off", False)   # the AE-7 can't turn it off
            kw.setdefault("sbx_lock", True)       # still locked in Direct Mode on 0.15.3
            super().__init__(idx, spec=controls(), **kw)

    globals()["FakeAe7Mixer"] = FakeAe7Mixer
    return FakeAe7Mixer


def pw_objects(index=0, pci=PCI):
    """The AE-7's PipeWire device and nodes (LIVE), for
    FakePipeWire.add_card_objects(). `index`: the ALSA card number; `pci`:
    its slot as PipeWire spells it."""
    objs = [o for o in _load(LIVE) if o["type"] in ("PipeWire:Interface:Device",
                                                     "PipeWire:Interface:Node")]
    text = json.dumps(objs)
    if pci != PCI:
        text = text.replace(PCI, pci).replace(PCI.replace("_", ":"), pci.replace("_", ":"))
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
