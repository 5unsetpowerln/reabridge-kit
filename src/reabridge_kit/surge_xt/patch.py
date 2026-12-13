"""The sounds of Surge XT, as it keeps them in its state and its .fxp files.

A patch is a piece of XML with wavetables after it. Surge XT believes what a patch says, so every
change is checked here against parameters.json, which was made by asking Surge XT itself.
"""

from __future__ import annotations

import functools
import json
import math
import os
import re
import struct
import xml.etree.ElementTree as ElementTree
from collections.abc import Iterator
from dataclasses import astuple, dataclass, is_dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from reabridge import EffectState

from . import lfo, wavetable

Element = ElementTree.Element

_WITH_WAVETABLE = ("Wavetable", "Window")  # the types of oscillators that have one
_FLOAT = "2"  # Surge XT's number for the type of a parameter with a fraction
_OSCILLATORS = 6  # three in each of the two scenes
_HEADER = struct.Struct("<4s7I")  # "sub3", the size of the XML and of the wavetable of each oscillator
_FXP = struct.Struct(">4sI4s I4sI I28sI")  # the header of a file, whose last number is the size of the patch after it
_WRAPPER = struct.Struct("<II")  # what REAPER puts before the state of a VST3 effect: its size, and 1


@dataclass(frozen=True)
class Parameter:
    """A parameter of a patch. Values are in Surge XT's own unit, such as semitones or decibels."""

    name: str  # as patches call it, such as "a_osc1_pitch"
    label: str  # as Surge XT and REAPER show it, such as "A Osc 1 Pitch"
    value: float
    choice: str | None  # what the value stands for, if it is one of a list
    min: float
    max: float
    shown: tuple[str, str, str]  # how Surge XT shows the least, the first and the greatest value
    choices: tuple[str, ...]
    sources: tuple[str, ...]  # what can modulate it
    active: bool | None  # None if it cannot be switched off
    extended: bool | None  # None if its range cannot be extended
    synced: bool | None  # None if it cannot follow the tempo


@dataclass(frozen=True)
class Routing:
    """A source that modulates a parameter."""

    source: str  # such as "feg", the filter envelope; see SOURCES
    target: str  # the name of a parameter
    depth: float  # what the source adds to the parameter at its fullest, in the parameter's unit
    muted: bool = False
    output: int = 0  # of an LFO: 0 as it is, 1 without its envelope, 2 its envelope; a formula has 8
    scene: str = "a"  # the scene of the source, which is free only if the target belongs to no scene


@dataclass(frozen=True)
class Macro:
    """One of the eight knobs a patch gives its player."""

    value: float  # from 0 to 1
    label: str
    bipolar: bool


@functools.cache
def _table() -> dict[str, Any]:
    return json.loads(resources.files(__package__).joinpath("parameters.json").read_text())


SOURCES: tuple[str, ...] = tuple(_table()["sources"][1:])


class Patch:
    """A sound of Surge XT.

    patch[name] is the value of a parameter, or the name of its choice if it has a list of them.

        patch = Patch.open("bass.fxp")
        patch["a_osc1_type"] = "Sine"
        patch["a_env2_decay"] = -3.5
        patch.route("feg", "a_osc1_pitch", 7)
        patch.save("kick.fxp")
    """

    def __init__(self, data: bytes):
        """Reads a patch as it is in a file after the header, or in the state of the effect."""
        tag, size, *wavetable_sizes = _HEADER.unpack_from(data) if len(data) >= _HEADER.size else (b"", 0)
        end = _HEADER.size + size
        if tag != b"sub3" or end + sum(wavetable_sizes) > len(data):
            raise ValueError("this is not a patch of Surge XT")
        self._root = _parse(data[_HEADER.size : end])
        self._wavetables = []
        for wavetable_size in wavetable_sizes:
            self._wavetables.append(data[end : end + wavetable_size])
            end += wavetable_size
        if self._root.tag != "patch" or self._root.find("parameters") is None:
            raise ValueError("this is not a patch of Surge XT")
        self._size = end

    def to_bytes(self) -> bytes:
        text = '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>' + ElementTree.tostring(self._root, encoding="unicode")
        body = _encode(text)
        return _HEADER.pack(b"sub3", len(body), *map(len, self._wavetables)) + body + b"".join(self._wavetables)

    def __eq__(self, other: object) -> bool:
        """Whether both sound the same, whatever their names."""
        if not isinstance(other, Patch):
            return NotImplemented
        return self._sound() == other._sound()

    __hash__ = None  # type: ignore[assignment]  # a patch can change

    def __repr__(self) -> str:
        return f"<Patch {self.name!r}>"

    def _sound(self) -> tuple[Any, ...]:
        if self._root.get("revision") != str(_table()["revision"]):
            return ElementTree.tostring(self._root), self._wavetables
        values = [(p.name, round(p.value, 5), p.active, p.extended, p.synced) for p in self.parameters()]
        routings = sorted((r.target, r.source, r.output, r.scene, round(r.depth, 5), r.muted) for r in self.routings())
        shapes = [_rounded(self.lfo_shape(f"{scene}_lfo{i}")) for scene in "ab" for i in range(12)]
        return values, routings, [(round(m.value, 5), m.label, m.bipolar) for m in self.macros()], shapes, self._wavetables

    # Files

    @classmethod
    def open(cls, path: str | os.PathLike[str]) -> Patch:
        """Reads an .fxp file.

        ValueError is raised if a value in it is infinite or not a number. Values out of range are
        taken, as Surge XT does: many of the patches it comes with have some.
        """
        data = Path(path).read_bytes()
        magic, _, kind, _, synthesizer, *_ = _FXP.unpack_from(data) if len(data) >= _FXP.size else (b"",) * 9
        if (magic, kind, synthesizer) != (b"CcnK", b"FPCh", b"cjs3"):
            raise ValueError(f"{os.fspath(path)} is not a patch file of Surge XT")
        patch = cls(data[_FXP.size :])
        for element in patch._root.iter():
            for key in ("value", "depth", "v"):  # of parameters, modulation and macros
                text = element.get(key)
                if text is not None and re.fullmatch(r"\s*[+-]?(nan|inf).*", text, re.IGNORECASE):
                    raise ValueError(f"{os.fspath(path)} is damaged: the {key} of its {element.tag} is {text!r}")
        return patch

    def save(self, path: str | os.PathLike[str]) -> None:
        """Writes a new .fxp file, which Surge XT can open too."""
        data = self.to_bytes()
        with Path(path).open("xb") as file:
            file.write(_FXP.pack(b"CcnK", 0, b"FPCh", 1, b"cjs3", 1, 1, self.name.encode()[:27], len(data)) + data)

    def load(self, source: str | os.PathLike[str] | Patch) -> None:
        """Becomes a copy of another patch, or of what is in an .fxp file."""
        other = Patch((source if isinstance(source, Patch) else Patch.open(source)).to_bytes())
        # This holds settings of the running effect rather than of the sound.
        here, there = self._root.find("dawExtraState"), other._root.find("dawExtraState")
        if there is not None:
            other._root.remove(there)
        if here is not None:
            other._root.append(here)
        self.__dict__.update(other.__dict__)

    # Parameters

    @property
    def _parameters(self) -> Element:
        """The parameters in the file, if they mean what the table says.

        Surge XT converts older patches when it loads them, which can change any of this.
        """
        revision, known = self._root.get("revision"), str(_table()["revision"])
        if revision != known:
            raise ValueError(
                f"this patch is in format {revision} and only {known} is known here. If it is older, let a Surge XT load "
                "it alone, which converts it, and read the patch of that"
            )
        return self._root.find("parameters")

    @property
    def name(self) -> str:
        return self._meta().get("name", "")

    @name.setter
    def name(self, name: str) -> None:
        if not isinstance(name, str) or not name or not name.isprintable():
            raise ValueError(f"{name!r} is not a name for a patch")
        self._meta().set("name", name)

    def __getitem__(self, name: str) -> float | str:
        parameter = self.parameter(name)
        return parameter.value if parameter.choice is None else parameter.choice

    def __setitem__(self, name: str, value: float | str) -> None:
        self.set(name, value)

    def parameters(self, part: str = "") -> list[Parameter]:
        """The parameters that have a meaning now, such as those of "a_osc1", "b_lfo0" or "fx1".

        The parameters of an oscillator or effect depend on its type, and an effect that is off has
        none but the type.
        """
        return [self._describe(name, about) for name, about in self._known() if name.startswith(part)]

    def parameter(self, name: str) -> Parameter:
        return self._describe(name, self._about(name))

    def set(
        self,
        name: str,
        value: float | str | None = None,
        *,
        active: bool | None = None,
        extended: bool | None = None,
        synced: bool | None = None,
    ) -> None:
        """Changes what is given of a parameter.

        A new type of an oscillator or effect brings its own parameters, at their first values, and
        removes the modulation of the old ones. An extended parameter counts a multiple of its
        value, which REAPER shows: an extended pitch of 1 is 12 semitones, and so is a depth of 1.
        """
        about = self._about(name)
        attributes = {}
        if active is not None:
            _check_option(name, "switched off", "deactivated" in about["attributes"])
            attributes["deactivated"] = "0" if active else "1"
        if extended is not None:
            _check_option(name, "extended", "extend_range" in about["attributes"])
            attributes["extend_range"] = "1" if extended else "0"
        if synced is not None:
            _check_option(name, "synced to the tempo", about["syncable"])
            attributes["temposync"] = "1" if synced else "0"
        if value is not None:
            number = _number(name, about, value)
            if re.fullmatch(r"[ab]_osc\d_type|fx\d+_type", name):
                if number != self._value(name, about):
                    self._change_type(name, number)
            else:
                attributes["value"] = _text(about, number)
        if attributes:
            self._element(name, about).attrib.update(attributes)

    def _change_type(self, name: str, number: int) -> None:
        oscillator = re.fullmatch(r"([ab])_osc(\d)_type", name)
        if oscillator:
            self._wavetables[self._oscillator(name.removesuffix("_type"))] = b""
        prefix = name.removesuffix("type") + ("param" if oscillator else "p")
        for element in [e for e in self._parameters if re.fullmatch(re.escape(prefix) + r"\d+", e.tag)]:
            self._parameters.remove(element)
        if not oscillator and number == 0:
            self._parameters.remove(self._element(name, self._about(name)))
            return
        self._element(name, self._about(name)).set("value", str(number))
        for i, about in enumerate(_table()["oscillators" if oscillator else "effects"][number]["parameters"]):
            if about is not None:
                self._element(f"{prefix}{i}", about)

    def _known(self) -> Iterator[tuple[str, dict[str, Any]]]:
        """The names of all parameters, and what the table says about them."""
        for name in _table()["parameters"]:
            for scene in "ab" if name.startswith("a_") else [""]:
                yield from self._with_its_own(scene + name[1:] if scene else name)

    def _with_its_own(self, name: str) -> Iterator[tuple[str, dict[str, Any]]]:
        about = self._about(name)
        yield name, about
        if part := re.fullmatch(r"([ab]_osc\d_|fx\d+_)type", name):
            numbered = part[1] + ("p" if part[1].startswith("fx") else "param")
            for i in range(12 if part[1].startswith("fx") else 7):
                if own := self._numbered(numbered, i):
                    yield f"{numbered}{i}", own

    def _about(self, name: str) -> dict[str, Any]:
        """What the table says about a parameter."""
        about = None
        if isinstance(name, str):
            if numbered := re.fullmatch(r"([ab]_osc[1-3]_param|fx(?:[1-9]|1[0-6])_p)(\d|1[01])", name):
                about = self._numbered(numbered[1], int(numbered[2]))
            else:
                about = _table()["parameters"].get(re.sub("^b_", "a_", name))
                if about and name.startswith("b_"):
                    about = about | {"label": re.sub("^A ", "B ", about["label"])}
        if about is None:
            raise ValueError(f"the patch has no parameter {name!r}; see parameters()")
        return about

    def _numbered(self, prefix: str, number: int) -> dict[str, Any] | None:
        """A parameter that the type of its oscillator or effect decides."""
        part = prefix.rsplit("_", 1)[0]
        kind = f"{part}_type"
        types = _table()["effects" if part.startswith("fx") else "oscillators"]
        parameters = types[int(self._value(kind, self._about(kind)))]["parameters"]
        if number >= len(parameters) or parameters[number] is None:
            return None
        return parameters[number] | {"label": self._about(kind)["label"].removesuffix("FX Type").removesuffix("Type") + parameters[number]["label"]}

    def _element(self, name: str, about: dict[str, Any]) -> Element:
        """Where the patch keeps a parameter. It leaves some out that have their first value."""
        element = self._parameters.find(name)
        if element is None:
            kind = "0" if about["integer"] else _FLOAT
            element = ElementTree.SubElement(self._parameters, name, type=kind, value=_text(about, about["default"]))
            element.attrib.update(about["attributes"])
        return element

    def _value(self, name: str, about: dict[str, Any]) -> float:
        element = self._parameters.find(name)
        value = about["default"] if element is None else float(element.get("value", about["default"]))
        return int(value) if about["integer"] else value

    def _describe(self, name: str, about: dict[str, Any]) -> Parameter:
        element = self._parameters.find(name)
        attributes = about["attributes"] if element is None else about["attributes"] | element.attrib
        value, choices = self._value(name, about), about.get("choices", ())
        place = value - about["min"]
        return Parameter(
            name,
            about["label"],
            value,
            choices[place] if choices and 0 <= place < len(choices) else None,
            about["min"],
            about["max"],
            tuple(about["shown"]),
            tuple(choices),
            _sources(about),
            attributes["deactivated"] != "1" if "deactivated" in about["attributes"] else None,
            attributes["extend_range"] == "1" if "extend_range" in about["attributes"] else None,
            attributes.get("temposync") == "1" if about["syncable"] else None,
        )

    # Modulation

    def routings(self) -> list[Routing]:
        """Everything that modulates a parameter."""
        return [
            Routing(
                _table()["sources"][int(routing.get("source"))],
                element.tag,
                float(routing.get("depth")),
                routing.get("muted") == "1",
                int(routing.get("source_index", 0)),
                element.tag[0] if _scene(element.tag) else "ab"[int(routing.get("source_scene", 0))],
            )
            for element in self._parameters
            for routing in element.findall("modrouting")
        ]

    def route(self, source: str, target: str, depth: float, *, muted: bool = False, output: int = 0, scene: str | None = None) -> None:
        """Lets a source modulate a parameter, or changes how it does. See Routing for the arguments.

        depth goes up to the difference between the parameter's least and greatest value.
        """
        about = self._about(target)
        if source not in SOURCES:
            raise ValueError(f"there is no source {source!r}; they are {SOURCES}")
        if source not in _sources(about):
            known = f"what can is {_sources(about)}" if _sources(about) else "nothing can"
            raise ValueError(f"{source!r} cannot modulate {target!r}; {known}")
        scene = self._source_scene(target, scene)
        outputs = self._outputs(source, scene)
        if not isinstance(output, int) or not 0 <= output < outputs:
            raise ValueError(f"output must be from 0 to {outputs - 1} for {source!r}, not {output!r}")
        most = about["max"] - about["min"]
        if not _is_number(depth) or depth == 0 or abs(depth) > most:
            hint = "; set() it extended=True for more" if self.parameter(target).extended is False else ""
            raise ValueError(f"depth must be from {-most} to {most} and not 0 for {target!r}, not {depth!r}{hint}")
        element = self._element(target, about)
        routing = self._find(element, source, output, scene)
        if routing is None:
            routing = ElementTree.SubElement(element, "modrouting", source=str(_table()["sources"].index(source)))
        routing.attrib.update(depth=f"{depth:.14f}", muted="1" if muted else "0", source_index=str(output))
        if not _scene(target):
            routing.set("source_scene", str("ab".index(scene)))

    def unroute(self, source: str, target: str, *, output: int = 0, scene: str | None = None) -> None:
        """Removes what route() made."""
        self._about(target)
        element = self._parameters.find(target)
        routing = None if element is None else self._find(element, source, output, self._source_scene(target, scene))
        if routing is None:
            raise ValueError(f"{source!r} does not modulate {target!r}; see routings()")
        element.remove(routing)

    def _find(self, element: Element, source: str, output: int, scene: str) -> Element | None:
        for routing in element.findall("modrouting"):
            if (
                _table()["sources"][int(routing.get("source"))] == source
                and int(routing.get("source_index", 0)) == output
                and (_scene(element.tag) or "ab"[int(routing.get("source_scene", 0))] == scene)
            ):
                return routing
        return None

    def _source_scene(self, target: str, scene: str | None) -> str:
        own = _scene(target)
        if scene not in (None, "a", "b") or (own and scene not in (None, own)):
            raise ValueError(f"the source's scene must be {own!r} for {target!r}, not {scene!r}" if own else f"{scene!r} is not a scene")
        return scene or own or "a"

    def _outputs(self, source: str, scene: str) -> int:
        """How many outputs a source has."""
        if lfo := re.fullmatch(r"([vs])lfo_(\d)", source):
            number = int(lfo[2]) - 1 + (6 if lfo[1] == "s" else 0)
            return 8 if self[f"{scene}_lfo{number}_shape"] == "Formula" else 3
        return 2 if source in ("rand_bi", "rand_uni") else 1

    # Wavetables

    def wavetable(self, name: str) -> wavetable.Wavetable | None:
        """The wavetable of an oscillator, such as "a_osc1".

        None if its type uses none, or if it has just been chosen: Surge XT then gives it one.
        """
        data = self._wavetables[self._oscillator(name)]
        if self[name + "_type"] not in _WITH_WAVETABLE or not data:
            return None
        return wavetable.decode(data, self._extra(name).get("wavetable_display_name", ""))

    def set_wavetable(self, name: str, new: wavetable.Wavetable) -> None:
        """Gives an oscillator a wavetable, and makes its type Wavetable unless it is Window."""
        if not isinstance(new, wavetable.Wavetable):
            raise TypeError(f"{new!r} is not a Wavetable")
        place = self._oscillator(name)
        if self[name + "_type"] not in _WITH_WAVETABLE:
            self[name + "_type"] = "Wavetable"
        self._wavetables[place] = wavetable.encode(new)
        extra = self._extra(name)
        for old in [key for key in extra.attrib if key.startswith("wavetable_")]:  # such as the script that made it
            del extra.attrib[old]
        extra.set("wavetable_display_name", new.name)

    def _oscillator(self, name: str) -> int:
        self._about(name + "_type")
        if not re.fullmatch(r"[ab]_osc\d", name):
            raise ValueError(f"{name!r} is not an oscillator")
        return "ab".index(name[0]) * 3 + int(name[-1]) - 1

    def _extra(self, name: str) -> Element:
        """Where patches keep what is no parameter of an oscillator."""
        scene, number = divmod(self._oscillator(name), 3)
        parent, tag = self._part("extraoscdata"), f"osc_extra_sc{scene}_osc{number}"
        found = parent.find(tag)
        return ElementTree.SubElement(parent, tag, scene=str(scene), osc=str(number)) if found is None else found

    # LFOs

    def lfo_shape(self, name: str) -> lfo.Shape | None:
        """What is drawn or programmed in an LFO, such as "a_lfo0", or "a_lfo6", the first of the scene's.

        None if the LFO has one of the plain shapes, or what Surge XT draws at first.
        """
        chosen = self[name + "_shape"]
        for kind, (choice, *_) in lfo.KINDS.items():
            if chosen == choice:
                element = self._find_shape(name, kind)
                return None if element is None else lfo.read(kind, element)
        return None

    def set_lfo_shape(self, name: str, shape: lfo.Shape) -> None:
        """Gives an LFO a step sequence, an MSEG or a formula of its own, and chooses that as its shape."""
        if type(shape) not in lfo.KINDS:
            raise TypeError(f"{shape!r} is not a Steps, MSEG or Formula")
        choice, part, tag = lfo.KINDS[type(shape)]
        self._about(name + "_shape")
        scene, number = _lfo_place(name)
        element = ElementTree.Element(tag, scene=str(scene), i=str(number))
        lfo.write(shape, element, voice=number < 6)
        old = self._find_shape(name, type(shape))
        if old is not None:
            self._part(part).remove(old)
        self._part(part).append(element)
        self[name + "_shape"] = choice

    def _find_shape(self, name: str, kind: type) -> Element | None:
        scene, number = _lfo_place(name)
        _, part, tag = lfo.KINDS[kind]
        for element in self._part(part).findall(tag):
            if (int(element.get("scene", 0)), int(element.get("i", 0))) == (scene, number):
                return element
        return None

    # Macros

    def macros(self) -> list[Macro]:
        """The eight macros, which routings call macro_1 to macro_8."""
        return [Macro(float(e.get("v", 0)), e.get("label", ""), e.get("bipolar") == "1") for e in self._macros()]

    def set_macro(self, number: int, *, value: float | None = None, label: str | None = None, bipolar: bool | None = None) -> None:
        """Changes what is given of the macro with a number from 1 to 8."""
        if not isinstance(number, int) or not 1 <= number <= 8:
            raise ValueError(f"a macro's number must be from 1 to 8, not {number!r}")
        element = self._macros()[number - 1]
        if value is not None and not (_is_number(value) and 0 <= value <= 1):
            raise ValueError(f"a macro's value must be from 0 to 1, not {value!r}")
        if label is not None and not (isinstance(label, str) and label.isprintable() and len(label.encode()) < 20):
            raise ValueError(f"a macro's label must be shorter than 20 bytes, not {label!r}")
        if value is not None:
            element.set("v", f"{value:.14f}")
        if label is not None:
            element.set("label", label)
        if bipolar is not None:
            element.set("bipolar", "1" if bipolar else "0")

    def _macros(self) -> list[Element]:
        parent = self._part("customcontroller")
        entries = {e.get("i"): e for e in parent.findall("entry")}
        new = {"bipolar": "0", "v": "0.0", "label": "-"}
        return [
            entries[str(i)] if str(i) in entries else ElementTree.SubElement(parent, "entry", i=str(i), **new) for i in range(8)
        ]

    def _meta(self) -> Element:
        return self._part("meta")

    def _part(self, tag: str) -> Element:
        found = self._root.find(tag)
        return ElementTree.SubElement(self._root, tag) if found is None else found


def patch_of(state: EffectState) -> Patch:
    """The patch in the state of a Surge XT."""
    return _unwrap(state)[1]


def state_with(state: EffectState, patch: Patch) -> EffectState:
    """The state of a Surge XT with another patch in it."""
    before, old, after = _unwrap(state)
    data = patch.to_bytes()
    if before:
        size, one = _WRAPPER.unpack(before)
        before = _WRAPPER.pack(size - old._size + len(data), one)
    return EffectState(state.effect, before + data + after)


def _unwrap(state: EffectState) -> tuple[bytes, Patch, bytes]:
    """What is before the patch, the patch, and what is after it."""
    if not re.search(r": Surge XT \(", state.effect):
        raise ValueError(f"{state.effect!r} is not Surge XT")
    start = 0 if state.data.startswith(b"sub3") else _WRAPPER.size
    patch = Patch(state.data[start:])
    end = start + patch._size
    if start and not end <= start + _WRAPPER.unpack_from(state.data)[0] <= len(state.data):
        raise ValueError("the state of Surge XT is not as expected; its version may be too new")
    return state.data[:start], patch, state.data[end:]


# Surge XT writes characters XML does not allow, and some of its patches are not in UTF-8. Those bytes
# are kept as characters that stand for nothing else, from this one on.
_ODD = 0xF700


def _parse(data: bytes) -> Element:
    text = data.rstrip(b"\0").decode(errors="surrogateescape")
    text = re.sub("[\udc80-\udcff]", lambda m: chr(_ODD + ord(m[0]) - 0xDC00), text)
    text = re.sub("[\x01-\x08\x0b\x0c\x0e-\x1f]", lambda m: chr(_ODD + ord(m[0])), text)
    text = re.sub("&#x(0?[1-8bcef]|1[0-9a-f]);", lambda m: chr(_ODD + int(m[1], 16)), text, flags=re.IGNORECASE)
    try:
        return ElementTree.fromstring(text.encode())
    except ElementTree.ParseError as e:
        raise ValueError(f"this patch of Surge XT is damaged: {e}") from None


def _encode(text: str) -> bytes:
    text = re.sub(f"[{chr(_ODD)}-{chr(_ODD + 0x1F)}]", lambda m: f"&#x{ord(m[0]) - _ODD:02X};", text)
    text = re.sub(f"[{chr(_ODD + 0x80)}-{chr(_ODD + 0xFF)}]", lambda m: chr(0xDC00 + ord(m[0]) - _ODD), text)
    return text.encode(errors="surrogateescape")


def _sources(about: dict[str, Any]) -> tuple[str, ...]:
    return () if about["sources"] is None else tuple(_table()["source_sets"][about["sources"]])


def _lfo_place(name: str) -> tuple[int, int]:
    """The scene of an LFO, and its number there."""
    return "ab".index(name[0]), int(name.removeprefix(name[0] + "_lfo"))


def _scene(name: str) -> str | None:
    """The scene a parameter belongs to."""
    return name[0] if name[1:2] == "_" else None


def _rounded(value: Any) -> Any:
    """The same with fewer digits, as Surge XT writes them."""
    if isinstance(value, float):
        return round(value, 5)
    if is_dataclass(value):
        return _rounded(astuple(value))
    return tuple(map(_rounded, value)) if isinstance(value, tuple) else value


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _number(name: str, about: dict[str, Any], value: float | str) -> float:
    choices = about.get("choices", [])
    if isinstance(value, str):
        if value not in choices:
            raise ValueError(f"{name!r} must be one of {choices or 'its numbers'}, not {value!r}")
        return about["min"] + choices.index(value)
    if not _is_number(value) or not about["min"] <= value <= about["max"] or (about["integer"] and value != int(value)):
        kind = "a whole number" if about["integer"] else "a number"
        raise ValueError(f"{name!r} must be {kind} from {about['min']} to {about['max']}, not {value!r}")
    return int(value) if about["integer"] else float(value)


def _text(about: dict[str, Any], value: float) -> str:
    return str(int(value)) if about["integer"] else f"{value:.14f}"


def _check_option(name: str, what: str, possible: bool) -> None:
    if not possible:
        raise ValueError(f"{name!r} cannot be {what}")
