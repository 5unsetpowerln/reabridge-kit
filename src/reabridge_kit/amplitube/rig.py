"""The sound of an AmpliTube 5: pedals, amplifiers, cabinets, microphones and the mixer."""

from __future__ import annotations

import json
import math
import os
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

import numpy as np
from reabridge import EffectState

from .._settings import Choice, Number, Parameter, Switch, Value, check_choice, describe
from .impulse import ImpulseResponse, decode, encode
from .state import EMPTY, plain, program_of, state_with_program
from .tone_models import ToneModel

_SILENT = -201  # what AmpliTube 5 keeps for no sound, in decibels


def _amplitude(low: float, high: float) -> Number:
    """Decibels, kept as the amplitude."""
    return Number(
        low,
        high,
        "dB",
        show=lambda kept: 20 * math.log10(kept),
        keep=lambda value: 10 ** (value / 20),
        least=10 ** (_SILENT / 20) * 1.001 if low == -math.inf else -math.inf,
    )


def _kind_of(told: dict) -> _Kind:
    if "choices" in told:
        return Choice(*told["choices"])
    if "switch" in told:
        return Switch()
    if "numbered" in told:
        return _Named({name: str(i) for i, name in enumerate(told["numbered"])})
    if "decibels" in told:
        return _amplitude(told["low"], told["high"])
    return Number(told["low"], told["high"], step=told.get("step"))


class _Named(Choice):
    """One of some names, each kept as something else."""

    def __init__(self, kept: dict[str, str]) -> None:
        super().__init__(*kept)
        self._kept = kept

    def read(self, text: str) -> str:
        for name, kept in self._kept.items():
            if plain(kept) == plain(text):
                return name
        raise ValueError(f"{text!r} is unknown here; the version of AmpliTube 5 may be too new")


class _Off(Switch):
    """Whether something is on, kept as whether it is bypassed."""

    def read(self, text: str) -> bool:
        return not super().read(text)

    def write(self, name: str, value: Value) -> str:
        return {"0": "1", "1": "0"}[super().write(name, value)]


_Kind = Number | Switch | Choice


@dataclass(frozen=True)
class _Gear:
    guid: str
    knobs: dict[str, tuple[str, str, _Kind]]  # by name: what it is kept as, its first value and its kind
    algorithms: tuple[dict[str, tuple[str, str, _Kind]], ...] = ()  # the further knobs with each "algorithm"
    cones: int = 0
    speakers: tuple[str, ...] = ()  # those usual in a cabinet, if they can be changed
    mics: str = ""  # "free" to place, "fixed", "rotary" for those of a rotating speaker, or "none"


    def knobs_in(self, element: ET.Element) -> dict[str, tuple[str, str, _Kind]]:
        """The knobs it has with what element, where it is kept, has chosen."""
        if not self.algorithms:
            return self.knobs
        key, first, kind = self.knobs["algorithm"]
        return self.knobs | self.algorithms[kind.choices.index(kind.read(element.get(key, first)))]


def _gear_of(told: dict) -> _Gear:
    def knobs_of(told: dict) -> dict[str, tuple[str, str, _Kind]]:
        return {name: (key, first, _kind_of(kind)) for name, (key, first, kind) in told.items()}

    rest = {key: told[key] for key in ("cones", "mics") if key in told}
    knobs, algorithms = knobs_of(told.get("knobs", {})), map(knobs_of, told.get("algorithms", {}).values())
    return _Gear(told["guid"], knobs, tuple(algorithms), speakers=tuple(told.get("speakers", ())), **rest)


_TABLE = json.loads(resources.files(__package__).joinpath("table.json").read_text())
_NOTHING = "Empty"
_AMPS = {name: _gear_of(told) for name, told in _TABLE["amps"].items()}
_EFFECTS = {_NOTHING: _Gear(EMPTY, {})} | {name: _gear_of(told) for name, told in _TABLE["effects"].items()}
_CABINETS = {name: _gear_of(told) for name, told in _TABLE["cabinets"].items()}
_SPEAKERS: dict[str, str] = _TABLE["speakers"]
_MICS: dict[str, str] = _TABLE["mics"]
_NAMES = {plain(gear.guid): name for gears in (_AMPS, _EFFECTS, _CABINETS) for name, gear in gears.items()}
_ROOMS = ("Large Studio", "Mid Studio", "Small Studio", "Hall", "Amp Closet", "Garage", "Subway", "Bathroom")
_ROOM_MICS = ("Condenser 87", "Condenser 414", "Condenser 12", "Condenser 170")


_SOUND = (
    "Chain", "Input", "StompA1", "StompA2", "StompB1", "StompB2", "StompB3", "StompStereo", "AmpA", "AmpB", "AmpC",
    "LoopFxA", "LoopFxB", "LoopFxC", "CabA", "CabB", "CabC", "Studio", "RackA", "RackB", "RackC", "RackDI",
    "RackMaster", "Output",
)  # fmt: skip


@dataclass(frozen=True)
class _Layout:
    kept: str
    amps: int
    cabinets: int


_LAYOUTS = {
    "one amp": _Layout("Chain11", 1, 1),
    "one amp, two cabinets": _Layout("Chain11Split", 1, 2),
    "two amps": _Layout("Chain12", 2, 2),
    "three amps": _Layout("Chain13", 3, 3),
    "two inputs": _Layout("Chain22", 2, 2),
}

_LAYOUT = _Named({name: layout.kept for name, layout in _LAYOUTS.items()})
_SPEAKER = _Named(_SPEAKERS)
_MIC = _Named(_MICS)
_SWITCH = Switch()
_ON = _Off()
_LEVEL = Number(-math.inf, 6, "dB", least=_SILENT)
_PAN = Number(-1, 1)
_HALF_PAN = Number(-1, 1, show=lambda kept: 2 * kept - 1, keep=lambda value: (value + 1) / 2)
_WIDTH = Number(0, 100, "%")
_ROTARY_WIDTH = Number(-100, 100, "%")
_DISTANCE = Number(0, 1)
_TONEX = {"amp": "TONEX", "effect": "TONEX Stomp"}
_IMPULSE = ("CustomIRBufferL", "CustomIRBufferR")
# Of a microphone that is not kept in the state, as of the cabinets with a rotating speaker.
_FIRST_MICS = ("Dynamic 57", "Condenser 87")


def _cone(count: int) -> Number:
    """One of the speakers in a cabinet, the first of which is kept as 0."""
    return Number(1, count, step=1, show=lambda kept: min(kept + 1, count), keep=lambda value: value - 1)


@dataclass(frozen=True)
class _Slot:
    """Where gear is put in: an attribute of a place tells which, and an element in it has the knobs."""

    gears: dict[str, _Gear]
    place: str
    key: str
    inner: str


@dataclass(frozen=True)
class _Knob:
    """A setting: an attribute of the program, in the element path leads to."""

    kind: _Kind
    path: str
    key: str
    first: str = "0"


def _channel(name: str, kept: str, place: tuple[str, _Kind]) -> dict[str, _Knob]:
    """What the mixer has for a channel."""
    side, kind = place
    return {
        f"{name}_level": _Knob(_LEVEL, "Studio", f"{kept}_Level"),
        f"{name}_{side.lower()}": _Knob(kind, "Studio", f"{kept}_{side}", "0.5" if kind is _HALF_PAN else "0"),
        f"{name}_mute": _Knob(_SWITCH, "Studio", f"{kept}_Mute"),
        f"{name}_solo": _Knob(_SWITCH, "Studio", f"{kept}_Solo"),
        f"{name}_phase": _Knob(_SWITCH, "Studio", f"{kept}_Phase"),
    }


class Rig:
    """The whole sound of an AmpliTube 5. Its settings are read and changed by name:

        rig["layout"] = "one amp"
        rig["amp1"] = "Brit 8000"
        rig["amp1_pre_amp"] = 6

    rig.parameters() tells the settings. They depend on the layout and on the gear.
    """

    def __init__(self, program: ET.Element) -> None:
        self._program = program
        chain = program.find("Chain")
        if chain.get("Preset") == "Chain11" and chain.get("MonoChainDualCab") == "1":
            chain.set("Preset", "Chain11Split")  # sounds the same, and has the second cabinet to set
        chain.attrib.pop("MonoChainDualCab", None)

    @classmethod
    def open(cls, path: str | os.PathLike[str]) -> Rig:
        """The rig of a .at5p file, such as those AmpliTube 5 comes with and those saved in it.

        They are in Documents/IK Multimedia/AmpliTube 5/Presets. The path is one of the machine this
        program runs on. ValueError is raised for the presets of older versions, and if something in
        it is none of AmpliTube 5.
        """
        path = os.fspath(path)
        try:
            program = ET.fromstring(Path(path).read_bytes().rstrip(b"\0"))
        except ET.ParseError as e:
            raise ValueError(f"{path} is not a preset of AmpliTube 5: {e}") from None
        _check(program, path)
        rig = cls(program)
        try:
            rig.parameters()
            for i in range(rig._layout.cabinets):
                rig.impulse_response(f"cabinet{i + 1}")  # one that is too long would crash REAPER
        except (ValueError, KeyError) as e:
            raise ValueError(f"{path} has what is unknown here: {e}") from None
        return rig

    def load(self, path: str | os.PathLike[str]) -> None:
        """Takes over the rig of a .at5p file. What is assigned to MIDI, the tuner and the quality stay."""
        loaded = Rig.open(path)._program
        for tag in _SOUND:
            place, new = self._program.find(tag), loaded.find(tag)
            place.attrib, place[:] = new.attrib, list(new)
        # AmpliTube 5 would leave what is missing in the file, such as a part of the mixer, as it was.
        for knob in self._knobs().values():
            self._program.find(knob.path).attrib.setdefault(knob.key, knob.first)
        for amp in self._program.iter("Amp"):
            _update_display(amp)

    def __getitem__(self, name: str) -> Value:
        if name in (slots := self._slots()):
            return self._gear(name, slots[name])[0]
        knob = self._knob(name)
        return knob.kind.read(self._text(knob))

    def __setitem__(self, name: str, value: Value) -> None:
        if name in (slots := self._slots()):
            self._set_gear(name, slots[name], value)
            return
        knob = self._knob(name)
        element = self._program.find(knob.path)
        element.set(knob.key, knob.kind.write(name, value))
        _update_display(element)
        if knob.key == "Algo":
            slot = name.removesuffix("_algorithm")
            for key, first, _ in self._gear(slot, slots[slot])[1].knobs_in(element).values():
                element.attrib.setdefault(key, first)
        if name == "layout":
            for place in self._places():
                self._program.find(place).set("Mute", "0")

    def __iter__(self) -> Iterator[str]:
        return (parameter.name for parameter in self.parameters())

    def __contains__(self, name: object) -> bool:
        return name in self._slots() or name in self._knobs()

    def parameters(self, start: str = "") -> list[Parameter]:
        """The settings whose names begin with start, such as "amp1", "pedal2" or "cabinet1_mic1"."""
        found = [describe(name, knob.kind.read(self._text(knob)), knob.kind) for name, knob in self._knobs().items()]
        for name, slot in self._slots().items():
            found.append(Parameter(name, self._gear(name, slot)[0], choices=tuple(slot.gears)))
        return [parameter for parameter in found if parameter.name.startswith(start)]

    def tone_model(self, name: str) -> ToneModel | None:
        """What the TONEX at a place such as "amp1" plays, without what only the library of TONEX knows of it.

        None if no TONEX is there, or if it has no tone model, with which it has no sound.
        """
        slot = self._slot(name)
        knobs = self._program.find(f"{slot.place}/{slot.inner}")
        if self._gear(name, slot)[0] not in _TONEX.values() or not knobs.get("ToneModelGUID"):
            return None
        return ToneModel(knobs.get("ToneModelName", ""), knobs.get("ToneModelGUID").lower())

    def set_tone_model(self, name: str, model: ToneModel) -> None:
        """Lets a TONEX play a tone model, and puts one in at a place such as "amp1" or "pedal1" if none is there."""
        if not isinstance(model, ToneModel):
            raise TypeError(f"{model!r} is not a ToneModel; ToneModels.open() gives those of TONEX")
        slot = self._slot(name)
        if slot.gears is _CABINETS:
            raise ValueError(f"{name} is a cabinet, and a TONEX goes where an amplifier or a pedal does")
        self[name] = _TONEX["amp" if slot.gears is _AMPS else "effect"]
        knobs = self._program.find(f"{slot.place}/{slot.inner}")
        knobs.set("ToneModelGUID", model.guid)
        knobs.set("ToneModelName", model.name)

    def impulse_response(self, name: str) -> ImpulseResponse | None:
        """That of a cabinet, such as "cabinet1". None if it is not "Custom IR", or if it has not been given one."""
        slot = self._slot(name)
        knobs = self._program.find(f"{slot.place}/{slot.inner}")
        if self._gear(name, slot)[0] != "Custom IR" or any(not knobs.get(key) for key in _IMPULSE):
            return None
        (left, rate), (right, _) = (decode(knobs.get(key)) for key in _IMPULSE)
        return ImpulseResponse(knobs.get("CustomIRName", ""), np.column_stack([left, right]), rate)

    def set_impulse_response(self, name: str, new: ImpulseResponse) -> None:
        """Makes a cabinet "Custom IR" with this impulse response. Its level is cabinet1_volume, first -20 dB."""
        if not isinstance(new, ImpulseResponse):
            raise TypeError(f"{new!r} is not an ImpulseResponse; ImpulseResponse.open() reads a file")
        slot = self._slot(name)
        if slot.gears is not _CABINETS:
            raise ValueError(f"{name} is not a cabinet")
        self[name] = "Custom IR"
        knobs = self._program.find(f"{slot.place}/{slot.inner}")
        knobs.set("CustomIRName", new.name)
        for key, side in zip(_IMPULSE, new.samples.T):
            knobs.set(key, encode(side, new.rate))

    def __repr__(self) -> str:
        amps = ", ".join(repr(self[f"amp{i + 1}"]) for i in range(self._layout.amps))
        return f"<Rig {self['layout']!r}: {amps}>"

    # Where each setting is kept

    @property
    def _layout(self) -> _Layout:
        kept = self._program.find("Chain").get("Preset")
        for layout in _LAYOUTS.values():
            if layout.kept == kept:
                return layout
        raise ValueError(f"AmpliTube 5 has the layout {kept!r}, which is unknown here; its version may be too new")

    def _effect_places(self) -> dict[str, tuple[str, int]]:
        """Where the effects are, and how many fit there, by the names of the slots without their numbers."""
        layout = self._layout
        places = {"pedal": ("StompA1", 6)}
        if layout.kept == "Chain22":
            places["right_pedal"] = ("StompA2", 6)
        if layout.amps > 1:
            places["stereo"] = ("StompStereo", 3)
        for i, letter in zip(range(layout.amps), "ABC"):
            places[f"amp{i + 1}_pedal"] = (f"StompB{i + 1}", 6)
            places[f"amp{i + 1}_loop"] = (f"LoopFx{letter}", 4)
        for i, letter in zip(range(layout.cabinets), "ABC"):
            places[f"cabinet{i + 1}_effect"] = (f"Rack{letter}", 2)
        return places | {"di_effect": ("RackDI", 2), "master": ("RackMaster", 6)}

    def _places(self) -> list[str]:
        layout = self._layout
        return [
            *(place for place, _ in self._effect_places().values()),
            *(f"Amp{letter}" for letter in "ABC"[: layout.amps]),
            *(f"Cab{letter}" for letter in "ABC"[: layout.cabinets]),
        ]

    def _slots(self) -> dict[str, _Slot]:
        layout = self._layout
        slots = {f"amp{i + 1}": _Slot(_AMPS, f"Amp{'ABC'[i]}", "Model", "Amp") for i in range(layout.amps)}
        for i in range(layout.cabinets):
            slots[f"cabinet{i + 1}"] = _Slot(_CABINETS, f"Cab{'ABC'[i]}", "CabModel", "Cab")
        for start, (place, count) in self._effect_places().items():
            slots |= {f"{start}{i + 1}": _Slot(_EFFECTS, place, f"Stomp{i}", f"Slot{i}") for i in range(count)}
        return slots

    def _slot(self, name: str) -> _Slot:
        if (slot := self._slots().get(name)) is None:
            raise KeyError(f"AmpliTube 5 has no place {name!r} for gear with this layout")
        return slot

    def _knob(self, name: str) -> _Knob:
        try:
            return self._knobs()[name]
        except KeyError:
            raise KeyError(f"AmpliTube 5 has no {name!r} now, with this layout and gear; see parameters()") from None

    def _knobs(self) -> dict[str, _Knob]:
        knobs = {
            "layout": _Knob(_LAYOUT, "Chain", "Preset"),
            "input_level": _Knob(_amplitude(-15, 15), "Input", "Input", "1"),
            "output_level": _Knob(_amplitude(-math.inf, 15), "Output", "Output", "1"),
        }
        for name, slot in self._slots().items():
            gear = self._gear(name, slot)[1]
            inner = f"{slot.place}/{slot.inner}"
            if gear.guid != EMPTY:
                knobs[f"{name}_on"] = _Knob(_ON, inner if slot.gears is _EFFECTS else slot.place, "Bypass")
            for knob, (key, first, kind) in gear.knobs_in(self._program.find(inner)).items():
                knobs[f"{name}_{knob}"] = _Knob(kind, inner, key, first)
            if slot.gears is _CABINETS:
                knobs |= self._cabinet_knobs(name, slot, gear)
        return knobs | _channel("di", "DI", ("Pan", _HALF_PAN))

    def _cabinet_knobs(self, name: str, slot: _Slot, gear: _Gear) -> dict[str, _Knob]:
        inner, number = f"{slot.place}/{slot.inner}", name.removeprefix("cabinet")
        knobs = {
            f"{name}_speaker{i + 1}": _Knob(_SPEAKER, slot.place, f"SpeakerModel{i}", _SPEAKERS[speaker])
            for i, speaker in enumerate(gear.speakers)
        }
        knobs |= _channel(name, f"Cab{number}_Bus", ("Pan", _HALF_PAN))
        if gear.mics == "none":
            return knobs
        knobs[f"{name}_room"] = _Knob(Choice(*_ROOMS), inner, "RoomType", _ROOMS[0])
        knobs[f"{name}_room_mic"] = _Knob(Choice(*_ROOM_MICS), inner, "RoomMicType", _ROOM_MICS[0])
        knobs |= _channel(f"{name}_room", f"Cab{number}_Room", ("Width", _WIDTH))
        if gear.mics == "rotary":
            for part in ("Horn", "Drum"):
                kept = f"Cab{number}_Leslie_{part}"
                knobs |= _channel(f"{name}_{part.lower()}", kept, ("Width", _ROTARY_WIDTH))
            return knobs
        for i in range(2):
            mic = f"{name}_mic{i + 1}"
            knobs |= _channel(mic, f"Cab{number}_Mic{i + 1}", ("Pan", _PAN))
            if gear.mics == "free":
                knobs |= {
                    mic: _Knob(_MIC, inner, f"Mic{i}Model", _MICS[_FIRST_MICS[i]]),
                    f"{mic}_speaker": _Knob(_cone(gear.cones), inner, f"Mic{i}Speaker"),
                    f"{mic}_x": _Knob(_PAN, inner, f"Mic{i}XAxis"),
                    f"{mic}_y": _Knob(_PAN, inner, f"Mic{i}YAxis"),
                    f"{mic}_distance": _Knob(_DISTANCE, inner, f"Mic{i}Distance"),
                    f"{mic}_angled": _Knob(_SWITCH, inner, f"Mic{i}Angle"),
                }
        return knobs

    def _text(self, knob: _Knob) -> str:
        return self._program.find(knob.path).get(knob.key, knob.first)

    def _gear(self, name: str, slot: _Slot) -> tuple[str, _Gear]:
        guid = plain(self._program.find(slot.place).get(slot.key, ""))
        if (known := _NAMES.get(guid)) in slot.gears:
            return known, slot.gears[known]
        raise ValueError(f"AmpliTube 5 has {guid!r} as its {name}, which is unknown here; its version may be too new")

    def _set_gear(self, name: str, slot: _Slot, value: Value) -> None:
        if value == self._gear(name, slot)[0]:
            return
        check_choice(name, value, tuple(slot.gears))
        gear, place = slot.gears[value], self._program.find(slot.place)
        place.set(slot.key, gear.guid)
        knobs = place.find(slot.inner)
        firsts = {key: first for key, first, _ in gear.knobs_in(ET.Element("first")).values()}
        if slot.gears is not _CABINETS:
            knobs.attrib.clear()
            knobs.attrib.update(firsts)
            return
        # The microphones and the room stay, as when a cabinet is replaced in the window.
        for key in _IMPULSE:
            knobs.attrib.pop(key, None)
        knobs.attrib.update(firsts)
        for i, speaker in enumerate(gear.speakers):
            place.set(f"SpeakerModel{i}", _SPEAKERS[speaker])
        for i in range(2):
            cone = min(int(knobs.get(f"Mic{i}Speaker", i)), gear.cones - 1)
            knobs.set(f"Mic{i}Speaker", str(cone))


def _update_display(amp: ET.Element) -> None:
    """The amplifier "Brit Valve Pre" has a display for one of its knobs, which wins when it is loaded."""
    shown = {"Middle": "Mid"}.get(name := amp.get("DataParam_MarshallJMP1", "Gain"), name)
    if (value := amp.get(f"{shown}_MarshallJMP1")) is not None:
        amp.set(f"DataValue{21 if shown in ('Gain', 'Volume') else 13}_MarshallJMP1", value)


def _check(program: ET.Element, path: str) -> None:
    if program.get("Format") != "at5p" or program.find("StompA1") is None:
        raise ValueError(
            f"{path} is not a preset of AmpliTube 5. Open one of an older version in its window and save it first"
        )
    missing = [tag for tag in _SOUND if program.find(tag) is None]
    if missing:
        raise ValueError(f"{path} is not a whole preset of AmpliTube 5: it has no {missing[0]}")


def rig_of(state: EffectState) -> Rig:
    """The rig in the state of an AmpliTube 5. ValueError is raised if it is not of one."""
    program = program_of(state)
    if any(program.find(tag) is None for tag in _SOUND):
        raise ValueError("the state of AmpliTube 5 is not as expected; its version may be too new")
    return Rig(program)


def state_with(state: EffectState, rig: Rig) -> EffectState:
    """The state of an AmpliTube 5 with another rig."""
    return state_with_program(state, rig._program)


def meaning(state: EffectState) -> EffectState:
    """The state without what AmpliTube 5 changes by itself: when it writes it, and when it has prepared a cabinet."""
    rig = rig_of(state)
    rig._program.set("GUID", "")
    for letter in "ABC":
        cabinet = rig._program.find(f"Cab{letter}")
        cabinet.attrib.pop("IRDecimation", None)
        cabinet.find("Cab").attrib.pop("GUILoadComplete", None)
    return state_with(state, rig)
