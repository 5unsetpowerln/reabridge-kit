"""The kit of a MODO DRUM: its drums, how they are played, the room and the mixer."""

from __future__ import annotations

import functools
import importlib.resources
import json
import math
import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from reabridge import EffectState

from .state import Node, read_preset, unwrap, wrap

Value = float | str | bool

_DRUMS = {
    "kick": "Slot8RightKick",
    "kick2": "Slot11LeftKick",
    "snare": "Slot14Snare",
    "hihat": "Slot15HiHat",
    "tom1": "Slot22Tom0",
    "tom2": "Slot23Tom1",
    "tom3": "Slot18Tom2",
    "floortom1": "Slot19FloorTom0",
    "floortom2": "Slot20FloorTom1",
    "ride": "Slot6Ride",
    **{f"cymbal{i}": f"Slot{slot}Cymbal" for i, slot in enumerate((2, 3, 4, 5, 9, 10, 12, 13, 21), 1)},
    "clap": "SlotClap",
    "tambourine": "SlotTambourine",
    "cowbell": "SlotCowbell",
}
_TOMS = ("tom1", "tom2", "tom3", "floortom1", "floortom2")
# Inches: the smallest and largest diameter and depth, each with its step.
_SIZES = {
    "kick": ((16, 28, 1), (12, 24, 1)),
    "kick2": ((16, 28, 1), (12, 24, 1)),
    "snare": ((12, 16, 1), (3.5, 6.5, 0.5)),
    "tom1": ((6, 8, 0.5), (5, 8, 1)),
    "tom2": ((9, 11, 0.5), (7, 10, 1)),
    "tom3": ((12, 14, 0.5), (9, 12, 1)),
    "floortom1": ((14, 16, 0.5), (13, 16, 1)),
    "floortom2": ((18, 20, 0.5), (15, 18, 1)),
}
# At 24 inches MODO DRUM lets out a burst as loud as can be, every few times it starts to play.
_DEEPEST_KICK = (23, "deeper ones make MODO DRUM burst out at times")
_STICKS = ("No Tip", "Teardrop Nylon", "Teardrop Wood")
_EQ_TYPES = ("Hi Pass", "Low Shelf", "Bell", "Hi Shelf", "Low Pass")
_SWITCHES = ("FastAttack", "Hard", "Exp")


@functools.cache
def _table() -> dict:
    return json.loads(importlib.resources.files(__package__).joinpath("table.json").read_text())


@dataclass(frozen=True)
class Parameter:
    """One setting of a kit, as Kit.parameters tells it."""

    name: str
    value: Value
    low: float | None = None
    high: float | None = None
    step: float | None = None
    unit: str = ""
    choices: tuple[str, ...] = ()


class _Number:
    """A number shown from low to high and kept from stored[0] to stored[1]."""

    def __init__(
        self,
        low: float,
        high: float,
        unit: str = "",
        stored: tuple[float, float] | None = None,
        step: float | None = None,
        limit: tuple[float, str] | None = None,
    ) -> None:
        """limit is the highest value to take when that is not high, and why."""
        self.low, self.high, self.unit, self.step = low, limit[0] if limit else high, unit, step
        self._why = limit[1] if limit else ""
        self._from, self._to = stored or (low, high)
        self._span = high - low

    def is_sane(self, text: str) -> bool:
        # Kits that come with MODO DRUM go past the range by up to a third of it.
        room = (self._to - self._from) / 2
        return self._from - room <= float(text) <= self._to + room

    def read(self, text: str) -> float:
        part = (float(text) - self._from) / (self._to - self._from)
        value = self.low + part * self._span
        if self.step:  # MODO DRUM rounds too, such as the sizes in kits of older versions
            value = self.low + math.floor((value - self.low) / self.step + 0.5) * self.step
        return round(value, 4)

    def write(self, name: str, value: Value) -> str:
        _check_number(name, value, self.low, self.high, self.unit, self._why)
        if self.step and abs((value - self.low) / self.step - round((value - self.low) / self.step)) > 1e-6:
            raise ValueError(f"{name} goes in steps of {self.step:g} from {self.low:g}, not {value}")
        part = (value - self.low) / (self._span or 1)
        return f"{self._from + part * (self._to - self._from):.15f}"


class _Fader:
    """Decibels kept as a factor of the amplitude."""

    low, high, unit, step = -math.inf, 6.0, "dB", None

    def is_sane(self, text: str) -> bool:
        return 0 <= float(text) <= 4  # 12 dB; kits that come with MODO DRUM go up to 7.5 dB

    def read(self, text: str) -> float:
        factor = float(text)
        return round(20 * math.log10(factor), 6) if factor > 0 else -math.inf

    def write(self, name: str, value: Value) -> str:
        _check_number(name, value, self.low, self.high, self.unit)
        return f"{10 ** (value / 20):.15f}"


class _Switch:
    def read(self, text: str) -> bool:
        return float(text) != 0

    def write(self, name: str, value: Value) -> str:
        if not isinstance(value, bool):
            raise TypeError(f"{name} is True or False, not {value!r}")
        return str(int(value))


class _Choice:
    """One of some names, kept as the text that stored tells."""

    def __init__(self, stored: dict[str, str]) -> None:
        self._stored = stored
        self.choices = tuple(stored)

    def read(self, text: str) -> str:
        for name, kept in self._stored.items():
            if kept == text or _is_same_number(kept, text):
                return name
        return text

    def write(self, name: str, value: Value) -> str:
        if not isinstance(value, str) or value not in self._stored:
            raise ValueError(f"{name} is one of {', '.join(map(repr, self.choices))}, not {value!r}")
        return self._stored[value]


_Kind = _Number | _Fader | _Switch | _Choice


def _numbered(*names: str) -> _Choice:
    return _Choice({name: str(i) for i, name in enumerate(names)})


def _is_same_number(a: str, b: str) -> bool:
    try:
        return float(a) == float(b)
    except ValueError:
        return False


def _check_number(name: str, value: Value, low: float, high: float, unit: str, why: str = "") -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} is a number, not {value!r}")
    if not low <= value <= high:  # nor NaN
        raise ValueError(f"{name} goes from {low:g} to {high:g} {unit}".rstrip() + f", not {value}" + (f": {why}" if why else ""))


@dataclass(frozen=True)
class _Knob:
    kind: _Kind
    node: Node
    key: str
    also: tuple[tuple[Node, str], ...] = ()  # other places that hold the same
    effect: Node | None = None  # the one in the mixer it belongs to
    bypass: str | None = None  # a second switch beside this one, without which it does nothing

    def text(self) -> str:
        bypassed = self.bypass in self.node and float(self.node[self.bypass]) == 0
        return "0" if bypassed else self.node[self.key]

    def set_text(self, text: str) -> None:
        for node, key in ((self.node, self.key), *self.also):
            node[key] = text
        if self.bypass:
            self.node[self.bypass] = "1"
        if self.effect:
            _spell_anew(self.effect)


class Kit:
    """The whole sound of a MODO DRUM. Its settings are read and changed by name:

        kit["kick_diameter"] = 24
        kit["snare_volume"] = -3

    kit.parameters("kick") tells the settings of a part, kit.parts the parts.
    """

    def __init__(self, project: Node, notes: Node | None = None) -> None:
        self._project = project
        self._notes = notes

    @classmethod
    def open(cls, path: str | os.PathLike[str]) -> Kit:
        """The kit of a .mdrp file, such as those MODO DRUM comes with and those saved in it.

        They are in Documents/IK Multimedia/MODO DRUM/PresetsGlobal. The path is one of the machine
        this program runs on. ValueError is raised if a part is missing or a number is far out of range.
        """
        kit = cls(read_preset(Path(path).read_bytes()))
        kit._check(os.fspath(path))
        return kit

    def _check(self, path: str) -> None:
        """Refuses numbers far out of range, which MODO DRUM would play as they are."""
        buses = self._project.child("FX_BUS_LIST")
        parts = [(slot, *more) for slot in _DRUMS.values() for more in (("ELEMENT", "PARAMETERS"), ("MIXER_CHANNEL",))]
        parts += [("MIXER_CHANNEL",), ("OVERHEAD_BUS", "MIXER_CHANNEL"), ("ROOM_BUS", "MIXER_CHANNEL")]
        if buses is None or len(buses.children) != 2 or not all(self._project.child(*part) for part in parts):
            raise ValueError(f"{path} is not a whole kit of MODO DRUM")
        for part in self.parts:
            for name, knob in self._knobs(part).items():
                if isinstance(knob.kind, (_Number, _Fader)):
                    try:
                        sane = knob.kind.is_sane(knob.text())
                    except ValueError:  # not a number
                        sane = False
                    if not sane:
                        raise ValueError(f"{path} is damaged: its {name} is kept as {knob.text()!r}")

    def load(self, path: str | os.PathLike[str]) -> None:
        """Takes over the kit of a .mdrp file. Which notes play what stays."""
        self._project = Kit.open(path)._project
        for effect in _effects(self._project):
            _spell_anew(effect)

    @property
    def name(self) -> str:
        """The name of the preset the kit comes from. It stays when the kit is changed."""
        return self._project["presetName"] if "presetName" in self._project else ""

    @property
    def parts(self) -> tuple[str, ...]:
        """What the names of the settings begin with: the drums, and the rest of the mixer."""
        buses = self._project.child("BUS_LIST")
        return (
            *(part for part, slot in _DRUMS.items() if self._project.child(slot)),
            *("toms", "overhead", "room", "fx1", "fx2"),
            *(f"bus{i}" for i in range(1, len(buses.children) + 1 if buses else 1)),
            "master",
        )

    @property
    def notes(self) -> dict[str, dict[str, int]]:
        """The MIDI notes that play the drums which are on, by part and stroke; empty for a kit of a file."""
        result = {}
        for part, slot in _DRUMS.items():
            strokes = self._notes.child(slot) if self._notes else None
            if strokes and self[f"{part}_on"]:
                result[part] = {stroke.type: int(stroke["MIDINote"]) for stroke in strokes.children}
        return result

    def __getitem__(self, name: str) -> Value:
        knob = self._knob(name)
        return knob.kind.read(knob.text())

    def __setitem__(self, name: str, value: Value) -> None:
        knob = self._knob(name)
        text = knob.kind.write(name, value)
        part, _, rest = name.partition("_")
        if re.fullmatch(r"fx\d", rest):
            self._change_effect(knob.node, text)
        elif part in _TOMS and self["toms_linked"] and rest in self._tom_knobs(part):
            for tom in _TOMS:  # as in the window of MODO DRUM, and it makes them the same anyway
                self._tom_knobs(tom)[rest].set_text(text)
        else:
            knob.set_text(text)

    def __iter__(self):
        return (name for part in self.parts for name in self._knobs(part))

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and name.partition("_")[0] in self.parts and name in self._knobs(name.partition("_")[0])

    def parameters(self, start: str = "") -> list[Parameter]:
        """The settings whose names begin with start, such as "kick", "snare_eq" or "room"."""
        found = []
        for part in self.parts:
            if not (part.startswith(start) or start.startswith(part)):
                continue
            for name, knob in self._knobs(part).items():
                if name.startswith(start):
                    kind = knob.kind
                    details = {key: getattr(kind, key) for key in ("low", "high", "step", "unit", "choices") if hasattr(kind, key)}
                    found.append(Parameter(name, kind.read(knob.text()), **details))
        return found

    def toms_are_same(self) -> bool:
        """Whether all toms have the settings that MODO DRUM keeps the same while they are linked."""
        # MODO DRUM itself writes the same value with more or fewer digits.
        toms = [[round(float(knob.text()), 4) for knob in self._tom_knobs(tom).values()] for tom in _TOMS]
        return all(tom == toms[0] for tom in toms)

    def __repr__(self) -> str:
        return f"<Kit {self.name!r}>"

    # Where each setting is kept

    def _knob(self, name: str) -> _Knob:
        part = name.partition("_")[0]
        if part not in self.parts:
            raise KeyError(f"MODO DRUM has no {name!r}; names begin with one of {', '.join(self.parts)}")
        try:
            return self._knobs(part)[name]
        except KeyError:
            raise KeyError(f"MODO DRUM has no {name!r} now; see parameters({part!r})") from None

    def _knobs(self, part: str) -> dict[str, _Knob]:
        project = self._project
        knobs: dict[str, _Knob] = {}
        if slot := _DRUMS.get(part):
            knobs |= self._drum_knobs(part, project.child(slot))
        elif part == "toms":
            knobs["linked"] = _Knob(_Switch(), project, "TomsLinked")
            knobs |= self._hand_knobs("Toms")
        elif part == "room":
            knobs["type"] = _Knob(_Choice({name: name for name in _table()["rooms"]}), project, "drumRoomId")
        knobs |= self._strip_knobs(part)
        return {f"{part}_{name}": knob for name, knob in knobs.items() if knob.key in knob.node}

    def _strip(self, part: str) -> Node | None:
        project = self._project
        if part in _DRUMS:
            return project.child(_DRUMS[part], "MIXER_CHANNEL")
        if part in ("overhead", "room"):
            return project.child(f"{part.upper()}_BUS", "MIXER_CHANNEL")
        if match := re.fullmatch(r"(fx|bus)(\d+)", part):
            strips = project.child("FX_BUS_LIST" if match[1] == "fx" else "BUS_LIST").children
            return strips[int(match[2]) - 1]
        return project.child("MIXER_CHANNEL") if part == "master" else None

    def _drum_knobs(self, part: str, slot: Node) -> dict[str, _Knob]:
        element = slot.child("ELEMENT")
        knobs = {
            "on": _Knob(_Switch(), slot, "isEnabled"),
            "model": _Knob(self._models(part), element, "referencedElementId"),
        }
        if part in _SIZES:
            knobs |= self._shell_knobs(part, element.child("PARAMETERS"))
        else:
            knobs["damp"] = _Knob(_Number(0, 100, "%", (0, 10)), element.child("PARAMETERS"), "Damp")
            knobs["tuning"] = _Knob(_Number(-10, 10, "", (0, 10)), element.child("PARAMETERS"), "Tuning")
        knobs |= self._sends_to_rooms(element)
        if part in ("kick", "snare", "kick2"):
            knobs["tom_buzz"] = _Knob(_Number(0, 100, "%", (-10, 10)), element, "buzzSendTomGain")
        if part in ("kick", "kick2"):
            knobs["snare_buzz"] = _Knob(_Number(0, 100, "%", (-10, 10)), element, "buzzSendSnareGain")
            for name, key, choices in (
                ("beater", "BeaterType", ("Felt", "Plastic", "Wood")),
                ("technique", "Technique", ("Heel-Up", "Heel-Down")),
            ):
                # Both kicks share one pedal setting, which a new MODO DRUM keeps in the drums only.
                shared = (self._project, f"Kick{key}")
                places = [(node, key) for drum in ("kick", "kick2") if (node := self._shell(drum))]
                first = shared if shared[1] in self._project else (self._shell(part), key)
                knobs[name] = _Knob(_numbered(*choices), *first, also=(shared, *places))
        if part == "snare":
            knobs |= self._hand_knobs("Snare")
        return knobs

    def _shell(self, part: str) -> Node | None:
        return self._project.child(_DRUMS[part], "ELEMENT", "PARAMETERS")

    @staticmethod
    def _models(part: str) -> _Choice:
        names = _table()["models"][_DRUMS[part]]
        if part in _SIZES or part == "hihat":  # Kick_Studio, Tom0_Studio: only the last part tells something
            return _Choice({name.partition("_")[2]: name for name in names})
        return _Choice({name: name for name in names})

    @staticmethod
    def _shell_knobs(part: str, values: Node) -> dict[str, _Knob]:
        (small, large, step), (shallow, deep, depth_step) = _SIZES[part]
        level, tuning, damp = _Number(0, 10), _Number(-10, 10, "", (0, 10)), _Number(0, 100, "%", (0, 10))
        kick = part in ("kick", "kick2")
        knobs: dict[str, tuple[_Kind, str]] = {
            "head": (_numbered("Clear", "Coated"), "BatterSkinType"),
            "head_damp": (damp, "BatterDamp"),
            "head_tuning": (tuning, "BatterTuning"),
            "head_volume": (level, "BatterVolume"),
            "edge": (_numbered("Point", "Sharp", "Rounded"), "ShellEdgeType"),
            "diameter": (_Number(small, large, "inches", (0, 10), step), "ShellDiameter"),
            "depth": (
                _Number(shallow, deep, "inches", (0, 10), depth_step, limit=_DEEPEST_KICK if kick else None),
                "ShellWidth" if kick else "ShellHeight",
            ),
            "resonant_volume": (level, "CarryVolume"),
        }
        if part == "snare":
            knobs["wires"] = (_numbered("Medium", "Large"), "SnaresType")
            knobs["wires_tension"] = (level, "SnaresTension")
        else:
            knobs["resonant_damp"] = (damp, "CarryDamp")
            knobs["resonant_tuning"] = (tuning, "CarryTuning")
        return {name: _Knob(kind, values, key) for name, (kind, key) in knobs.items()}

    @staticmethod
    def _sends_to_rooms(element: Node) -> dict[str, _Knob]:
        return {  # -90 is off
            "room": _Knob(_Number(-90, 6, "dB"), element, "roomGain"),
            "overhead": _Knob(_Number(-90, 6, "dB"), element, "OHGain"),
        }

    def _tom_knobs(self, part: str) -> dict[str, _Knob]:
        """The settings of a tom that MODO DRUM keeps the same for all toms while they are linked."""
        element = self._project.child(_DRUMS[part], "ELEMENT")
        return self._shell_knobs(part, element.child("PARAMETERS")) | self._sends_to_rooms(element)

    def _hand_knobs(self, drum: str) -> dict[str, _Knob]:
        place = "Snares" if drum == "Snare" else "Toms"
        knobs = {}
        for hand, letter in (("left", "L"), ("right", "R")):
            for name, kind, key in (
                ("stick", _numbered(*_STICKS), f"{drum}StickType"),
                ("stick_volume", _Number(0, 10), f"{drum}StickVolume"),
                ("position", _Number(0, 100, "%", (0, 1)), f"{place}BeatingPosition"),  # from the center to the rim
                ("angle", _Number(-180, 180, "degrees", (-math.pi, math.pi)), f"{place}BeatingAngle"),
                ("area", _Number(0, 10), f"{place}BeatingArea"),
            ):
                knobs[f"{hand}_{name}"] = _Knob(kind, self._project, key + letter)
        return knobs

    def _strip_knobs(self, part: str) -> dict[str, _Knob]:
        strip = self._strip(part)
        if strip is None:
            return {}
        knobs = {
            "volume": _Knob(_Fader(), strip, "gain"),
            "pan": _Knob(_Number(-1, 1), strip, "pan"),
            "mute": _Knob(_Switch(), strip, "mute"),
            "solo": _Knob(_Switch(), strip, "solo"),
            "invert": _Knob(_Switch(), strip, "invertPhase"),
        }
        if part != "master":
            # Pairs of channels of the plug-in. What leaves by one does not pass the master of MODO DRUM.
            outputs = {"Master": "0"} | {f"Bus {name[3:]}": name[3:] for name in self.parts if name.startswith("bus")}
            outputs |= {f"{3 + 2 * i}-{4 + 2 * i}": str(100 + i) for i in range(15)}
            knobs["output"] = _Knob(_Choice(outputs), strip, "outputIndex")
        if part in _DRUMS:
            for i, send in enumerate(_children(strip, "SEND_LIST"), 1):
                knobs[f"send{i}_on"] = _Knob(_Switch(), send, "sendEnabled")
                knobs[f"send{i}"] = _Knob(_Number(-90, 6, "dB"), send, "gain")
        if equalizer := strip.child("EFFECT"):
            knobs["eq_on"] = _Knob(_Switch(), equalizer, "effectEnabled", effect=equalizer)
            q, shelf_q = (_Number(*_table()["effects"]["Equalizer"][key][:2]) for key in ("Q", "ShelfQ"))
            for band in range(1, 9):
                for name, kind, key in (
                    ("on", _Switch(), "Enable"),
                    ("type", _numbered(*_EQ_TYPES), "Mode"),
                    ("freq", _Number(20, 20000, "Hz"), "Freq"),
                    ("gain", _Number(-20, 20, "dB"), "Gain"),
                    ("q", q, "Q"),
                    ("shelf_q", shelf_q, "ShelfQ"),
                ):
                    knobs[f"eq{band}_{name}"] = _Knob(
                        kind,
                        equalizer.child("PARAMETERS"),
                        f"Band{band}{key}",
                        effect=equalizer,
                        bypass=f"Band{band}Process" if name == "on" else None,
                    )
        types = _Choice({"None": ""} | {name: name for name in _table()["effects"] if name != "Equalizer"})
        for i, effect in enumerate(_children(strip, "EFFECT_LIST"), 1):
            knobs[f"fx{i}"] = _Knob(types, effect, "effectId")
            if effect["effectId"]:
                knobs[f"fx{i}_on"] = _Knob(_Switch(), effect, "effectEnabled", effect=effect)
                for key, (low, high, _, steps) in _table()["effects"].get(effect["effectId"], {}).items():
                    kind = _Switch() if key in _SWITCHES else _fixed_or_number(low, high, steps)
                    knobs[f"fx{i}_{_snake(key)}"] = _Knob(kind, effect.child("PARAMETERS"), key, effect=effect)
        return knobs

    @staticmethod
    def _change_effect(effect: Node, type_: str) -> None:
        if type_ == effect["effectId"]:
            return
        effect["effectId"] = type_
        effect["effectEnabled"] = str(int(bool(type_)))
        knobs = effect.child("PARAMETERS")
        knobs.values.clear()
        for key, (_, _, usual, _) in _table()["effects"].get(type_, {}).items():
            knobs[key] = repr(usual)
        _spell_anew(effect)


def _effects(node: Node) -> Iterator[Node]:
    if node.type == "EFFECT":
        yield node
    for child in node.children:
        yield from _effects(child)


def _spell_anew(effect: Node) -> None:
    """Writes the numbers of an effect as MODO DRUM never does, which makes it take them.

    When MODO DRUM loads a kit, it leaves out the knobs of effects whose text is the very one a new
    MODO DRUM begins with, and plays without them. It writes up to 20 decimals.
    """
    knobs = effect.child("PARAMETERS")
    for key in knobs.values if knobs else ():
        knobs[key] = f"{Decimal(knobs[key]):.21f}"


def _children(node: Node, type_: str) -> list[Node]:
    found = node.child(type_)
    return found.children if found else []


def _fixed_or_number(low: float, high: float, steps: bool) -> _Number:
    if low == high:  # no kit tells more, and a range of one value has no scale
        return _Number(low, high, stored=(low, low + 1))
    return _Number(low, high, step=1 if steps else None)


def _snake(name: str) -> str:
    """PeakReduction is peak_reduction, HiMidkHz hi_mid_khz."""
    name = re.sub(r"(dB|kHz|Hz)$", lambda unit: "_" + unit[1].lower(), name)
    return re.sub(r"(?<=[a-z])(?=[A-Z])", "_", name).lower()


def kit_of(state: EffectState) -> Kit:
    """The kit in the state of a MODO DRUM."""
    _, root, _ = unwrap(state)
    return Kit(root.child("PROJECT"), root.child("MIDI_MAP"))


def state_with(state: EffectState, kit: Kit) -> EffectState:
    """The state of a MODO DRUM with another kit in it."""
    before, root, after = unwrap(state)
    root.children[root.children.index(root.child("PROJECT"))] = kit._project
    return EffectState(state.effect, wrap(before, root, after, state.data))


