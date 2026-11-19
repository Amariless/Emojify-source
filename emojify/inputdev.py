"""The few parts of the Linux evdev interface keygrab.py needs, with ioctl from the stdlib.

Emojify used python-evdev for this, but a package manager can remove it as an orphan
(it often arrives as someone else's dependency), silently turning off the keyboard capture.
"""

from __future__ import annotations

import fcntl
import glob
import os
import struct
from typing import NamedTuple

EV_KEY, EV_ABS = 0x01, 0x03
ABS_X, ABS_Y = 0x00, 0x01
KEY_ENTER, KEY_A = 28, 30
BTN_LEFT, BTN_RIGHT, BTN_MIDDLE, BTN_TOUCH = 0x110, 0x111, 0x112, 0x14A
INPUT_PROP_DIRECT = 0x01
LED_NUML, LED_CAPSL = 0x00, 0x01
KEY_MAX, LED_MAX, INPUT_PROP_MAX = 0x2FF, 0x0F, 0x1F
VIRTUAL_KEYBOARD = "Emojify virtual keyboard"  # ours (insert.py): never grabbed

_EVENT = struct.Struct("llHHi")  # struct input_event (timeval, type, code, value)
_ABSINFO = struct.Struct("6i")  # value, minimum, maximum, fuzz, flat, resolution
_READ, _WRITE = 2, 1


def _ioc(direction: int, nr: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (ord("E") << 8) | nr


EVIOCGRAB = _ioc(_WRITE, 0x90, 4)


class Event(NamedTuple):
    type: int
    code: int
    value: int


def _bits(raw: bytes) -> set[int]:
    return {i * 8 + b for i, byte in enumerate(raw) if byte for b in range(8) if byte >> b & 1}


def list_devices() -> list[str]:
    return sorted(p for p in glob.glob("/dev/input/event*") if os.access(p, os.R_OK))


class InputDevice:
    def __init__(self, path: str) -> None:
        self.path = path
        self.fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            self.name = self._get(0x06, 256).split(b"\0", 1)[0].decode(errors="replace")
        except OSError:
            os.close(self.fd)
            raise

    def _get(self, nr: int, size: int) -> bytes:
        return fcntl.ioctl(self.fd, _ioc(_READ, nr, size), bytes(size))

    def keys(self) -> set[int]:
        """Key and button codes the device has."""
        return _bits(self._get(0x20 + EV_KEY, KEY_MAX // 8 + 1))

    def props(self) -> set[int]:
        return _bits(self._get(0x09, INPUT_PROP_MAX // 8 + 1))

    def abs_span(self, axis: int) -> int:
        """Range of an absolute axis (0 if the device doesn't have it)."""
        try:
            _value, low, high, *_rest = _ABSINFO.unpack(self._get(0x40 + axis, _ABSINFO.size))
        except OSError:
            return 0
        return high - low

    def pressed(self) -> set[int]:
        """Keys held down right now."""
        return _bits(self._get(0x18, KEY_MAX // 8 + 1))

    def leds(self) -> set[int]:
        return _bits(self._get(0x19, LED_MAX // 8 + 1))

    def grab(self) -> None:
        fcntl.ioctl(self.fd, EVIOCGRAB, 1)

    def ungrab(self) -> None:
        fcntl.ioctl(self.fd, EVIOCGRAB, 0)

    def read(self) -> list[Event]:
        """Pending events; raises BlockingIOError if there are none, OSError if the device is gone."""
        data = os.read(self.fd, _EVENT.size * 64)
        return [Event(*_EVENT.unpack_from(data, i)[2:]) for i in range(0, len(data) - _EVENT.size + 1, _EVENT.size)]

    def close(self) -> None:
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1
