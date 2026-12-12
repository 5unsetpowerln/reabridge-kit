"""Audio files as arrays."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from math import gcd
from pathlib import Path

import numpy as np
import soundfile
from reabridge import Audio
from scipy.signal import resample_poly


@dataclass(frozen=True)
class Sound:
    """A sound mixed down to one channel."""

    samples: np.ndarray  # 1 is full scale
    rate: int  # samples per second

    @property
    def seconds(self) -> float:
        return len(self.samples) / self.rate

    def at_rate(self, rate: int) -> Sound:
        if rate == self.rate:
            return self
        common = gcd(rate, self.rate)
        return Sound(resample_poly(self.samples, rate // common, self.rate // common), rate)


def read_sound(source: str | os.PathLike[str] | Audio, *, start_seconds: float = 0, seconds: float | None = None) -> Sound:
    """Reads a file, or what an AudioItem plays of its file, at the item's volume.

    start_seconds and seconds choose a part, counted from where the item begins in the file. An
    item that outlasts its file is not repeated. Fades, envelopes and effects are not applied: to
    hear those, render the project and read the result.
    """
    if not isinstance(source, Audio):
        source = Audio(os.fspath(source), 0.0, 1.0, False, 0.0)
    if source.rate != 1:
        raise ValueError(f"the item plays its file at {source.rate} times its speed: render it and read the result")
    samples, rate = soundfile.read(_local(source.path), always_2d=True)
    mono = samples.mean(axis=1)
    begin = round(source.start_seconds * rate)
    part = mono[:begin][::-1] if source.reversed else mono[begin:]
    first = round(start_seconds * rate)
    last = None if seconds is None else first + round(seconds * rate)
    return Sound(part[first:last] * 10 ** (source.volume_db / 20), rate)


def _local(path: str) -> Path:
    """Where this program finds a file of a REAPER for Windows, when it runs in WSL."""
    drive = re.match(r"([A-Za-z]):[/\\](.*)", path)
    if drive and os.name != "nt":
        return Path("/mnt", drive[1].lower(), drive[2].replace("\\", "/"))
    return Path(path)
