# SPDX-License-Identifier: GPL-2.0-only
"""The kernel's ca0132 driver's mixer controls, for tests: the Sound Blaster
Z, ZxR, Recon3D, Recon3Di, AE-5 and AE-7 (boards.CA0132_MODELS).

Built from the kernel source (sound/hda/codecs/ca0132.c and
sound/hda/common/codec.c, torvalds/linux master, read 2026-12-16): names,
types, counts, ranges, enum items and start values as ca0132_build_controls()
adds them, per quirk. Kit 0.7.3 checked the AE-5 against a real AE-5 Plus
(kernel 7.3.9; a 7.0 dump agreed but for the older layout below) and fixed:

  - the HD-audio amps (Front / Surround / Center / LFE / Master, Capture,
    What U Hear) are 0-99 (AMP_MAX), not 0-90;
  - the AE-5's nine jack controls ("... Jack", iface CARD, read-only), from
    its pin config (other cards: unknown, left out);
  - IEC958 Playback Default reads [0x04, 0, 0, 0], the masks [0x0f, 0xff] /
    [0x0f]; IEC958 Playback Switch and HP/Speaker Auto Detect start off.
Kit 0.7.7 adds the dB scales (FakeMixer.db_scale()) from the same card's
TLVs, and the LED strip reads and writes as bytes (get_bytes / set_bytes:
3 bytes, R G B, per LED). Still a guess: the other cards' jacks, and the start values the real card
didn't show (a restored state hides them). Not modelled: PCM Playback
Volume and Digital Capture Volume, alsa-lib's softvol controls (userspace),
and kernels before about 7.1 (no separate "AE-5: Sound Filter": its items
follow Headphone Gain's; "FX: Surround Playback Switch" is a 0-100 level).

ca0132 greys nothing out (no inactive flags), and has no Direct Mode or SBX
rule: FakeCa0132Mixer turns FakeMixer's driver rules off. Its quirks that an
app can see:

  - the AE-7's "Input Source" lists three items but takes only the first two
    (no front microphone): a write of the third changes nothing, no event;
  - an enum write past its items changes nothing (the driver's put returns 0);
  - "Wedge Angle Capture Volume" starts at 10, below its own minimum (20);
  - the effect switches start from the wrong field (ca0132_effects[].reqs[0]
    instead of the default): FX: Surround reads off, the rest on;
  - "AE-5 LED Strip" / "... Count" (iface CARD) are only in newer kernels
    (not Fedora's 7.3.8): controls("ae5", led_strip=False) for those.
"""

from .. import mixer as alsa
from .mixer import FakeMixer

BOOL, INT, ENUM, BYTES, IEC958 = (alsa.TYPE_BOOLEAN, alsa.TYPE_INTEGER, alsa.TYPE_ENUMERATED,
                                  alsa.TYPE_BYTES, alsa.TYPE_IEC958)
AMP_MAX = 99           # HD-audio amp steps (a real AE-5 Plus; not in the source)
AMP_0DB = 90           # where the amps start (0x5a), and Capture's start is AMP_MAX

MODELS = ("sbz", "zxr", "r3d", "r3di", "ae5", "ae7")
EQ_PRESETS = ("Flat", "Acoustic", "Classical", "Country", "Dance", "Jazz", "New Age", "Pop",
              "Rock", "Vocal")
VOICEFX_PRESETS = ("Neutral", "Female2Male", "Male2Female", "ScrappyKid", "Elderly", "Orc",
                   "Elf", "Dwarf", "AlienBrute", "Robot", "Marine", "Emo", "DeepVoice",
                   "Munchkin")
# "%s %s" of the preset name and " Ohms)": two spaces, as the driver has it
HP_GAIN = ("Low (16-31  Ohms)", "Medium (32-149  Ohms)", "High (150-600  Ohms)")
SOUND_FILTER = ("Slow Roll Off", "Minimum Phase", "Fast Roll Off")
INPUT_SOURCE = ("Microphone", "Line In", "Front Microphone")
CHANNEL_CONFIG = ("2.0", "2.1", "4.0", "4.1", "5.1")
OUT_EFFECTS = ("Surround", "Crystalizer", "Dialog Plus", "Smart Volume", "X-Bass", "Equalizer")
IN_EFFECTS = ("Echo Cancellation", "Voice Focus", "Mic SVM", "Noise Reduction")
# switches' start values: reqs[0] != 0 (the driver's own slip, see above)
_FX_ON = {"Surround": False, "Crystalizer": True, "Dialog Plus": True, "Smart Volume": True,
          "X-Bass": True, "Equalizer": True, "Echo Cancellation": False, "Voice Focus": True,
          "Mic SVM": True, "Noise Reduction": True}
_SLIDERS = {"Surround": 67, "Crystalizer": 65, "Dialog Plus": 50, "Smart Volume": 74,
            "X-Bass": 50}
# the AE-5's jack controls, in order: name, a start value, and its index
_AE5_JACKS = (("Mic Jack", False, {}), ("Line Phantom Jack", True, {}),
              ("Line Out Front Jack", True, {}), ("Line Out Surround Phantom Jack", True, {}),
              ("Line Out CLFE Jack", False, {}), ("Headphone Jack", True, {}),
              ("SPDIF Phantom Jack", True, {}), ("SPDIF Phantom Jack", True, {"index": 1}),
              ("SPDIF In Phantom Jack", True, {}))
_CON_MASK = [0x0F, 0xFF] + [0] * 22
_PRO_MASK = [0x0F] + [0] * 23
_STATUS = [0x04] + [0] * 23   # a real AE-5 Plus (Playback Default)


def _c(name, type_, value, count=1, min_=0, max_=1, items=(), writable=True, **where):
    spec = {"name": name, "type": type_, "count": count, "min": min_, "max": max_,
            "items": list(items), "writable": writable, "inactive": False, "value": value}
    spec.update(where)
    return spec


def _enum(name, items, value=0):
    return _c(name, ENUM, value, max_=len(items) - 1, items=items)


# dB scales (FakeMixer db_scale()), as a real AE-5 Plus's TLVs: the amps
# -90 dB at 0 in 1 dB steps (AMP_0DB = 0 dB, AMP_MAX = +9 dB), the virtual
# master -99 dB at 0; the EQ bands -24..+24 dB; Wedge Angle's TLV gives its
# degrees as "dB" (20 at 0). Other cards: the same codec, so the same scales
AMP_DB = [-90.0, 1.0, False]
MASTER_DB = [-99.0, 1.0, False]
EQ_DB = [-24.0, 1.0, False]


def _vol(name, value=AMP_0DB, count=2, max_=AMP_MAX, min_=0, db=AMP_DB):
    return _c(name, INT, value if count == 1 else [value] * count, count, min_, max_, db=list(db))


def _sw(name, value=True, count=1):
    return _c(name, BOOL, value if count == 1 else [value] * count, count)


def controls(model, led_strip=True):
    """The control specs (FakeMixer's spec=) of a ca0132 card, in the order
    the driver adds them. `model`: a boards.CA0132_MODELS key. `led_strip`:
    the AE-5's LED strip controls (newer kernels)."""
    if model not in MODELS:
        raise ValueError(f"not a ca0132 model: {model!r} (known: {MODELS})")
    mmio = model != "r3di"                 # use_pci_mmio: every card but the Recon3Di
    out = [
        # desktop_mixer / r3di_mixer
        _vol("Front Playback Volume"), _sw("Front Playback Switch", count=2),
        _vol("Surround Playback Volume"), _sw("Surround Playback Switch", count=2),
        _vol("Center Playback Volume", count=1), _sw("Center Playback Switch"),
        _vol("LFE Playback Volume", count=1), _sw("LFE Playback Switch"),
        _vol("Capture Volume", AMP_MAX), _sw("Capture Switch", count=2),
        _vol("What U Hear Capture Volume"), _sw("What U Hear Capture Switch", count=2),
        # on only when the headphone pin can sense a plug (ca0132_config):
        # off on the AE-5 Plus
        _sw("HP/Speaker Auto Detect Playback Switch", model != "ae5"),
        # the virtual master over Front / Surround / Center / LFE
        _vol("Master Playback Volume", count=1, db=MASTER_DB), _sw("Master Playback Switch"),
    ]
    for fx in OUT_EFFECTS:
        out.append(_sw(f"FX: {fx} Playback Switch", _FX_ON[fx]))
    for fx in IN_EFFECTS:
        if fx == "Echo Cancellation" and mmio:
            continue                       # "Desktop cards break if Echo Cancellation is used"
        out.append(_sw(f"FX: {fx} Capture Switch", _FX_ON[fx]))
    out += [
        _enum("FX: Smart Volume Setting", ("Normal", "Loud", "Night")),
        _enum("FX: Equalizer Preset Switch", EQ_PRESETS),
        _sw("Enable OutFX Playback Switch", True),     # the SBX switch
        _sw("Enable InFX Capture Switch", False),      # CrystalVoice
    ]
    for fx, level in _SLIDERS.items():
        out.append(_c(f"FX: {fx} Playback Volume", INT, level, max_=100))
    out += [
        _c("FX: X-Bass Crossover Playback Volume", INT, 8, min_=1, max_=100),   # 8 = 80 Hz
        _enum("VoiceFX Capture Switch", VOICEFX_PRESETS),
        _enum("Output Select", ("Speakers", "Headphone")),
        _enum("Surround Channel Config", CHANNEL_CONFIG),
        _sw("Full-Range Front Speakers", True), _sw("Full-Range Rear Speakers", True),
        _c("Bass Redirection Crossover", INT, 8, min_=1, max_=100),
        _sw("Bass Redirection", False),
        _enum("Mic Boost Capture Switch", ("0 dB", "10 dB", "20 dB", "30 dB")),
    ]
    if model != "zxr":                     # the ZxR has a mic input only
        out.append(_enum("Input Source", INPUT_SOURCE))
    if model == "ae5" and led_strip:
        out += [_c("AE-5 LED Strip", BYTES, [0] * 300, count=300, max_=0, iface=alsa.IFACE_CARD),
                _c("AE-5 LED Strip Count", INT, 10, min_=1, max_=100, iface=alsa.IFACE_CARD)]
    if model in ("ae5", "ae7"):            # the AE-7 gets the AE-5's names
        out += [_enum("AE-5: Headphone Gain", HP_GAIN), _enum("AE-5: Sound Filter", SOUND_FILTER)]
    if model == "zxr":
        out.append(_sw("ZxR: 600 Ohm Gain", False))
    # tuning controls (ENABLE_TUNING_CONTROLS is on in the source)
    # Wedge Angle starts at 10, below its 20-180 range: the driver stores
    # "30 - 20" and its get doesn't add the 20 back
    out += [_c("Wedge Angle Capture Volume", INT, 10, min_=20, max_=180, db=[20.0, 1.0, False]),
            _c("SVM Level Capture Volume", INT, 74, max_=100)]
    for band in range(10):                 # 0-48 = -24..+24 dB, 24 = 0 dB
        out.append(_c(f"EQ Band{band} Playback Volume", INT, 24, max_=48, db=list(EQ_DB)))
    digital_out = model != "zxr"           # the ZxR's S/PDIF is on its DBPro board
    digital_in = model in ("sbz", "r3d")
    if model == "ae5":                     # its pin config's jacks, as on a real AE-5 Plus
        card = alsa.IFACE_CARD
        for name, plugged, where in _AE5_JACKS:
            out.append(_c(name, BOOL, plugged, writable=False, iface=card, **where))
    if digital_out:
        out += [_c("IEC958 Playback Con Mask", IEC958, list(_CON_MASK), max_=1, writable=False),
                _c("IEC958 Playback Pro Mask", IEC958, list(_PRO_MASK), max_=1, writable=False),
                _c("IEC958 Playback Default", IEC958, list(_STATUS), max_=1),
                _sw("IEC958 Playback Switch", False),
                _sw("IEC958 Default PCM Playback Switch", False)]
    if digital_in:
        out += [_sw("IEC958 Capture Switch", True),
                _c("IEC958 Capture Default", IEC958, list(_STATUS), max_=1, writable=False)]
    # channel maps (iface PCM): the analog PCM's own 6-channel map, then the
    # HD-audio core's for the other PCMs (What U Hear 2, digital 1)
    pcm = alsa.IFACE_PCM
    out.append(_c("Playback Channel Map", INT, [0] * 6, count=6, max_=36, writable=False,
                  iface=pcm, device=0))
    out.append(_c("Capture Channel Map", INT, [0] * 2, count=2, max_=36, writable=False,
                  iface=pcm, device=2))
    if digital_out:
        out.append(_c("Playback Channel Map", INT, [0] * 2, count=2, max_=36, writable=False,
                      iface=pcm, device=1))
    if digital_in:
        out.append(_c("Capture Channel Map", INT, [0] * 2, count=2, max_=36, writable=False,
                      iface=pcm, device=1))
    return out


# PipeWire: a ca0132 card's objects as pw-dump shows an HD-audio card on
# snd_hda_intel with its card profile (ACP), for FakePipeWire.add_card_objects().
# The shape follows a real snd_hda_intel card's nodes; a ca0132 owner's
# pw-dump replaces it. The default profile's nodes: analog out and in (PCM 0).
_CODEC_NAMES = {"sbz": "Sound Blaster Z", "zxr": "Sound Blaster ZxR", "r3d": "Recon3D",
                "r3di": "Recon3Di", "ae5": "Sound BlasterX AE-5", "ae7": "Sound Blaster AE-7"}
_SUBSYS = {"sbz": "11020023", "zxr": "11020033", "r3d": "11020013", "r3di": "1458a016",
           "ae5": "11020051", "ae7": "11020081"}


def _card_props(model, index, card_id, pci):
    short = "HDA Intel PCH" if model == "r3di" else "HDA Creative"
    long_ = f"{short} at 0xfe300000 irq 133"
    return {"alsa.card": index, "alsa.card_name": short, "alsa.driver_name": "snd_hda_intel",
            "alsa.id": card_id, "alsa.long_card_name": long_, "alsa.mixer_name": _CODEC_NAMES[model],
            "alsa.components": f"HDA:11020011,{_SUBSYS[model]},00100918",
            "api.alsa.card": index, "api.alsa.card.longname": long_,
            "api.alsa.card.name": short, "device.bus": "pci",
            "device.bus-path": f"pci-{pci.replace('_', ':', 2)}"}


def pw_objects(model="sbz", index=2, card_id="Creative", pci="0000_07_00.0", digital=False):
    """A ca0132 card's pw-dump objects: its device and default-profile nodes
    (analog sink and source, PCM 0), plus the S/PDIF sink (PCM 1) if
    `digital`. Node names: alsa_output.pci-<pci>.analog-stereo, ..."""
    card = _card_props(model, index, card_id, pci)
    dev = card | {"api.alsa.path": f"hw:{index}", "api.alsa.use-acp": True,
                  "device.name": f"alsa_card.pci-{pci}", "media.class": "Audio/Device",
                  "object.path": f"alsa:acp:{card_id}"}
    out = [{"id": 0, "type": "PipeWire:Interface:Device", "info": {"props": dev}}]
    nodes = [("alsa_output", "analog-stereo", "Audio/Sink", f"front:{index}", 0, "playback"),
             ("alsa_input", "analog-stereo", "Audio/Source", f"front:{index}", 0, "capture")]
    if digital:
        nodes.append(("alsa_output", "iec958-stereo", "Audio/Sink", f"iec958:{index}", 1,
                      "playback"))
    for i, (kind, profile, media, path, pcm, stream) in enumerate(nodes):
        props = card | {"alsa.device": pcm, "alsa.subdevice": 0, "alsa.class": "generic",
                        "alsa.name": "CA0132 Digital" if pcm == 1 else "CA0132 Analog",
                        "api.alsa.path": path, "api.alsa.pcm.card": index,
                        "api.alsa.pcm.stream": stream, "media.class": media,
                        "node.name": f"{kind}.pci-{pci}.{profile}",
                        "object.path": f"alsa:acp:{card_id}:{i}:{stream}"}
        out.append({"id": 0, "type": "PipeWire:Interface:Node", "info": {"props": props}})
    return out


def hdmi_objects(index=0, card_id="HDMI", device=3, pci="0000_0f_00.1"):
    """An HDMI sink on snd_hda_intel (as a real one's props): another card,
    or (card_id = a ca0132 card's id) an HDMI codec on that same card."""
    long_ = "HDA ATI HDMI at 0xfcb20000 irq 229"
    props = {"alsa.card": index, "alsa.card_name": "HDA ATI HDMI", "alsa.device": device,
             "alsa.driver_name": "snd_hda_intel", "alsa.id": card_id,
             "alsa.long_card_name": long_, "alsa.components": "HDA:1002aa01,00aa0100,00100800",
             "api.alsa.card.longname": long_, "api.alsa.card.name": "HDA ATI HDMI",
             "api.alsa.path": f"hdmi:{index},0", "api.alsa.pcm.card": index,
             "api.alsa.pcm.stream": "playback", "media.class": "Audio/Sink",
             "node.name": f"alsa_output.pci-{pci}.hdmi-stereo"}
    return [{"id": 0, "type": "PipeWire:Interface:Node", "info": {"props": props}}]


class FakeCa0132Mixer(FakeMixer):
    """A FakeMixer of a ca0132 card: controls(model), no driver rules (ca0132
    greys nothing out), and the driver's refusals (see above)."""

    def __init__(self, model="sbz", idx=0, led_strip=True, **kw):
        kw.setdefault("driver_rules", False)
        super().__init__(idx, spec=controls(model, led_strip), **kw)
        self.model = model

    def _refused(self, c, value):
        if c.type != alsa.TYPE_ENUMERATED:
            return False
        if isinstance(value, str):
            value = c.items.index(value) if value in c.items else len(c.items)
        limit = 2 if (self.model == "ae7" and c.name == "Input Source") else len(c.items)
        return not 0 <= int(value) < limit

    def set(self, key, value):
        c = self._control(key)
        if self._refused(c, value):
            self._writable(c)
            self.writes.append((c.name, value))   # the write happened; the driver ignored it
            return
        super().set(key, value)
