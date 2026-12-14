"""Turning the tabs of Guitar Pro into riffs and strum patterns, as the buttons of Ample Guitar SC do."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path
from typing import Iterator

from .chords import FRETS
from .riff import OPEN_STRINGS, Pattern, Riff, RiffNoise, RiffNote, RiffPoint, RiffSlideOut, Stroke
from .tab_files import VIBRATO, Beat, Measure, Note, Track, read_tab

_ACCENT = 126
_STACCATO = Fraction(1, 8)
_LEGATO_OVERLAP = Fraction(1, 24)  # beats: enough for the next note to be slid or hammered
_SHORTEST = Fraction(1, 32)
_BEFORE_END = Fraction(1, 96)
_SLIDE_OUT = Fraction(1, 8)
# The noise of a slapped dead note, by its string, and of the other dead beats, one after the other
_SLAPPED = {1: "Slap", 2: "Silent Stroke", 3: "Scratch", 4: "FX Slide 2", 5: "Pick Scrape", 6: "FX Slide 1"}
_DEAD = ("Downstroke Noise 1", "Upstroke Noise 1", "Downstroke Noise 2", "Upstroke Noise 2")
# The frets where the string is touched for its harmonics, and how far above the open string these are, in semitones
_NODES = {12: 12, 7: 19, 19: 19, 5: 24, 24: 24, 4: 28, 9: 28, 16: 28, 3.2: 31, 2.7: 34, 2.4: 36}
_STAYS = "Mute 2", 30  # the stroke for a rest, which stops what sounds
_CELLS = 16


@dataclass
class Tab:
    """A tab of Guitar Pro.

        tab = Tab.load("song.gp")
        guitar.riff = tab.riff(track=2, first=9, last=16)
        guitar.patterns[1] = tab.pattern(measure=9, track=2)

    The riff has the notes on the strings and frets of the tab, with their dynamics, ties, slides, hammer-ons, palm
    mutes, harmonics, dead notes, vibrato and bends, and the pattern has its strokes. Repeats are not played again, and
    grace notes, trills and tremolo picking are left out.
    """

    name: str
    tempo: float
    _tracks: list[Track]

    @classmethod
    def load(cls, path: str | os.PathLike[str]) -> Tab:
        """The tab in a .gp, .gpx, .gp5, .gp4 or .gp3 file of this machine. ValueError is raised if it is not one."""
        return cls(*read_tab(Path(path)))

    @property
    def tracks(self) -> list[str]:
        """The names of the tracks, of which the first one is track 1."""
        return [track.name for track in self._tracks]

    def measures(self, track: int = 1) -> int:
        """How many measures a track has."""
        return len(self._track(track).measures)

    def tuning(self, track: int = 1) -> dict[str, int]:
        """The settings that give the guitar the tuning and the capo of a track."""
        source = self._track(track)
        tunes = {f"string{n}_tune": pitch - OPEN_STRINGS[n - 1] for n, pitch in enumerate(source.pitches, 1)}
        return tunes | {"capo": source.capo}

    def riff(self, track: int = 1, first: int = 1, last: int | None = None, *, bend_range: float = 2) -> Riff:
        """The measures first to last of a track as a riff.

        bend_range is the setting of the guitar, in semitones. ValueError is raised if the tab bends further. What is
        above the 22 frets of this guitar is put on a higher string, and ValueError is raised if there is no free one.
        """
        measures = self._measures(track, first, last)
        pitches = self._track(track).pitches
        riff = Riff(self.name, time_signature=measures[0].time_signature, tempo=self.tempo, loop=False)
        total = sum(measure.length for measure in measures)
        riff.measures = math.ceil(total / measures[0].bar)
        writer = _Writer(riff, self.tempo, bend_range)
        for voice in range(max(len(measure.voices) for measure in measures)):
            writer.write(
                (at, place, end, _within_frets(beat, pitches, first + measure))
                for at, measure, place, end, beat in _voice(measures, voice)
            )
        writer.settle()
        riff.notes.sort(key=lambda note: (note.start, -note.string))
        riff.noises.sort(key=lambda noise: noise.start)
        for points in riff.curves.values():
            points.sort(key=lambda point: point.at)
        return riff

    def pattern(self, measure: int, track: int = 1) -> Pattern:
        """The strokes of one measure, as far as the 16 cells of a pattern go. A rest is a soft "Mute 2"."""
        (source,) = self._measures(track, measure, measure)
        signature = source.time_signature if source.time_signature in ("2/4", "3/4", "4/4", "6/8") else "4/4"
        pattern = Pattern(f"{self.name} {measure}", time_signature=signature, tempo=self.tempo)
        taken: set[tuple[str, int]] = set()
        for beat in (beat for voice in source.voices for beat in voice):
            cell = int(beat.start * 4) + 1
            cells = max(int((beat.start + beat.length) * 4) - cell + 1, 1)
            if cell > _CELLS:
                continue
            for kind, velocity in _strokes(beat):
                if (kind, cell) not in taken:
                    taken |= {(kind, n) for n in range(cell, cell + cells)}
                    pattern.strokes.append(Stroke(kind, cell, min(cells, _CELLS + 1 - cell), velocity))
        return pattern

    def _track(self, number: int) -> Track:
        if not 1 <= number <= len(self._tracks):
            raise ValueError(f"the tracks are those from 1 to {len(self._tracks)}, not {number}")
        track = self._tracks[number - 1]
        if len(track.pitches) != 6:
            raise ValueError(f"track {number}, {track.name!r}, is for {len(track.pitches)} strings, not for 6")
        return track

    def _measures(self, track: int, first: int, last: int | None) -> list[Measure]:
        measures = self._track(track).measures
        last = len(measures) if last is None else last
        if not 1 <= first <= last <= len(measures):
            raise ValueError(f"the measures are those from 1 to {len(measures)}, not {first} to {last}")
        return measures[first - 1 : last]


def _voice(measures: list[Measure], voice: int) -> Iterator[tuple[Fraction, int, int, Fraction, Beat]]:
    """The beats of a voice: when they start, their measure, their place in it, and when that measure ends."""
    at = Fraction(0)
    for number, measure in enumerate(measures):
        if voice < len(measure.voices):
            for place, beat in enumerate(measure.voices[voice]):
                yield at + beat.start, number, place, at + measure.length, beat
        at += measure.length


def _within_frets(beat: Beat, pitches: tuple[int, ...], measure: int) -> Beat:
    """The beat with the frets that this guitar is given for its notes."""
    notes = []
    for note in beat.notes:
        string, fret = note.string, note.fret if note.harmonic is None else _harmonic_fret(note.harmonic)
        while fret > FRETS:
            string -= 1
            if not string or any(other.string == string for other in beat.notes):
                above = f"above the {FRETS} frets of this guitar"
                raise ValueError(f"measure {measure} has a note on string {note.string} that is {above}")
            fret -= pitches[string - 1] - pitches[string]
        notes.append(replace(note, string=string, fret=fret))
    return replace(beat, notes=tuple(notes))


def _strokes(beat: Beat) -> list[tuple[str, int]]:
    heard = [note for note in beat.notes if not note.dead]
    if not beat.notes:
        return [_STAYS]
    if not heard:
        return [("Mute 1", beat.velocity)]
    if beat.brush and len(heard) > 1:
        damped = any(note.palm_muted for note in heard)
        return [(f"Damped {beat.brush}" if damped else beat.brush, beat.velocity)]
    return [(f"String {note.string}", beat.velocity) for note in heard if not note.tied]


class _Writer:
    """Writes the beats of one voice after the other into a riff."""

    def __init__(self, riff: Riff, tempo: float, bend_range: float) -> None:
        self._riff = riff
        self._bend_range = bend_range
        self._beats_per_ms = tempo / 60000

    def write(self, beats: Iterator[tuple[Fraction, int, Fraction, Beat]]) -> None:
        last: dict[int, int] = {}  # the place in the notes of the last one on each string
        ringing: dict[int, Fraction] = {}  # until when they ring
        notes = self._riff.notes

        def end(string: int, at: Fraction) -> None:
            """Ends what rings on a string."""
            if string in ringing:
                note = notes[last[string]]
                until = min(ringing.pop(string), at)
                if until > note.start + note.length:
                    notes[last[string]] = replace(note, length=until - note.start)

        for start, place, bar_end, beat in beats:
            if not beat.notes:
                for string in list(ringing):
                    end(string, start)
                continue
            heard = [note for note in beat.notes if not note.dead]
            if not heard:
                for note in beat.notes:
                    end(note.string, start)
                self._riff.noises.append(
                    RiffNoise(float(start), float(beat.length), _noise(beat, place), beat.velocity)
                )
                continue
            palm_muted = any(note.palm_muted for note in heard)
            heard.sort(key=lambda note: note.string, reverse=beat.brush == "Down")
            between = (beat.brush_ms / len(heard) + 4) * self._beats_per_ms if beat.brush else 0  # as it is played
            for n, note in enumerate(heard):
                until = start + beat.length
                if note.tied and note.string in last:
                    place_ = last[note.string]
                    before = notes[place_]
                    if before.start + before.length < until:
                        notes[place_] = replace(before, length=until - before.start)
                else:
                    end(note.string, start)
                    late = Fraction(between * n).limit_denominator(1000)
                    last[note.string] = len(notes)
                    notes.append(
                        RiffNote(
                            note.string,
                            note.fret,
                            start + late,
                            min(_STACCATO, beat.length) if note.staccato else beat.length - late,
                            _ACCENT if note.accent else beat.velocity,
                            _articulation(note, palm_muted),
                        )
                    )
                if note.rings:
                    ringing[note.string] = bar_end
                self._ornaments(note, beat, start, until)
                if note.slides or note.hammers:
                    self._join(last[note.string], "Slide" if note.slides else "Hammer-On & Pull-Off")
        for string in list(ringing):
            end(string, ringing[string])

    def _join(self, place: int, legato: str) -> None:
        self._riff.notes[place] = replace(self._riff.notes[place], legato=legato)

    def _ornaments(self, note: Note, beat: Beat, start: Fraction, until: Fraction) -> None:
        riff = self._riff
        if note.slides_out:
            out = RiffSlideOut(float(start + beat.length / 2), float(min(_SLIDE_OUT, beat.length / 2)), 30)
            if out not in riff.slide_outs:
                riff.slide_outs.append(out)
        if depth := beat.vibrato or (VIBRATO if note.vibrato else 0):
            self._curve(1, [(start, depth), (until, 0)])
        if note.bend:
            if (furthest := max(semitones for _, semitones in note.bend)) > self._bend_range:
                raise ValueError(f"the tab bends by {furthest:g} semitones, and the bend_range is {self._bend_range:g}")
            before_end = until - _BEFORE_END  # where the string goes back to its pitch for the next note
            points = [
                (
                    min(start + Fraction(at).limit_denominator(1000) * beat.length, before_end),
                    semitones / self._bend_range * 100,
                )
                for at, semitones in note.bend
            ]
            self._curve("bend", points, (0.5, 0.5))
            self._curve("bend", [(until, 0)])

    def _curve(self, name: str | int, points: list, shape: tuple[float, float] | None = None) -> None:
        curve = self._riff.curves.setdefault(name, [])
        for at, value in points:
            curve[:] = [point for point in curve if point.at != float(at)]
            curve.append(RiffPoint(float(at), value, shape if at != points[-1][0] else None))

    def settle(self) -> None:
        """To be called after the last voice: lets the notes that lead into the next one on their string overlap it."""
        strings: dict[int, RiffNote] = {}
        notes = self._riff.notes
        for place in sorted(range(len(notes)), key=lambda place: notes[place].start, reverse=True):
            note = notes[place]
            following = strings.get(note.string)
            if note.legato is not None:
                if following is not None and abs(note.start + note.length - following.start) < _LEGATO_OVERLAP:
                    note = replace(note, length=following.start + _LEGATO_OVERLAP - note.start)
                else:
                    note = replace(note, legato=None)
            strings[note.string] = note
            length = note.length if note.length > 0 else _SHORTEST  # a slow brush can be longer than its beat
            notes[place] = replace(note, start=float(note.start + note.length - length), length=float(length))


def _noise(beat: Beat, place: int) -> str:
    if beat.slapped:
        return _SLAPPED[beat.notes[0].string]
    if any(note.ghost for note in beat.notes):
        return "Silent Press"
    return _DEAD[place % len(_DEAD)]


def _harmonic_fret(touched: float) -> int:
    """The fret that a "Natural Harmonic" is given for one touched there: it sounds an octave above its fret."""
    semitones = min(_NODES, key=lambda node: abs(node - touched))
    return _NODES[semitones] - 12


def _articulation(note: Note, palm_muted: bool) -> str:
    if note.harmonic is not None:
        return "Natural Harmonic"
    if note.pinched:
        return "Pinch Harmonic"
    if palm_muted:
        return "Palm Mute"
    return "Slide In" if note.slides_in else "Sustain"
