# SPDX-License-Identifier: GPL-2.0-only
"""Test harness: SbAe9-AudioMon on the shared fake AE-9 (sbae9kit.testing).

setup() must run before anything imports the app. It:
  - points XDG_CONFIG / CACHE / STATE / DATA_HOME at a temp folder (settings,
    the debug log and icons never touch the real ones) and runs Qt offscreen,
  - makes any real subprocess start fail,
  - swaps the app's PipeWire graph (pw-dump), pw-link worker and pw-record
    meters for the kit's fakes, and the driver info for a fixed string,
  - shortens the modelled waits (TIME_SCALE) and the app's SILENT timings.

The fake card is support.PW (reset() makes a fresh one per test).
"""

import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from sbae9kit import testing  # noqa: E402

# Settings, the debug log and icons go to a temp folder from the moment this
# module is imported, so a test that imports the app before setup() can
# never touch the real ones. setup() checks the app took it.
_TMP = testing.isolate("sbae9-audiomon", offscreen=False)

# The driver the kit's card snapshot was taken on (testing.card_info()), as
# core.driver_info() writes it in the debug log
_CARD = testing.card_info()
FAKE_DRIVER = f"snd_hda_codec_creative_ae9 {_CARD['version']} srcversion {_CARD['srcversion']}"
PW = None
# the driver's "Card Model" per ALSA card number (0.13.0+); empty: an older driver
CARD_MODELS = {}
SOUND_ROOT = None   # the fake /sys/class/sound + /proc/asound card detection reads
CONTROLS = None     # the fake ControlWatcher of the window made last
HW_PARAMS = None    # the fake /proc/asound/AE9/pcm0p/sub0/hw_params
_done = False
_poisoned = None    # the guard's message once it tripped: every later setup() refuses too

REAL = {}   # the real classes, before the fakes replace them

# What driver 0.10.0 starts with on the real machine.
DRIVER_STATE = {"Headphone Profile": "Off", "PCM Bit Depth": "24-bit", "Direct Mode Switch": "on",
                "Head Unit Output": "Headphones", "SBX Switch": "off", "Speaker Config": "2.1",
                "FX Surround Switch": "on", "Bass Redirect Switch": "off",
                "Speaker Level Front L Volume": "+0 dB", "Speaker Level Front R Volume": "+0 dB",
                "Speaker Distance Front L": "0 cm", "Speaker Distance Front R": "0 cm",
                "Optical Out Mirror Switch": "off",
                "Voice Clarity Capture Switch": "off", "Acoustic Echo Cancellation Capture Switch": "off",
                "Noise Reduction Capture Switch": "off", "Mic Smart Volume Capture Switch": "off",
                "Mic EQ Capture Enum": "Off", "Voice Morphing Capture Enum": "Neutral",
                "Mic Monitor Playback Switch": "off", "Mic Monitor Used Since Power-up": "off",
                "Headphone Virtualization Switch": "on", "Line Out Virtualization Switch": "off",
                "Card Answering": "on", "Driver Health": "0, 0, 0, 0, 0, 96, 5, 86"}


class _FakeLinker(testing.FakeLinker):
    """The kit's fake runs each command at once: nothing queued to drop."""

    def drop_queued(self):
        pass


class FakeControls:
    """Stands in for driverstate.ControlWatcher: set() is a control changing."""

    def __init__(self, *a, **k):
        global CONTROLS
        CONTROLS = self
        self.error = None
        self.values = dict(DRIVER_STATE)
        self._pending = list(self.values.items())

    def set(self, name, value):
        self.values[name] = value
        self._pending.append((name, value))

    def poll(self):
        out, self._pending = self._pending, []
        return out

    def stop(self):
        pass


def set_stream(text):
    """Write the fake hw_params ("closed" or a format like the kernel's)."""
    with open(HW_PARAMS, "w") as f:
        f.write(text)


OPTICAL_OUT = testing.OPTICAL_OUT     # the separate optical output, hw:AE9,4 (driver 0.12.0)
OPTICAL_HW_PARAMS = None    # the fake /proc/asound/AE9/pcm4p/sub0/hw_params
MIC_HW_PARAMS = None        # the fake /proc/asound/AE9/pcm0c/sub0/hw_params
MODULE_PARAMS = None        # the fake /sys/module/.../parameters
FORMATS = ((testing.SINK, 48000), (testing.OPTICAL_OUT, 48000), (testing.MIC, 96000),
           (testing.WHAT_U_HEAR, 96000), (testing.OPTICAL, 48000), (testing.REAR_RCA, 48000),
           # the live card's names for the same nodes (testing.LIVE_FIXTURE)
           (testing.LIVE_WHAT_U_HEAR, 96000), (testing.LIVE_OPTICAL, 48000),
           (testing.LIVE_REAR_RCA, 48000))


def set_optical_stream(text):
    """Write the optical PCM's fake hw_params ("closed" or "format: S16_LE ...")."""
    with open(OPTICAL_HW_PARAMS, "w") as f:
        f.write(text)


def set_mic_stream(text):
    """Write the mic PCM's fake hw_params ("closed" or "format: ...\nrate: 48000 ...")."""
    with open(MIC_HW_PARAMS, "w") as f:
        f.write(text)


def _add_formats(pw):
    """Give the card's nodes the Format params the real card reports in
    pw-dump (S32LE), and the optical output a level of its own."""
    for name, rate in FORMATS:
        n = pw.node(name)
        if n:
            n["info"]["params"] = {"Format": [
                {"mediaType": "audio", "mediaSubtype": "raw", "format": "S32LE", "rate": rate,
                 "channels": 2, "position": ["FL", "FR"]}]}
    pw.optical_out_db = None
    level_of = pw.level_of

    def with_optical(src_nid):
        o = pw.objects.get(src_nid)
        if o and o["info"]["props"].get("node.name") == OPTICAL_OUT:
            return pw.optical_out_db if pw.optical_out_db is not None else float("-inf")
        return level_of(src_nid)

    pw.level_of = with_optical
    pw._bump()


def kit_which(which):
    """Answer the kit's shutil.which (the driver's commands) with `which`,
    in the kit's boards module only: the real shutil.which stays for every
    other thread and module."""
    from unittest import mock
    from types import SimpleNamespace
    from sbae9kit import boards
    return mock.patch.object(boards, "shutil", SimpleNamespace(which=which))


def kit_run(**answer):
    """Answer the kit's subprocess.run (amixer) with a Mock(**answer), in the
    kit's boards module only. `with kit_run(...) as sp:` sp.run is the Mock."""
    import subprocess
    from unittest import mock
    from types import SimpleNamespace
    from sbae9kit import boards
    return mock.patch.object(boards, "subprocess", SimpleNamespace(
        run=mock.Mock(**answer), SubprocessError=subprocess.SubprocessError))


def _respawning(fake, app_name):
    """The kit's fake meter, plus what capture.Capture does when pw-record
    exits (PipeWire restarted: its node is gone): start it again, so a new
    node with the same name turns up (FakePipeWire.restart())."""

    class Capture(fake):
        def take(self):
            if self.nid not in self._pw.objects:
                self.nid = self._pw.capture_node(self.node_name, self.label, self._names,
                                                 self.passive, app_name)
            return super().take()

    return Capture


def sound_tree(*cards):
    """Point the kit's card detection at fake cards (testing.AE9_CARD, ...;
    none at all for no card). reset() puts the AE-9 back, and no Card Model."""
    root = testing.fake_sound_tree(SOUND_ROOT, cards)
    from audiomon import core
    core.redetect()
    return root


def reset(**card):
    """A fresh fake card for the next test or scenario."""
    global PW
    CARD_MODELS.clear()
    from audiomon import driverstate
    driverstate.LET_GO.clear()          # no card let go of by an earlier test
    # no AE-7 on the fake PCI bus, and no park files (testing.fake_ae7_pci adds them)
    shutil.rmtree(os.path.join(SOUND_ROOT, "sys", "bus", "pci", "devices"), ignore_errors=True)
    shutil.rmtree(os.path.join(SOUND_ROOT, "etc"), ignore_errors=True)
    sound_tree(testing.AE9_CARD)        # card detection finds the AE-9, never the host's cards
    # driver 0.12.0: Rear RCA In and Optical Out too
    PW = testing.FakePipeWire(**dict(dict(rear_rca=True, optical_out=True), **card))
    _add_formats(PW)
    return PW


def current():
    return PW


def setup(offscreen=True, time_scale=0.06, quiet=True):
    """Install the fakes. time_scale 0.06 turns PipeWire's 5 s idle -> suspend
    into 0.3 s; the app's What U Hear grace and SILENT wait shrink to match.
    Runs once per process (every test module calls it)."""
    global _done, _poisoned
    if _poisoned:
        raise RuntimeError(_poisoned)
    if _done:
        return
    global HW_PARAMS, OPTICAL_HW_PARAMS, MIC_HW_PARAMS, MODULE_PARAMS, SOUND_ROOT
    tmp = _TMP
    if offscreen:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    SOUND_ROOT = os.path.join(tmp, "sound")
    testing.block_subprocesses()
    testing.TIME_SCALE = time_scale

    from audiomon import capture, core, driverstate, eventlog, monitor, pipewire
    for path in (core.CONFIG_PATH, core.LOG_PATH):
        if not path.startswith(tmp):
            _poisoned = f"the app's {path} isn't in the test folder: import it after support"
            raise RuntimeError(_poisoned)
    _done = True
    REAL.setdefault("ControlWatcher", driverstate.ControlWatcher)
    driverstate.ControlWatcher = FakeControls
    HW_PARAMS = driverstate.HW_PARAMS = os.path.join(tmp, "hw_params")
    set_stream("closed")
    OPTICAL_HW_PARAMS = driverstate.OPTICAL_HW_PARAMS = os.path.join(tmp, "optical_hw_params")
    set_optical_stream("closed")
    MIC_HW_PARAMS = driverstate.MIC_HW_PARAMS = os.path.join(tmp, "mic_hw_params")
    set_mic_stream("closed")
    from sbae9kit import ae9
    MODULE_PARAMS = ae9.MODULE_PARAMS = os.path.join(tmp, "module_params")
    os.makedirs(MODULE_PARAMS, exist_ok=True)
    for name, value in (("pcm_bits", "24"), ("cap_bits", "24")):   # as on the real card
        with open(os.path.join(MODULE_PARAMS, name), "w") as f:
            f.write(value + "\n")
    REAL.setdefault("Linker", pipewire.Linker)      # for tests of the real command lines
    REAL.setdefault("Capture", capture.Capture)
    REAL.setdefault("Graph", pipewire.Graph)
    pipewire.Graph = current
    pipewire.Linker = lambda graph=None: _FakeLinker(current)
    capture.Capture = _respawning(testing.make_fake_capture(current, core.CHANNEL_MAPS, core.RATE,
                                                            app_name=core.APP_NAME), core.APP_NAME)
    core.driver_info = lambda: FAKE_DRIVER
    from sbae9kit import boards
    REAL.setdefault("read_card_model", boards.read_card_model)   # amixer, for its own tests
    testing.fake_card_models(CARD_MODELS)       # detection never runs amixer in tests
    if time_scale <= 0.1:          # test speed (the demo keeps the real timings)
        monitor.WIRE_GRACE = 0.3
        monitor.SILENT_AFTER = 0.25
        monitor.PW_RESTART_GRACE = 0.5
        monitor.SETTLE = 0.5
    if quiet:
        eventlog.print = lambda *a, **k: None   # the log also echoes to stdout
    reset()
