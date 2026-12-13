"""The wavetables of Surge XT."""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile

MAX_FRAMES = 512
MAX_SIZE = 4096
_HEADER = struct.Struct("<4sIHH")  # a tag, the size of a frame, how many there are, and flags
_ONE_SHOT, _INT16, _FULL_RANGE = 1, 4, 8
_FULL = 1 << 14  # what Surge XT saves 1.0 as


@dataclass(frozen=True, eq=False)
class Wavetable:
    """Waves for an oscillator, whose Morph goes from the first to the last.

    Samples go from -1 to 1, though Surge XT keeps louder ones too, up to 2.
    Each frame lasts one period of the note, also in a sound to play once, which so is faster for higher notes.

        t = np.arange(2048) / 2048
        Wavetable(np.stack([np.sin(2 * np.pi * t), 1 - 2 * t]), "sine to saw")
    """

    frames: np.ndarray  # one wave in each row: up to 512, whose length is a power of 2 up to 4096
    name: str = "reabridge"  # as Surge XT shows it
    one_shot: bool = False  # whether the frames are a sound to play once, which ends before the last three of them

    def __post_init__(self) -> None:
        frames = np.atleast_2d(np.asarray(self.frames, dtype=np.float64))
        if frames.ndim != 2:
            raise ValueError("the frames of a Wavetable must be rows of samples")
        count, size = frames.shape
        if not 1 <= count <= MAX_FRAMES:
            raise ValueError(f"a Wavetable has from 1 to {MAX_FRAMES} frames, not {count}")
        if not 2 <= size <= MAX_SIZE or size & (size - 1):
            raise ValueError(f"the length of a frame must be a power of 2 from 2 to {MAX_SIZE}, not {size}")
        if self.one_shot and count < 4:  # Surge XT would look for the end after it
            raise ValueError(f"a Wavetable to play once has at least 4 frames, not {count}")
        if not np.all(np.abs(frames) <= 2):  # which is false for NaN too
            raise ValueError("the samples of a Wavetable must be from -1 to 1, or at most from -2 to 2")
        if not isinstance(self.name, str) or not self.name.isprintable():
            raise ValueError(f"{self.name!r} is not a name for a Wavetable")
        frames = frames.copy()
        frames.flags.writeable = False
        object.__setattr__(self, "frames", frames)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Wavetable):
            return NotImplemented
        return (self.name, self.one_shot) == (other.name, other.one_shot) and np.array_equal(self.frames, other.frames)

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        count, size = self.frames.shape
        return f"<Wavetable {self.name!r}, {count} frames of {size}>"

    @classmethod
    def open(cls, path: str | os.PathLike[str], *, size: int | None = None) -> Wavetable:
        """Reads a .wt file or a sound file such as .wav.

        size is the length of a wave in a sound file. It can be left out when the file tells it, as
        those made for Surge XT and Serum do. A file that does not is taken as a sound to play once,
        as Surge XT does. Of several channels the first is taken.
        """
        path = Path(path)
        data = path.read_bytes()
        if data.startswith(b"vawt"):
            return decode(data, path.stem)
        samples = soundfile.read(path, always_2d=True)[0][:, 0]
        one_shot = False
        if size is None:
            size, one_shot = _waves_in_wav(data)
        if one_shot:
            size = size or max(8, min(1024, 2 ** (max(len(samples), 1).bit_length() - 3)))
            samples = np.pad(samples, (0, -len(samples) % size + 3 * size))
        count = len(samples) // size
        return cls(samples[: count * size].reshape(count, size), path.stem, one_shot)


def decode(data: bytes, name: str) -> Wavetable:
    """Reads a wavetable of a .wt file or a patch."""
    _, size, count, flags = _HEADER.unpack_from(data)
    kind = "<i2" if flags & _INT16 else "<f4"
    body = data[_HEADER.size :][: size * count * np.dtype(kind).itemsize]
    body += bytes(size * count * np.dtype(kind).itemsize - len(body))  # Surge XT takes short files like this too
    frames = np.frombuffer(body, kind).reshape(count, size).astype(np.float64)
    if flags & _INT16:
        frames /= 2 * _FULL if flags & _FULL_RANGE else _FULL
    return Wavetable(np.clip(frames, -2, 2), name, bool(flags & _ONE_SHOT))


def encode(wavetable: Wavetable) -> bytes:
    """As Surge XT saves wavetables in patches."""
    count, size = wavetable.frames.shape
    header = _HEADER.pack(bytes(4), size, count, _INT16 | (_ONE_SHOT if wavetable.one_shot else 0))
    return header + np.clip(np.round(wavetable.frames * _FULL), -(1 << 15), (1 << 15) - 1).astype("<i2").tobytes()


def _waves_in_wav(data: bytes) -> tuple[int | None, bool]:
    """The length of a wave and whether they are to play once, from where synthesizers write it in .wav files."""
    found: dict[bytes, int] = {}
    place = 12 if data[:4] == b"RIFF" else len(data)
    while place + 8 <= len(data):
        tag, length = struct.unpack_from("<4sI", data, place)
        body = data[place + 8 : place + 8 + length]
        if tag == b"clm " and body[3:7].isdigit():
            found[b"clm "] = int(body[3:7])
        elif tag == b"uhWT":
            found[b"clm "] = 2048
        elif tag in (b"srge", b"srgo") and len(body) >= 8:
            found[tag] = struct.unpack_from("<I", body, 4)[0]
        elif tag == b"smpl" and len(body) >= 52 and struct.unpack_from("<I", body, 28)[0]:
            first, last = struct.unpack_from("<2I", body, 44)
            found[tag] = last - first + 1
        place += 8 + length + length % 2
    if b"srgo" in found:
        return found[b"srgo"], True
    size = next((found[tag] for tag in (b"clm ", b"srge", b"smpl") if tag in found), None)
    return size, size is None
