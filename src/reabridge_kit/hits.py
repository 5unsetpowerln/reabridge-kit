"""Finding the hits of a sound, and comparing those of two sounds."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import numpy as np
from scipy.signal import butter, lfilter, sosfilt

from .sound import Sound

BANDS = ((20, 50), (50, 90), (90, 150), (150, 300), (300, 800), (800, 2000), (2000, 5000), (5000, 14000))  # Hz
MOMENTS = (0.0, 0.01, 0.03, 0.06, 0.1, 0.15, 0.2, 0.3, 0.5, 1.0)  # seconds after the hit

_STEP = 0.0005  # seconds between two levels when looking for hits
_WINDOW = 0.002
_RISE = 6.0  # dB a hit rises by within _RISE_TIME
_RISE_TIME = 0.008
_LEAD = 0.002  # seconds measured before a hit, so that its beginning is not cut


def find_hits(
    sound: Sound,
    *,
    near: Iterable[float] | None = None,
    within: float = 0.06,
    min_gap: float = 0.09,
    quietest_db: float = -14.0,
    lowest_hz: float = 150.0,
) -> list[float]:
    """The times in seconds at which hits begin.

    A hit is a sudden rise of what the sound has above lowest_hz, where it is not blurred by the
    swings of a low tone. quietest_db is how far below the loudest hit one may be, and min_gap how
    soon another may follow. A rise soon after a hit that stays below it is taken for a part of it.

    With near, rough times of the hits, only the strongest rise within so many seconds of each is
    taken, however quiet it is. Those without one are left out.
    """
    level = _levels(sound, lowest_hz)
    ahead = round(0.01 / _STEP)
    peak = np.array([level[i : i + ahead].max() for i in range(len(level))])
    back = round(_RISE_TIME / _STEP)
    before = np.concatenate([np.full(back, -120.0), level[:-back]])[: len(level)]
    rise = level - np.maximum(before, level.max() - 40)

    if near is not None:
        found = set()
        for time in near:
            first = max(0, round((time - within) / _STEP))
            nearby = rise[first : round((time + within) / _STEP) + 1]
            if len(nearby) and nearby.max() >= _RISE:
                start = first + int(nearby.argmax())
                while start > 0 and rise[start - 1] >= _RISE:
                    start -= 1
                found.add(start)
        return [i * _STEP for i in sorted(found)]

    hits: list[int] = []
    for i in np.flatnonzero((rise >= _RISE) & (peak >= level.max() + quietest_db)):
        if hits:
            gap = (i - hits[-1]) * _STEP
            if gap < min_gap or (gap < 1.5 * min_gap and peak[i] < peak[hits[-1]] - 3):
                continue
        hits.append(int(i))
    return [i * _STEP for i in hits]


def _levels(sound: Sound, lowest_hz: float) -> np.ndarray:
    high = sosfilt(butter(2, lowest_hz, "highpass", fs=sound.rate, output="sos"), sound.samples)
    total = np.concatenate([[0.0], np.cumsum(high**2)])
    ends = (np.arange(int(sound.seconds / _STEP)) * _STEP * sound.rate).astype(int) + 1
    starts = np.maximum(0, ends - round(_WINDOW * sound.rate))
    return _db((total[ends] - total[starts]) / (_WINDOW * sound.rate))


@dataclass(frozen=True)
class Difference:
    """A level of both sounds in dB, averaged over the hits."""

    first: float
    second: float
    low: float  # the smallest difference of a single hit
    high: float  # and the largest

    @property
    def mean(self) -> float:
        """The first minus the second."""
        return self.first - self.second

    def __str__(self) -> str:
        return f"{self.first:7.1f} {self.second:7.1f} {self.mean:+7.1f}   ({self.low:+.1f} .. {self.high:+.1f})"


@dataclass(frozen=True)
class HitComparison:
    """Two sounds compared hit by hit. Differences are the first minus the second, in dB."""

    seconds: float  # how long a stretch of every hit was measured
    hits: tuple[list[float], list[float]]  # all hits of both sounds
    pairs: list[tuple[float, float]]  # the hits compared
    peak: Difference
    rms: Difference
    loudness: Difference  # in LUFS of one channel, without the gates
    bands: dict[tuple[float, float], Difference]  # by Hz
    moments: dict[tuple[float, float], Difference]  # by seconds after the hit

    def __str__(self) -> str:
        delays = [(a - b) * 1000 for a, b in self.pairs]
        lines = [
            f"{len(self.pairs)} pairs compared, of {len(self.hits[0])} and {len(self.hits[1])} hits, {self.seconds * 1000:.0f} ms of each",
            f"the first sound is later by {np.mean(delays):+.1f} ms ({min(delays):+.1f} .. {max(delays):+.1f})",
            "",
            f"{'dB':16}{'first':>7} {'second':>7} {'diff':>7}   (over the hits)",
            f"{'peak':16}{self.peak}",
            f"{'RMS':16}{self.rms}",
            f"{'loudness':16}{self.loudness}",
            *(f"{f'{low:g}-{high:g} Hz':16}{difference}" for (low, high), difference in self.bands.items()),
            *(f"{f'{a * 1000:.0f}-{b * 1000:.0f} ms':16}{difference}" for (a, b), difference in self.moments.items()),
        ]
        return "\n".join(lines)


def compare_hits(
    first: Sound,
    second: Sound,
    *,
    hits: tuple[Sequence[float], Sequence[float]] | None = None,
    seconds: float = 0.2,
    within: float = 0.06,
    bands: Sequence[tuple[float, float]] = BANDS,
) -> HitComparison:
    """Compares the hits of two sounds that begin at the same place of the music.

    hits are the times of the hits of both, found by find_hits unless given. Hits at most within
    seconds apart are a pair. Pairs are left out when either sound has another hit, or ends,
    before seconds have passed.
    """
    if seconds <= 0:
        raise ValueError(f"seconds must be more than 0, not {seconds}")
    second = second.at_rate(first.rate)
    rate = first.rate
    found = tuple(sorted(h) for h in hits) if hits else (find_hits(first), find_hits(second))
    pairs = [
        (a, b)
        for a, b in _pair(*found, within)
        if _is_alone(a, found[0], seconds, first) and _is_alone(b, found[1], seconds, second)
    ]
    if not pairs:
        raise ValueError(
            f"no hits to compare: the sounds have {len(found[0])} and {len(found[1])} hits, and no two of them are within "
            f"{within} s of each other with no other hit for {seconds} s"
        )

    lead, length = round(_LEAD * rate), round(seconds * rate)
    cut = [np.array([_cut(s.samples, round(t * rate), lead, length) for t in times]) for s, times in zip((first, second), zip(*pairs))]
    weighted = [
        np.array([_cut(samples, round(t * rate), lead, length) for t in times])
        for samples, times in zip((_k_weighted(first), _k_weighted(second)), zip(*pairs))
    ]

    size = 2 ** int(np.ceil(np.log2((lead + length) * 4)))
    frequencies = np.fft.rfftfreq(size, 1 / rate)
    spectra = [np.abs(np.fft.rfft(c * _fades(lead, length, rate), size, axis=1)) ** 2 * 2 / size / length for c in cut]

    def band(low: float, high: float) -> Difference:
        inside = (frequencies >= low) & (frequencies < high)
        return _difference(*(s[:, inside].sum(axis=1) for s in spectra))

    def moment(begin: float, end: float) -> Difference:
        inside = slice(lead + round(begin * rate), lead + round(end * rate))
        return _difference(*((c[:, inside] ** 2).mean(axis=1) for c in cut))

    ends = [m for m in MOMENTS if m < seconds] + [seconds]
    return HitComparison(
        seconds,
        found,
        pairs,
        peak=_difference(*((c**2).max(axis=1) for c in cut)),
        rms=_difference(*((c**2).mean(axis=1) for c in cut)),
        loudness=_difference(*((w**2).mean(axis=1) for w in weighted)),
        bands={(low, high): band(low, high) for low, high in bands if high <= rate / 2},
        moments={(a, b): moment(a, b) for a, b in zip(ends, ends[1:])},
    )


def _pair(first: Sequence[float], second: Sequence[float], within: float) -> list[tuple[float, float]]:
    """Every two hits that are each other's nearest."""
    if not first or not second:
        return []
    a, b = np.array(first), np.array(second)
    distance = np.abs(a[:, None] - b)
    return [
        (first[i], second[j])
        for i, j in enumerate(distance.argmin(axis=1))
        if distance[i, j] <= within and distance[:, j].argmin() == i
    ]


def _is_alone(hit: float, hits: Sequence[float], seconds: float, sound: Sound) -> bool:
    return hit + seconds <= sound.seconds and not any(0 < other - hit < seconds for other in hits)


def _cut(samples: np.ndarray, start: int, lead: int, length: int) -> np.ndarray:
    part = samples[max(0, start - lead) : start + length]
    return np.concatenate([np.zeros(lead + length - len(part)), part])


def _fades(lead: int, length: int, rate: int) -> np.ndarray:
    """Keeps the edges of the cut from showing up as high frequencies."""
    window = np.ones(lead + length)
    window[:lead] = np.linspace(0, 1, lead, endpoint=False)
    out = min(length // 4, round(0.01 * rate))
    window[-out:] *= np.cos(np.linspace(0, np.pi / 2, out)) ** 2
    return window


def _k_weighted(sound: Sound) -> np.ndarray:
    """The weighting of loudness in ITU-R BS.1770, for any sample rate."""
    k = np.tan(np.pi * 1681.974450955533 / sound.rate)
    q, high = 0.7071752369554196, 10 ** (3.999843853973347 / 20)
    middle = high**0.4996667741545416
    d = 1 + k / q + k * k
    shelf = [(high + middle * k / q + k * k) / d, 2 * (k * k - high) / d, (high - middle * k / q + k * k) / d]
    samples = lfilter(shelf, [1, 2 * (k * k - 1) / d, (1 - k / q + k * k) / d], sound.samples)
    k, q = np.tan(np.pi * 38.13547087602444 / sound.rate), 0.5003270373238773
    d = 1 + k / q + k * k
    samples = lfilter([1, -2, 1], [1, 2 * (k * k - 1) / d, (1 - k / q + k * k) / d], samples)
    return samples * 10 ** (-0.691 / 20)


def _difference(first: np.ndarray, second: np.ndarray) -> Difference:
    """Of the power of every hit in both sounds."""
    each = _db(first) - _db(second)
    return Difference(_db(first.mean()), _db(second.mean()), float(each.min()), float(each.max()))


def _db(power):
    return 10 * np.log10(np.maximum(power, 1e-12))
