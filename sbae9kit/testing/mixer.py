# SPDX-License-Identifier: GPL-2.0-only
"""FakeMixer: the AE-9's ALSA mixer controls, for control apps' tests.

Stands in for sbae9kit.mixer.Mixer. It starts from a snapshot of the real
card's controls (names, types, ranges, enum items, values and inactive
flags): by default the whole card as the driver has it today
(LIVE_CONTROLS, 76 controls on testing.DRIVER_VERSION, with the driver's
Direct Mode / SBX rule); with FakeMixer(live=False), driver 0.6.8's 36
(CONTROLS), the default before kit 0.6.0. It behaves like the real thing
as far as an app can see: writes are logged and come back as change events
through a pipe, changes made "elsewhere" (the head-unit knob, alsamixer, the
driver) arrive the same way, and inactive controls still read and write.

Listen-only apps (SbAe9-AudioMon) don't use this: it imports sbae9kit.mixer.
"""

import errno
import json
import os

from .. import mixer as alsa
from . import fixture_path


CONTROLS = "ae9_controls.json"                # driver 0.6.8: FakeMixer(live=False)
LIVE_CONTROLS = "ae9_controls_live.json"      # the whole card today (testing.DRIVER_VERSION):
                                              # FakeMixer(), the default from kit 0.6.0


def load_controls(name=CONTROLS):
    with open(fixture_path(name)) as f:
        return json.load(f)


# The driver's rule for its DSP controls (creative_ae9_fx.c, fx_update_active()
# and fx_eq_path(), as in Windows): Direct Mode off makes SBX and the speaker
# controls usable; SBX on (with Direct Mode off) makes the effects usable. The
# EQ (switch, bands, pre-gain, preset) needs Direct Mode off and SBX on or,
# from driver 0.14.0 (both boards' EQ_ALONE), Scout Mode off (`eq_alone`).
# The rest are inactive: greyed out, writes kept for later. SBX itself is locked
# while Direct Mode is on: a write is refused and the value snaps back.
# Driver 0.15.3 (kit 0.10.0, the default: greys=False) greys nothing: alsactl
# store wrote greyed controls as inactive and restore skipped them, so effects
# saved in Direct Mode were lost at each reboot. Every control stays active and
# an app works out what's heard itself (EQ heard: Direct Mode off and SBX on or
# Scout Mode off). The AE-9 then keeps an SBX write in Direct Mode (nothing is
# sent until Direct Mode goes off; sbx_lock=False); the AE-7 and AE-5 keep the
# lock (sbx_lock=True). greys=True: the drivers before 0.15.3.
ANSWERING = "Card Answering"
DIRECT = "Direct Mode Switch"
SBX = "SBX Switch"
SCOUT = "Scout Mode Switch"
EQ_PREFIXES = ("EQ ",)
SPEAKER_PREFIXES = ("Speaker Config", "Bass Redirect ", "Speaker Level ", "Speaker Distance ",
                    "Headphone Profile")
EFFECT_PREFIXES = ("FX ", "Scout Mode ")

# What a write does to other controls (kit 0.9.1), from the released driver
# 0.15.1 (creative_ae9_fx.c, fx_put(), fx_scout(), hp_virt_put(); the AE-5
# and AE-7 share it). With driver_rules on:
#  - "EQ Preset" copies its curve into the pre-gain and the ten bands
#    (EQ_PRESETS, 0.1 dB, shown in whole dB as the driver rounds them) and
#    sends a VALUE event for every other DSP control, even when the item is
#    the same one again (the driver reports a change for every preset write).
#  - "Scout Mode Switch" on saves Smart Volume (switch, level, mode), the EQ
#    Switch and the EQ values, then sets Smart Volume on at 90 in mode 0, the
#    EQ on with EQ_SCOUT; off puts the saved ones back. Then the same events.
#  - "Headphone Virtualization Switch" stays on where the board can't turn it
#    off (the AE-5 and AE-7: hp_virt_off=False): a write of off changes
#    nothing and a VALUE event makes mixers snap back.
# Always, as the kernel does: a write to a read-only control fails with EPERM,
# and a write that changes nothing sends no event.
EQ_PRESET = "EQ Preset"
EQ_SWITCH = "EQ Switch"
EQ_VALUES = ("EQ Pre-gain Volume", "EQ 31Hz Volume", "EQ 62Hz Volume", "EQ 125Hz Volume",
             "EQ 250Hz Volume", "EQ 500Hz Volume", "EQ 1kHz Volume", "EQ 2kHz Volume",
             "EQ 4kHz Volume", "EQ 8kHz Volume", "EQ 16kHz Volume")
EQ_PRESETS = {    # 0.1 dB: pre-gain, 31 Hz ... 16 kHz
    "Acoustic": (0, 0, 0, 20, 0, 0, 25, 20, 20, 20, 30),
    "Cinema": (0, 0, 0, 0, 0, 20, 30, 0, 0, 10, 10),
    "Classical": (0, 0, 0, 15, 20, 10, 30, 10, 0, 30, 30),
    "Concert": (0, 0, 0, 0, 0, 0, 0, 0, -10, 30, -50),
    "Country": (0, 0, 0, 0, 0, 20, 25, 25, 20, 30, 30),
    "Dance": (0, 0, 0, 10, 15, 5, 15, 20, 10, 25, 25),
    "Flat": (0,) * 11,
    "Gaming": (0, 0, 0, 30, -20, 0, 30, 0, 0, 30, 20),
    "Hip Hop": (0, 0, 0, 20, 25, 15, 25, 0, -25, -10, -15),
    "Jazz": (0, 0, 0, 0, 25, 25, 30, 10, 10, 30, 30),
    "Night": (0, 0, 0, 0, 0, 0, 0, 0, -10, 30, -50),
    "Pop": (-10, 17, 26, 21, 27, 7, 34, 12, 56, 60, 52),
    "R&B": (0, 0, 0, 0, -15, 25, 15, 20, 0, 20, 10),
    "Rock": (0, 0, 0, 20, 10, 0, 30, 10, -10, 30, 30),
    "Stadium": (0, 39, 57, 43, 30, 36, 35, 33, 40, 60, 68),
    "Vocal": (0, 0, 0, -15, -5, 30, 30, 30, 0, 0, 10),
    "Project CARS": (0,) * 11, "Racing": (0,) * 11, "Rocket League": (0,) * 11,
    "RPG": (0,) * 11,
}
EQ_SCOUT = (0, 20, 30, 30, -20, -20, 0, 30, 40, 30, 20)
SMART_VOLUME = ("FX Smart Volume Switch", "FX Smart Volume Volume", "FX Smart Volume Mode")
SCOUT_SMART_VOLUME = (True, 90, 0)
HP_VIRT = "Headphone Virtualization Switch"
HU_OUTPUT = "Head Unit Output"            # Speakers / Headphones
HU_AUTO = "Head Unit Auto Switch"
HU_PHONES = "Head Unit 3.5mm Phones Plugged"


def eq_step(tenths):
    """A 0.1 dB EQ value as the band control shows it (0-24, 12 = 0 dB): whole
    dB, halves away from zero, as the driver's DIV_ROUND_CLOSEST."""
    db = (abs(tenths) + 5) // 10
    return 12 + (db if tenths >= 0 else -db)


def dsp_stage(name):
    """Which stage of the rule gates a control: "sbx" (Direct Mode off),
    "effects" (and SBX on), "eq" (and SBX on, or Scout Mode off with
    eq_alone), or None (not gated)."""
    if name == SBX or name.startswith(SPEAKER_PREFIXES):
        return "sbx"
    if name.startswith(EQ_PREFIXES):
        return "eq"
    if name.startswith(EFFECT_PREFIXES):
        return "effects"
    return None


class FakeMixer:
    """Same API as sbae9kit.mixer.Mixer, plus test helpers. Writes are in
    .writes; FakeMixer.last is the newest one (apps make their own)."""
    last = None

    def __init__(self, idx=0, spec=None, driver_rules=None, live=True, eq_alone=True,
                 hp_virt_off=True, greys=False, sbx_lock=None):
        """`live`: the whole card as the driver has it today (LIVE_CONTROLS),
        the default from kit 0.6.0; False for the 0.6.8 snapshot (CONTROLS).
        `driver_rules`:
        follow the driver's Direct Mode / SBX rule for inactive flags (above);
        on by default with `live` (driver 0.12.13 on has the rule), off
        otherwise (driver 0.6.8 never greyed anything out). `eq_alone`: the
        EQ works with SBX off unless Scout Mode is on (driver 0.14.0 on);
        False for the older rule (EQ only with SBX on). `hp_virt_off`: the
        board can turn Headphone Virtualization off (the AE-9); False for the
        AE-5 and AE-7, where it stays on (kit 0.9.1). `greys` (kit 0.10.0):
        True for the drivers before 0.15.3, which grey the DSP controls out
        by Direct Mode / SBX / Scout Mode; False (the default, driver 0.15.3)
        leaves every control active, the snapshot's flags too. `sbx_lock`: SBX
        is refused in Direct Mode (snaps back); None: as `greys` (the AE-9:
        locked before 0.15.3, kept from 0.15.3); FakeAe5Mixer / FakeAe7Mixer
        pass True."""
        self.card_index = idx
        self.driver_rules = live if driver_rules is None else driver_rules
        self.eq_alone = eq_alone
        self.hp_virt_off = hp_virt_off
        self.greys = bool(greys)
        self.sbx_lock = self.greys if sbx_lock is None else bool(sbx_lock)
        self._scout_saved = None   # what Scout Mode on put aside (kit 0.9.1)
        # values: {name: value} of the controls in .controls; extra_values:
        # {numid: value} of the others that share a name (see mixer.by_name)
        self.by_numid, self.values, self.extra_values = {}, {}, {}
        self.db = {}             # {numid: DbScale}, from a spec's "db"
        specs = spec or load_controls(LIVE_CONTROLS if live else CONTROLS)
        for i, s in enumerate(specs):
            c = alsa.Control(numid=s.get("numid", i + 1), name=s["name"], type=s["type"],
                             count=s["count"], min=s["min"], max=s["max"], items=list(s["items"]),
                             inactive=bool(s.get("inactive", False)),
                             writable=s.get("writable", True),
                             iface=s.get("iface", alsa.IFACE_MIXER), device=s.get("device", 0),
                             subdevice=s.get("subdevice", 0), index=s.get("index", 0))
            self.by_numid[c.numid] = c
            if s.get("db"):                 # [min_db, step_db, mute]: db_scale() (kit 0.7.7)
                self.db[c.numid] = alsa.DbScale(*s["db"])
        self.controls = alsa.by_name(self.by_numid.values())
        if self.driver_rules and not self.greys:     # driver 0.15.3: nothing greyed
            for c in self.by_numid.values():
                if dsp_stage(c.name):
                    c.inactive = False
        for s, c in zip(specs, self.by_numid.values()):
            if self.controls[c.name] is c:
                self.values[c.name] = s["value"]
            else:
                self.extra_values[c.numid] = s["value"]
        self.writes = []
        self._events = []
        self._r, self._w = os.pipe()
        os.set_blocking(self._r, False)
        os.set_blocking(self._w, False)   # a test that never reads events mustn't hang
        self.lost = False        # lose_card() / reload_card(): calls raise CardLost
        self.card_back = False   # reload_card(): the card is back (for a fake ae9.card_present)
        self.answering = True    # stop_answering(): writes fail with a plain ENODEV
        self.closed = False      # close(): calls fail as the real mixer's do (kit 0.7.0)
        FakeMixer.last = self

    # sbae9kit.mixer.Mixer API: a control is a name, a numid or a Control
    def _control(self, key):
        return alsa.resolve(self.controls, self.by_numid, key)

    def _value(self, c):
        return self.values[c.name] if self.controls[c.name] is c else self.extra_values[c.numid]

    def has(self, key):
        try:
            self._control(key)
            return True
        except (KeyError, TypeError):
            return False

    def named(self, name):
        return sorted((c for c in self.by_numid.values() if c.name == name), key=lambda c: c.numid)

    def _live(self):
        if self.lost:
            raise alsa.CardLost(self.card_index)
        if self.closed:
            raise alsa.AlsaError(errno.ENODEV, f"hw:{self.card_index}: mixer closed")

    def _writable(self, c):
        self._live()
        if not c.writable:   # as the kernel: a read-only control refuses (kit 0.9.1)
            raise alsa.AlsaError(errno.EPERM, f"write {c.name}")
        if not self.answering:
            raise alsa.AlsaError(errno.ENODEV, f"write {c.name}")

    def get(self, key):
        """As the real get(): channel 0 of a control with several (an int,
        bool or enum index); get_all() has every channel."""
        self._live()
        c = self._control(key)
        if c.type == alsa.TYPE_IEC958:
            # what the real get() reads: the integer view of the value, i.e.
            # the status bytes as a little-endian long (AES0 for the usual 4 / 6)
            return int.from_bytes(bytes(self._value(c))[:8], "little", signed=True)
        value = self._value(c)
        if isinstance(value, (list, tuple)):
            value = value[0] if value else 0
            return bool(value) if c.type == alsa.TYPE_BOOLEAN else value
        return value

    def get_all(self, key):
        """Test helper: every channel's value, as a list (one item for a
        single-channel control). The real Mixer has no such call."""
        self._live()
        c = self._control(key)
        value = self._value(c)
        return list(value) if isinstance(value, (list, tuple)) else [value]

    def set(self, key, value):
        c = self._control(key)
        self._writable(c)
        name = c.name
        if c.type not in (alsa.TYPE_BOOLEAN, alsa.TYPE_INTEGER, alsa.TYPE_ENUMERATED):
            raise TypeError(f"{name}: set() writes booleans, integers and enums"
                            + (", use set_iec958()" if c.type == alsa.TYPE_IEC958 else "")
                            + (", use set_bytes()" if c.type == alsa.TYPE_BYTES else ""))
        if c.type == alsa.TYPE_ENUMERATED and isinstance(value, str):
            value = c.items.index(value)
        if c.type == alsa.TYPE_BOOLEAN:
            value = bool(value)
        self.writes.append((name, value))
        if c.type == alsa.TYPE_ENUMERATED and not 0 <= int(value) < len(c.items):
            # the driver refuses an item past the list, changing nothing
            # (every enum from driver 0.14.2; the real set() raises the same)
            raise alsa.AlsaError(errno.EINVAL, f"write {name}")
        if c.type == alsa.TYPE_INTEGER:
            value = max(c.min, min(c.max, int(round(value))))   # as the real set() clamps
        if isinstance(self._value(c), (list, tuple)):
            value = [value] * len(self._value(c))               # every channel, as the real one
        if self.controls[name] is not c:   # a same-name extra: no driver rules apply
            if self.extra_values[c.numid] != value:
                self.extra_values[c.numid] = value
                self._event(c.numid, alsa.EVENT_MASK_VALUE)
            return
        self._put(name, value)

    def _put(self, name, value):
        """A write that reached the driver: its rules, then the value."""
        c = self.controls[name]
        if (self.driver_rules and self.sbx_lock and name == SBX and self._direct()
                and bool(value) != bool(self.values[name])):
            self._event(c.numid, alsa.EVENT_MASK_VALUE)   # locked: refused, mixers snap back
            return
        if self.driver_rules and name == HP_VIRT and not self.hp_virt_off:
            if not value:
                self._event(c.numid, alsa.EVENT_MASK_VALUE)   # stays on: mixers snap back
            return
        if self.driver_rules and name == EQ_PRESET:
            self._store(name, value)            # a change every time, as the driver says
            return
        if value == self.values[name]:
            return                              # no change: the kernel sends no event
        self._store(name, value)

    def get_iec958(self, key):
        self._live()
        return bytes(self._value(self._control(key)))

    def set_iec958(self, key, status):
        c = self._control(key)
        self._writable(c)
        status = bytes(status)[:24]
        self.writes.append((c.name, status))
        value = status + bytes(self._value(c))[len(status):]
        if value == bytes(self._value(c)):
            return                              # no change: no event
        if self.controls[c.name] is c:
            self._store(c.name, value)
        else:
            self.extra_values[c.numid] = value
            self._event(c.numid, alsa.EVENT_MASK_VALUE)

    def get_bytes(self, key):
        """A bytes control's value, as the real get_bytes() (kit 0.7.7)."""
        self._live()
        c = self._control(key)
        if c.type != alsa.TYPE_BYTES:
            raise TypeError(f"{c.name}: get_bytes() reads bytes controls")
        return bytes(self._value(c))

    def set_bytes(self, key, data):
        """As the real set_bytes(): the data's bytes from the first, the rest
        kept; longer than the control is a ValueError. .writes logs
        (name, bytes) as set_iec958 does (kit 0.7.7)."""
        c = self._control(key)
        self._writable(c)
        if c.type != alsa.TYPE_BYTES:
            raise TypeError(f"{c.name}: set_bytes() writes bytes controls")
        data = bytes(data)
        if len(data) > c.count:
            raise ValueError(f"{c.name}: {len(data)} bytes, the control holds {c.count}")
        self.writes.append((c.name, data))
        value = list(data) + list(self._value(c))[len(data):]
        if value == list(self._value(c)):
            return                              # no change: no event
        if self.controls[c.name] is c:
            self._store(c.name, value)
        else:
            self.extra_values[c.numid] = value
            self._event(c.numid, alsa.EVENT_MASK_VALUE)

    def db_scale(self, key):
        """The control's DbScale (min_db, step_db, mute) or None, from its
        spec's "db" (kit 0.7.7)."""
        self._live()
        return self.db.get(self._control(key).numid)

    def subscribe(self):
        self._live()
        return self._r

    def read_events(self):
        if self.lost and not self._events:
            self.close()   # the real mixer lets go of the card: stop watching the fd
            raise alsa.CardLost(self.card_index)
        if self.closed:
            self._live()
        try:
            while os.read(self._r, 4096):
                pass
        except BlockingIOError:
            pass
        ev, self._events = self._events, []
        if self.lost:
            self._wake()   # as the real fd: once the card is gone it stays ready (poll: error)
        return ev

    def rescan(self):
        self._live()

    def refresh_info(self, numid):
        self._live()
        return self.by_numid.get(numid)

    def close(self):
        """As the real one: safe to call twice; get / set / subscribe /
        read_events / rescan / refresh_info then raise AlsaError(ENODEV)
        ("mixer closed"), or CardLost if the card was lost; has() and
        named() still answer."""
        self.closed = True
        for fd in (self._r, self._w):
            try:
                os.close(fd)
            except OSError:
                pass

    # test helpers: the card going away
    def lose_card(self):
        """The card is gone (unplugged, unbound, driver unloaded): the fd
        turns readable and stays so until the mixer is closed, as the real
        one does; read_events() hands over what was pending and then
        raises CardLost (and closes, as the real mixer lets go), and every
        other call raises CardLost. has() and named() still answer."""
        self.lost = True
        self.card_back = False
        self._wake()

    def reload_card(self):
        """As lose_card(), and the card is back at once: .card_back is True
        (patch ae9.card_present with it), and a new FakeMixer is the reloaded
        card. This one stays lost: a lost mixer never reopens."""
        self.lose_card()
        self.card_back = True

    def stop_answering(self, stopped=True):
        """The card is there but its codecs stopped answering (driver
        0.12.8 on): writes raise a plain AlsaError(ENODEV), not CardLost,
        and "Card Answering" (if the card has it) goes off. stopped=False
        undoes it."""
        self.answering = not stopped
        if self.has(ANSWERING) and self.values.get(ANSWERING) != self.answering:
            self._store(ANSWERING, self.answering)

    # test helpers
    def _event(self, numid, mask):
        self._events.append((numid, mask))
        self._wake()

    def _wake(self):
        try:
            os.write(self._w, b"x")   # wakes the fd; read_events() reads self._events
        except BlockingIOError:
            pass                      # the pipe is full, so the fd is readable anyway
        except OSError:
            pass                      # closed

    def _store(self, name, value):
        self.values[name] = value
        self._event(self.controls[name].numid, alsa.EVENT_MASK_VALUE)
        if not self.driver_rules:
            return
        if name == EQ_PRESET:
            self._preset(value)
        elif name == SCOUT:
            self._scout(bool(value))
        if name in (DIRECT, SBX, SCOUT):
            self.apply_driver_rules()
        if name in (EQ_PRESET, SCOUT):
            self._notify_others(name)

    def _eq_values(self):
        return [self.values[n] for n in EQ_VALUES if n in self.values]

    def _set_eq(self, steps):
        for n, v in zip(EQ_VALUES, steps):
            if n in self.values:
                self.values[n] = v

    def _preset(self, index):
        """EQ Preset's curve into the pre-gain and the bands (by item name, so
        an older driver's order works too; an unknown name changes none)."""
        items = self.controls[EQ_PRESET].items
        curve = EQ_PRESETS.get(items[index]) if 0 <= index < len(items) else None
        if curve:
            self._set_eq(eq_step(t) for t in curve)

    def _scout(self, on):
        if on:
            self._scout_saved = ([self.values.get(n) for n in SMART_VOLUME],
                                 self.values.get(EQ_SWITCH), self._eq_values())
            for n, v in zip(SMART_VOLUME, SCOUT_SMART_VOLUME):
                if n in self.values:
                    self.values[n] = v
            if EQ_SWITCH in self.values:
                self.values[EQ_SWITCH] = True
            self._set_eq(eq_step(t) for t in EQ_SCOUT)
        elif self._scout_saved:
            sv, eq_on, eq = self._scout_saved
            for n, v in zip(SMART_VOLUME, sv):
                if n in self.values:
                    self.values[n] = v
            if EQ_SWITCH in self.values:
                self.values[EQ_SWITCH] = eq_on
            self._set_eq(eq)
            self._scout_saved = None

    def _notify_others(self, name):
        """A VALUE event for every other DSP control (fx_notify_others)."""
        for c in sorted(self.controls.values(), key=lambda c: c.numid):
            if c.name != name and (c.name == DIRECT or dsp_stage(c.name)):
                self._event(c.numid, alsa.EVENT_MASK_VALUE)

    def _direct(self):
        return bool(self.values.get(DIRECT, False))

    def apply_driver_rules(self):
        """Set every gated control's inactive flag from Direct Mode and SBX, as
        the driver does; an INFO event for each one that changes."""
        ok = self.heard() if self.greys else {"sbx": True, "effects": True, "eq": True}
        for c in sorted(self.controls.values(), key=lambda c: c.numid):
            stage = dsp_stage(c.name)
            if stage is None:
                continue
            inactive = not ok[stage]
            if c.inactive != inactive:
                c.inactive = inactive
                self._event(c.numid, alsa.EVENT_MASK_INFO)

    def heard(self):
        """Which DSP stages are in the path now, by the driver's rule (above),
        whether or not the driver greys the rest: {"sbx", "effects", "eq"}."""
        sbx_ok = not self._direct()
        fx_ok = sbx_ok and bool(self.values.get(SBX, False))
        return {"sbx": sbx_ok, "effects": fx_ok,
                "eq": fx_ok or (sbx_ok and self.eq_alone and not self.values.get(SCOUT, False))}

    def dsp_mode(self, sbx=None):
        """Direct Mode off, from outside (head unit, alsamixer), and optionally
        SBX on / off: the DSP controls come alive as on the real card."""
        self.external(DIRECT, False)
        if sbx is not None:
            self.external(SBX, bool(sbx))

    def direct_mode(self, sbx=None):
        """Direct Mode on, from outside, with SBX set first if `sbx` is given
        (SBX is locked once Direct Mode is on, before 0.15.3 and on the AE-7 / AE-5):
        the DSP controls grey out with greys=True, as drivers before 0.15.3 do. The snapshot holds whatever mode the card was in, so a
        test that needs a mode sets it with this or dsp_mode()."""
        if sbx is not None:
            self.external(DIRECT, False)
            self.external(SBX, bool(sbx))
        self.external(DIRECT, True)

    def external(self, name, value):
        """A change made outside the app (head-unit knob, alsamixer, the
        driver). Read-only controls too (a plug, Driver Health). The driver's
        rules apply as to an app's write; no change sends no event."""
        c = self.controls[name]
        if c.type == alsa.TYPE_ENUMERATED and isinstance(value, str):
            value = c.items.index(value)
        self._put(name, value)

    def plug(self, name=HU_PHONES, plugged=True):
        """A jack's plug going in (or out, plugged=False), as the card reports
        it: the read-only plug control changes. On the head unit's 3.5 mm
        headphone jack, with "Head Unit Auto Switch" on, the driver then
        switches "Head Unit Output" to the headphones (back to the speakers
        on unplugging), as it does once the plug has held still (kit 0.9.1)."""
        if bool(self.values[name]) == bool(plugged):
            return
        self._store(name, bool(plugged))
        if (self.driver_rules and name == HU_PHONES and self.values.get(HU_AUTO)
                and HU_OUTPUT in self.values):
            want = 1 if plugged else 0
            if self.values[HU_OUTPUT] != want:
                self._store(HU_OUTPUT, want)

    def set_inactive(self, name, inactive=True):
        """The driver greys a control out (or back in), e.g. the effects with
        SBX off. It keeps its value; apps get an INFO event."""
        c = self.controls[name]
        c.inactive = bool(inactive)
        self._event(c.numid, alsa.EVENT_MASK_INFO)

    def set_items(self, name, items):
        """Swap an enum's items (e.g. the old driver's EQ preset order)."""
        cur = self.controls[name].items[self.values[name]]
        self.controls[name].items = list(items)
        self.values[name] = items.index(cur) if cur in items else 0

    def _add(self, name, value, **kw):
        """Add a control, or replace one the snapshot already has (same numid)."""
        old = self.controls.get(name)
        numid = old.numid if old else max(self.by_numid, default=0) + 1
        c = alsa.Control(numid=numid, name=name, count=1, writable=kw.pop("writable", True), **kw)
        self.controls[name] = c
        self.by_numid[numid] = c
        self.values[name] = value
        return c

    def add_bool(self, name, value=True, writable=True):
        """A switch, added or replaced (e.g. an older driver's name, or a
        read-only "Head Unit 3.5mm Phones Plugged" set up for a test)."""
        return self._add(name, value, type=alsa.TYPE_BOOLEAN, min=0, max=1, items=[],
                         writable=writable)

    def add_enum(self, name, items, value=0):
        """An enum, added or replaced."""
        return self._add(name, value, type=alsa.TYPE_ENUMERATED, min=0, max=len(items) - 1,
                         items=list(items))

    def add_iec958(self, name="IEC958 Playback Default", status=b"\x04"):
        """An IEC958 control (driver 0.12.0's optical out: AES0 bit 1 = non-audio)."""
        return self._add(name, bytes(status).ljust(24, b"\0"), type=alsa.TYPE_IEC958,
                         min=0, max=0, items=[])

    def remove(self, name):
        c = self.controls.pop(name)
        self.by_numid.pop(c.numid, None)
        self.values.pop(name, None)
