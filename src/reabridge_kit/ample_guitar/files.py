"""The files of Ample Guitar SC, which it keeps in Documents/Ample Sound.

Their paths are those of the machine this program runs on. The ones that Ample Guitar SC itself opens, a tab and a
file of the sample editor, have to be given to it as the machine REAPER runs on calls them.
"""

from __future__ import annotations

import json
import os
import re
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TypeVar

from .._settings import check_choice, check_number, check_switch

T = TypeVar("T")


def read_xml(path: str | os.PathLike[str], suffix: str, tag: str, read: Callable[[ElementTree.Element], T]) -> T:
    path = Path(path)
    if path.suffix.lower() != suffix:
        raise ValueError(f"{path} is no {suffix}")
    try:
        element = ElementTree.fromstring(path.read_bytes())
    except ElementTree.ParseError as e:
        raise ValueError(f"{path} is not a file of Ample Guitar SC: {e}") from None
    if element.tag != tag:
        raise ValueError(f"{path} is not what its extension says: it holds {element.tag!r}, not {tag!r}")
    if "Name" not in element.attrib and tag in ("Riff", "Pattern"):  # files are named by their own name
        element.set("Name", path.stem)
    try:
        return read(element)
    except (KeyError, ValueError, TypeError, AttributeError) as e:
        raise ValueError(f"{path} is not a whole file of Ample Guitar SC: {e}") from None


def write_xml(path: str | os.PathLike[str], suffix: str, element: ElementTree.Element) -> None:
    path = Path(path)
    if path.suffix.lower() != suffix:
        raise ValueError(f"{path} has to end with {suffix}")
    path.write_bytes(b'<?xml version="1.0" encoding="UTF-8"?>\n\n' + ElementTree.tostring(element))


_PICKUPS = {".agscnk": "Neck", ".agscbt": "Neck+Middle", ".agscmb": "Middle+Bridge", ".agscbg": "Bridge"}
_PLAYED = {
    "Sustain": "Sus",
    "Palm Mute": "PM",
    "Natural Harmonic": "NH",
    "Hammer-On": "HO",
    "Pull-Off": "PO",
    "Slide Up": "SU",
    "Slide Down": "SD",
    "Slide In": "SI",
    "Pop": "Pop",
    "Pinch Harmonic": "PH",
}
_PLAYED_NAMES = {kept: name for name, kept in _PLAYED.items()}
_PLACE = ("Articulation", "RootNote", "VelLayer", "Cycle")
_AS_RECORDED = {"Tune": "0", "Gain": "1"}
# For each choice of pickups and each articulation with its string: the lowest note, and how many cycles each layer of
# the notes from there on has. The files leave out some samples that are as they were recorded.
_ALL = json.loads(Path(__file__).with_name("samples.json").read_text())


@dataclass(frozen=True)
class Sample:
    """A recorded note. The layers go from 1 for the softest velocities to 4, and the cycles are takes of one note."""

    articulation: str
    string: int
    note: int
    layer: int
    cycle: int
    tune: float
    gain: float


class SampleEdits:
    """What the sample editor keeps for one choice of pickups: the tune and the gain of every sample.

        edits = SampleEdits.load("Tune_Default.AGSCNk")
        edits.change(gain=0.8, string=6, articulation="Palm Mute")
        edits.save("Tune_Mine.AGSCNk")

    The setting sample_file of a guitar is the file it uses.
    """

    def __init__(self, root: ElementTree.Element, suffix: str) -> None:
        self._root, self._suffix = root, suffix
        self._elements = [element for element in root.iter() if element.tag.lower() == "sample"]
        if not self._elements:
            raise ValueError("it has no samples")
        _ = self.samples
        first, there = self._elements[0], {_place_of(element) for element in self._elements}
        self._info = next(parent for parent in root.iter() if first in parent)
        self._left_out = [
            ElementTree.Element(first.tag, first.attrib | place | _AS_RECORDED)
            for place in _places(_PICKUPS[suffix])
            if tuple(place.values()) not in there
        ]
        self._elements += self._left_out

    @classmethod
    def load(cls, path: str | os.PathLike[str]) -> SampleEdits:
        """The file of one of the pickups, whose extension tells which: .AGSCNk, .AGSCBt, .AGSCMB or .AGSCBg."""
        suffix = Path(path).suffix.lower()
        if suffix not in _PICKUPS:
            raise ValueError(f"{path} is none of {', '.join(_PICKUPS)}")
        return read_xml(path, suffix, "Infos", lambda root: cls(root, suffix))

    def save(self, path: str | os.PathLike[str]) -> None:
        for element in [e for e in self._left_out if (e.get("Tune"), e.get("Gain")) != tuple(_AS_RECORDED.values())]:
            element.set("ID", str(1 + max(int(other.get("ID", 0)) for other in self._info)))
            self._info.append(element)
            self._left_out.remove(element)
        write_xml(path, self._suffix, self._root)

    @property
    def pickups(self) -> str:
        return _PICKUPS[self._suffix]

    @property
    def samples(self) -> list[Sample]:
        return [_sample_of(element) for element in self._elements]

    def change(
        self,
        *,
        tune: float | None = None,
        gain: float | None = None,
        articulation: str | None = None,
        string: int | None = None,
        note: int | None = None,
        layer: int | None = None,
        cycle: int | None = None,
    ) -> int:
        """Gives a tune (-100 to 100) or a gain (0 to 2) to the samples that are all of the rest, and tells how many."""
        if tune is None and gain is None:
            raise ValueError("there is neither a tune nor a gain to change")
        if tune is not None:
            check_number("tune", tune, -100, 100)
        if gain is not None:
            check_number("gain", gain, 0, 2)
        if articulation is not None:
            check_choice("articulation", articulation, _PLAYED)
        wanted = dict(articulation=articulation, string=string, note=note, layer=layer, cycle=cycle)
        changed = 0
        for element in self._elements:
            sample = _sample_of(element)
            if any(value is not None and getattr(sample, name) != value for name, value in wanted.items()):
                continue
            changed += 1
            for key, value in (("Tune", tune), ("Gain", gain)):
                if value is not None:
                    element.set(key, f"{value:g}")
        if not changed:
            raise ValueError("no sample is like that")
        return changed


def _place_of(element: ElementTree.Element) -> tuple[str, ...]:
    return tuple(element.get(key) for key in _PLACE)


def _places(pickups: str) -> Iterator[dict[str, str]]:
    for played, (lowest, notes) in _ALL[pickups].items():
        for note, layers in enumerate(notes.split(), lowest):
            for layer, cycles in enumerate(layers.replace("-", "")):
                for cycle in range(int(cycles)):
                    yield dict(zip(_PLACE, (played, str(note), str(layer), str(cycle))))


def _sample_of(element: ElementTree.Element) -> Sample:
    played, string = re.fullmatch(r"(\D+)(\d)", element.get("Articulation")).groups()
    return Sample(
        _PLAYED_NAMES[played],
        int(string),
        int(element.get("RootNote")),
        int(element.get("VelLayer")) + 1,
        int(element.get("Cycle")) + 1,
        float(element.get("Tune")),
        float(element.get("Gain")),
    )


_EXPORTS = {"Single Channel": "strman", "MIDI Guitar Channels": "channel"}


@dataclass(frozen=True)
class MidiSetup:
    """How every Ample Guitar SC of a user treats MIDI. It keeps this apart from projects, in AGSC_info.xml, which is
    in Documents/Ample Sound/AGSC/Configs, and reads it when it is added or its project is opened.

    out sends what it plays as MIDI, with a channel for each string or on one. With guitar_mode, the channels 1 to 16 in
    channels choose the 6th string to the 1st.
    """

    out: bool = False
    export: str = "Single Channel"
    guitar_mode: bool = False
    channels: tuple[int, int, int, int, int, int] = (6, 5, 4, 3, 2, 1)

    @classmethod
    def load(cls, path: str | os.PathLike[str]) -> MidiSetup:
        kept = {value.get("name"): value.get("val") for value in _properties(path).findall("VALUE")}
        setup = cls()
        names = {text: name for name, text in _EXPORTS.items()}
        return replace(
            setup,
            out=kept.get("midiOut") == "true",
            export=names.get(kept.get("midiExportMode"), setup.export),
            guitar_mode=kept.get("midiGuitarMode") == "true",
            channels=tuple(
                int(kept.get(f"midiGuitarChannel{string}", usual))
                for string, usual in zip(range(6, 0, -1), setup.channels)
            ),
        )

    def save(self, path: str | os.PathLike[str]) -> None:
        """Changes the file, which has to be there, and leaves the rest in it."""
        check_switch("out", self.out)
        check_choice("export", self.export, _EXPORTS)
        check_switch("guitar_mode", self.guitar_mode)
        if len(self.channels) != 6:
            raise ValueError(f"there are channels for 6 strings, not {len(self.channels)}")
        for channel in self.channels:
            check_number("a MIDI channel", channel, 1, 16, step=1)
        root = _properties(path)
        values = {
            "midiOut": str(self.out).lower(),
            "midiExportMode": _EXPORTS[self.export],
            "midiGuitarMode": str(self.guitar_mode).lower(),
        } | {f"midiGuitarChannel{string}": str(int(channel)) for string, channel in zip(range(6, 0, -1), self.channels)}
        for name, value in values.items():
            element = root.find(f"VALUE[@name='{name}']")
            if element is None:
                element = ElementTree.SubElement(root, "VALUE", name=name)
            element.set("val", value)
        write_xml(path, ".xml", root)


def _properties(path: str | os.PathLike[str]) -> ElementTree.Element:
    return read_xml(path, ".xml", "PROPERTIES", lambda root: root)
