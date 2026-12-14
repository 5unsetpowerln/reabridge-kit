"""The sound of a MODO BASS 2: the instrument, how it is played, and the studio."""

from __future__ import annotations

import math
import os
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from xml.etree.ElementTree import ParseError

from reabridge import EffectState

from .._juce import Node, from_base64, to_base64, unwrap, wrap
from .._settings import Parameter, Value, check_choice, check_number, check_switch, describe


class _Number:
    """A number shown from low to high, kept as what keep makes of it."""

    def __init__(
        self,
        low: float,
        high: float,
        unit: str = "",
        step: float | None = None,
        *,
        show: Callable[[float], float] = float,
        keep: Callable[[float], float] = float,
        least: float = -math.inf,
    ) -> None:
        """least is what low is kept as, where MODO BASS 2 does not take the true one."""
        self.low, self.high, self.unit, self.step = low, high, unit, step
        self._show, self._keep = show, keep
        self._least = least

    def read(self, text: str) -> float:
        if float(text) <= self._least:
            return self.low
        value = self._show(float(text))
        return round(value) if self.step else round(value, 4)

    def write(self, name: str, value: Value) -> str:
        check_number(name, value, self.low, self.high, self.unit, self.step)
        kept = max(self._keep(value), self._least)
        return str(round(kept)) if self.step else repr(float(kept))


class _Fader:
    """Decibels, kept as the place of the fader: the amplitude is its third power."""

    low, high, unit, step = -math.inf, 0, "dB", None
    _SILENT = 1e-3

    def read(self, text: str) -> float:
        place = float(text)
        return round(60 * math.log10(place), 3) if place > 2 * self._SILENT else -math.inf

    def write(self, name: str, value: Value) -> str:
        check_number(name, value, self.low, self.high, self.unit)
        return repr(max(10 ** (value / 60), self._SILENT))


class _Switch:
    def read(self, text: str) -> bool:
        return text == "1"

    def write(self, name: str, value: Value) -> str:
        check_switch(name, value)
        return str(int(value))


class _Choice:
    """One of some texts. The line breaks in them are told as spaces."""

    def __init__(self, *kept: str) -> None:
        self._kept = {text.replace("\n", " "): text for text in kept}
        self.choices = tuple(self._kept)

    def read(self, text: str) -> str:
        return text.replace("\n", " ")

    def write(self, name: str, value: Value) -> str:
        check_choice(name, value, self.choices)
        return self._kept[value]


class _Numbered(_Choice):
    """One of some names, kept as its place among them."""

    def read(self, text: str) -> str:
        return self.choices[int(text)]

    def write(self, name: str, value: Value) -> str:
        check_choice(name, value, self.choices)
        return str(self.choices.index(value))


_Kind = _Number | _Fader | _Switch | _Choice

_TEN = _Number(0, 10)
# When MODO BASS 2 is loaded, it overlooks a 0 of these and plays as at 10. It takes 0.01, which sounds the same.
_PICKUP_TEN = _Number(0, 10, least=0.01)
_PERCENT = _Number(0, 100, "%")
_INCHES = _Number(0.5, 12, "inches from the bridge")
_VELOCITY = _Number(0, 127)
_A4 = _Number(430, 450, "Hz")
_EQ = _Number(-15, 15, "dB")
_AMP_EQ = _Number(-16, 16, "dB")
_FADER = _Fader()
_SWITCH = _Switch()


@dataclass(frozen=True)
class _Model:
    """What MODO BASS 2 puts into an instrument: a pickup is its type, its place and whether it is on."""

    bridge: tuple[str, float, bool]
    neck: tuple[str, float, bool]
    circuit: str = "Passive"
    strings: int = 4
    fingerboard: str = "Fretted"


# The pickups and circuits are those the manual tells, and their places those of the presets it comes with.
_ELECTRIC = {
    "'60s P-Bass": _Model(("'60s P SC", 0.62, False), ("'60s P SC", 5.6, True)),
    "'70s P-Bass": _Model(("'70s P SC", 5.7, False), ("'70s P SC", 5.7, True)),
    "'70s J-Bass": _Model(("'70s J BSC", 2.7, True), ("'70s J NSC", 6.25, True)),
    "Punk Bass": _Model(("Punk SC", 0.62, False), ("Punk SC", 6.29, True)),
    "Fretless Jazz": _Model(("F-Jazz BSC", 2.36, True), ("F-Jazz NSC", 6.25, True), fingerboard="Fretless"),
    "Fretless Bass Man": _Model(
        ("F. Bass Man HB", 3.67, True), ("F. Bass Man HB", 9.3, False), "Active", fingerboard="Fretless"
    ),
    "Fusion J-Bass": _Model(("Fusion J BSC", 2.54, True), ("Fusion J NSC", 6.29, True)),
    "Horn Bass": _Model(("Horn BSC", 1.57, True), ("Horn NSC", 5.35, True)),
    "Aluminum": _Model(("Alm SC", 0.62, False), ("Alm SC", 6.3, True), "Active"),
    "Modern J-Bass": _Model(("Modern J BSC", 2.7, True), ("Modern J NSC", 6.25, True)),
    "Devil Bass": _Model(("Devil SC", 7.76, False), ("Devil SC", 7.76, True)),
    "Bass Man 5": _Model(("Bass Man 5 HB", 3.67, True), ("Bass Man 5 HB", 3.67, False), "Active", 5),
    "Rick n' Bass": _Model(("Rick n' B. BSC", 4.3, True), ("Rick n' B. NSC", 8.68, True)),
    "Studio Bass": _Model(("Studio BSC", 2.76, True), ("Studio NSC", 6.2, True), "Active", 5),
    "Violin Bass": _Model(("Violin BSC", 1.75, True), ("Violin NSC", 7.64, True)),
    "Thunder Bass": _Model(("Thunder BHB", 2.7, True), ("Thunder NHB", 7, True)),
    "Japan Bass": _Model(("Japan BHB", 2.47, True), ("Japan NHB", 5.6, True), "Active"),
    "Flame Bass": _Model(("Flame BSC", 2.29, True), ("Flame NSC", 4.9, True), "Active"),
    "Imperial Bass": _Model(("Imperial BHB", 2.6, True), ("Imperial NHB", 6, True), "Active", 6),
    "Metal Bass": _Model(("Metal BSC", 3.3, True), ("Metal NSC", 4.78, True), "Active", 5),
}
_DOUBLE = {"Studio Upright": "Steel", "Rockabilly": "Nylon"}  # and its strings
_PICKUPS = _Choice(*dict.fromkeys(pickup[0] for m in _ELECTRIC.values() for pickup in (m.bridge, m.neck)))

_Settings = dict[str, tuple[str, _Kind]]  # by name: where it is kept, and how

_FIRST: _Settings = {
    "model": ("BassModel", _Choice(*_ELECTRIC, *_DOUBLE)),
    "volume": ("MasterGain", _FADER),
    "velocity": ("VelocityScaler", _Number(-1, 1)),
}
_HAND: _Settings = {
    "fingering": ("Fingering", _Choice("First\nPosition", "Easy", "Nearest")),
    "open_string": ("OpenString", _SWITCH),
}
_ELECTRIC_SETTINGS: _Settings = {
    "play_style": ("PlayStyle", _Choice("FINGER", "PICK", "SLAP")),
    "muting": ("Muting", _PERCENT),
    "finger_stroke": ("FingerStroke", _Choice("ALT.", "INDEX", "MIDDLE")),
    "finger_touch": ("FingerTouch", _Choice("Soft", "Normal", "Hard")),
    "pick_stroke": ("PickStroke", _Choice("ALT.", "DOWN", "UP")),
    "pick_scratch": ("PickScratch", _Choice("Light", "Normal", "Hard")),
    "slap_stroke": ("SlapStroke", _Choice("AUTO", "SLAP", "PULL")),
    "slap_threshold": ("PullVelocityThreshold", _VELOCITY),
    "pluck_position": ("PluckPosition", _INCHES),
    "slap_position": ("PluckPositionSlap", _Number(4, 9, "inches from the bridge")),
    "let_ring": ("LetRing", _SWITCH),
    **_HAND,
    "detach_noise": ("DetachNoise", _TEN),
    "slide_noise": ("SlideNoise", _TEN),
    "fingerboard": ("Fingerboard", _Choice("Fretted", "Fretless")),
    "strings": ("NumStrings", _Number(4, 6, step=1, show=lambda v: v + 4, keep=lambda v: v - 4)),
    "string_drop": ("StringDrop", _SWITCH),
    "string_action": ("StringAction", _Choice("Low", "Standard", "High")),
    "string_type": ("StringType", _Choice("Round\nWound", "Flat\nWound")),
    "string_gauge": ("StringGauge", _Choice("Light", "Medium", "Heavy")),
    "string_age": ("StringAge", _Choice("New", "Broken\nIn", "Old")),
    "a4_reference": ("StringA4Ref", _A4),
    "bridge_pickup": ("ElecBridgeType", _PICKUPS),
    "bridge_on": ("ElecBridgeIsOn", _SWITCH),
    "bridge_volume": ("ElecBridgeVolume", _PICKUP_TEN),
    "bridge_position": ("ElecBridgePosition", _INCHES),
    "neck_pickup": ("ElecNeckType", _PICKUPS),
    "neck_on": ("ElecNeckIsOn", _SWITCH),
    "neck_volume": ("ElecNeckVolume", _PICKUP_TEN),
    "neck_position": ("ElecNeckPosition", _INCHES),
    "circuit": ("ElecCircuit", _Choice("Passive", "Active")),
    "tone": ("ElecTone", _PICKUP_TEN),
    "bass": ("ElecBass", _TEN),
    "middle": ("ElecMiddle", _TEN),
    "treble": ("ElecTreble", _TEN),
    "piezo_out": ("ElecPiezo", _TEN),
}
_DOUBLE_SETTINGS: _Settings = {
    "play_style": ("DBPlayStyle", _Choice("PIZZICATO", "SLAP")),
    "muting": ("DBMuting", _PERCENT),
    "pizzicato_touch": ("DBPizzicatoTouch", _Choice("Soft", "Normal", "Hard")),
    "slap_stroke": ("DBSlapStroke", _Choice("AUTO", "SLAP", "PULL")),
    "slap_threshold": ("DBSlapVelocityThreshold", _VELOCITY),
    "let_ring": ("DBLetRing", _SWITCH),
    **_HAND,
    "detach_noise": ("DBDetachNoise", _TEN),
    "slide_noise": ("DBSlideNoise", _TEN),
    "string_action": ("DBStringAction", _Choice("Low", "Standard")),
    "string_type": ("DBStringType", _Choice("Steel", "Nylon")),
    "string_gauge": ("DBStringGauge", _Choice("Medium", "Heavy")),
    "string_age": ("DBStringAge", _Choice("Broken\nIn", "Old")),
    "a4_reference": ("DBStringA4Ref", _A4),
    "mic": ("MicType", _Choice("Condenser 87", "Condenser 414", "Ribbon 121")),
    "mic_volume": ("MicVolume", _TEN),
    "mic_x": ("MicX", _TEN),
    "mic_y": ("MicY", _TEN),
    "mic_distance": ("MicZ", _TEN),
    "mic_piezo": ("MicPiezoVolume", _TEN),
    "mic_room": ("MicRoomVolume", _TEN),
    "mic_width": ("MicRoomWidth", _Number(0, 100, "%", show=lambda v: 100 * v, keep=lambda v: v / 100)),
    "mics_out": ("MicsVolume", _TEN),
}
_LAST: _Settings = {"stomp_out": ("DIGain", _TEN), "amp_out": ("AmpGain", _TEN), "amp_on": ("AmpOn", _SWITCH)}


@dataclass(frozen=True)
class _Gear:
    """An amplifier or effect: the type MODO BASS 2 keeps it as, its knobs, and what they begin with."""

    type: str
    knobs: dict[str, tuple[str, _Kind, Value]]


# The keys are the names in the window. MODO BASS 2 takes REAPER down with it when it is given another type.
_AMPS = {
    "Solid State": _Gear(
        "AmpSSState",
        {
            "gain": ("Gain", _TEN, 3.6),
            "bass": ("Bass", _TEN, 6.3),
            "mid": ("Mid", _TEN, 2.8),
            "treble": ("Treble", _TEN, 6.1),
            **{
                f"eq_{hz}": (f"Freq{hz}Hz", _AMP_EQ, value)
                for hz, value in zip(
                    (40, 90, 120, 300, 500, 1000, 2000, 5000, 9000), (0.32, 3.52, -4.48, -1.92, 2.24, 8.32, 5.12, 0, -3.52)
                )
            },
            "limit": ("Limit", _SWITCH, True),
        },
    ),
    "Tube": _Gear(
        "AmpTubeState",
        {
            "gain": ("Gain", _TEN, 4.5),
            "bass": ("Bass", _TEN, 8.6),
            "mid": ("Mid", _TEN, 5.4),
            "mid_freq": ("MidFreq", _Number(0, 4, step=1), 1),
            "treble": ("Treble", _TEN, 6.9),
            "punch": ("Punch", _SWITCH, False),
            "harmonics": ("Harmonic", _SWITCH, False),
        },
    ),
}
_STOMPS = {
    "Octaver": _Gear(
        "OctaverState", {"blend": ("Blend", _TEN, 6), "volume": ("Volume", _TEN, 6.2), "texture": ("Texture", _TEN, 3)}
    ),
    "Distortion": _Gear(
        "DistortionState",
        {
            "drive": ("Drive", _TEN, 0),
            "tone": ("Tone", _TEN, 7),
            "volume": ("Volume", _Number(-40, 20, "dB", show=lambda v: 6 * v - 40, keep=lambda v: (v + 40) / 6), -28),
            "mix": ("Mix", _PERCENT, 100),
        },
    ),
    "Chorus": _Gear("ChorusState", {"rate": ("Rate", _TEN, 3), "depth": ("Depth", _TEN, 4), "volume": ("Volume", _TEN, 10)}),
    "Comp": _Gear("CompState", {"comp": ("Comp", _TEN, 1.8), "volume": ("Volume", _TEN, 8)}),
    "Delay": _Gear(
        "DelayState",
        {
            "feedback": ("Feedback", _TEN, 4),
            "time": ("Delay", _Number(20, 1000, "ms"), 500),
            "dry": ("Dry", _TEN, 10),
            "wet": ("Wet", _TEN, 5),
        },
    ),
    "Env Filter": _Gear(
        "EnvFilterState",
        {
            "freq": (
                "Freq",
                _Number(10, 5000, "Hz", show=lambda v: 10 * 500 ** (v / 10), keep=lambda v: 10 * math.log(v / 10, 500)),
                100,
            ),
            "depth": ("Depth", _TEN, 10),
            "resonance": ("Resonance", _TEN, 5),
            "mode": ("Mode", _Numbered("LP", "BP", "HP"), "LP"),
        },
    ),
    "Graphic EQ": _Gear(
        "GraphicEQState",
        {
            **{f"eq_{hz}": (f"AmpFreq{i}", _EQ, 0) for i, hz in enumerate((50, 120, 400, 500, 800, 1200, 4500, 10000), 1)},
            "gain": ("Gain", _EQ, 0),
        },
    ),
}
# Where each is kept, with the gear it can be.
_SLOTS = {"amp": ("AmpNode", _AMPS), **{f"stomp{i + 1}": (f"Stomp{i}", _STOMPS) for i in range(4)}}

# What can be assigned to MIDI, by what it can be assigned to.
_WHEELS = {"slide": "Slide", "bend": "Bend"}
_AMOUNTS = {
    "vibrato": "Vibrato",
    "pluck_position": "PluckPos",
    "left_hand_position": "LeftHandPos",
    "muting": "Muting",
    "master_volume": "MasterVolume",
}
_STYLES = {"finger": "FingerMode", "pick": "PickMode", "slap": "SlapMode"}
_ARTICULATIONS = {
    "hammer_on_pull_off": "HamOnPullOff",
    "legato_slide": "LegatoSlide",
    "ghost_mode": "GhostMode",
    "harmonics": "Harmonics",
    "let_ring": "LetRing",
    "chord_mode": "ChordMode",
    "down_stroke": "DownStroke",
    "up_stroke": "UpStroke",
    **{f"force_{string}_string": f"Force{string.upper()}String" for string in "cgdaeb"},
}
_DETACH = {"stop_on_detach": "StopOnDetach"}
_DOUBLE_NOISES = {"db_slap_noise": "SlapPullStop1", "db_stop_strings": "SlapPullStop2"}
_CONTROLS = {
    name: (kept, types, latches)
    for names, types, latches in (
        (_STYLES, ("Off", "CC", "KS"), False),
        (_WHEELS, ("Off", "CC", "AT", "PW"), False),
        (_AMOUNTS, ("Off", "CC", "AT"), False),
        (_ARTICULATIONS, ("Off", "CC", "KS"), True),
        (_DETACH, ("Off", "KS"), True),
        (_DOUBLE_NOISES, ("Off", "KS"), False),
    )
    for name, kept in names.items()
}
_CONTROL_SETTINGS: _Settings = {
    "slide_range": ("SlideRange", _Number(1, 24, "semitones", step=1)),
    "vibrato_rate": ("VibratoRate", _Number(2, 5, "Hz", show=lambda v: v / 60, keep=lambda v: v * 60)),
}


@dataclass(frozen=True)
class Control:
    """What plays an articulation: a key (KS), a controller (CC), the aftertouch (AT), the pitch wheel (PW) or nothing (Off).

    number is the MIDI note of the key or the number of the controller. With latch it stays until played again.
    """

    type: str
    number: int | None = None
    latch: bool = False


@dataclass(frozen=True)
class _Knob:
    kind: _Kind
    key: str
    within: str | None = None  # what of the state holds it as a tree of its own

    def text(self, root: Node) -> str:
        return (_tree(root, self.within) if self.within else root)[self.key]

    def set_text(self, root: Node, text: str) -> None:
        if not self.within:
            root[self.key] = text
            return
        tree = _tree(root, self.within)
        tree[self.key] = text
        _put_tree(root, self.within, tree)


class Bass:
    """The whole sound of a MODO BASS 2. Its settings are read and changed by name:

        bass["model"] = "Metal Bass"
        bass["play_style"] = "PICK"

    bass.parameters() tells the settings. They depend on the model, which is an electric or a double bass.
    """

    def __init__(self, root: Node) -> None:
        self._root = root

    @classmethod
    def open(cls, path: str | os.PathLike[str]) -> Bass:
        """The bass of a .mb2 file, such as those MODO BASS 2 comes with and those saved in it.

        They are in Documents/IK Multimedia/MODO BASS 2/Presets. The path is one of the machine
        this program runs on. ValueError is raised if a setting is missing or is none of MODO BASS 2.
        """
        try:
            root = Node.from_xml(Path(path).read_bytes())
        except ParseError as e:
            raise ValueError(f"{os.fspath(path)} is not a preset of MODO BASS 2: {e}") from None
        bass = cls(root)
        bass._check(os.fspath(path))
        return bass

    def _check(self, path: str) -> None:
        if self._root.type != "AppState":
            raise ValueError(f"{path} is not a preset of MODO BASS 2")
        try:
            for slot in _SLOTS:
                self._complete_gear(slot)
            for table in (_FIRST, _ELECTRIC_SETTINGS, _DOUBLE_SETTINGS, _LAST):
                for name, (key, kind) in table.items():
                    if key != "VelocityScaler":
                        _check_kept(name, kind, self._root[key])
            for name, knob in self._knobs().items():
                _check_kept(name, knob.kind, knob.text(self._root))
        except (KeyError, ValueError, IndexError, TypeError) as e:
            raise ValueError(f"{path} is not a whole preset of MODO BASS 2: {e}") from None

    def load(self, path: str | os.PathLike[str]) -> None:
        """Takes over the bass of a .mb2 file. What is assigned to MIDI, and the velocity, stay."""
        for key, (type_, data) in Bass.open(path)._root.values.items():
            if key in self._root and not key.startswith(("_", "Pattern", "Lock")):
                self._root.values[key] = (type_, data)
        for name, (_, kind) in _ELECTRIC_SETTINGS.items():
            if kind is _PICKUP_TEN and not self.is_double:
                self[name] = self[name]

    @property
    def is_double(self) -> bool:
        """Whether it is a double bass, which has other settings than an electric one."""
        return self._root["BassModel"] in _DOUBLE

    def __getitem__(self, name: str) -> Value:
        if name in _SLOTS:
            return self._gear(name)[0]
        knob = self._knob(name)
        return knob.kind.read(knob.text(self._root))

    def __setitem__(self, name: str, value: Value) -> None:
        if name in _SLOTS:
            self._set_gear(name, value)
            return
        knob = self._knob(name)
        if knob.key == "BassModel":
            self._set_model(name, value)
        else:
            knob.set_text(self._root, knob.kind.write(name, value))

    def __iter__(self) -> Iterator[str]:
        return (parameter.name for parameter in self.parameters())

    def __contains__(self, name: object) -> bool:
        return name in _SLOTS or name in self._knobs()

    def parameters(self, start: str = "") -> list[Parameter]:
        """The settings whose names begin with start, such as "string", "neck" or "stomp1"."""
        found = []
        for name, knob in self._knobs().items():
            found.append(describe(name, knob.kind.read(knob.text(self._root)), knob.kind))
        found += [Parameter(slot, self._gear(slot)[0], choices=tuple(gears)) for slot, (_, gears) in _SLOTS.items()]
        return [parameter for parameter in found if parameter.name.startswith(start)]

    @property
    def controls(self) -> dict[str, Control]:
        """What is assigned to MIDI. Pressing the key of "harmonics" while a note begins plays it as a harmonic."""
        settings = _tree(self._root, "ControlsSettings")
        result = {}
        for name, (kept, _, latches) in _CONTROLS.items():
            tree = _tree(settings, kept)
            number = {"CC": "ValueCC", "KS": "ValueKS"}.get(tree["Type"])
            result[name] = Control(tree["Type"], int(tree[number]) if number else None, latches and tree["Latch"] == "1")
        return result

    def assign(self, name: str, control: Control) -> None:
        """Assigns an articulation to MIDI: bass.assign("harmonics", Control("KS", 29))."""
        if name not in _CONTROLS:
            raise KeyError(f"MODO BASS 2 has no control {name!r}; it has {', '.join(_CONTROLS)}")
        kept, types, latches = _CONTROLS[name]
        check_choice(f"the type of {name}", control.type, types)
        if control.type in ("CC", "KS"):
            check_number(f"the number of {name}", control.number, 0, 119 if control.type == "CC" else 112, step=1)
        elif control.number is not None:
            raise ValueError(f"{name} has no number when it is assigned to {control.type}")
        if control.latch and not latches:
            raise ValueError(f"{name} cannot latch")
        settings = _tree(self._root, "ControlsSettings")
        tree = _tree(settings, kept)
        tree["Type"] = control.type
        if control.number is not None:
            tree["ValueCC" if control.type == "CC" else "ValueKS"] = str(control.number)
        if latches:
            tree["Latch"] = str(int(control.latch))
        _put_tree(settings, kept, tree)
        _put_tree(self._root, "ControlsSettings", settings)

    def __repr__(self) -> str:
        return f"<Bass {self['model']!r}, {self['play_style']}>"

    # Where each setting is kept

    def _knob(self, name: str) -> _Knob:
        try:
            return self._knobs()[name]
        except KeyError:
            kind = "a double bass" if self.is_double else "an electric bass"
            raise KeyError(f"MODO BASS 2 has no {name!r} now, with {kind}; see parameters()") from None

    def _knobs(self) -> dict[str, _Knob]:
        settings = {**_FIRST, **(_DOUBLE_SETTINGS if self.is_double else _ELECTRIC_SETTINGS), **_LAST}
        knobs = {name: _Knob(kind, key) for name, (key, kind) in settings.items()}
        if "ControlsSettings" in self._root:
            knobs |= {name: _Knob(kind, key, "ControlsSettings") for name, (key, kind) in _CONTROL_SETTINGS.items()}
        else:  # a preset
            del knobs["velocity"]
        for slot, (kept, _) in _SLOTS.items():
            if slot != "amp":
                knobs[f"{slot}_on"] = _Knob(_SWITCH, f"{kept}IsOn")
            for name, (key, kind, _) in self._gear(slot)[1].knobs.items():
                knobs[f"{slot}_{name}"] = _Knob(kind, key, kept)
        return knobs

    def _gear(self, slot: str) -> tuple[str, _Gear]:
        kept, gears = _SLOTS[slot]
        type_ = _tree(self._root, kept).type
        for name, gear in gears.items():
            if gear.type == type_:
                return name, gear
        raise ValueError(f"MODO BASS 2 has {type_!r} as its {slot}, which is unknown here; its version may be too new")

    def _set_gear(self, slot: str, value: Value) -> None:
        kept, gears = _SLOTS[slot]
        check_choice(slot, value, gears)
        if value == self._gear(slot)[0]:
            return
        _put_tree(self._root, kept, Node(gears[value].type, {}))
        self._complete_gear(slot)

    def _complete_gear(self, slot: str) -> None:
        """Puts in the knobs that are missing, such as the mix of a distortion in presets, as MODO BASS 2 does."""
        tree = _tree(self._root, _SLOTS[slot][0])
        for name, (key, kind, first) in self._gear(slot)[1].knobs.items():
            if key not in tree:
                tree[key] = kind.write(name, first)
        _put_tree(self._root, _SLOTS[slot][0], tree)

    def _set_model(self, name: str, value: Value) -> None:
        self._root["BassModel"] = _FIRST["model"][1].write(name, value)
        if value in _DOUBLE:
            self["string_type"] = _DOUBLE[value]
            # As in all presets with a double bass, which has no such settings of its own.
            self._root["Fingerboard"], self._root["NumStrings"] = "Fretless", "1"
            return
        model = _ELECTRIC[value]
        for part, (pickup, position, on) in (("bridge", model.bridge), ("neck", model.neck)):
            self[f"{part}_pickup"], self[f"{part}_position"], self[f"{part}_on"] = pickup, position, on
        self["circuit"], self["strings"], self["fingerboard"] = model.circuit, model.strings, model.fingerboard


def _check_kept(name: str, kind: _Kind, text: str) -> None:
    """Raises an error if text is not what MODO BASS 2 keeps."""
    kind.write(name, kind.read(text))


def _tree(node: Node, name: str) -> Node:
    return Node.from_bytes(from_base64(node[name]))[0]


def _put_tree(node: Node, name: str, tree: Node) -> None:
    node[name] = to_base64(tree.to_bytes())


def bass_of(state: EffectState) -> Bass:
    """The bass in the state of a MODO BASS 2. ValueError is raised if it is not of one."""
    bass = Bass(_unwrap(state)[1])
    bass._gear("amp")
    return bass


def state_with(state: EffectState, bass: Bass) -> EffectState:
    """The state of a MODO BASS 2 with another bass."""
    before, _, after = _unwrap(state)
    if "ControlsSettings" not in bass._root:
        raise ValueError("the bass of a file is taken over with load()")
    return EffectState(state.effect, wrap(before, bass._root, after, state.data))


def meaning(state: EffectState) -> EffectState:
    """The state without what differs each time MODO BASS 2 writes it."""
    return state_with(state, bass_of(state))


def _unwrap(state: EffectState) -> tuple[bytes, Node, bytes]:
    if not re.search(r": MODO BASS 2 \(", state.effect):
        raise ValueError(f"{state.effect!r} is not MODO BASS 2")
    try:
        before, root, after = unwrap(state)
        if root.type != "AppState" or not all(key in root for key in ("BassModel", "AmpNode", "ControlsSettings")):
            raise ValueError
    except ValueError:
        raise ValueError("the state of MODO BASS 2 is not as expected; its version may be too new") from None
    _clean(root)
    return before, root, after


def _clean(node: Node) -> None:
    """Drops what MODO BASS 2 leaves behind the trees within a tree: pieces of its memory, different at each time."""
    for name, (type_, _) in node.values.items():
        if type_ == 5 and re.match(r"\d+\.[A-Za-z]", node[name]):
            tree = _tree(node, name)
            _clean(tree)
            _put_tree(node, name, tree)
