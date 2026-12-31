# SPDX-License-Identifier: GPL-2.0-only
"""sbae9kit.testing: the fake AE-9 both apps test against.

No card, no PipeWire, no real settings: tests run against a fake PipeWire
graph and ALSA mixer built from snapshots of the real card (tools/snapshot_card.py):

    The defaults from kit 0.6.0: the whole card today (DRIVER_VERSION, below):
    fixtures/pw_ae9_live.json       LIVE_FIXTURE: the card profile's device and its
                                    six nodes (Analog Out, Optical Out, Head Unit
                                    Mic / Aux, Rear RCA In, What U Hear, Optical In)
    fixtures/ae9_controls_live.json LIVE_CONTROLS, FakeMixer(): all 76 mixer
                                    controls, in the mode the card was in (DSP
                                    mode, SBX on: set the one a test needs)
    Driver 0.6.8, the defaults before kit 0.6.0, on request:
    fixtures/pw_ae9_stereo.json     FakePipeWire(fixture=FIXTURE): sink + mic
                                    only; the extras come from the old drop-in names
    fixtures/ae9_controls.json      FakeMixer(live=False): driver 0.6.8's 36
                                    controls (CONTROLS)
    fixtures/ae9_card.json          card_info(): version, module options, PCMs

    pipewire   FakePipeWire (graph, ports, links, running / idle / suspended,
               levels, a run() dispatcher for PipeWire commands), FakeLinker
               (pw-link), make_fake_capture (pw-record meters)
    (here)     write_reload_notice / dead_pid: ae9-reload's notice file;
               fake_sound_tree + AE9_CARD, AE7_CARD, ...: cards for detection
               (SBZ_CARD, ZXR_CARD, ...: cards on the kernel's ca0132 driver)
    ca0132     the ca0132 cards' controls (from the kernel source, checked
               against a real AE-5 Plus) and FakeCa0132Mixer (imports
               sbae9kit.mixer, as mixer does)
    ae5        the AE-5 / AE-5 Plus on our driver (0.15.0): FakeAe5Mixer, its
               PipeWire objects, card_info (from an AE-5 Plus, kit 0.7.3)
    ae7        the AE-7 on our driver (0.15.1): FakeAe7Mixer, its PipeWire
               objects, card_info (from a real AE-7, kit 0.9.2)
    mixer      FakeMixer, the card's ALSA controls (control apps only; it
               imports sbae9kit.mixer, so listen-only apps don't import it)

A test harness in each app (tests/support.py) does, before loading the app:

    from sbae9kit import testing
    tmp = testing.isolate("sbae9-audiomon")   # temp XDG folders, Qt offscreen
    testing.block_subprocesses()               # a real command fails the test
    testing.TIME_SCALE = 0.06                  # 5 s waits become 0.3 s

then swaps the app's PipeWire / pw-link / pw-record hooks for the fakes here.
Nothing here imports either app or Qt; numpy is only needed for
make_fake_capture.
"""

import atexit
import os
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures")

# One knob for every wait the fakes (and the apps' tests) model. Real time is
# 1.0; tests usually run at a few percent of it.
TIME_SCALE = 1.0


def scaled(seconds):
    """A real-world duration, at the current TIME_SCALE."""
    return seconds * TIME_SCALE


def fixture_path(name):
    return os.path.join(FIXTURES, name)


def isolate(app_id, offscreen=True):
    """Point XDG_CONFIG_HOME / CACHE / STATE / DATA at a fresh temp folder
    (removed at exit) so settings, logs and icons never touch the real ones.
    Call before the app computes its paths. Returns the temp folder."""
    tmp = tempfile.mkdtemp(prefix=f"{app_id}-tests-")
    atexit.register(shutil.rmtree, tmp, True)
    for var in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME"):
        os.environ[var] = os.path.join(tmp, var.split("_")[1].lower())
    if offscreen:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return tmp


def _no_subprocess(*a, **k):
    raise AssertionError(f"tried to run a real command under the fake AE-9: {a}")


def block_subprocesses():
    """Make subprocess.Popen / run fail the test, so nothing reaches the real
    PipeWire or card. (Apps swap their QProcess uses for fakes themselves.)"""
    subprocess.Popen = _no_subprocess
    subprocess.run = _no_subprocess


def dead_pid():
    """A PID that isn't running (for a stale notice)."""
    pid = 4194304   # above the kernel's pid_max ceiling: never alive
    while os.path.exists(f"/proc/{pid}"):
        pid += 1
    return pid


def write_reload_notice(path, pid=None, age_s=0.0):
    """A fake ae9-reload notice (driver 0.12.13) at `path`. `pid`: None for
    this test process (a live reload), an int (dead_pid() for a stale
    notice), or "" for an empty notice. `age_s` back-dates its mtime (an
    empty notice stops counting after ae9.RELOAD_NOTICE_MAX_S). Remove the
    file to end the reload. Returns `path`."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w") as f:
        f.write("" if pid == "" else f"{os.getpid() if pid is None else pid}\n")
    if age_s:
        t = os.stat(path).st_mtime - age_s
        os.utime(path, (t, t))
    return path


# Cards for fake_sound_tree(): (id, shortname, longname, subsystem vendor:device,
# PCI driver, PCMs). Our driver binds the PCI device itself.
AE9_CARD = ("AE9", "Sound Blaster AE-9", "Creative Labs Sound Blaster AE-9 at 0xfbf04000 irq 44",
            (0x1102, 0x0071), "snd-hda-codec-creative-ae9", ("0p", "0c", "1c", "2c", "3c", "4p"))
AE7_CARD = ("AE7", "Sound Blaster AE-7", "Creative Labs Sound Blaster AE-7 at 0xfc004000 irq 45",
            (0x1102, 0x0081), "snd-hda-codec-creative-ae9", ("0p", "0c", "2c", "4p"))   # driver 0.14: optical out
AE7_INTREE = ("Generic", "HD-Audio Generic", "HD-Audio Generic at 0xfc004000 irq 45",
              (0x1102, 0x0081), "snd_hda_intel", ("0p", "0c"))   # an AE-7 on the in-tree driver
# The AE-5 on our driver (0.15.0; supported from kit 0.7.6), as the
# ae5-port build names it; one model, the name by subsystem (testing.ae5)
AE5_CARD = ("AE5", "Sound BlasterX AE-5", "Creative Labs Sound BlasterX AE-5 at 0xfc504000 irq 44",
            (0x1102, 0x0051), "snd-hda-codec-creative-ae9", ("0p", "0c", "2c", "4p"))
AE5_PLUS_CARD = ("AE5", "Sound BlasterX AE-5 Plus",
                 "Creative Labs Sound BlasterX AE-5 Plus at 0xfc504000 irq 44",
                 (0x1102, 0x0191), "snd-hda-codec-creative-ae9", ("0p", "0c", "2c", "4p"))
# Cards on the kernel's ca0132 driver (boards.find_cards(drivers=("ae", "ca0132"))):
# a 7th field, the card's codecs, each {"name", "subsystem"} (Vendor Id
# 0x11020011 unless "vendor" says otherwise), written to /proc/asound/<id>/codec#N.
# snd_hda_intel names a Creative card "HDA Creative" (id "Creative"); PCMs as
# HD-audio numbers them: 0 analog, 2 What U Hear, 1 digital (S/PDIF), 4 the
# ZxR DBPro's analog in. From the kernel source, not from a card.
SBZ_CARD = ("Creative", "HDA Creative", "HDA Creative at 0xfe300000 irq 133",
            (0x1102, 0x0023), "snd_hda_intel", ("0p", "0c", "1p", "1c", "2c"),
            ({"name": "Sound Blaster Z", "subsystem": 0x11020023},))
ZXR_CARD = ("Creative", "HDA Creative", "HDA Creative at 0xfe300000 irq 133",
            (0x1102, 0x0010), "snd_hda_intel", ("0p", "0c", "1p", "1c", "2c", "4c"),
            ({"name": "Sound Blaster ZxR", "subsystem": 0x11020033},       # the card
             {"name": "CA0132", "subsystem": 0x1102003f}))                 # its DBPro board
R3D_CARD = ("Creative", "HDA Creative", "HDA Creative at 0xfe300000 irq 133",
            (0x1102, 0x0013), "snd_hda_intel", ("0p", "0c", "1p", "1c", "2c"),
            ({"name": "Recon3D", "subsystem": 0x11020013},))
R3DI_CARD = ("PCH", "HDA Intel PCH", "HDA Intel PCH at 0xf7f10000 irq 32",
             (0x1458, 0xa016), "snd_hda_intel", ("0p", "0c", "1p", "2c"),
             ({"name": "Recon3Di", "subsystem": 0x1458a016},))            # on a Gigabyte board
AE5_CA0132 = ("Creative", "HDA Creative", "HDA Creative at 0xfc104000 irq 46",
              (0x1102, 0x0051), "snd_hda_intel", ("0p", "0c", "1p", "2c"),
              ({"name": "Sound BlasterX AE-5", "subsystem": 0x11020051},))
AE7_CA0132 = ("Creative", "HDA Creative", "HDA Creative at 0xfc004000 irq 45",
              (0x1102, 0x0081), "snd_hda_intel", ("0p", "0c", "1p", "2c"),
              ({"name": "Sound Blaster AE-7", "subsystem": 0x11020081},))
HDMI_CARD = ("HDMI", "HDA ATI HDMI", "HDA ATI HDMI at 0xfcb20000 irq 229",
             (0x1002, 0xab28), "snd_hda_intel", ("3p",))
USB_CARD = ("C920", "HD Pro Webcam C920", "HD Pro Webcam C920 at usb-0000:13:00.3-4.3, high speed",
            None, "snd-usb-audio", ("0c",))


def fake_hw_params(root, card_id="AE9", pcm="pcm0p", fmt="S32_LE", rate=48000, channels=2,
                   period=1024, buffer=4096):
    """A PCM opened (or closed, fmt=None) in a fake_sound_tree(): its
    /proc/asound/<id>/<pcm>/sub0/hw_params as the kernel writes it, for
    ae9.pcm_stream() / pcm_format() / pcm_open_at() (kit 0.9.1). A DSD
    stream: fmt="DSD_U32_BE", rate=88200 (DSD64)."""
    sub0 = os.path.join(root, "proc", "asound", card_id, pcm, "sub0")
    os.makedirs(sub0, exist_ok=True)
    text = "closed\n" if fmt is None else (
        f"access: RW_INTERLEAVED\nformat: {fmt}\nsubformat: STD\nchannels: {channels}\n"
        f"rate: {rate} ({rate}/1)\nperiod_size: {period}\nbuffer_size: {buffer}\n")
    with open(os.path.join(sub0, "hw_params"), "w") as f:
        f.write(text)
    return text


def fake_sound_tree(root, cards=(AE9_CARD,), point=True):
    """A fake /sys/class/sound and /proc/asound under `root`, one entry per card
    (cards[i] is card i; None leaves a gap). A card's optional 7th field is
    its codecs (SBZ_CARD): /proc/asound/<id>/codec#N. Two cards with the same
    id get "_1", "_2" ..., as ALSA does. `point`: aim sbae9kit.boards at it
    (boards.ROOT) and forget the cached card. Returns `root`."""
    from .. import boards
    sys_sound = os.path.join(root, "sys", "class", "sound")
    proc = os.path.join(root, "proc", "asound")
    drivers = os.path.join(root, "sys", "bus", "pci", "drivers")
    shutil.rmtree(sys_sound, ignore_errors=True)
    shutil.rmtree(proc, ignore_errors=True)
    os.makedirs(sys_sound)
    os.makedirs(proc)
    listing, listing_ids = [], []
    for i, card in enumerate(cards):
        if card is None:
            continue
        cid, short, longname, sub, driver, pcms = card[:6]
        codecs = card[6] if len(card) > 6 else ()
        taken = {e[0] for e in listing_ids}
        base, n = cid, 0
        while cid in taken:
            n += 1
            cid = f"{base}_{n}"
        listing_ids.append((cid,))
        dev = os.path.join(root, "sys", "devices", f"card{i}-device")
        os.makedirs(dev, exist_ok=True)
        os.makedirs(os.path.join(drivers, driver), exist_ok=True)
        link = os.path.join(dev, "driver")
        if os.path.lexists(link):
            os.remove(link)
        os.symlink(os.path.join(drivers, driver), link)
        if sub:
            for name, val in zip(("subsystem_vendor", "subsystem_device"), sub):
                with open(os.path.join(dev, name), "w") as f:
                    f.write(f"0x{val:04x}\n")
        cdir = os.path.join(sys_sound, f"card{i}")
        os.makedirs(cdir)
        os.symlink(dev, os.path.join(cdir, "device"))
        with open(os.path.join(cdir, "id"), "w") as f:
            f.write(cid + "\n")
        for pcm in pcms:
            os.makedirs(os.path.join(proc, cid, f"pcm{pcm}"), exist_ok=True)
        for n, codec in enumerate(codecs):
            os.makedirs(os.path.join(proc, cid), exist_ok=True)
            with open(os.path.join(proc, cid, f"codec#{n}"), "w") as f:
                f.write(f"Codec: {codec.get('name', 'CA0132')}\nAddress: {n}\n"
                        f"AFG Function Id: 0x1 (unsol 1)\n"
                        f"Vendor Id: 0x{codec.get('vendor', 0x11020011):08x}\n"
                        f"Subsystem Id: 0x{codec['subsystem']:08x}\n"
                        f"Revision Id: 0x100918\n")
        listing.append(f"{i:2d} [{cid:<15}]: {driver} - {short}\n                      {longname}\n")
    with open(os.path.join(proc, "cards"), "w") as f:
        f.write("".join(listing) or "--- no soundcards ---\n")
    if point:
        boards.ROOT = root
        boards.refresh()
    return root


def fake_ae7_pci(root, driver=None, parked=False, slot="0000:07:00.0", point=True):
    """A fake AE-7 PCI device under `root`/sys/bus/pci/devices for
    boards.ae7_waiting(): `driver` bound to it (None: no driver, e.g.
    "snd_hda_intel" or boards.DRIVER), and the driver's AE-7 park files if
    `parked`. `point`: aim sbae9kit.boards at `root`. Returns the device folder."""
    from .. import boards
    dev = os.path.join(root, "sys", "bus", "pci", "devices", slot)
    os.makedirs(dev, exist_ok=True)
    for name, val in zip(("vendor", "device", "subsystem_vendor", "subsystem_device"),
                         boards.AE7_PCI):
        with open(os.path.join(dev, name), "w") as f:
            f.write(f"0x{val:04x}\n")
    link = os.path.join(dev, "driver")
    if os.path.lexists(link):
        os.remove(link)
    if driver:
        target = os.path.join(root, "sys", "bus", "pci", "drivers", driver)
        os.makedirs(target, exist_ok=True)
        os.symlink(target, link)
    for f in boards.AE7_PARK_FILES:
        path = os.path.join(root, f)
        if parked:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").close()
        elif os.path.exists(path):
            os.remove(path)
    if point:
        boards.ROOT = root
    return dev


def fake_opt_in(root, key, on=True, firmware=True):
    """Under `root`: model `key`'s ("ae7", "ae5") opt-in file if `on`, and
    the DSP firmware (both images in lib/firmware/creative-ae9/) if
    `firmware`, for boards.waiting()'s "firmware" state (kit 0.9.2)."""
    from .. import boards
    for rel, want in ((boards.OPT_IN_FILES[key][0], on),
                      *((os.path.join(boards.FIRMWARE_DIRS[0], f), firmware)
                        for f in boards.FIRMWARE_FILES)):
        path = os.path.join(root, rel)
        if want:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").close()
        elif os.path.exists(path):
            os.remove(path)


_REAL_READ_CARD_MODEL = []


def fake_card_models(models=None):
    """Make boards.read_card_model() answer from `models` ({ALSA card number:
    "Sound Blaster AE-9"}) instead of running amixer, so detect_cards() and
    card_models() see what a test says. Returns that dict: change it as the
    test goes. Undo with real_card_models()."""
    from .. import boards
    models = {} if models is None else models
    if not _REAL_READ_CARD_MODEL:
        _REAL_READ_CARD_MODEL.append(boards.read_card_model)
    boards.read_card_model = lambda index: models.get(index)
    return models


def real_card_models():
    """Undo fake_card_models(): boards.read_card_model() runs amixer again."""
    from .. import boards
    if _REAL_READ_CARD_MODEL:
        boards.read_card_model = _REAL_READ_CARD_MODEL.pop()


from .pipewire import (  # noqa: E402,F401
    FakeLinker, FakePipeWire, make_fake_capture,
    MIC, MIC_DESC, OPTICAL, OPTICAL_OUT, REAR_RCA, SINK, WHAT_U_HEAR, WUH_OFFSET_DB,
    FIXTURE, LIVE_FIXTURE, LIVE_OPTICAL, LIVE_REAR_RCA, LIVE_WHAT_U_HEAR,
)


def card_info():
    """The snapshot's driver facts: {"version", "srcversion", "params", "pcms"}."""
    import json
    with open(fixture_path("ae9_card.json")) as f:
        return json.load(f)


DRIVER_VERSION = "0.15.2"   # the driver the live fixtures (LIVE_*) match
# Kit 0.9.3: ae9_card.json and pw_ae9_live.json re-snapshotted on the released
# 0.15.2 (2026-12-30, idle, DSP mode; the Rear RCA node, which an app's level
# meter had open, set back to suspended without its running-only props, and the
# meter's links dropped). Its controls are the 0.14.2 snapshot's exactly (names,
# types, ranges, items, dB scales); only the card's state differed (Master,
# which head unit jack was plugged), so ae9_controls_live.json stays as it was.
# Re-snapshotted on the released 0.14.2 (kit 0.8.2, 2026-12-21), with the
# card's dB scales. Before that: taken on 0.13.1 and checked against 0.14.1
# (2026-12-15): the same
# controls, types, ranges and items; only the card's state differed. Kit
# 0.4.9 added the second Playback Channel Map (device 0) from 0.14.1. The
# fake's EQ rule follows 0.14.0 on (FakeMixer eq_alone).
# Checked against 0.15.0-rc1 (2026-12-20, unreleased): the same 76 controls,
# types, ranges and items (the real card lists that Channel Map first), so
# not swapped. The released 0.15.0 and 0.15.1 have no AE-9 control changes
# (the driver's git, via SBAE9), so the 0.14.2 snapshot stands (and on 0.15.2).
