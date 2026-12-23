# SPDX-License-Identifier: GPL-2.0-only
"""ALSA mixer controls (snd_ctl_*) via ctypes: read AND write.

Talks to the card's mixer controls directly, the same way alsamixer does,
including controls the kernel marks inactive (which `amixer contents` hides).
Also exposes the control device's poll fd so the UI can react to changes
made elsewhere (head-unit knob, alsamixer, the desktop volume slider).

This is the only kit module that can change the card. Listen-only apps
(SbAe9-AudioMon) never import it; read-only facts about the card are in
sbae9kit.ae9.
"""

import collections
import ctypes
import ctypes.util
import errno
import functools
import threading
from dataclasses import dataclass, field

_lib = ctypes.CDLL(ctypes.util.find_library("asound") or "libasound.so.2")
_libc = ctypes.CDLL(None)
_libc.free.restype = None
_libc.free.argtypes = [ctypes.c_void_p]

_vp = ctypes.c_void_p
_P = ctypes.POINTER(ctypes.c_void_p)


def _sig(name, restype, *args):
    fn = getattr(_lib, name)
    fn.restype = restype
    fn.argtypes = list(args)
    return fn


snd_card_get_index = _sig("snd_card_get_index", ctypes.c_int, ctypes.c_char_p)
snd_card_next = _sig("snd_card_next", ctypes.c_int, ctypes.POINTER(ctypes.c_int))
snd_card_get_name = _sig("snd_card_get_name", ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_char_p))
snd_card_get_longname = _sig("snd_card_get_longname", ctypes.c_int, ctypes.c_int, _P)
snd_ctl_open = _sig("snd_ctl_open", ctypes.c_int, _P, ctypes.c_char_p, ctypes.c_int)
snd_ctl_close = _sig("snd_ctl_close", ctypes.c_int, _vp)
snd_ctl_nonblock = _sig("snd_ctl_nonblock", ctypes.c_int, _vp, ctypes.c_int)
snd_ctl_subscribe_events = _sig("snd_ctl_subscribe_events", ctypes.c_int, _vp, ctypes.c_int)
snd_ctl_poll_descriptors_count = _sig("snd_ctl_poll_descriptors_count", ctypes.c_int, _vp)

snd_ctl_elem_list_malloc = _sig("snd_ctl_elem_list_malloc", ctypes.c_int, _P)
snd_ctl_elem_list_free = _sig("snd_ctl_elem_list_free", None, _vp)
snd_ctl_elem_list = _sig("snd_ctl_elem_list", ctypes.c_int, _vp, _vp)
snd_ctl_elem_list_get_count = _sig("snd_ctl_elem_list_get_count", ctypes.c_uint, _vp)
snd_ctl_elem_list_get_used = _sig("snd_ctl_elem_list_get_used", ctypes.c_uint, _vp)
snd_ctl_elem_list_alloc_space = _sig("snd_ctl_elem_list_alloc_space", ctypes.c_int, _vp, ctypes.c_uint)
snd_ctl_elem_list_free_space = _sig("snd_ctl_elem_list_free_space", None, _vp)
snd_ctl_elem_list_get_numid = _sig("snd_ctl_elem_list_get_numid", ctypes.c_uint, _vp, ctypes.c_uint)
snd_ctl_elem_list_get_name = _sig("snd_ctl_elem_list_get_name", ctypes.c_char_p, _vp, ctypes.c_uint)
snd_ctl_elem_list_get_interface = _sig("snd_ctl_elem_list_get_interface", ctypes.c_int, _vp, ctypes.c_uint)
snd_ctl_elem_list_get_device = _sig("snd_ctl_elem_list_get_device", ctypes.c_uint, _vp, ctypes.c_uint)
snd_ctl_elem_list_get_subdevice = _sig("snd_ctl_elem_list_get_subdevice", ctypes.c_uint, _vp, ctypes.c_uint)
snd_ctl_elem_list_get_index = _sig("snd_ctl_elem_list_get_index", ctypes.c_uint, _vp, ctypes.c_uint)

snd_ctl_elem_id_malloc = _sig("snd_ctl_elem_id_malloc", ctypes.c_int, _P)
snd_ctl_elem_id_free = _sig("snd_ctl_elem_id_free", None, _vp)
snd_ctl_elem_id_set_numid = _sig("snd_ctl_elem_id_set_numid", None, _vp, ctypes.c_uint)

snd_ctl_elem_info_malloc = _sig("snd_ctl_elem_info_malloc", ctypes.c_int, _P)
snd_ctl_elem_info_free = _sig("snd_ctl_elem_info_free", None, _vp)
snd_ctl_elem_info_set_id = _sig("snd_ctl_elem_info_set_id", None, _vp, _vp)
snd_ctl_elem_info = _sig("snd_ctl_elem_info", ctypes.c_int, _vp, _vp)
snd_ctl_elem_info_get_type = _sig("snd_ctl_elem_info_get_type", ctypes.c_int, _vp)
snd_ctl_elem_info_get_count = _sig("snd_ctl_elem_info_get_count", ctypes.c_uint, _vp)
snd_ctl_elem_info_get_min = _sig("snd_ctl_elem_info_get_min", ctypes.c_long, _vp)
snd_ctl_elem_info_get_max = _sig("snd_ctl_elem_info_get_max", ctypes.c_long, _vp)
snd_ctl_elem_info_get_items = _sig("snd_ctl_elem_info_get_items", ctypes.c_uint, _vp)
snd_ctl_elem_info_set_item = _sig("snd_ctl_elem_info_set_item", None, _vp, ctypes.c_uint)
snd_ctl_elem_info_get_item_name = _sig("snd_ctl_elem_info_get_item_name", ctypes.c_char_p, _vp)
snd_ctl_elem_info_is_inactive = _sig("snd_ctl_elem_info_is_inactive", ctypes.c_int, _vp)
snd_ctl_elem_info_is_writable = _sig("snd_ctl_elem_info_is_writable", ctypes.c_int, _vp)

snd_ctl_elem_value_malloc = _sig("snd_ctl_elem_value_malloc", ctypes.c_int, _P)
snd_ctl_elem_value_free = _sig("snd_ctl_elem_value_free", None, _vp)
snd_ctl_elem_value_set_id = _sig("snd_ctl_elem_value_set_id", None, _vp, _vp)
snd_ctl_elem_value_clear = _sig("snd_ctl_elem_value_clear", None, _vp)
snd_ctl_elem_read = _sig("snd_ctl_elem_read", ctypes.c_int, _vp, _vp)
snd_ctl_elem_write = _sig("snd_ctl_elem_write", ctypes.c_int, _vp, _vp)
snd_ctl_elem_value_get_boolean = _sig("snd_ctl_elem_value_get_boolean", ctypes.c_int, _vp, ctypes.c_uint)
snd_ctl_elem_value_get_integer = _sig("snd_ctl_elem_value_get_integer", ctypes.c_long, _vp, ctypes.c_uint)
snd_ctl_elem_value_get_enumerated = _sig("snd_ctl_elem_value_get_enumerated", ctypes.c_uint, _vp, ctypes.c_uint)
snd_ctl_elem_value_set_boolean = _sig("snd_ctl_elem_value_set_boolean", None, _vp, ctypes.c_uint, ctypes.c_long)
snd_ctl_elem_value_set_integer = _sig("snd_ctl_elem_value_set_integer", None, _vp, ctypes.c_uint, ctypes.c_long)
snd_ctl_elem_value_set_enumerated = _sig("snd_ctl_elem_value_set_enumerated", None, _vp, ctypes.c_uint, ctypes.c_uint)

# IEC958 (S/PDIF channel status) values: snd_aes_iec958_t is status[24],
# subcode[147], pad, dig_subframe[4] = 176 bytes; passed by pointer.
IEC958_SIZE = 176
snd_ctl_elem_value_get_iec958 = _sig("snd_ctl_elem_value_get_iec958", None, _vp, ctypes.c_char_p)
snd_ctl_elem_value_set_iec958 = _sig("snd_ctl_elem_value_set_iec958", None, _vp, ctypes.c_char_p)
snd_ctl_elem_value_get_bytes = _sig("snd_ctl_elem_value_get_bytes", ctypes.c_void_p, _vp)
snd_ctl_elem_value_set_byte = _sig("snd_ctl_elem_value_set_byte", None, _vp, ctypes.c_uint, ctypes.c_ubyte)
snd_ctl_elem_tlv_read = _sig("snd_ctl_elem_tlv_read", ctypes.c_int, _vp, _vp,
                             ctypes.POINTER(ctypes.c_uint), ctypes.c_uint)

snd_ctl_event_malloc = _sig("snd_ctl_event_malloc", ctypes.c_int, _P)
snd_ctl_event_free = _sig("snd_ctl_event_free", None, _vp)
snd_ctl_read = _sig("snd_ctl_read", ctypes.c_int, _vp, _vp)
snd_ctl_event_get_type = _sig("snd_ctl_event_get_type", ctypes.c_int, _vp)
snd_ctl_event_elem_get_numid = _sig("snd_ctl_event_elem_get_numid", ctypes.c_uint, _vp)
snd_ctl_event_elem_get_mask = _sig("snd_ctl_event_elem_get_mask", ctypes.c_uint, _vp)


snd_ctl_card_info_malloc = _sig("snd_ctl_card_info_malloc", ctypes.c_int, _P)
snd_ctl_card_info_free = _sig("snd_ctl_card_info_free", None, _vp)
snd_ctl_card_info = _sig("snd_ctl_card_info", ctypes.c_int, _vp, _vp)


class _PollFd(ctypes.Structure):
    _fields_ = [("fd", ctypes.c_int), ("events", ctypes.c_short), ("revents", ctypes.c_short)]


snd_ctl_poll_descriptors = _sig("snd_ctl_poll_descriptors", ctypes.c_int, _vp, ctypes.POINTER(_PollFd), ctypes.c_uint)

TYPE_BOOLEAN, TYPE_INTEGER, TYPE_ENUMERATED, TYPE_BYTES, TYPE_IEC958 = 1, 2, 3, 4, 5

# A control's dB scale from its TLV (kit 0.7.7): the dB at its minimum, the dB
# per step, and whether the minimum mutes. Value v is min_db + (v - min) * step_db.
DbScale = collections.namedtuple("DbScale", "min_db step_db mute")
TLV_CONTAINER, TLV_DB_SCALE, TLV_DB_MINMAX, TLV_DB_MINMAX_MUTE = 0, 1, 4, 5
TLV_DB_SCALE_MUTE = 0x10000


def _s32(word):
    word &= 0xFFFFFFFF
    return word - 0x100000000 if word & 0x80000000 else word


def parse_db_tlv(words, cmin=0, cmax=0):
    """A DbScale from TLV words (unsigned ints, as the kernel gives them), or
    None: DB_SCALE, DB_MINMAX / DB_MINMAX_MUTE (needs the control's range
    cmin..cmax), the first of those in a CONTAINER. DB_RANGE and DB_LINEAR
    (several or curved scales) give None."""
    words = list(words)
    i = 0
    while i + 2 <= len(words):
        kind, size = words[i], words[i + 1]
        body = words[i + 2:i + 2 + size // 4]
        if kind == TLV_CONTAINER:
            found = parse_db_tlv(body, cmin, cmax)
            if found:
                return found
        elif kind == TLV_DB_SCALE and len(body) >= 2:
            return DbScale(_s32(body[0]) / 100, (body[1] & 0xFFFF) / 100,
                           bool(body[1] & TLV_DB_SCALE_MUTE))
        elif kind in (TLV_DB_MINMAX, TLV_DB_MINMAX_MUTE) and len(body) >= 2:
            lo, hi = _s32(body[0]) / 100, _s32(body[1]) / 100
            steps = cmax - cmin
            return DbScale(lo, (hi - lo) / steps if steps > 0 else 0.0,
                           kind == TLV_DB_MINMAX_MUTE)
        i += 2 + (size + 3) // 4
    return None
EVENT_MASK_VALUE, EVENT_MASK_INFO, EVENT_MASK_ADD = 1, 2, 4
EVENT_MASK_REMOVE = 0xFFFFFFFF


class AlsaError(OSError):
    pass


class AlsaNoMemory(AlsaError, MemoryError):
    """libasound couldn't allocate: an AlsaError (so `except OSError`
    handles it like any card error) that is also a MemoryError."""

    def __init__(self, what):
        super().__init__(errno.ENOMEM, f"out of memory: {what}")


class CardLost(AlsaError):
    """The card is gone: unplugged, unbound or its driver unloaded. Not a
    card whose codecs stopped answering: that write fails with a plain
    AlsaError(ENODEV) while the card is still there. A lost mixer has let
    go of the card (its fd is closed: stop watching it) and every later
    call raises CardLost. It never reopens the card: make a new Mixer once
    the card is back (sbae9kit.ae9.card_present)."""

    def __init__(self, card_index):
        super().__init__(errno.ENODEV, f"hw:{card_index}: the card is gone")


# what the kernel answers on a card that's gone (snd_card_disconnect: every
# call on the control device fails, poll() reports an error)
_GONE = (errno.ENODEV, errno.EBADFD, errno.ENXIO, errno.EIO)


def _alloc(fn):
    p = ctypes.c_void_p()
    if fn(ctypes.byref(p)) < 0:
        raise AlsaNoMemory(fn.__name__)
    return p


IFACE_CARD, IFACE_HWDEP, IFACE_MIXER, IFACE_PCM = 0, 1, 2, 3


@dataclass
class Control:
    numid: int
    name: str
    type: int = 0
    count: int = 1
    min: int = 0
    max: int = 1
    items: list = field(default_factory=list)
    inactive: bool = False
    writable: bool = True
    # ALSA tells controls with the same name apart by these (the AE-9 has
    # two "Playback Channel Map": PCM device 0 and device 4)
    iface: int = IFACE_MIXER
    device: int = 0
    subdevice: int = 0
    index: int = 0


def by_name(controls):
    """{name: Control} from a list of controls. With several of a name, the
    one with the lowest device, subdevice and index wins: the one ALSA (and
    amixer name=...) picks for a bare name."""
    out = {}
    for c in sorted(controls, key=lambda c: (c.device, c.subdevice, c.index, c.numid), reverse=True):
        out[c.name] = c
    return dict(sorted(out.items(), key=lambda kv: kv[1].numid))


def resolve(controls, by_numid, key):
    """The Control for `key`: a name (see by_name), a numid, or a Control."""
    if isinstance(key, Control):
        return by_numid[key.numid]
    if isinstance(key, int) and not isinstance(key, bool):
        return by_numid[key]
    return controls[key]


def find_card(*hints):
    """Return the card index whose id/name matches one of the hints."""
    for h in hints:
        idx = snd_card_get_index(h.encode())
        if idx >= 0:
            return idx
    card = ctypes.c_int(-1)
    while snd_card_next(ctypes.byref(card)) == 0 and card.value >= 0:
        text = card_longname(card.value)
        if text and any(h.lower() in text.lower() for h in hints):
            return card.value
    return -1


def card_longname(index):
    """The card's long name, "" if there's none. alsa-lib hands back a
    strdup'd copy, which is freed here."""
    p = ctypes.c_void_p()
    if snd_card_get_longname(index, ctypes.byref(p)) < 0 or not p.value:
        return ""
    try:
        return ctypes.string_at(p.value).decode(errors="replace")
    finally:
        _libc.free(p)


def _open(method):
    """A Mixer method that talks to the card: one call at a time (the value
    buffers are shared, and ctypes lets other threads run during each C
    call), and an AlsaError(ENODEV) once the mixer is closed, where
    libasound would abort the whole process."""
    @functools.wraps(method)
    def call(self, *args, **kw):
        with self._lock:
            if not self._h:
                if self.lost:
                    raise CardLost(self.card_index)
                raise AlsaError(errno.ENODEV, f"hw:{self.card_index}: mixer closed")
            return method(self, *args, **kw)
    return call


# The value types set() writes; IEC958 has set_iec958(), and BYTES and
# INTEGER64 have no writer (set_integer would put them in the wrong place).
_SETTABLE = (TYPE_BOOLEAN, TYPE_INTEGER, TYPE_ENUMERATED)


class Mixer:
    """An open control device for one card. Safe to share between threads
    (calls take turns). After close(), calls raise AlsaError(ENODEV).

    When the card goes away, the call that finds out sets .lost, closes
    the mixer (so it never holds up the card's removal) and raises
    CardLost; so does every call after it. A write the card refuses
    because its codecs stopped answering raises a plain AlsaError(ENODEV)
    and leaves .lost False. A REMOVE event for one control is passed on
    by read_events() like any other event."""

    def __init__(self, card_index):
        self.card_index = card_index
        self.lost = False
        self._lock = threading.RLock()
        self._h = ctypes.c_void_p()
        err = snd_ctl_open(ctypes.byref(self._h), f"hw:{card_index}".encode(), 0)
        if err < 0:
            raise AlsaError(-err, f"cannot open hw:{card_index}")
        self._id = self._info = self._val = self._ev = None
        self.controls = {}   # name -> Control (see by_name; named() for all of a name)
        self.by_numid = {}   # numid -> Control, every one
        try:
            self._id = _alloc(snd_ctl_elem_id_malloc)
            self._info = _alloc(snd_ctl_elem_info_malloc)
            self._val = _alloc(snd_ctl_elem_value_malloc)
            self._ev = _alloc(snd_ctl_event_malloc)
            self.rescan()
        except BaseException:
            self.close()   # frees what was allocated and closes the handle
            raise

    def close(self):
        """Free the ALSA objects and close the control device. Safe to call
        more than once."""
        with self._lock:
            self._close()

    def _close(self):
        for attr, free in (("_id", snd_ctl_elem_id_free), ("_info", snd_ctl_elem_info_free),
                           ("_val", snd_ctl_elem_value_free), ("_ev", snd_ctl_event_free)):
            p = getattr(self, attr, None)
            if p:
                setattr(self, attr, None)
                free(p)
        if self._h:
            h, self._h = self._h, ctypes.c_void_p()
            snd_ctl_close(h)

    # --- a card that's gone ---------------------------------------------------
    def _card_gone(self):
        """Is the card itself gone? Asks for its card info, which every live
        card answers without touching the hardware (a card whose codecs
        stopped answering still does)."""
        try:
            info = _alloc(snd_ctl_card_info_malloc)
        except AlsaNoMemory:
            return False
        try:
            err = snd_ctl_card_info(self._h, info)
        finally:
            snd_ctl_card_info_free(info)
        return err < 0 and -err in _GONE

    def _fail(self, err, what):
        """Raise for a libasound error code: CardLost (and close) if the
        card is gone, else AlsaError."""
        if -err in _GONE and self._card_gone():
            self.lost = True
            self._close()
            raise CardLost(self.card_index)
        raise AlsaError(-err, what)

    # --- enumeration -----------------------------------------------------
    @_open
    def rescan(self):
        lst = _alloc(snd_ctl_elem_list_malloc)
        space = False
        try:
            err = snd_ctl_elem_list(self._h, lst)
            if err < 0:
                self._fail(err, "list controls")
            n = snd_ctl_elem_list_get_count(lst)
            if snd_ctl_elem_list_alloc_space(lst, n) < 0:
                raise AlsaNoMemory("snd_ctl_elem_list_alloc_space")
            space = True
            err = snd_ctl_elem_list(self._h, lst)
            if err < 0:
                self._fail(err, "list controls")
            found = []
            for i in range(snd_ctl_elem_list_get_used(lst)):
                c = Control(snd_ctl_elem_list_get_numid(lst, i),
                            snd_ctl_elem_list_get_name(lst, i).decode(errors="replace"),
                            iface=snd_ctl_elem_list_get_interface(lst, i),
                            device=snd_ctl_elem_list_get_device(lst, i),
                            subdevice=snd_ctl_elem_list_get_subdevice(lst, i),
                            index=snd_ctl_elem_list_get_index(lst, i))
                self._load_info(c)
                found.append(c)
            # the same dicts, refilled: callers may hold them
            self.by_numid.clear()
            self.by_numid.update((c.numid, c) for c in found)
            self.controls.clear()
            self.controls.update(by_name(found))
        finally:
            if space:
                snd_ctl_elem_list_free_space(lst)
            snd_ctl_elem_list_free(lst)

    def _load_info(self, c):
        snd_ctl_elem_id_set_numid(self._id, c.numid)
        snd_ctl_elem_info_set_id(self._info, self._id)
        if snd_ctl_elem_info(self._h, self._info) < 0:
            return
        c.type = snd_ctl_elem_info_get_type(self._info)
        c.count = snd_ctl_elem_info_get_count(self._info)
        c.inactive = bool(snd_ctl_elem_info_is_inactive(self._info))
        c.writable = bool(snd_ctl_elem_info_is_writable(self._info))
        if c.type == TYPE_INTEGER:
            c.min = snd_ctl_elem_info_get_min(self._info)
            c.max = snd_ctl_elem_info_get_max(self._info)
        elif c.type == TYPE_BOOLEAN:
            c.min, c.max = 0, 1
        elif c.type == TYPE_ENUMERATED:
            items = []
            for k in range(snd_ctl_elem_info_get_items(self._info)):
                snd_ctl_elem_info_set_item(self._info, k)
                snd_ctl_elem_info(self._h, self._info)
                items.append(snd_ctl_elem_info_get_item_name(self._info).decode(errors="replace"))
            c.items = items
            c.min, c.max = 0, max(0, len(items) - 1)

    @_open
    def refresh_info(self, numid):
        c = self.by_numid.get(numid)
        if c:
            self._load_info(c)
        return c

    def has(self, key):
        """Is there a control by this name (or numid, or Control)?"""
        try:
            resolve(self.controls, self.by_numid, key)
            return True
        except (KeyError, TypeError):
            return False

    def named(self, name):
        """Every control called `name`, by numid (usually one)."""
        return sorted((c for c in self.by_numid.values() if c.name == name), key=lambda c: c.numid)

    # --- values ------------------------------------------------------------
    # get/set/get_iec958/set_iec958 take a name, a numid or a Control.
    def _prep(self, key):
        c = resolve(self.controls, self.by_numid, key)
        snd_ctl_elem_id_set_numid(self._id, c.numid)
        # Start from zeros: the kernel copies our buffer in, and a driver's
        # get fills only what it knows (an IEC958 mask sets 1-2 of its 24
        # bytes), so the rest would be the last control's value (kit 0.7.3)
        snd_ctl_elem_value_clear(self._val)
        snd_ctl_elem_value_set_id(self._val, self._id)
        return c

    @_open
    def get(self, key):
        """Value of channel 0: bool, int or enum index."""
        c = self._prep(key)
        err = snd_ctl_elem_read(self._h, self._val)
        if err < 0:
            self._fail(err, f"read {c.name}")
        if c.type == TYPE_BOOLEAN:
            return bool(snd_ctl_elem_value_get_boolean(self._val, 0))
        if c.type == TYPE_ENUMERATED:
            return int(snd_ctl_elem_value_get_enumerated(self._val, 0))
        return int(snd_ctl_elem_value_get_integer(self._val, 0))

    @_open
    def get_iec958(self, key):
        """The 24 channel-status bytes (AES0..AES23) of an IEC958 control."""
        c = self._prep(key)
        err = snd_ctl_elem_read(self._h, self._val)
        if err < 0:
            self._fail(err, f"read {c.name}")
        buf = ctypes.create_string_buffer(IEC958_SIZE)
        snd_ctl_elem_value_get_iec958(self._val, buf)
        return buf.raw[:24]

    @_open
    def set_iec958(self, key, status):
        """Write an IEC958 control's channel-status bytes (the rest is kept)."""
        c = self._prep(key)
        snd_ctl_elem_read(self._h, self._val)
        buf = ctypes.create_string_buffer(IEC958_SIZE)
        snd_ctl_elem_value_get_iec958(self._val, buf)
        status = bytes(status)[:24]
        ctypes.memmove(buf, status, len(status))
        snd_ctl_elem_value_set_iec958(self._val, buf)
        err = snd_ctl_elem_write(self._h, self._val)
        if err < 0:
            self._fail(err, f"write {c.name}")

    @_open
    def get_bytes(self, key):
        """A bytes control's value (its count of bytes), kit 0.7.7."""
        c = self._prep(key)
        if c.type != TYPE_BYTES:
            raise TypeError(f"{c.name}: get_bytes() reads bytes controls")
        err = snd_ctl_elem_read(self._h, self._val)
        if err < 0:
            self._fail(err, f"read {c.name}")
        return ctypes.string_at(snd_ctl_elem_value_get_bytes(self._val), c.count)

    @_open
    def set_bytes(self, key, data):
        """Write a bytes control: `data`'s bytes from the first; any the data
        doesn't reach keep their value. More than the control's count is an
        error (ValueError), kit 0.7.7."""
        c = self._prep(key)
        if c.type != TYPE_BYTES:
            raise TypeError(f"{c.name}: set_bytes() writes bytes controls")
        data = bytes(data)
        if len(data) > c.count:
            raise ValueError(f"{c.name}: {len(data)} bytes, the control holds {c.count}")
        err = snd_ctl_elem_read(self._h, self._val)
        if err < 0:
            self._fail(err, f"read {c.name}")
        for i, b in enumerate(data):
            snd_ctl_elem_value_set_byte(self._val, i, b)
        err = snd_ctl_elem_write(self._h, self._val)
        if err < 0:
            self._fail(err, f"write {c.name}")

    @_open
    def db_scale(self, key):
        """The control's DbScale (min_db, step_db, mute) from its TLV, or None
        when it has none the kit reads (parse_db_tlv), kit 0.7.7."""
        c = self._prep(key)
        for words in (64, 1024):           # 256 bytes, then 4 KiB for a long one (kit 0.8.3)
            buf = (ctypes.c_uint * words)()
            err = snd_ctl_elem_tlv_read(self._h, self._id, buf, ctypes.sizeof(buf))
            if err != -errno.ENOMEM:
                break
        if err < 0:
            if -err in _GONE and self._card_gone():
                self._fail(err, f"read {c.name}'s dB scale")
            return None                    # no TLV (ENXIO), or none readable
        return parse_db_tlv(buf[:], c.min, c.max)

    @_open
    def set(self, key, value):
        """Set every channel of a control. Enums accept index or item name."""
        c = self._prep(key)
        if c.type not in _SETTABLE:
            raise TypeError(f"{c.name}: set() writes booleans, integers and enums"
                            + (", use set_iec958()" if c.type == TYPE_IEC958 else "")
                            + (", use set_bytes()" if c.type == TYPE_BYTES else ""))
        snd_ctl_elem_read(self._h, self._val)
        if c.type == TYPE_ENUMERATED and isinstance(value, str):
            value = c.items.index(value)
        for ch in range(max(1, c.count)):
            if c.type == TYPE_BOOLEAN:
                snd_ctl_elem_value_set_boolean(self._val, ch, 1 if value else 0)
            elif c.type == TYPE_ENUMERATED:
                snd_ctl_elem_value_set_enumerated(self._val, ch, int(value))
            else:
                v = max(c.min, min(c.max, int(round(value))))
                snd_ctl_elem_value_set_integer(self._val, ch, v)
        err = snd_ctl_elem_write(self._h, self._val)
        if err < 0:
            self._fail(err, f"write {c.name}")

    # --- events --------------------------------------------------------------
    @_open
    def subscribe(self):
        """Enable change events; returns the fd to watch for reads."""
        snd_ctl_nonblock(self._h, 1)
        snd_ctl_subscribe_events(self._h, 1)
        n = snd_ctl_poll_descriptors_count(self._h)
        pfds = (_PollFd * max(1, n))()
        snd_ctl_poll_descriptors(self._h, pfds, n)
        return pfds[0].fd

    @_open
    def read_events(self):
        """Drain pending events: list of (numid, mask). Raises CardLost when
        the card is gone (its fd turns readable for that, with no events)."""
        out = []
        while True:
            r = snd_ctl_read(self._h, self._ev)
            if r == 0 or r == -errno.EAGAIN:
                break
            if r < 0:
                # the card gone: CardLost (after handing over what came
                # first, if anything). Any other error ends the read, as before.
                if not out and -r in _GONE and self._card_gone():
                    self._fail(r, "read events")
                break
            if snd_ctl_event_get_type(self._ev) == 0:  # SND_CTL_EVENT_ELEM
                out.append((snd_ctl_event_elem_get_numid(self._ev),
                            snd_ctl_event_elem_get_mask(self._ev)))
        return out
