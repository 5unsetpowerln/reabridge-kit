"""Turning the tabs of Guitar Pro into riffs and strum patterns, as the buttons of Ample Guitar SC do."""

from __future__ import annotations

import math
import os
import zipfile
from dataclasses import dataclass, field, replace
from fractions import Fraction
from pathlib import Path
from typing import Iterator
from xml.etree import ElementTree

from .riff import Pattern, Riff, RiffNoise, RiffNote, RiffPoint, RiffSlideOut, Stroke

_VELOCITIES = {"PPP": 15, "PP": 30, "P": 50, "MP": 60, "MF": 80, "F": 100, "FF": 120, "FFF": 127}
_ACCENT = 26
_LEGATO_OVERLAP = Fraction(1, 24)  # beats: enough for the next note to be slid or hammered
_SHORTEST = Fraction(1, 32)
_BEFORE_END = Fraction(1, 96)
_SLIDE_OUT = Fraction(1, 8)
_VIBRATO, _WIDE_VIBRATO = 93, 127
# The noise of a slapped dead note, by its string, and of the other dead beats, one after the other
_SLAPPED = {1: "Slap", 2: "Silent Stroke", 3: "Scratch", 4: "FX Slide 2", 5: "Pick Scrape", 6: "FX Slide 1"}
_DEAD = ("Downstroke Noise 1", "Upstroke Noise 1", "Downstroke Noise 2", "Upstroke Noise 2")
_STAYS = "Mute 2", 30  # the stroke for a rest, which stops what sounds
_CELLS = 16


@dataclass(frozen=True)
class _Note:
    string: int
    """From 1, the highest one."""
    fret: int
    tied: bool = False
    """It goes on from the note before it."""
    dead: bool = False
    palm_muted: bool = False
    harmonic: str | None = None
    slides: bool = False
    slides_in: bool = False
    slides_out: bool = False
    hammers: bool = False
    rings: bool = False
    staccato: bool = False
    accent: bool = False
    ghost: bool = False
    vibrato: bool = False
    bend: tuple[tuple[float, float], ...] = ()
    """(place in the note from 0 to 1, semitones)"""


@dataclass(frozen=True)
class _Beat:
    start: Fraction
    """From the start of its measure, in quarter notes."""
    length: Fraction
    velocity: int
    notes: tuple[_Note, ...] = ()
    brush: str | None = None
    """Down or Up"""
    brush_ms: int = 30
    popped: bool = False
    slapped: bool = False
    vibrato: int = 0


@dataclass
class _Measure:
    length: Fraction
    time_signature: str
    voices: list[list[_Beat]] = field(default_factory=list)


@dataclass
class _Track:
    name: str
    strings: int
    measures: list[_Measure]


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
    _tracks: list[_Track]

    @classmethod
    def load(cls, path: str | os.PathLike[str]) -> Tab:
        """The tab in a .gp file of this machine. ValueError is raised if it is not one."""
        path = Path(path)
        try:
            with zipfile.ZipFile(path) as file:
                return _tab_of(ElementTree.fromstring(file.read("Content/score.gpif")), path.stem)
        except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, AttributeError, TypeError, IndexError) as e:
            raise ValueError(f"{path} is not a .gp file of Guitar Pro 7 or 8: {e!r}") from e

    @property
    def tracks(self) -> list[str]:
        """The names of the tracks, of which the first one is track 1."""
        return [track.name for track in self._tracks]

    def measures(self, track: int = 1) -> int:
        """How many measures a track has."""
        return len(self._track(track).measures)

    def riff(self, track: int = 1, first: int = 1, last: int | None = None, *, bend_range: float = 2) -> Riff:
        """The measures first to last of a track as a riff.

        bend_range is the setting of the guitar, in semitones. ValueError is raised if the tab bends further.
        """
        measures = self._measures(track, first, last)
        riff = Riff(self.name, time_signature=measures[0].time_signature, tempo=self.tempo, loop=False)
        total = sum(measure.length for measure in measures)
        riff.measures = math.ceil(total / measures[0].length)
        writer = _Writer(riff, self.tempo, bend_range)
        for voice in range(max(len(measure.voices) for measure in measures)):
            writer.write(_voice(measures, voice))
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

    def _track(self, number: int) -> _Track:
        if not 1 <= number <= len(self._tracks):
            raise ValueError(f"the tracks are those from 1 to {len(self._tracks)}, not {number}")
        track = self._tracks[number - 1]
        if track.strings != 6:
            raise ValueError(f"track {number}, {track.name!r}, is for {track.strings} strings, not for 6")
        return track

    def _measures(self, track: int, first: int, last: int | None) -> list[_Measure]:
        measures = self._track(track).measures
        last = len(measures) if last is None else last
        if not 1 <= first <= last <= len(measures):
            raise ValueError(f"the measures are those from 1 to {len(measures)}, not {first} to {last}")
        return measures[first - 1 : last]


def _voice(measures: list[_Measure], voice: int) -> Iterator[tuple[Fraction, int, Fraction, _Beat]]:
    """The beats of a voice: when they start, their place in the measure, and when that measure ends."""
    at = Fraction(0)
    for measure in measures:
        if voice < len(measure.voices):
            for place, beat in enumerate(measure.voices[voice]):
                yield at + beat.start, place, at + measure.length, beat
        at += measure.length


def _strokes(beat: _Beat) -> list[tuple[str, int]]:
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

    def write(self, beats: Iterator[tuple[Fraction, int, Fraction, _Beat]]) -> None:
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
                            beat.length / 2 if note.staccato else beat.length - late,
                            min(beat.velocity + (_ACCENT if note.accent else 0), 127),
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

    def _ornaments(self, note: _Note, beat: _Beat, start: Fraction, until: Fraction) -> None:
        riff = self._riff
        if note.slides_out:
            out = RiffSlideOut(float(start + beat.length / 2), float(min(_SLIDE_OUT, beat.length / 2)), 30)
            if out not in riff.slide_outs:
                riff.slide_outs.append(out)
        if depth := beat.vibrato or (_VIBRATO if note.vibrato else 0):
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


def _noise(beat: _Beat, place: int) -> str:
    if beat.slapped:
        return _SLAPPED[beat.notes[0].string]
    if any(note.ghost for note in beat.notes):
        return "Silent Press"
    return _DEAD[place % len(_DEAD)]


def _articulation(note: _Note, palm_muted: bool) -> str:
    if note.harmonic is not None:
        return "Natural Harmonic" if note.harmonic == "Natural" else "Pinch Harmonic"
    if palm_muted:
        return "Palm Mute"
    return "Slide In" if note.slides_in else "Sustain"


# What is in a .gp file: the parts of the score refer to each other by their ids.
_BRUSH_MS = "687935489"
_NOTE_VALUES = ("Whole", "Half", "Quarter", "Eighth", "16th", "32nd", "64th", "128th", "256th")


def _tab_of(root: ElementTree.Element, name: str) -> Tab:
    parts = {tag: {e.get("id"): e for e in root.find(tag)} for tag in ("Bars", "Voices", "Beats", "Notes", "Rhythms")}
    tempo = next(
        (
            float(automation.findtext("Value").split()[0])
            for automation in root.iter("Automation")
            if automation.findtext("Type") == "Tempo"
        ),
        120.0,
    )
    tracks = []
    for element in root.find("Tracks"):
        tuning = next((p for p in element.iter("Property") if p.get("name") == "Tuning"), None)
        strings = len(tuning.findtext("Pitches").split()) if tuning is not None else 0
        tracks.append(_Track(element.findtext("Name").strip(), strings, []))
    for master in root.find("MasterBars"):
        signature = master.findtext("Time")
        count, unit = map(int, signature.split("/"))
        for track, bar in zip(tracks, master.findtext("Bars").split()):
            voices = [
                _beats_of(parts["Voices"][voice], parts, track.strings)
                for voice in parts["Bars"][bar].findtext("Voices").split()
                if voice != "-1"
            ]
            track.measures.append(_Measure(Fraction(4 * count, unit), signature, voices))
    title = (root.findtext("Score/Title") or "").strip()
    return Tab(title or name, tempo, tracks)


def _beats_of(voice: ElementTree.Element, parts: dict, strings: int) -> list[_Beat]:
    result, at = [], Fraction(0)
    velocity = _VELOCITIES["F"]
    for id_ in voice.findtext("Beats").split():
        beat = parts["Beats"][id_]
        velocity = _VELOCITIES.get(beat.findtext("Dynamic"), velocity)
        if beat.find("GraceNotes") is not None:
            continue
        rhythm = parts["Rhythms"][beat.find("Rhythm").get("ref")]
        length = Fraction(4, 2 ** _NOTE_VALUES.index(rhythm.findtext("NoteValue")))
        if (dots := rhythm.find("AugmentationDot")) is not None:
            length *= 2 - Fraction(1, 2 ** int(dots.get("count")))
        for tag in ("PrimaryTuplet", "SecondaryTuplet"):
            if (tuplet := rhythm.find(tag)) is not None:
                length *= Fraction(int(tuplet.get("den")), int(tuplet.get("num")))
        has = _properties(beat)
        notes = tuple(_note_of(parts["Notes"][n], strings) for n in (beat.findtext("Notes") or "").split())
        result.append(
            _Beat(
                at,
                length,
                127 if "Popped" in has else velocity,
                notes,
                has.get("Brush"),
                next((int(x.findtext("Int")) for x in beat.iter("XProperty") if x.get("id") == _BRUSH_MS), 30),
                "Popped" in has,
                "Slapped" in has,
                {"Wide": _WIDE_VIBRATO, "Slight": _VIBRATO}.get(has.get("VibratoWTremBar"), 0),
            )
        )
        at += length
    return result


def _note_of(note: ElementTree.Element, strings: int) -> _Note:
    has = _properties(note)
    slide, accent = int(has.get("Slide", 0)), int(note.findtext("Accent") or 0)
    tie = note.find("Tie")
    bend = ()
    if "Bended" in has:
        places = (("Origin", "Origin"), ("MiddleOffset1", "Middle"), ("MiddleOffset2", "Middle"), ("Dest", "Dest"))
        offsets = {"Origin": "BendOriginOffset", "Dest": "BendDestinationOffset"}
        values = {"Origin": "BendOriginValue", "Middle": "BendMiddleValue", "Dest": "BendDestinationValue"}
        points = {}
        for place, value in places:
            if (offset := has.get(offsets.get(place, f"Bend{place}"))) is not None and values[value] in has:
                points[float(offset) / 100] = float(has[values[value]]) / 50
        bend = tuple(sorted(points.items()))
    return _Note(
        string=strings - int(has["String"]),
        fret=int(has["Fret"]),
        tied=tie is not None and tie.get("destination") == "true",
        dead="Muted" in has,
        palm_muted="PalmMuted" in has,
        harmonic=has.get("HarmonicType"),
        slides=bool(slide & 3),
        slides_out=bool(slide & 12),
        slides_in=bool(slide & 16),
        hammers="HopoOrigin" in has,
        rings=note.find("LetRing") is not None,
        staccato=bool(accent & 1),
        accent=bool(accent & 12),
        ghost=note.find("AntiAccent") is not None,
        vibrato=note.find("Vibrato") is not None,
        bend=bend,
    )


def _properties(element: ElementTree.Element) -> dict[str, str]:
    return {p.get("name"): "".join(p.itertext()).strip() for p in element.findall("Properties/Property")}
