# SPDX-License-Identifier: GPL-2.0-only
"""The driver's state, read-only: a few of the card's ALSA controls and the
playback stream's format, so the debug log shows what changed just before
a dropout.

Controls are followed with `amixer -c AE9 events` and read with
`amixer cget`. Nothing here ever writes a control (AudioMon is listen-only).
"""

import os
import queue
import re
import subprocess
import threading
import time

from sbae9kit import ae9

from . import core
from .core import child_cmd

# What a dropout is most likely to follow, then the speaker setup that can make
# What U Hear's two sides differ on purpose in DSP mode (names as driver 0.10.0
# has them).
WATCH = ("Direct Mode Switch", "SBX Switch", "PCM Bit Depth", "Speaker Config",
         "Headphone Profile", "Head Unit Output",
         "FX Surround Switch", "Bass Redirect Switch",
         "Speaker Level Front L Volume", "Speaker Level Front R Volume",
         "Speaker Distance Front L", "Speaker Distance Front R",
         "Optical Out Mirror Switch",      # driver 0.12.1+: the optical jack copies the main output
         # driver 0.12.2+: Voice Clarity on the mic, mic monitoring, headphone mode
         "Voice Clarity Capture Switch", "Acoustic Echo Cancellation Capture Switch",
         "Noise Reduction Capture Switch", "Mic Smart Volume Capture Switch",
         "Mic EQ Capture Enum", "Voice Morphing Capture Enum",
         "Mic Monitor Playback Switch",
         "Mic Monitor Used Since Power-up",     # drivers 0.12.3-0.12.6: Voice Clarity broken until power-off (0.12.7 fixes it, always off)
         "Headphone Virtualization Switch", "Line Out Virtualization Switch",
         "Card Answering")      # driver 0.12.9+: off once the card stops answering
CARD_ANSWERING = "Card Answering"

# driver 0.12.11+: one read-only control with 8 counters. Followed with the
# others but logged on its own (see monitor). Its events cover the warning
# counters and the free slots; the two info counters are polled.
HEALTH = "Driver Health"
HEALTH_POLL = 5.0       # seconds between reads for the info counters
HEALTH_FIELDS = (       # (short text, tooltip text, a warning when > 0)
    ("verb timeouts", "verb timeouts: commands the card didn't answer", True),
    ("lost replies", "RIRB replies that never landed", True),
    ("other-codec replies", "RIRB answers from another codec", True),
    ("bad write pointer", "unreadable RIRB write pointer (bus glitch or a failing card)", True),
    ("BDLs kept", "BDLs kept: a stream's DMA engine that wouldn't stop", True),
    ("late replies", "RIRB replies that landed late (grows with traffic, not an alarm)", False),
    ("longest wait", "longest late wait in µs (normally 8 or less)", False),
    ("free router slots", "free router slots for DSP-mode routes (a trend; low below 10, "
                          "-1 until first measured)", False),
    # driver 0.12.17+ (planned): a 9th counter. Older drivers send 8 values,
    # newer ones may send more: AudioMon reads the ones it knows.
    ("late DAC I2C NACKs", "late DAC I2C NACKs: DAC writes the chip didn't acknowledge", True),
)
HEALTH_MIN = 8          # the counters every Driver Health control has (0.12.11+)
SLOTS_LOW = 10

# driver 0.12.13+: ae9-reload writes its PID here while it reloads the driver.
# AudioMon lets go of the card for as long as that reload runs.
RELOAD_NOTICE = ae9.reload_notice_path()
RELOAD = "ae9-reload"           # poll() name for "released" / "reopened"
NOTICE_EVERY = 0.25             # seconds between checks (ae9-reload waits 5 s)
SHORT = {"Direct Mode Switch": "Direct Mode", "SBX Switch": "SBX", "FX Surround Switch": "Surround",
         "Bass Redirect Switch": "Bass Redirect",
         "Speaker Level Front L Volume": "Front L level", "Speaker Level Front R Volume": "Front R level",
         "Speaker Distance Front L": "Front L distance", "Speaker Distance Front R": "Front R distance",
         "Optical Out Mirror Switch": "Optical mirror",
         "Voice Clarity Capture Switch": "Voice Clarity",
         "Acoustic Echo Cancellation Capture Switch": "Echo cancellation",
         "Noise Reduction Capture Switch": "Noise reduction",
         "Mic Smart Volume Capture Switch": "Mic Smart Volume",
         "Mic EQ Capture Enum": "Mic EQ", "Voice Morphing Capture Enum": "Voice morphing",
         "Mic Monitor Playback Switch": "Mic Monitor",
         "Mic Monitor Used Since Power-up": "Mic Monitor used since power-up",
         "Headphone Virtualization Switch": "Headphone virtualization",
         "Line Out Virtualization Switch": "Line Out virtualization",
         "Card Answering": "Card answering"}

# The detected card's files (sbae9kit's detection: the AE-9 now, the AE-7
# later), looked up each time so a card found later or after a reload counts.
# Tests set these to fake files; None = the card's own.
HW_PARAMS = None            # pcm0p: the main playback stream
OPTICAL_HW_PARAMS = None    # pcm4p: the optical output (driver 0.12.0+)
MIC_HW_PARAMS = None        # pcm0c: the mic / line-in
# Polled (never opened) while the card isn't answering, to see the driver reload
RELOAD_PATHS = None


def card_proc():
    """/proc/asound/<the detected card's id> ("AE9" when none is found)."""
    return f"/proc/asound/{core.card_id()}"


def hw_params_path(pcm="pcm0p"):
    """The hw_params file of one of the card's PCMs (or the test's fake)."""
    fake = {"pcm0p": HW_PARAMS, f"pcm{ae9.OPTICAL_OUT[1]}p": OPTICAL_HW_PARAMS,
            "pcm0c": MIC_HW_PARAMS}.get(pcm)
    return fake or f"{card_proc()}/{pcm}/sub0/hw_params"


def reload_paths():
    """The driver's module and the card in /proc/asound: both there = loaded."""
    return RELOAD_PATHS or (ae9.MODULE, card_proc())

# Bits on the optical wire per sample format: S/PDIF carries 24 at most, so the
# optical PCM's S32_LE is 24-bit there; passthrough (AC-3 / DTS) runs as S16_LE.
WIRE_BITS = {"S16LE": 16, "S24LE": 24, "S243LE": 24, "S32LE": 24}

# Native DSD sample formats: the one-bit samples a frame holds per channel
DSD_BITS = {"DSD_U8": 8, "DSD_U16_LE": 16, "DSD_U16_BE": 16, "DSD_U32_LE": 32, "DSD_U32_BE": 32}

_EVENT = re.compile(r"event (\w+): numid=(\d+),iface=\w+,name='(.*)'")
_ITEM = re.compile(r"; Item #(\d+) '(.*)'")
_VALUES = re.compile(r"^\s*: values=(.*)$", re.M)
_INT = re.compile(r"type=INTEGER,.*?min=(-?\d+)")
_DB = re.compile(r"dBscale-min=(-?[\d.]+)dB,step=([\d.]+)dB")
_NUM = re.compile(r"-?\d+(?:\.\d+)?")
_ENV = dict(os.environ, LC_ALL="C")


def parse_health(value):
    """The Driver Health counters from its value text (the 8 of driver
    0.12.11+, plus any later ones AudioMon knows; extra unknown ones are
    dropped), or None."""
    try:
        vals = [int(v) for v in (value or "").split(",")]
    except ValueError:
        return None
    return vals[:len(HEALTH_FIELDS)] if len(vals) >= HEALTH_MIN else None


def health_problems(vals, live_slots=True):
    """[(short text, count)] for the counters that should stay 0 and don't,
    plus the free router slots when they run low. `live_slots`: the driver
    re-measures the slots (the AE-9, every 30 s); on the AE-7 / AE-5 only a
    debug dump does, so a low count there may be old and isn't flagged."""
    out = [(f[0], v) for f, v in zip(HEALTH_FIELDS, vals) if f[2] and v > 0]
    if live_slots and 0 <= vals[7] < SLOTS_LOW:
        out.append(("free router slots", vals[7]))
    return out


def slots_text(value, live_slots=True):
    """The free router slots as shown: the AE-7 / AE-5 measure them only when
    a debug dump reads the driver's state, and keep that count (driver 0.15.1)."""
    if live_slots:
        return "not measured yet" if value < 0 else str(value)
    return ("measured only by a debug dump" if value < 0
            else f"{value} (from the last debug dump, may be old)")


def health_text(vals, live_slots=True):
    """(the health line, a problem?) for the counters, or n/a without them."""
    if vals is None:
        return "Driver health: n/a", False
    problems = health_problems(vals, live_slots)
    head = (" · ".join(f"{n} {t}" if t != "free router slots" else f"{n} free router slots (low)"
                       for t, n in problems) if problems else "OK")
    slots = slots_text(vals[7], live_slots)
    return (f"Driver health: {head} · late replies {vals[5]} (max {vals[6]} µs) · "
            f"free router slots {slots}"), bool(problems)


class ReloadNotice:
    """Whether an ae9-reload is running, by the kit's shared check
    (ae9.reload_notice_active): the notice exists and its PID is alive. A
    stale one (the PID is gone) doesn't count; an empty or unreadable one
    counts for ae9.RELOAD_NOTICE_MAX_S after it was written."""

    def __init__(self, path=None):
        self.path = path or RELOAD_NOTICE

    def active(self, now=None):
        return ae9.reload_notice_active(self.path, now)


def short(name):
    return SHORT.get(name, name)


def parse_event(line):
    """`amixer events` line -> (kind, numid, name), or None."""
    m = _EVENT.search(line)
    return (m.group(1), int(m.group(2)), m.group(3)) if m else None


def parse_cget(text):
    """`amixer cget` output -> the value as text: an enum's item name,
    on/off, a level in dB, a distance in cm, or the number(s). None if
    there's no value line."""
    m = _VALUES.search(text)
    if not m:
        return None
    items = dict(_ITEM.findall(text))
    vals = [items.get(v, v) for v in m.group(1).split(",")]
    i, db = _INT.search(text), _DB.search(text)
    if i and db:
        lo, start, step = int(i.group(1)), float(db.group(1)), float(db.group(2))
        vals = [f"{start + (int(v) - lo) * step:+g} dB" for v in vals]
    elif i and "Distance" in text:
        vals = [f"{v} cm" for v in vals]
    return ", ".join(vals)


def number(value):
    """The number in a control's value text ("+3 dB" -> 3.0), or None."""
    m = _NUM.search(value or "")
    return float(m.group()) if m else None


def rate(stream):
    """The rate in a read_hw_params() summary, Hz, or None."""
    m = re.search(r"(\d+) Hz", stream or "")
    return int(m.group(1)) if m else None


def channels(stream):
    """The channel count in a read_hw_params() summary, or None."""
    m = re.search(r"(\d+) ch", stream or "")
    return int(m.group(1)) if m else None


def voice_clarity_wanted(ds):
    """The driver's rule for routing the voice processor into the mic
    recording (driver 0.12.2): the master on and at least one effect on."""
    if ds.get("Voice Clarity Capture Switch") != "on":
        return False
    return (any(ds.get(n) == "on" for n in ("Acoustic Echo Cancellation Capture Switch",
                                            "Noise Reduction Capture Switch",
                                            "Mic Smart Volume Capture Switch"))
            or ds.get("Mic EQ Capture Enum", "Off") != "Off"
            or ds.get("Voice Morphing Capture Enum", "Neutral") != "Neutral")


def headphone_mode(ds):
    """The DSP's headphone mode (driver 0.12.2): Headphones, Direct Mode off
    and Headphone Virtualization on. A 5.1 source is folded into L/R there,
    and SBX Surround virtualizes."""
    return (ds.get("Head Unit Output") == "Headphones" and ds.get("Direct Mode Switch") == "off"
            and ds.get("Headphone Virtualization Switch") == "on")


def output_jack(ds, dsp=None):
    """Where the main output plays, as text, or None if unknown. `dsp`: the
    stream runs through the DSP (default: Direct Mode off)."""
    if dsp is None:
        dsp = ds.get("Direct Mode Switch") == "off"
    hu = ds.get("Head Unit Output")
    if hu == "Headphones":
        if ds.get("Line Out Virtualization Switch") == "on" and dsp:
            return "RCA out (headphone mix)"
        return "headphones"
    if hu == "Speakers":
        return "RCA out"
    return hu


def capture_bits():
    """The bit depth the card records (the driver's cap_bits), or None."""
    try:
        return int(ae9.module_param("cap_bits"))
    except (TypeError, ValueError):
        return None


def wire_bits(fmt):
    """Bits on the optical wire for a sample format ("S32_LE" or "S32LE"), or None."""
    return WIRE_BITS.get(str(fmt or "").upper().replace("_", ""))


def read_format(path):
    """The sample format of an open PCM ("S32_LE"), or None while it's closed."""
    return read_field(path, "format")


def read_field(path, field):
    """A field of an open PCM's hw_params ("format", "rate"), or None while it's closed."""
    try:
        with open(path) as f:
            m = re.search(rf"^{field}: (\S+)", f.read(), re.M)
    except OSError:
        return None
    return m.group(1) if m else None


def read_stream(path=None):
    """The open playback PCM's hw_params fields ({"format": "S32_LE",
    "rate": "48000", ...}), or None while it's closed (or the card is gone)."""
    try:
        with open(path or hw_params_path()) as f:
            text = f.read()
    except OSError:
        return None
    fields = dict(re.findall(r"^(\w+): (\S+)", text, re.M))
    return fields if "format" in fields else None


def summary(fields):
    """'S32_LE, 2 ch, 48000 Hz, period 1024, buffer 4096' for read_stream()'s fields."""
    parts = [fields["format"]]
    if "channels" in fields:
        parts.append(f"{fields['channels']} ch")
    if "rate" in fields:
        parts.append(f"{fields['rate']} Hz")
    for key, word in (("period_size", "period"), ("buffer_size", "buffer")):
        if key in fields:
            parts.append(f"{word} {fields[key]}")
    return ", ".join(parts)


def read_hw_params(path=None):
    """The open playback stream as 'S32_LE, 2 ch, 48000 Hz, period 1024,
    buffer 4096', or None while it's closed (or the card is gone)."""
    fields = read_stream(path)
    return summary(fields) if fields else None


def dsd_name(fields):
    """"DSD64", "DSD128"... for a native DSD stream's hw_params fields, "DSD"
    when the rate is odd, None for PCM. hw_params counts frames: a DSD frame
    holds 8, 16 or 32 one-bit samples per channel, so the DSD rate is the
    frame rate times those bits (DSD_U32_BE at 88200 Hz = 2.8224 MHz = DSD64)."""
    bits = DSD_BITS.get(str((fields or {}).get("format", "")).upper())
    if not bits:
        return None
    try:
        n = int(fields["rate"]) * bits / 44100
    except (KeyError, ValueError):
        return "DSD"
    return f"DSD{round(n)}" if n >= 32 and abs(n - round(n)) < 0.01 else "DSD"


def direct_stream(fields):
    """(label, detail) for a stream another app opened on the card directly,
    outside PipeWire: ("Native DSD64", "DSD_U32_BE, 2 ch, 88200 Hz, ...") or
    ("Direct playback", "S32_LE, 2 ch, 192000 Hz, ...")."""
    dsd = dsd_name(fields)
    return (f"Native {dsd}" if dsd else "Direct playback"), summary(fields)


# Let go of the card, shared by every ControlWatcher: a view rebuild (a setting,
# a palette) makes a new watcher, which must not open a card the old one let go
# of. {"reload": an ae9-reload, "gone": the driver seen unloaded} while let go;
# empty once the card is opened again.
LET_GO = {}


class ControlWatcher:
    """Follows the watched controls. poll() returns the (name, value) pairs
    seen since the last call: every watched control once at the start (and
    whenever the card comes back), then each change.

    When "Card Answering" (driver 0.12.9+) goes off, it lets go of the card:
    amixer exits and nothing opens the card again until the driver has been
    unloaded and loaded, so `modprobe -r` isn't blocked by AudioMon. Older
    drivers don't have the control: the card counts as answering.

    It also lets go while ae9-reload runs (driver 0.12.13+ writes a notice
    file for that), and opens the card again once the reload is over."""

    def __init__(self, card=None, watch=WATCH):
        self._card = card           # None: the detected card, looked up each time
        self.watch = set(watch) | {HEALTH}
        self.error = None
        self._health = None         # (numid, last value) once the control is seen
        self._health_read = threading.Lock()    # held while _poll_health reads the card
        self.released = False       # let go of the card: it stopped answering, or a reload
        self._reload = False        # ...and it's for an ae9-reload
        self.notice = ReloadNotice()
        self._q = queue.Queue()
        if LET_GO:                  # an earlier watcher let go: stay off the card
            self.released = True
            self._reload = LET_GO["reload"]
            self._q.put((RELOAD, "released") if self._reload else (CARD_ANSWERING, "off"))
        self._stopping = False
        self._proc = None
        threading.Thread(target=self._run, daemon=True).start()
        threading.Thread(target=self._poll_health, daemon=True).start()
        threading.Thread(target=self._watch_notice, daemon=True).start()

    @property
    def card(self):
        return self._card or core.card_id()

    def _watch_notice(self):
        """Let go of the card as soon as an ae9-reload starts."""
        while not self._stopping:
            time.sleep(NOTICE_EVERY)
            if not self.released and self.notice.active():
                self._release_for_reload()

    def _release_for_reload(self):
        self._reload = True
        self.released = True
        LET_GO.update(reload=True, gone=False)
        self._q.put((RELOAD, "released"))
        proc = self._proc
        if proc and proc.poll() is None:
            proc.terminate()
        self._health_read_done()

    def _health_read_done(self):
        """Once let go: wait out a health read that started just before, so
        nothing of ours has the card's control device open after this."""
        with self._health_read:
            pass

    def _poll_health(self):
        """Read Driver Health every few seconds: its late-reply counters change
        all the time, so the driver sends no events for them. The read is
        cached in the driver (no card I/O), and skipped once the card is let go."""
        while not self._stopping:
            time.sleep(HEALTH_POLL)
            with self._health_read:
                h, proc = self._health, self._proc
                if not h or self.released or not proc or proc.poll() is not None:
                    continue
                value = self._cget(h[0])
            if value is not None and value != h[1] and not self.released:
                self._health = (h[0], value)
                self._q.put((HEALTH, value))

    def poll(self):
        out = []
        while not self._q.empty():
            out.append(self._q.get())
        return out

    def _cget(self, numid):
        try:
            r = subprocess.run(child_cmd(["amixer", "-c", self.card, "cget", f"numid={numid}"]),
                               capture_output=True, text=True, timeout=3, env=_ENV)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return parse_cget(r.stdout) if r.returncode == 0 else None

    def _run(self):
        while not self._stopping:
            if not self.released and self.notice.active():
                self._release_for_reload()      # don't even start amixer
            if self.released:
                self._wait_released()
                continue
            try:
                proc = subprocess.Popen(child_cmd(["amixer", "-c", self.card, "events"]),
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        text=True, env=_ENV)
            except FileNotFoundError:
                self.error = "amixer not found (install alsa-utils)"
                return
            self._proc = proc
            if self._stopping:
                proc.terminate()    # stop() came while amixer was starting: it saw the old one
            for line in proc.stdout:
                ev = parse_event(line)
                if self.released or self._stopping:
                    break
                if not ev or ev[2] not in self.watch or ev[0] not in ("add", "value"):
                    continue
                value = self._cget(ev[1])
                if value is None:
                    continue
                if ev[2] == CARD_ANSWERING and value == "off":
                    self.released = True    # before the queue, so poll() sees it with the value
                    LET_GO.update(reload=False, gone=False)
                    self._q.put((ev[2], value))
                    proc.terminate()        # let go of the card's control device
                    self._health_read_done()
                    break
                if ev[2] == HEALTH:
                    self._health = (ev[1], value)
                self._q.put((ev[2], value))
            if proc.poll() is None:
                proc.terminate()    # released while amixer was starting
            proc.wait()
            self._health = None
            if self.released:
                self._wait_released()
            elif not self._stopping:
                time.sleep(3.0)     # no card (or it went away): try again
                if core.card() is None:
                    core.redetect()  # look for a card again

    def _wait_released(self):
        """Hold off the card until it's safe to open it again."""
        if self._reload:
            self._wait_for_reload_notice()
        else:
            self._wait_for_reload()
        if not self._stopping:
            if self._reload:
                self._q.put((RELOAD, "reopened"))
            self._reload = False
            self.released = False
            # Clear LET_GO before looking for the cards again: a changed card
            # list rebuilds the view, and its new watcher must not start let go.
            LET_GO.clear()
            core.redetect()         # the reloaded driver's card (its id can't change, its number can)

    def _wait_for_reload_notice(self):
        """Wait until the ae9-reload is over (its notice gone, or its PID dead),
        then for the module and the card to be there."""
        while not self._stopping and self.notice.active():
            time.sleep(NOTICE_EVERY)
        while not self._stopping and not all(os.path.exists(p) for p in reload_paths()):
            time.sleep(NOTICE_EVERY)
        time.sleep(1.0)             # let the card settle

    def _wait_for_reload(self, every=0.5):
        """Wait, without opening the card, until the driver has gone away and
        come back (its module and the card in /proc/asound). An ae-reload's
        notice counts as gone: a fast reload can unload and load between two
        looks, so follow the notice until the reload is over."""
        gone = LET_GO.get("gone", False)    # an earlier watcher may have seen it go
        while not self._stopping:
            if self.notice.active():
                LET_GO["gone"] = True
                self._wait_for_reload_notice()
                return
            present = all(os.path.exists(p) for p in reload_paths())
            if not present:
                gone = LET_GO["gone"] = True
            elif gone:
                time.sleep(1.0)     # let the new card instance settle
                return
            time.sleep(every)

    def stop(self):
        self._stopping = True
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
