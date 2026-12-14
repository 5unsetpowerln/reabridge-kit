"""The impulse responses for the cabinet "Custom IR"."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import scipy.signal
import soundfile

from .._juce import from_base64, to_base64

# As long as those AmpliTube 5 makes itself. One of 16384 samples crashed REAPER.
LENGTH = 2048
_HIGHEST_RATE = 48000
_FADE = 256


@dataclass(frozen=True, eq=False)
class ImpulseResponse:
    """How a cabinet sounds: up to 2048 samples for the left and for the right, as an array with two columns."""

    name: str
    samples: np.ndarray
    rate: int

    def __post_init__(self) -> None:
        samples = np.asarray(self.samples, dtype=np.float32)
        if samples.ndim == 1:
            samples = np.column_stack([samples, samples])
        if samples.ndim != 2 or samples.shape[1] != 2 or not 1 <= len(samples) <= LENGTH:
            raise ValueError(f"an impulse response is 1 to {LENGTH} samples in one or two columns, not {samples.shape}")
        if not np.isfinite(samples).all():
            raise ValueError("an impulse response has finite samples")
        if not 8000 <= self.rate <= 192000:
            raise ValueError(f"the rate of an impulse response goes from 8000 to 192000, not {self.rate}")
        object.__setattr__(self, "samples", samples)

    @classmethod
    def open(cls, path: str | os.PathLike[str]) -> ImpulseResponse:
        """Reads a WAV file, of the machine this program runs on.

        What AmpliTube 5 takes is about 43 milliseconds long, so the rest of a longer one is faded out.
        """
        samples, rate = soundfile.read(path, always_2d=True)
        samples = samples[:, :2] if samples.shape[1] > 1 else samples[:, 0]
        if rate > _HIGHEST_RATE:
            samples = scipy.signal.resample_poly(samples, _HIGHEST_RATE, rate, axis=0)
            rate = _HIGHEST_RATE
        if len(samples) > LENGTH:
            samples = samples[:LENGTH].copy()
            fade = np.cos(np.linspace(0, np.pi / 2, _FADE)) ** 2
            samples[-_FADE:] = (samples[-_FADE:].T * fade).T
        return cls(Path(path).stem, samples, rate)


def encode(samples: np.ndarray, rate: int) -> str:
    """One side as AmpliTube 5 keeps it: the rate, the length and the samples."""
    whole = np.zeros(LENGTH + 2, dtype="<f4")
    whole[:2] = rate, LENGTH
    whole[2 : 2 + len(samples)] = samples
    return to_base64(whole.tobytes())


def decode(text: str) -> tuple[np.ndarray, int]:
    data = from_base64(text)
    whole = np.frombuffer(data[: len(data) // 4 * 4], dtype="<f4")
    if len(whole) < 3 or whole[1] != len(whole) - 2:
        raise ValueError("the impulse response is not kept as expected; the version of AmpliTube 5 may be too new")
    return whole[2:], round(float(whole[0]))
