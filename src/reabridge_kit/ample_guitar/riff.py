"""What the riffer and the strummer of Ample Guitar SC play: riffs and strum patterns."""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ElementTree
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from .._settings import check_choice, check_number, check_switch
from .chords import CHORD_TYPES, FRETS, ROOTS, Chord, Frets, check_frets
from .files import read_xml, write_xml

OPEN_STRINGS = (64, 59, 55, 50, 45, 40)  # the notes of the 1st string to the 6th
CATEGORIES = (
    "Pop", "Rock", "Metal", "Folk", "Funk", "Jazz", "Blues", "Country", "Reggae", "Alternative", "R&B", "Classical",
    "Other",
)  # fmt: skip

_TICKS = 480  # of a beat, which is a quarter note
_BEATS = (0, 4096)

# Ample Guitar SC silently plays another articulation than these as a sustain, and another noise as a scratch.
_ARTICULATIONS = {
    "Sustain": "Sus",
    "Palm Mute": "PM",
    "Natural Harmonic": "NH",
    "Pinch Harmonic": "PH",
    "Slide In": "SI",
    "Slide Guitar": "SG",
}
_STRUM_ARTICULATIONS = {name: name for name in _ARTICULATIONS}
_LEGATOS = {None: "No Legato", "Hammer-On & Pull-Off": "Hammer-On/Pull-Off", "Slide": "Legato Slide"}
_STROKES = {"Down": "Down", "Up": "Up", "Mute 1": "Mute1", "Mute 2": "Mute2"}
_NOISES = {
    name: name
    for name in (
        "Scratch", "Slap", "Silent Press", "Silent Stroke", "Downstroke Noise 1", "Downstroke Noise 2",
        "Upstroke Noise 1", "Upstroke Noise 2", "Raking", "Pick Scrape", "FX Slide 1", "FX Slide 2",
    )
}  # fmt: skip
_QUALITIES = {"Maj": "Maj", "min": "minor", "5": "5", "sus2": "sus2", "sus4": "sus4", "dim": "dim", "aug": "aug"}
_QUALITIES["User"] = "user"
_EXTENSIONS = {None: "null", "6": "6", "7": "7", "Maj7": "Maj7", "add9": "add9"}
_ALTERATIONS = {None: "null"} | {
    name: name for name in ("9", "b9", "#9", "11", "b5", "add11", "add#11", "add13")
}  # fmt: skip
_KEYS = (*ROOTS, *(root + "m" for root in ROOTS))
_RIFF_TYPES = ("Riff", "ARP", "Strum", "Fill")
_RIFF_QUANTIZES = tuple(f"1/{n}{triplet}" for n in (4, 8, 16, 32, 64) for triplet in ("", "Tri"))
_BEND = "bend"
_CURVES = {
    _BEND: "Bend",
    1: "1.Mod",
    2: "2.Breath",
    3: "3.Control",
    4: "4.Foot",
    7: "7.Volume",
    8: "8.Balance",
    64: "64.Hold",
    118: "118.Control",
}
_STRUM_CHORD_TYPES = (*CHORD_TYPES, "13", "m11real")
_SLOTS = (0, 1, 3, 4)  # of the curves in the window
_SHOWN = (_BEND, 1, 64, 7)

@dataclass(frozen=True)
class RiffNote:
    """A note on a string, from start for length, in beats of the riff.

    A "Natural Harmonic" sounds an octave above its fret. legato leads into the next note on the same string, and is
    heard only if this note lasts until after that one has started.
    """

    string: int
    fret: int
    start: float
    length: float
    velocity: int = 100
    articulation: str = "Sustain"
    legato: str | None = None
    release_velocity: int = 80
    muted: bool = False


@dataclass(frozen=True)
class RiffStrum:
    """A stroke over several strings.

    frets are those of the 6th string to the 1st, where None is a string that is not played. time is how long the
    stroke takes from the first string to the last, in ms. velocity_gradient makes the high strings louder, or softer
    when it is below 0. A strum that rings goes on until the next one, and others stop after their length.
    """

    start: float
    length: float
    frets: Frets | None
    stroke: str = "Down"
    velocity: int = 100
    velocity_gradient: int = 0
    time: int = 15
    articulation: str = "Sustain"
    legato: str | None = None
    rings: bool = False
    muted: bool = False
    chord: tuple[str, str, int] | None = None
    """The root, the type and the position that the window tells, where 4 is a fingering of one's own. The frets alone
    are what sounds."""
    bass: str | None = None


@dataclass(frozen=True)
class RiffNoise:
    """A noise such as "Scratch" or "Slap"."""

    start: float
    length: float
    kind: str
    velocity: int = 100
    muted: bool = False


@dataclass(frozen=True)
class RiffSlideOut:
    """Lets the note that sounds at start slide down and away."""

    start: float
    length: float
    velocity: int = 100
    muted: bool = False


@dataclass(frozen=True)
class RiffChord:
    """A chord in the lane above the notes, which tells the harmony and does not sound."""

    start: float
    length: float
    root: str
    type: str = "Maj"
    extension: str | None = None
    alteration: str | None = None
    bass: str | None = None
    position: int = 1
    frets: Frets = (None,) * 6


@dataclass(frozen=True)
class RiffPoint:
    """A point of a curve. The value stays until the next point, or goes there if there is a shape.

    The shape is where the curve is half way: (0.5, 0.5) is a straight line, and (0.5, 0.1) starts slowly.
    """

    at: float
    value: float
    shape: tuple[float, float] | None = None


@dataclass
class Riff:
    """A riff, whose times are in beats (quarter notes) from its first bar.

    curves are those of MIDI controllers by their number, where 1 is the vibrato and 7 the volume, and that of the
    pitch is called "bend". It goes from -100 to 100 % of the setting bend_range.
    """

    name: str = "Riff"
    measures: int = 4
    time_signature: str = "4/4"
    notes: list[RiffNote] = field(default_factory=list)
    strums: list[RiffStrum] = field(default_factory=list)
    noises: list[RiffNoise] = field(default_factory=list)
    slide_outs: list[RiffSlideOut] = field(default_factory=list)
    chords: list[RiffChord] = field(default_factory=list)
    curves: dict[str | int, list[RiffPoint]] = field(default_factory=dict)
    tempo: float = 120
    key: str = "C"
    quantize: str = "1/16"
    category: str = "Other"
    type: str = "Riff"
    author: str = ""
    loop: bool = True
    loop_start: float = 0
    loop_end: float | None = None
    """None is the end of the last bar."""

    @classmethod
    def load(cls, path: str | os.PathLike[str]) -> Riff:
        """The riff in a .griff file of this machine. ValueError is raised if it is not one.

        Those made for other instruments have articulations and noises that Ample Guitar SC does not have. They become
        "Sustain" and "Scratch", as in its window.
        """
        return read_xml(path, ".griff", "Riff", riff_of)

    def save(self, path: str | os.PathLike[str]) -> None:
        """Writes a .griff file, which the window lists if it is in Documents/Ample Sound/Riff4/Guitar4."""
        write_xml(path, ".griff", element_of_riff(self))

    @property
    def beats(self) -> float:
        """How long all its bars are."""
        return self.measures * _bar(self.time_signature)

    def add_pattern(
        self, pattern: Pattern, chord: Chord, start: float = 0, *, times: int = 1, strum_time: int = 29
    ) -> None:
        """Strums a chord as the strummer does with this pattern, one round after the other.

        riff.add_pattern(guitar.patterns[1], Chord("A", "min"), start=0, times=2)

        A round is as long as pattern.beats. The softer a stroke is, the fewer strings it has. A single string rings
        until it is played again.
        """
        frets, cell = chord.fingering, _cell(pattern)
        check_number("times", times, 1, 1024, step=1)
        name = None if chord.type == "User" else (chord.root, chord.type, 4 if chord.frets else chord.position)
        strokes = [
            (start + round_ * pattern.beats + (stroke.cell - 1) * cell, stroke)
            for round_ in range(int(times))
            for stroke in sorted(_of(pattern.strokes, Stroke), key=lambda stroke: stroke.cell)
            if stroke.cell <= _ROUNDS[pattern.time_signature]  # the strummer does not get further either
        ]
        ends = dict.fromkeys(range(1, 7), start + times * pattern.beats)  # when the string is played again
        for at, stroke in reversed(strokes):
            check_choice("the kind of a stroke", stroke.kind, list(_STROKE_NOTES))
            velocity = max(stroke.velocity, 1)
            played: Frets | None = None
            if stroke.kind.startswith("String"):
                string = int(stroke.kind[-1])
                if (fret := frets[6 - string]) is not None and ends[string] > at:
                    self.notes.append(RiffNote(string, fret, at, ends[string] - at, velocity))
                    ends[string] = at
                continue
            how = {"stroke": stroke.kind}
            if not stroke.kind.startswith("Mute"):
                way = stroke.kind.removeprefix("Damped ")
                played = _strummed(frets, way, velocity)
                how = {
                    "stroke": "Up" if way == "Up" else "Down",
                    "time": strum_time,
                    "articulation": "Sustain" if way == stroke.kind else "Palm Mute",
                    "chord": name,
                }
            self.strums.append(RiffStrum(at, stroke.cells * cell, played, velocity=velocity, rings=True, **how))
            for string in ends:
                if played is None or played[6 - string] is not None:
                    ends[string] = at
        self.notes.sort(key=lambda note: note.start)
        self.strums.sort(key=lambda strum: strum.start)


# The 14 ways to strum, by their notes
_STROKE_NOTES = {
    "String 6": 62,
    "String 5": 64,
    "String 4": 65,
    "String 3": 67,
    "String 2": 69,
    "String 1": 71,
    "Down": 72,
    "Down High": 74,
    "Up": 76,
    "Mute 1": 77,
    "Mute 2": 78,
    "Damped Down": 79,
    "Damped Down High": 81,
    "Damped Up": 83,
}
_STROKE_NAMES = {note: name for name, note in _STROKE_NOTES.items()}
_CELLS = 16
# The cells until a pattern starts again
_ROUNDS = {"2/4": 8, "3/4": 12, "4/4": 16, "6/8": 12, "4/4Tri": 12, "3/4Tri": 9}
_PATTERN_SIGNATURES = tuple(_ROUNDS)
_PATTERN_QUANTIZES = ("1/64", "1/32", "1/16", "1/8", "1/4", "1/2", "1/1")


@dataclass(frozen=True)
class Stroke:
    """A stroke of a strum pattern, in the cells 1 to 16."""

    kind: str
    cell: int
    cells: int = 1
    velocity: int = 100


@dataclass
class Pattern:
    """A strum pattern: strokes in up to 16 cells, each as long as quantize, or two thirds of it in 4/4Tri and 3/4Tri.

    It starts again after 8 cells in 2/4, 9 in 3/4Tri, 12 in 3/4, 6/8 and 4/4Tri, and 16 in 4/4.
    """

    name: str = "Pattern"
    strokes: list[Stroke] = field(default_factory=list)
    time_signature: str = "4/4"
    quantize: str = "1/16"
    tempo: float = 120
    category: str = "Other"
    author: str = ""

    @classmethod
    def load(cls, path: str | os.PathLike[str]) -> Pattern:
        """The pattern in a .strumseq file of this machine. ValueError is raised if it is not one."""
        return read_xml(path, ".strumseq", "Pattern", pattern_of)

    def save(self, path: str | os.PathLike[str]) -> None:
        """Writes a .strumseq file, which the window lists if it is in Documents/Ample Sound/Strum Patterns."""
        write_xml(path, ".strumseq", element_of_pattern(self))

    @property
    def beats(self) -> float:
        """How long it is until it starts again, in quarter notes."""
        return _ROUNDS[self.time_signature] * _cell(self)


def _cell(pattern: Pattern) -> float:
    """How long a cell is, in beats."""
    check_choice("the time signature of a pattern", pattern.time_signature, _PATTERN_SIGNATURES)
    check_choice("the quantize of a pattern", pattern.quantize, _PATTERN_QUANTIZES)
    return 4 / int(pattern.quantize.split("/")[1]) * (2 / 3 if pattern.time_signature.endswith("Tri") else 1)


def _strummed(frets: Frets, way: str, velocity: int) -> Frets:
    """The strings that the strummer plays of a chord: "Down" begins with the low ones, the other ways with the high."""
    held = [place for place, fret in enumerate(frets) if fret is not None]
    level = 3 if velocity >= 96 else 2 if velocity >= 64 else 1 if velocity >= 32 else 0
    if len(held) > 2:
        if way == "Down":
            held = held[: (3, 3, 4, 6)[level]]
        elif way == "Up":
            held = (held[:-1][-3:], held[-3:], held[-4:], held)[level]
        else:
            held = (held[:-1][-3:], held[:-1][-3:], held[:-1][-4:], held[-4:])[level]
    return tuple(fret if place in held else None for place, fret in enumerate(frets))


# Riffs as XML


def riff_of(element: ElementTree.Element, open_strings: Sequence[int] = OPEN_STRINGS) -> Riff:
    get = element.get
    riff = Riff(
        name=get("Name", "Riff"),
        measures=int(get("Measures")),
        time_signature=get("Time-Signature"),
        tempo=float(get("Tempo")),
        key=get("Key"),
        quantize=get("Quantize"),
        category=get("Category"),
        type=get("Type"),
        author=get("Author"),
        loop=get("loopMode") == "true",
        loop_start=_beats(get("loopStart")),
        loop_end=_beats(get("loopEnd")),
    )
    for string in element.findall("String"):
        for note in string.findall("Note"):
            riff.notes.append(_note_of(int(string.get("ID")), note, open_strings))
    for strum in element.findall("Strum"):
        riff.strums.append(_strum_of(strum))
    for note in element.findall("Note"):
        common = (*_span(note), int(note.get("Velocity")), _muted(note))
        if note.get("FX") == "1":
            start, length, velocity, muted = common
            kind = _name(_NOISES, note.get("Articulation"), "Scratch")
            riff.noises.append(RiffNoise(start, length, kind, velocity, muted))
        elif note.get("LegType") == "SO":
            riff.slide_outs.append(RiffSlideOut(*common))
        else:
            raise ValueError(f"an expression {note.get('LegType')!r} is not known")
    for chord in element.findall("Chord"):
        riff.chords.append(
            RiffChord(
                *_span(chord),
                chord.get("RootNote"),
                _name(_QUALITIES, chord.get("ChordType")),
                _name(_EXTENSIONS, chord.get("Extension")),
                _name(_ALTERATIONS, chord.get("Alteration")),
                chord.get("BassNote"),
                int(chord.get("Position")) + 1,
                _frets_of(chord),
            )
        )
    for curve in element:
        if curve.tag.startswith("cc-"):
            riff.curves[_name(_CURVES, curve.tag.removeprefix("cc-"))] = [_point_of(point) for point in curve]
    _drop_after_the_end(riff)
    riff.notes.sort(key=lambda note: note.start)  # they are kept string by string
    return riff


def _drop_after_the_end(riff: Riff) -> None:
    """Some of the riffs that come with Ample Guitar SC go on after their last bar, where nothing is played, or have
    things of no length.
    """
    last = riff.beats
    for timed in (riff.notes, riff.strums, riff.noises, riff.slide_outs, riff.chords):
        timed[:] = [one for one in timed if one.start < last and one.length > 0]
    cut = {curve: [point for point in points if point.at <= last] for curve, points in riff.curves.items()}
    riff.curves = {curve: points for curve, points in cut.items() if points}
    riff.loop_start, riff.loop_end = min(riff.loop_start, last), min(riff.loop_end, last)


def element_of_riff(riff: Riff, open_strings: Sequence[int] = OPEN_STRINGS) -> ElementTree.Element:
    """Raises an error if something in the riff is not what the window has.

    The open strings are those of the guitar as it is tuned: natural harmonics are kept by their pitches.
    """
    _check_texts(riff.name, riff.author)
    check_number("the measures of a riff", riff.measures, 1, 256, step=1)
    _check_signature(riff.time_signature)
    check_choice("the key of a riff", riff.key, _KEYS)
    check_choice("the quantize of a riff", riff.quantize, _RIFF_QUANTIZES)
    check_choice("the category of a riff", riff.category, CATEGORIES)
    check_choice("the type of a riff", riff.type, _RIFF_TYPES)
    check_number("the tempo of a riff", riff.tempo, 1, 300)
    check_switch("loop", riff.loop)
    end = riff.beats if riff.loop_end is None else riff.loop_end
    check_number("loop_start", riff.loop_start, 0, riff.beats)
    check_number("loop_end", end, 0, riff.beats)
    element = ElementTree.Element(
        "Riff",
        {
            "Author": riff.author,
            "Category": riff.category,
            "Measures": str(int(riff.measures)),
            "Time-Signature": riff.time_signature,
            "Quantize": riff.quantize,
            "Tempo": f"{riff.tempo:g}",
            "Type": riff.type,
            "Rating": "0",
            "numStr": "6",
            "Inst": "AGSC",
            "Ver": "2.1",
            "PPQBase": str(_TICKS),
            "loopMode": "true" if riff.loop else "false",
            "loopStart": _ticks(riff.loop_start),
            "loopEnd": _ticks(end),
            "Key": riff.key,
        },
    )
    for slot, curve in zip(_SLOTS, _shown(riff.curves)):
        element.set(f"ccName-{slot}", _CURVES[curve])
        element.set(f"ccVisibility-{slot}", "1")
    last = riff.beats
    for chord in _in_order(riff.chords, RiffChord):
        element.append(_element_of_chord(chord, last))
    notes = _in_order(riff.notes, RiffNote)
    for string in range(6, 0, -1):
        if on_string := [note for note in notes if note.string == string]:
            ElementTree.SubElement(element, "String", ID=str(string)).extend(
                _element_of_note(note, last, open_strings) for note in on_string
            )
    for note in notes:
        check_number("the string of a note", note.string, 1, 6, step=1)
    for noise in _in_order(riff.noises, RiffNoise):
        kept = _kept("the kind of a noise", noise.kind, _NOISES)
        element.append(_timed("Note", noise, last, FX="1", Articulation=kept))
    for slide in _in_order(riff.slide_outs, RiffSlideOut):
        element.append(_timed("Note", slide, last, Leg="1", LegType="SO"))
    for strum in _in_order(riff.strums, RiffStrum):
        element.append(_element_of_strum(strum, last))
    for curve, points in riff.curves.items():
        if points:
            element.append(_element_of_curve(curve, points, last))
    return element


def _note_of(string: int, note: ElementTree.Element, open_strings: Sequence[int]) -> RiffNote:
    articulation = _name(_ARTICULATIONS, note.get("Articulation"), "Sustain")
    fret = int(note.get("Fret"))
    if articulation == "Natural Harmonic" and string <= len(open_strings):  # whose fret is kept otherwise
        fret = max(int(note.get("NoteID")) - open_strings[string - 1], 0)
    return RiffNote(
        string,
        fret,
        *_span(note),
        int(note.get("Velocity")),
        articulation,
        _name(_LEGATOS, note.get("Legato")),
        int(note.get("Off-Velocity")),
        _muted(note),
    )


def _element_of_note(note: RiffNote, last: float, open_strings: Sequence[int]) -> ElementTree.Element:
    check_number("a fret", note.fret, 0, FRETS, step=1)
    check_number("release_velocity", note.release_velocity, 0, 127, step=1)
    pitch = open_strings[note.string - 1] + int(note.fret)
    if note.articulation == "Natural Harmonic" and pitch < OPEN_STRINGS[-1]:  # it would vanish
        raise ValueError(
            f"string {note.string} has no natural harmonic at fret {note.fret} as it is tuned: "
            f"the lowest one is at fret {OPEN_STRINGS[-1] - open_strings[note.string - 1]}"
        )
    return _timed(
        "Note",
        note,
        last,
        **{"Off-Velocity": str(int(note.release_velocity))},
        Articulation=_kept("the articulation of a note", note.articulation, _ARTICULATIONS),
        Fret=str(int(note.fret)),
        NoteID=str(pitch),
        Legato=_kept("the legato of a note", note.legato, _LEGATOS),
    )


def _strum_of(strum: ElementTree.Element) -> RiffStrum:
    fingering = strum.find("Fingering")
    get = strum.get
    return RiffStrum(
        *_span(strum),
        None if fingering is None else _frets_of(fingering),
        _name(_STROKES, get("StrumType")),
        int(get("Velocity")),
        int(get("VelVariance")),
        int(get("StrumTime")),
        _name(_STRUM_ARTICULATIONS, get("Articulation"), "Sustain"),
        _name(_LEGATOS, get("Legato")),
        get("RelType") == "strummerRel",
        _muted(strum),
        None if get("ChordRoot") is None else (get("ChordRoot"), get("ChordType"), int(get("ChordPos")) + 1),
        get("Bass"),
    )


def _element_of_strum(strum: RiffStrum, last: float) -> ElementTree.Element:
    check_number("velocity_gradient", strum.velocity_gradient, -127, 127, step=1)
    check_number("the time of a strum", strum.time, 0, 1000, "ms", step=1)
    check_switch("rings", strum.rings)
    element = _timed(
        "Strum",
        strum,
        last,
        StrumType=_kept("the stroke of a strum", strum.stroke, _STROKES),
        StrumTime=str(int(strum.time)),
        VelVariance=str(int(strum.velocity_gradient)),
        Articulation=_kept("the articulation of a strum", strum.articulation, _STRUM_ARTICULATIONS),
        Legato=_kept("the legato of a strum", strum.legato, _LEGATOS),
        RelType="strummerRel" if strum.rings else "settingsRel",
    )
    if strum.chord is not None:
        root, type_, position = strum.chord
        check_choice("the root of a chord", root, ROOTS)
        check_choice("the type of a chord", type_, _STRUM_CHORD_TYPES)
        check_number("the position of a chord", position, 1, 4, step=1)
        element.set("ChordType", type_)
        element.set("ChordRoot", root)
        element.set("ChordPos", str(int(position) - 1))
    if strum.bass is not None:
        check_choice("the bass of a chord", strum.bass, ROOTS)
        element.set("Bass", strum.bass)
    if strum.frets is None:
        if not strum.stroke.startswith("Mute"):
            raise ValueError("a strum has frets, unless it is a mute")
    else:
        if all(fret is None for fret in strum.frets):
            raise ValueError("a strum plays at least one string")
        _add_frets(ElementTree.SubElement(element, "Fingering"), strum.frets)
        for string in element.iter("String"):
            string.set("Ignored", "True" if string.get("Fret") == "-1" else "False")
    return element


def _element_of_chord(chord: RiffChord, last: float) -> ElementTree.Element:
    check_choice("the root of a chord", chord.root, ROOTS)
    check_choice("the bass of a chord", chord.bass or chord.root, ROOTS)
    check_number("the position of a chord", chord.position, 1, 4, step=1)
    begin, end = _checked_span(chord, last)
    element = ElementTree.Element(
        "Chord",
        ChordType=_kept("the type of a chord", chord.type, _QUALITIES),
        RootNote=chord.root,
        Extension=_kept("the extension of a chord", chord.extension, _EXTENSIONS),
        Alteration=_kept("the alteration of a chord", chord.alteration, _ALTERATIONS),
        Position=str(int(chord.position) - 1),
        Begin=begin,
        End=end,
        BassNote=chord.bass or chord.root,
    )
    _add_frets(element, chord.frets)
    return element


def _point_of(point: ElementTree.Element) -> RiffPoint:
    shape = None
    if point.get("curveType") == "curve":
        shape = (float(point.get("curvePointTickProp", "0.5")), float(point.get("curvePointValueProp", "0.5")))
    return RiffPoint(_beats(point.get("tick")), float(point.get("value")), shape)


def _element_of_curve(curve: str | int, points: Iterable[RiffPoint], last: float) -> ElementTree.Element:
    element = ElementTree.Element(f"cc-{_CURVES[curve]}")
    for point in sorted(points, key=lambda point: point.at):
        check_number("the time of a point", point.at, 0, last, "beats")
        check_number(f"a value of the curve {curve!r}", point.value, -100 if curve == _BEND else 0, _top(curve))
        kept = ElementTree.SubElement(element, "p", tick=_ticks(point.at), value=repr(float(point.value)))
        if point.shape is None:
            kept.set("curveType", "stair")
            continue
        for part in point.shape:
            check_number("the shape of a point", part, -0.001, 1)  # the files have values a little below 0
        kept.set("curveType", "curve")
        kept.set("curvePointTickProp", repr(float(point.shape[0])))
        kept.set("curvePointValueProp", repr(float(point.shape[1])))
    return element


def _top(curve: str | int) -> int:
    return 100 if curve == _BEND else 127


def _shown(curves: Mapping[str | int, Sequence[RiffPoint]]) -> list[str | int]:
    """The curves in the four places of the window: those that are used, and the usual ones where there is room."""
    used = [curve for curve, points in curves.items() if points]
    for curve in used:
        if curve not in _CURVES:
            raise ValueError(f"a curve is one of {', '.join(map(repr, _CURVES))}, not {curve!r}")
    if len(used) > len(_SLOTS):
        raise ValueError(f"a riff has up to {len(_SLOTS)} curves, not {len(used)}")
    shown: list[str | int | None] = [curve if curve in used else None for curve in _SHOWN]
    others = [curve for curve in used if curve not in _SHOWN]
    # The last places first: the bend is the one that is looked for most.
    for place in range(len(shown) - 1, -1, -1):
        if shown[place] is None:
            shown[place] = others.pop(0) if others else _SHOWN[place]
    return shown


# Patterns as XML


def pattern_of(element: ElementTree.Element) -> Pattern:
    get = element.get
    strokes = []
    for note in element.findall("Note"):
        first, last = int(note.get("Begin")), int(note.get("End"))
        number = int(note.get("Note"))
        if number not in _STROKE_NAMES:
            raise ValueError(f"a pattern has a note {number}")
        strokes.append(Stroke(_STROKE_NAMES[number], first, last - first + 1, int(note.get("Velocity"))))
    name = get("Name", "Pattern")
    return Pattern(
        name, strokes, get("Time-Signature"), get("Quantize"), float(get("BPM")), get("Category"), get("Author")
    )


def element_of_pattern(pattern: Pattern) -> ElementTree.Element:
    """Raises an error if something in the pattern is not what the window has."""
    _check_texts(pattern.name, pattern.author)
    check_choice("the time signature of a pattern", pattern.time_signature, _PATTERN_SIGNATURES)
    check_choice("the quantize of a pattern", pattern.quantize, _PATTERN_QUANTIZES)
    check_choice("the category of a pattern", pattern.category, CATEGORIES)
    check_number("the tempo of a pattern", pattern.tempo, 1, 300)
    element = ElementTree.Element(
        "Pattern",
        {
            "Author": pattern.author,
            "Category": pattern.category,
            "Time-Signature": pattern.time_signature,
            "Quantize": pattern.quantize,
            "BPM": f"{pattern.tempo:g}",
        },
    )
    for stroke in sorted(_of(pattern.strokes, Stroke), key=lambda stroke: stroke.cell):
        check_choice("the kind of a stroke", stroke.kind, _STROKE_NOTES)
        check_number("the cell of a stroke", stroke.cell, 1, _CELLS, step=1)
        check_number("the cells of a stroke", stroke.cells, 1, _CELLS - stroke.cell + 1, step=1)
        check_number("velocity", stroke.velocity, 0, 127, step=1)
        ElementTree.SubElement(
            element,
            "Note",
            Note=str(_STROKE_NOTES[stroke.kind]),
            Velocity=str(int(stroke.velocity)),
            Begin=str(int(stroke.cell)),
            End=str(int(stroke.cell + stroke.cells - 1)),
        )
    return element


# What both have in common


def _name(names: Mapping[object, str], kept: str | None, instead: str | None = None) -> object:
    """The name of what is kept. Files made for other instruments have names that are read as another one instead."""
    for name, text in names.items():
        if text == kept:
            return name
    if instead is not None:
        return instead
    raise ValueError(f"{kept!r} is none of {', '.join(map(repr, names.values()))}")


def _kept(what: str, name: object, names: Mapping[object, str]) -> str:
    if name not in names:
        raise ValueError(f"{what} is one of {', '.join(map(repr, names))}, not {name!r}")
    return names[name]


def _beats(ticks: str) -> float:
    return int(ticks) / _TICKS


def _ticks(beats: float) -> str:
    return str(round(beats * _TICKS))


def _bar(signature: str) -> float:
    _check_signature(signature)
    count, unit = signature.split("/")
    return int(count) * 4 / int(unit)


def _check_signature(signature: str) -> None:
    if not isinstance(signature, str) or not re.fullmatch(r"([1-9]|1\d)/(2|4|8|16)", signature):
        raise ValueError(f"a time signature is such as '4/4' or '7/8', not {signature!r}")


def _check_texts(*texts: str) -> None:
    for text in texts:
        if not isinstance(text, str):
            raise TypeError(f"{text!r} is not a text")


def _span(element: ElementTree.Element) -> tuple[float, float]:
    begin, end = int(element.get("Begin")), int(element.get("End"))
    return begin / _TICKS, (end - begin) / _TICKS


def _checked_span(what: object, last: float) -> tuple[str, str]:
    kind = type(what).__name__
    check_number(f"the start of a {kind}", what.start, 0, last, "beats")
    check_number(f"the length of a {kind}", what.length, 1 / _TICKS, _BEATS[1], "beats")
    begin, end = _ticks(what.start), _ticks(what.start + what.length)
    if round(last * _TICKS) <= int(begin):
        raise ValueError(f"a {kind} starts at {what.start:g} beats, where the riff of {last:g} beats has ended")
    return begin, end


def _timed(tag: str, what: object, last: float, **attributes: str) -> ElementTree.Element:
    check_number("velocity", what.velocity, 1, 127, step=1)
    check_switch("muted", what.muted)
    begin, end = _checked_span(what, last)
    common = {"Velocity": str(int(what.velocity)), "Begin": begin, "End": end, "Muted": str(what.muted)}
    return ElementTree.Element(tag, common | attributes)


def _muted(element: ElementTree.Element) -> bool:
    return element.get("Muted") == "True"


def _of(all_: Iterable[object], kind: type) -> Collection:
    found = list(all_)
    for one in found:
        if not isinstance(one, kind):
            raise TypeError(f"{one!r} is not a {kind.__name__}")
    return found


def _in_order(all_: Iterable[object], kind: type) -> list:
    return sorted(_of(all_, kind), key=lambda one: one.start)


def _frets_of(element: ElementTree.Element) -> Frets:
    kept = {string.get("ID"): string for string in element.findall("String")}
    strings = [kept[str(number)] for number in range(6, 0, -1)]
    return tuple(
        None if int(string.get("Fret")) < 0 or string.get("Ignored") == "True" else int(string.get("Fret"))
        for string in strings
    )


def _add_frets(element: ElementTree.Element, frets: Frets) -> None:
    check_frets(frets)
    for string, fret in zip(range(6, 0, -1), frets):
        ElementTree.SubElement(element, "String", ID=str(string), Fret=str(-1 if fret is None else int(fret)))
