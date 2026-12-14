"""Reading the tabs of Guitar Pro: what is played, without how it is written."""

from __future__ import annotations

import struct
import zipfile
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree

import guitarpro
from guitarpro import models as gp

VIBRATO, _WIDE_VIBRATO = 93, 127
_VELOCITIES = {"PPP": 15, "PP": 30, "P": 50, "MP": 60, "MF": 80, "F": 100, "FF": 120, "FFF": 127}


@dataclass(frozen=True)
class Note:
    string: int
    """From 1, the highest one."""
    fret: int
    tied: bool = False
    """It goes on from the note before it."""
    dead: bool = False
    palm_muted: bool = False
    harmonic: float | None = None
    """Where a natural harmonic is touched, in frets"""
    pinched: bool = False
    """It is another kind of harmonic."""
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
class Beat:
    start: Fraction
    """From the start of its measure, in quarter notes."""
    length: Fraction
    velocity: int
    notes: tuple[Note, ...] = ()
    brush: str | None = None
    """Down or Up"""
    brush_ms: int = 30
    popped: bool = False
    slapped: bool = False
    vibrato: int = 0


@dataclass
class Measure:
    bar: Fraction
    """How long it is by its time signature"""
    time_signature: str
    voices: list[list[Beat]] = field(default_factory=list)

    @property
    def length(self) -> Fraction:
        """A measure can have more beats than its time signature tells. The next one starts after them."""
        return max([self.bar, *(voice[-1].start + voice[-1].length for voice in self.voices if voice)])


@dataclass
class Track:
    name: str
    pitches: tuple[int, ...]
    """Of the open strings, from the highest one. Drums have none."""
    capo: int
    measures: list[Measure]


Score = tuple[str, float, list[Track]]
"""Its title, its tempo and its tracks"""


def read_tab(path: Path) -> Score:
    """ValueError is raised if the file is not what its extension says."""
    try:
        read = _READERS[path.suffix.lower()]
    except KeyError:
        raise ValueError(f"{path} is none of {', '.join(_READERS)}") from None
    data = path.read_bytes()
    try:
        title, tempo, tracks = read(data, path)
    except (
        zipfile.BadZipFile,
        ElementTree.ParseError,
        guitarpro.GPException,
        struct.error,
        LookupError,
        AttributeError,
        TypeError,
        ValueError,
        EOFError,
    ) as e:
        raise ValueError(f"{path} is not a tab of Guitar Pro: {e!r}") from e
    return title or path.stem, tempo, tracks


def _read_gp(data: bytes, path: Path) -> Score:
    with zipfile.ZipFile(path) as file:
        return _of_gpif(file.read("Content/score.gpif"))


def _read_gpx(data: bytes, path: Path) -> Score:
    return _of_gpif(_files_of(_unpacked(data))["score.gpif"])


def _read_older(data: bytes, path: Path) -> Score:
    return _of_song(guitarpro.parse(str(path)))


_READERS = {".gp": _read_gp, ".gpx": _read_gpx, ".gp5": _read_older, ".gp4": _read_older, ".gp3": _read_older}


# The container of a .gpx file: sectors of 4096 bytes, which are compressed as one


def _unpacked(data: bytes) -> bytes:
    """The sectors. Compressed ones are bits that tell either some bytes or which of those before come again."""
    kind, data = data[:4], data[4:]
    if kind == b"BCFS":
        return data
    if kind != b"BCFZ":
        raise ValueError("it begins otherwise than a .gpx file")
    (length,), data = struct.unpack_from("<i", data), data[4:]
    result, at = bytearray(), 0

    def take(count: int) -> int:
        nonlocal at
        value = 0
        for at in range(at, at + count):
            value = value << 1 | data[at >> 3] >> 7 - (at & 7) & 1
        at += 1
        return value

    def take_reversed(count: int) -> int:
        return sum(take(1) << place for place in range(count))

    try:
        while len(result) < length:
            if take(1):
                size = take(4)
                back, count = take_reversed(size), take_reversed(size)
                start = len(result) - back
                if start < 0:
                    raise ValueError("it repeats what is not there")
                result += result[start : start + min(back, count)]
            else:
                result += bytes(take(8) for _ in range(take_reversed(2)))
    except IndexError:
        pass  # there are files that end a little before the length they tell
    return bytes(result[4:])  # after another BCFS


def _files_of(sectors: bytes) -> dict[str, bytes]:
    size, files = 0x1000, {}
    for at in range(size, len(sectors) - 0x98, size):
        if struct.unpack_from("<i", sectors, at) != (2,):
            continue
        name = sectors[at + 4 : at + 0x83].split(b"\0")[0].decode("latin-1")
        (length,) = struct.unpack_from("<i", sectors, at + 0x8C)
        places = struct.unpack_from(f"<{(size - 0x94) // 4}i", sectors.ljust(at + size, b"\0"), at + 0x94)
        blocks = places[: places.index(0)] if 0 in places else places
        files[name] = b"".join(sectors[block * size : (block + 1) * size] for block in blocks)[:length]
    return files


# The older files, as PyGuitarPro reads them


def _of_song(song: gp.Song) -> Score:
    tracks = []
    for track in song.tracks:
        measures = []
        for measure in track.measures:
            signature = measure.header.timeSignature
            count, unit = signature.numerator, signature.denominator.value
            voices = [_beats_of_voice(voice) for voice in measure.voices]
            measures.append(Measure(Fraction(4 * count, unit), f"{count}/{unit}", voices))
        pitches = () if track.isPercussionTrack else tuple(string.value for string in track.strings)
        tracks.append(Track(track.name.strip(), pitches, track.offset, measures))
    return song.title.strip(), float(song.tempo), tracks


def _beats_of_voice(voice: gp.Voice) -> list[Beat]:
    result, at = [], Fraction(0)
    for beat in voice.beats:
        if beat.status is gp.BeatStatus.empty:
            continue
        tuplet = beat.duration.tuplet
        length = Fraction(4, beat.duration.value) * (Fraction(3, 2) if beat.duration.isDotted else 1)
        length *= Fraction(tuplet.times, tuplet.enters)
        effect = beat.effect
        popped = effect.slapEffect is gp.SlapEffect.popping
        result.append(
            Beat(
                at,
                length,
                127 if popped else _velocity(beat),
                tuple(_note_of_song(note) for note in beat.notes),
                {gp.BeatStrokeDirection.down: "Down", gp.BeatStrokeDirection.up: "Up"}.get(effect.stroke.direction),
                1920 // effect.stroke.value if effect.stroke.value else 30,
                popped,
                effect.slapEffect is gp.SlapEffect.slapping,
                _WIDE_VIBRATO if effect.vibrato else 0,
            )
        )
        at += length
    return result


def _velocity(beat: gp.Beat) -> int:
    kept = max((note.velocity for note in beat.notes), default=gp.Velocities.forte)
    return _VELOCITIES["F"] if kept == gp.Velocities.forte else kept


def _note_of_song(note: gp.Note) -> Note:
    effect = note.effect
    slides = set(effect.slides)
    bend = ()
    if effect.bend is not None:
        points = {point.position / gp.BendEffect.maxPosition: point.value / 2 for point in effect.bend.points}
        bend = tuple(sorted(points.items()))
    natural = isinstance(effect.harmonic, gp.NaturalHarmonic)
    return Note(
        string=note.string,
        fret=note.value,
        tied=note.type is gp.NoteType.tie,
        dead=note.type is gp.NoteType.dead,
        palm_muted=effect.palmMute,
        harmonic=float(note.value) if natural else None,
        pinched=effect.harmonic is not None and not natural,
        slides=bool(slides & {gp.SlideType.shiftSlideTo, gp.SlideType.legatoSlideTo}),
        slides_out=bool(slides & {gp.SlideType.outDownwards, gp.SlideType.outUpwards}),
        slides_in=gp.SlideType.intoFromBelow in slides,
        hammers=effect.hammer,
        rings=effect.letRing,
        staccato=effect.staccato,
        accent=effect.accentuatedNote or effect.heavyAccentuatedNote,
        ghost=effect.ghostNote,
        vibrato=effect.vibrato,
        bend=bend,
    )


# The score in a .gp or .gpx file, whose parts refer to each other by their ids
_BRUSH_MS = "687935489"
_NOTE_VALUES = ("Whole", "Half", "Quarter", "Eighth", "16th", "32nd", "64th", "128th", "256th")


def _of_gpif(text: bytes) -> Score:
    root = ElementTree.fromstring(text)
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
        has = {p.get("name"): p for p in element.iter("Property")}
        pitches = has["Tuning"].findtext("Pitches").split() if "Tuning" in has else []
        capo = int(has["CapoFret"].findtext("Fret")) if "CapoFret" in has else 0
        tracks.append(Track(element.findtext("Name").strip(), tuple(map(int, reversed(pitches))), capo, []))
    for master in root.find("MasterBars"):
        signature = master.findtext("Time")
        count, unit = map(int, signature.split("/"))
        for track, bar in zip(tracks, master.findtext("Bars").split()):
            voices = [
                _beats_of(parts["Voices"][voice], parts, len(track.pitches))
                for voice in parts["Bars"][bar].findtext("Voices").split()
                if voice != "-1"
            ]
            track.measures.append(Measure(Fraction(4 * count, unit), signature, voices))
    return (root.findtext("Score/Title") or "").strip(), tempo, tracks


def _beats_of(voice: ElementTree.Element, parts: dict, strings: int) -> list[Beat]:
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
            Beat(
                at,
                length,
                127 if "Popped" in has else velocity,
                notes,
                has.get("Brush"),
                next((int(x.findtext("Int")) for x in beat.iter("XProperty") if x.get("id") == _BRUSH_MS), 30),
                "Popped" in has,
                "Slapped" in has,
                {"Wide": _WIDE_VIBRATO, "Slight": VIBRATO}.get(has.get("VibratoWTremBar"), 0),
            )
        )
        at += length
    return result


def _note_of(note: ElementTree.Element, strings: int) -> Note:
    has = _properties(note)
    slide, accent = int(has.get("Slide", 0)), int(note.findtext("Accent") or 0)
    tie = note.find("Tie")
    bend = ()
    if "Bended" in has:
        # .gpx files leave the usual places out
        places = {"OriginOffset": 0, "MiddleOffset1": 50, "MiddleOffset2": 50, "DestinationOffset": 100}
        points = {}
        for place, usual in places.items():
            value = has.get(f"Bend{place.split('Offset')[0]}Value")
            if value is not None:
                points[float(has.get(f"Bend{place}", usual)) / 100] = float(value) / 50
        bend = tuple(sorted(points.items()))
    return Note(
        string=strings - int(has["String"]),
        fret=int(has["Fret"]),
        tied=tie is not None and tie.get("destination") == "true",
        dead="Muted" in has,
        palm_muted="PalmMuted" in has,
        harmonic=float(has.get("HarmonicFret", has["Fret"])) if has.get("HarmonicType") == "Natural" else None,
        pinched=has.get("HarmonicType", "Natural") != "Natural",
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
