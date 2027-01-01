# SPDX-License-Identifier: GPL-2.0-only
"""The AE-5 / AE-5 Plus on our driver, for tests (kit 0.7.3; 0.7.5: rc1;
0.9.0: driver 0.15.1).

The driver runs the AE-5 from 0.15.0, opt-in (ae5=1); boards.MODELS["ae5"]
is supported (kit 0.7.6) and provisional. Show the card's own name:
Card.name / Card.short ("Sound BlasterX AE-5 Plus" / "AE-5 Plus" on an AE-5
Plus). Snapshots of an AE-5 Plus on driver
0.15.0-rc1 (e00ad74, 2026-12-20; tools/snapshot_card.py --card AE5):

    fixtures/ae5_controls.json    CONTROLS: all 79 mixer controls, idle, DSP
                                  mode, SBX off (FakeAe5Mixer()). Driver
                                  0.15.1 (kit 0.9.0): rc1's 76 plus three
                                  from 0.15.1-rc2 (6e776c1b, 2026-12-25):
                                  "Multipurpose Input Select" (Microphone /
                                  Line-In / Front Microphone), "Line-In
                                  Capture Volume" (0-99, -90 dB + 1 dB steps,
                                  mute) and the read-only "Front Panel
                                  Headphone Plugged". The state stays rc1's
                                  (rc2's snapshot was taken in Direct Mode).
                                  0.15.1 renames "Card Headphone Headset-out
                                  Plugged" to "Card Headphone Plugged"
                                  (Creative's "Headphone Jack"); no other
                                  changes (SBAE9, from the release branch)
    fixtures/pw_ae5_live.json     LIVE: PipeWire with the AE-5's profile set
                                  (creative-ae5.conf): the device and its four
                                  nodes, Analog Out (hw:AE5,0), Optical Out
                                  (4), the rear Mic In (0) and What U Hear (2),
                                  with their params (formats, rates, volumes)
    fixtures/pw_ae5_fallback.json FALLBACK: PipeWire without the profile set
                                  (an earlier build, ae5-port 6999f7d): its
                                  generic "stereo-fallback" sink and source
    fixtures/ae5_card.json        card_info(): driver, module options, PCMs
                                  (0.15.1-rc2's, hp_custom cleared, with the
                                  release's version and srcversion; name a
                                  0.15.1 build by its sha256, the srcversion
                                  doesn't tell them apart)

The LEDs (driver 0.15.1): with the module option ae5_led=1 (default 0) the
driver adds three CARD controls, LED_CONTROLS: "AE-5 On-Card LEDs" (bytes,
R G B for LEDs 0-4, LED 0 farthest from the bracket), "LED Switch" and
"LED Brightness" (0-100). led=True adds them (controls(), FakeAe5Mixer,
card_info()); card_info() also carries 0.15.1's two new options, ae5_led and
ae5_led_global (0-31, debug), which rc2's snapshot predates.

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
BUILD = "0.15.1"              # CONTROLS: rc2 6e776c1b with the release's rename (LIVE: 0.15.0-rc1 e00ad74;
                               # rc2 has the same PipeWire nodes)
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


# ae5_led=1's controls (driver 0.15.1; SBAE9, from the source and a card run
# on 2026-12-26): added right after "Line Out Virtualization Switch" (numids
# 17-19), so Card Answering, Driver Health and the rest move up by three. Start
# values as read after load: LEDs all 0, the switch on, brightness 100;
# nothing reaches the LEDs until a control is written
IFACE_CARD = 0
LED_AFTER = "Line Out Virtualization Switch"
LED_CONTROLS = (
    {"name": "AE-5 On-Card LEDs", "type": 4, "count": 15, "min": 0, "max": 0, "items": [],
     "writable": True, "inactive": False, "value": [0] * 15, "iface": IFACE_CARD},
    {"name": "LED Switch", "type": 1, "count": 1, "min": 0, "max": 1, "items": [],
     "writable": True, "inactive": False, "value": True, "iface": IFACE_CARD},
    {"name": "LED Brightness", "type": 2, "count": 1, "min": 0, "max": 100, "items": [],
     "writable": True, "inactive": False, "value": 100, "iface": IFACE_CARD},
)
LED_OPTION = "ae5_led"   # boards.MODELS["ae5"].features["lighting_option"]

# driver= "0.15.0": the AE-5 as the released 0.15.0 has it (rc1's controls and
# options), for an app's test of a card without 0.15.1's inputs
DRIVERS = ("0.15.0", "0.15.1", "0.15.3")   # 0.15.2: as 0.15.1
DRIVER = "0.15.3"      # the default (kit 0.10.0)
# 0.15.3: ae5_led defaults to 1, so the LED controls are there unless
# ae5_led=0; nothing greyed (FakeMixer greys=False), SBX still locked in
# Direct Mode. The same controls as 0.15.1 otherwise.
LED_DEFAULT_FROM = "0.15.3"
NEW_IN_0_15_1 = ("Multipurpose Input Select", "Line-In Capture Volume",
                 "Front Panel Headphone Plugged")
RENAMED_IN_0_15_1 = {"Card Headphone Plugged": "Card Headphone Headset-out Plugged"}
OPTIONS_NEW_IN_0_15_1 = ("ae5_led", "ae5_led_global", "dac_lock_wait_ms", "dac_start_win")


def _driver(driver, led):
    """The led flag for `driver`: None means the driver's default (on from
    0.15.3, off before)."""
    if driver not in DRIVERS:
        raise ValueError(f"driver {driver!r}: one of {DRIVERS}")
    if led is None:
        led = driver == LED_DEFAULT_FROM
    if led and driver == "0.15.0":
        raise ValueError("the LEDs are new in driver 0.15.1")
    return led


def controls(plus=True, led=None, driver=DRIVER):
    """The control specs (FakeMixer's spec=). `plus`: Card Model reads
    "Sound BlasterX AE-5 Plus" (the snapshot's card), else "... AE-5".
    `led`: the driver loaded with ae5_led=1 (LED_CONTROLS added); None: the
    driver's default (on from 0.15.3, kit 0.10.0). `driver`: "0.15.3" (the
    default), "0.15.1" (0.15.2 is the same), or "0.15.0" for the released
    0.15.0's 76 (no 0.15.1 inputs, the old jack name)."""
    from .mixer import load_controls
    led = _driver(driver, led)
    specs = load_controls(CONTROLS)
    if driver == "0.15.0":
        specs = [s for s in specs if s["name"] not in NEW_IN_0_15_1]
        for s in specs:
            s["name"] = RENAMED_IN_0_15_1.get(s["name"], s["name"])
    if not plus:
        for s in specs:
            if s["name"] == "Card Model":
                s["items"] = [NAME]
    if led:
        at = next(i for i, s in enumerate(specs) if s["name"] == LED_AFTER) + 1
        specs[at:at] = json.loads(json.dumps(LED_CONTROLS))
    return specs


RELEASE_SHA256 = "0750c93714662655d614669af7f12547dda5142d20bea29d7ea4c0c9b49cde35"   # 0.15.1's module


def card_info(led=None, driver=DRIVER):
    """The snapshot's driver facts: {"card_id", "driver", "longname",
    "version", "srcversion", "params", "pcms", "build"}. `led`: ae5_led=1
    (params "ae5_led" "Y", else "N"; None: the driver's default). `driver`:
    "0.15.3": its version (srcversion None: not recorded); "0.15.0": its
    version and its 24 options (srcversion None)."""
    led = _driver(driver, led)
    info = _load("ae5_card.json")
    params = dict(info["params"], ae5_led="Y" if led else "N", ae5_led_global="31")
    if driver == "0.15.0":
        params = {k: v for k, v in params.items() if k not in OPTIONS_NEW_IN_0_15_1}
        info.update(version="0.15.0", srcversion=None, build="0.15.0")
    elif driver == "0.15.3":
        info.update(version="0.15.3", srcversion=None, build="0.15.3 (0.15.1's snapshot, 0.15.3's defaults)")
    info["params"] = dict(sorted(params.items()))
    return info


def __getattr__(name):
    """FakeAe5Mixer, a FakeMixer subclass, made on first use (see above)."""
    if name != "FakeAe5Mixer":
        raise AttributeError(name)
    from .mixer import FakeMixer

    class FakeAe5Mixer(FakeMixer):
        """FakeMixer with the AE-5's controls (CONTROLS). `plus`, `led`,
        `driver`: as controls()."""

        def __init__(self, idx=0, plus=True, led=None, driver=DRIVER, **kw):
            kw.setdefault("hp_virt_off", False)   # the AE-5 can't turn it off (kit 0.9.1)
            kw.setdefault("sbx_lock", True)       # still locked in Direct Mode on 0.15.3
            kw.setdefault("greys", driver != "0.15.3")   # 0.15.3 greys nothing (kit 0.10.0)
            super().__init__(idx, spec=controls(plus, led, driver), **kw)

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
