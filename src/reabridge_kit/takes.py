"""Judging a sound that comes out a little different each time by several renders of it."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import numpy as np
from reabridge import Project
from scipy.ndimage import maximum_filter1d

from .hits import _STEP, BANDS, HitComparison, _levels, compare_hits, find_hits
from .sound import Sound, _local, read_sound

_FAINT = -14.0  # dB below the louder hits; what is quieter is not reported
_AS_LOUD = 3.0  # dB by which a sound may be below the louder hits and still count as loud as they are
_STANDS_OUT = 10.0  # dB above the other takes at the same moment
_JITTER = 0.02  # seconds by which the same sound may move between takes
_ONE_SOUND = 0.05  # seconds in which what is found is one sound
_RINGING = 0.15  # seconds after a hit in which its own sound may rise again


async def render_takes(project: Project, directory: str | os.PathLike[str], count: int = 5) -> list[Sound]:
    """Renders the whole project count times in a row, and gives what came out.

    Instruments such as MODO DRUM have several versions of each hit, and play them in turn. They begin
    with the first when they are loaded, so each project.render() gives every note the same version
    again. Here they are loaded once and go on in their turn from take to take.

    directory is an absolute path on the machine REAPER runs on, which this program can read too.
    The files are written there and deleted once they are read.
    """
    if count < 1:
        raise ValueError(f"count must be at least 1, not {count}")
    name = uuid.uuid4().hex
    paths = [f"{os.fspath(directory)}/take-{name}-{i}.wav" for i in range(count)]
    try:
        await project.render(*paths)
        return [read_sound(path) for path in paths]
    finally:
        for path in paths:
            _local(path).unlink(missing_ok=True)


@dataclass(frozen=True)
class Spread:
    """The mean difference of every take from the reference, in dB."""

    takes: tuple[float, ...]

    @property
    def mean(self) -> float:
        return float(np.mean(self.takes))

    @property
    def deviation(self) -> float:
        """The standard deviation of one take: how far off judging by a single render would be."""
        return float(np.std(self.takes, ddof=1))

    @property
    def error(self) -> float:
        """The standard error of the mean, as long as the takes are not repetitions of each other."""
        return self.deviation / len(self.takes) ** 0.5

    def __str__(self) -> str:
        return f"{self.mean:+7.1f} {self.deviation:7.2f} {self.error:7.2f}"


@dataclass(frozen=True)
class Stray:
    """A loud sound of a take that the others lack, or that all have where no hit is."""

    take: int  # its index
    seconds: float
    peak_db: float  # 0 is full scale

    def __str__(self) -> str:
        return f"take {self.take} has a sound of {self.peak_db:+.1f} dBFS at {self.seconds:.3f} s that does not belong to the hits"


@dataclass(frozen=True)
class TakesComparison:
    """Several takes compared with one reference. Differences are the takes minus the reference, in dB."""

    comparisons: list[HitComparison]  # of each take
    strays: list[Stray]
    peak: Spread
    rms: Spread
    loudness: Spread
    bands: dict[tuple[float, float], Spread]
    moments: dict[tuple[float, float], Spread]

    def __str__(self) -> str:
        pairs = [len(c.pairs) for c in self.comparisons]
        return "\n".join(
            [
                f"{len(pairs)} takes, {min(pairs)} to {max(pairs)} pairs of hits in each",
                *(f"WARNING: {stray}" for stray in self.strays),
                "",
                f"{'dB':16}{'mean':>7} {'dev':>7} {'error':>7}   (over the takes)",
                f"{'peak':16}{self.peak}",
                f"{'RMS':16}{self.rms}",
                f"{'loudness':16}{self.loudness}",
                *(f"{f'{low:g}-{high:g} Hz':16}{spread}" for (low, high), spread in self.bands.items()),
                *(f"{f'{a * 1000:.0f}-{b * 1000:.0f} ms':16}{spread}" for (a, b), spread in self.moments.items()),
            ]
        )


def compare_takes(
    takes: Sequence[Sound],
    reference: Sound,
    *,
    near: Iterable[float] | None = None,
    seconds: float = 0.2,
    within: float = 0.06,
    bands: Sequence[tuple[float, float]] = BANDS,
) -> TakesComparison:
    """Compares several renders of the same music with a reference, as compare_hits does with one.

    Two settings differ when their means do by clearly more than their errors, e.g. by three times as
    much. Below that it may be luck.

    near are the rough times in seconds of all hits, from the notes for example. Without it, a hit is
    what at least half of the takes have at the same place.

    strays are sounds not much quieter than the hits that stand out from the other takes at the same
    moment by 10 dB, such as the pops some instruments make now and then. A sound that most takes
    have is one only with near, when it is away from the hits and as loud as the louder of them.
    """
    if len(takes) < 2:
        raise ValueError("a spread needs at least two takes")
    near = None if near is None else sorted(near)
    expected = _common(takes, within) if near is None else near
    wanted = find_hits(reference) if near is None else find_hits(reference, near=near, within=within)
    hits = [find_hits(take, near=expected, within=within) for take in takes]
    comparisons = [
        compare_hits(take, reference, hits=(times, wanted), seconds=seconds, within=within, bands=bands)
        for take, times in zip(takes, hits)
    ]

    def spread(of) -> Spread:
        return Spread(tuple(of(comparison).mean for comparison in comparisons))

    return TakesComparison(
        comparisons,
        _strays(takes, hits, expected, within),
        peak=spread(lambda c: c.peak),
        rms=spread(lambda c: c.rms),
        loudness=spread(lambda c: c.loudness),
        bands={band: spread(lambda c: c.bands[band]) for band in comparisons[0].bands},
        moments={moment: spread(lambda c: c.moments[moment]) for moment in comparisons[0].moments},
    )


def _common(takes: Sequence[Sound], within: float) -> list[float]:
    """The times at which at least half of the takes have a hit."""
    found = sorted((time, i) for i, take in enumerate(takes) for time in find_hits(take))
    common = []
    while found:
        group = [(time, i) for time, i in found if time - found[0][0] <= within]
        found = found[len(group) :]
        if len({i for _, i in group}) * 2 >= len(takes):
            common.append(float(np.median([time for time, _ in group])))
    return common


def _strays(takes: Sequence[Sound], hits: list[list[float]], expected: list[float], within: float) -> list[Stray]:
    levels = [_levels(take, 150.0) for take in takes]
    length = min(map(len, levels))
    levels = np.array([level[:length] for level in levels])
    nearby = maximum_filter1d(levels, 2 * round(_JITTER / _STEP) + 1, axis=1)
    ahead = round(0.01 / _STEP)

    def peak(take: int, time: float) -> float:
        first = round(time / _STEP)
        return float(levels[take, first : first + ahead].max(initial=-120.0))

    # Of the louder hits, as what was taken for hits may hold many faint ones.
    usual = float(np.percentile([peak(i, hit) for i, times in enumerate(hits) for hit in times], 90))
    strays = []
    for i, take in enumerate(takes):
        others = np.median(np.delete(nearby, i, axis=0), axis=0)
        times = list(np.flatnonzero((levels[i] >= others + _STANDS_OUT) & (levels[i] >= usual + _FAINT)) * _STEP)
        for time in find_hits(take, min_gap=0.02, quietest_db=usual - _AS_LOUD - float(levels[i].max())):
            rings = any(0 < time - hit < _RINGING and peak(i, time) < peak(i, hit) for hit in hits[i])
            if not rings and all(abs(time - hit) > within for hit in [*hits[i], *expected]):
                times.append(time)
        last = -1.0
        for time in sorted(times):
            if time - last > _ONE_SOUND:
                first = round(time * take.rate)
                loudest = np.abs(take.samples[first : first + round(_ONE_SOUND * take.rate)]).max()
                strays.append(Stray(i, float(time), float(20 * np.log10(loudest))))
            last = time
    return strays
