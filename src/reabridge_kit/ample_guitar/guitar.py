"""The sound of an Ample Guitar SC: the guitar, how it is played, its amplifier and its effects."""

from __future__ import annotations

import os
import re
import struct
import xml.etree.ElementTree as ElementTree
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from reabridge import EffectState

from .._settings import Number, Parameter, Value, check_choice, check_number, check_switch, describe


class _Switch:
    """Ample Guitar SC keeps some switches as 1 and 0, and others as 1 and -1."""

    def __init__(self, off: str) -> None:
        self._off = off

    def read(self, text: str) -> bool:
        return float(text) > 0

    def write(self, name: str, value: Value) -> str:
        check_switch(name, value)
        return "1" if value else self._off


class _Named:
    """One of some names, each kept as another text."""

    def __init__(self, names: dict[str, str]) -> None:
        self._kept = names
        self._names = {kept: name for name, kept in names.items()}
        self.choices = tuple(names)

    def read(self, text: str) -> str:
        if text not in self._names:
            raise ValueError(f"{text!r} is none of {', '.join(map(repr, self._names))}")
        return self._names[text]

    def write(self, name: str, value: Value) -> str:
        check_choice(name, value, self.choices)
        return self._kept[value]


class _Numbered(_Named):
    """One of some names, kept as its place among them. Ample Guitar SC can end REAPER when it is given another place."""

    def __init__(self, *names: str, first: int = 0) -> None:
        super().__init__({name: str(i) for i, name in enumerate(names, first)})

    def read(self, text: str) -> str:
        return super().read(f"{float(text):g}")  # 2.0000 in files


_Kind = Number | _Switch | _Named
_Settings = dict[str, tuple[str, _Kind]]  # by name: the Parameter it is kept as, and how

_ZERO, _MINUS = _Switch("0"), _Switch("-1")
_GAIN = Number(0, 2)
_TEN = Number(0, 10)
_FROM_ONE = Number(1, 10)
_TWELVE = Number(1, 12)
_PAN = Number(-100, 100)
_EQ = Number(-18, 18, "dB")
_SEND = Number(-60, 6, "dB")
_HERTZ = Number(20, 20000, "Hz")

_GUITAR: _Settings = {
    # Kept as the name of the samples, and not as a Parameter.
    "pickups": (
        "DBName",
        _Named({"Neck": "AGSCNk", "Neck+Middle": "AGSCBt", "Middle+Bridge": "AGSCMB", "Bridge": "AGSCBg"}),
    ),
    "volume": ("M-Master Vol", _GAIN),
    "pan": ("M-Pan", _PAN),
    "di_volume": ("M-Mic 1 Vol", _GAIN),
    "stereo_di_volume": ("M-Mic 2 Vol", _GAIN),
    "sound_mode": ("Sound Mode", _Named({"Stereo": "Stereo", "DI": "DI"})),
    "doubling": ("M-Doubling Tog", _ZERO),
    "doubling_width": ("M-Doubling Wid", Number(10, 50)),
    "release_volume": ("M-Rel Gain", _GAIN),
    "fx_volume": ("M-Fx Gain", _GAIN),
    "finger_noise": ("M-Fret Sound", _ZERO),
    "finger_noise_volume": ("M-FR Gain", _GAIN),
    "stroke_noise": ("Strok Noise Tog", _ZERO),
    "pick_attack": ("M-Pick A Ratio", Number(1, 3)),
    "pick_attack_random": ("M-Pick A Hum", _GAIN),
    "accent": ("M-Acc Mode", _Numbered("Pop", "Pinch Harmonic")),
    "play_mode": ("Play Mode", _Numbered("Instrument", "Keyboard", "Solo", "Fifth", "Octave")),
    "auto_legato": ("Auto Legato", _Numbered("Off", "Hammer-On & Pull-Off", "Slide")),
    "open_string_first": ("Open Str First", _ZERO),
    "capo": ("M-Capo", Number(0, 11, "frets", step=1)),
    "position_mode": ("M-Capo Logic Switch", _Numbered("Melody", "Chord")),
    "master_tune": ("Master Tune", Number(430, 450, "Hz")),
    **{f"string{n}_tune": (f"Str {n} Tuner", Number(-2, 0, "semitones", step=1)) for n in range(1, 7)},
    "bend_range": ("Bend Range", Number(1, 12, "semitones", step=1)),
    "poly_bend": ("Poly Bender Tog", _ZERO),
    "vibrato": ("M-Vibrato", Number(0, 1)),
    "vibrato_auto": ("S-Auto Mod Toggle", _ZERO),
    "vibrato_pitch": ("S-Mod Pitch Range", Number(0, 300, "cents")),
    "vibrato_volume": ("S-Mod Volume Range", Number(0, 9, "dB")),
    "vibrato_time": ("S-Mod Time", Number(150, 500, "ms")),
    "vibrato_start": ("S-Mod Start Time", Number(0, 1000, "ms")),
    "vibrato_attack": ("S-Mod Attack Time", Number(10, 1000, "ms")),
    "vibrato_hold": ("S-Mod Hold Time", Number(10, 1000, "ms")),
    "vibrato_decay": ("S-Mod Decay Time", Number(10, 5000, "ms")),
    "vibrato_sustain": ("S-Mod Sustain", Number(0, 100, "%")),
    "velocity_sensitivity": ("Vel Sensitivity", Number(25, 100, "%")),
    "auto_off_velocity": ("Auto Off Velocity", _ZERO),
    "sample_cycle": ("Cycle Mode Switch", _Numbered("Separate", "Round Robin", "Random")),
    "sample_cycle_x3": ("Cycle Plus Tog", _ZERO),
    "voices": ("Max Voices", Number(32, 256, step=1)),
    "sample_start": ("M-Start Time", Number(0, 50, "ms")),
    "attack": ("M-Attack Time", Number(1, 9000, "ms")),
    "decay": ("M-Decay Time", Number(1, 9000, "ms")),
    "sustain": ("M-Sustain DB", Number(-99, 0, "dB")),
    "release": ("M-Release Time", Number(1, 9000, "ms")),
    "strum": ("S-Strum Toggle", _ZERO),
    "strum_chord_mode": ("S-Chord Mode", _Numbered("Select", "Detect")),
    "strum_time": ("S-Strum Time", Number(1, 1000, "ms")),
    "strum_time_mode": ("S-Strum T Mode", _Numbered("All", "Each")),
    "strum_ring": ("S-ADSR Switch", _Numbered("Body Resonance", "Mute Depth")),
    "strum_release": ("S-Body Response", Number(0.1, 16, "s")),
    "strum_mute_depth": ("S-Mute Depth", Number(60, 1000)),
    "strum_noise_volume": ("S-Stroke Vol", _GAIN),
    "strum_time_random": ("S-Hum ST All", Number(0, 100, "ms")),
    "strum_separation": ("S-Hum ST Each", Number(0, 100, "%")),
    "strum_velocity_random": ("S-Hum Strum Vel", Number(0, 50)),
}


@dataclass(frozen=True)
class _Amp:
    kept: str
    cabinet: str  # that the window puts under it
    settings: _Settings


def _channels(amp: str) -> _Settings:
    settings: _Settings = {"amp_channel": (f"AMP-{amp}-ChannelIndex", _Numbered("1", "2", "3"))}
    for n, modes in ((1, ("Clean", "Pushed")), (2, ("Raw", "Vintage", "Modern")), (3, ("Raw", "Vintage", "Modern"))):
        settings[f"amp_ch{n}_mode"] = (f"AMP-{amp}-Ch{n}-Mode", _Numbered(*modes))
        for knob in ("Gain", "Master", "Bass", "Mid", "Treble", "Presence"):
            settings[f"amp_ch{n}_{knob.lower()}"] = (f"AMP-{amp}-Ch{n}-{knob}", _TEN)
    settings["amp_predrive"] = (f"AMP-{amp}-PreODEnabled", _MINUS)
    return settings


_AMPS = {  # by the names in the window
    "57 Delight": _Amp(
        "57 Tweed",
        "1x12-57D",
        {
            "amp_tone": ("AMP-57D-Tone", _TWELVE),
            "amp_volume": ("AMP-57D-Gain", _TWELVE),
            "amp_master": ("AMP-57D-Master", _TWELVE),
            "amp_predrive": ("AMP-57D-PreODEnabled", _ZERO),
        },
    ),
    "65 Twang": _Amp(
        "65 Twang",
        "2x12-65T",
        {
            "amp_bright": ("AMP-65T-Bright", _MINUS),
            "amp_volume": ("AMP-65T-Volume", _FROM_ONE),
            "amp_treble": ("AMP-65T-Treble", _FROM_ONE),
            "amp_mid": ("AMP-65T-Mid", _FROM_ONE),
            "amp_bass": ("AMP-65T-Bass", _FROM_ONE),
            "amp_predrive": ("AMP-65T-PreODEnabled", _MINUS),
            "amp_predrive_drive": ("AMP-65T-PreOD-Drive", _FROM_ONE),
            "amp_predrive_level": ("AMP-65T-PreOD-Level", _FROM_ONE),
            "amp_master": ("AMP-65T-Master", _FROM_ONE),
        },
    ),
    "65 Delight": _Amp(
        "65 Delight",
        "1x12-65D",
        {
            "amp_bright": ("AMP-65Delux-Bright-Toggle", _MINUS),
            "amp_volume": ("AMP-65Delux-Volume", _FROM_ONE),
            "amp_treble": ("AMP-65Delux-Treble", _FROM_ONE),
            "amp_mid": ("AMP-65Delux-Mid", _FROM_ONE),
            "amp_bass": ("AMP-65Delux_Bass", _FROM_ONE),
            "amp_predrive": ("AMP-65Delux-PreODEnabled", _MINUS),
            # These three are called otherwise in the state, after knobs of the real amplifier.
            "amp_predrive_drive": ("AMP-65Delux-Reverb", _FROM_ONE),
            "amp_predrive_level": ("AMP-65Delux-Speed", _FROM_ONE),
            "amp_master": ("AMP-65Delux-Intensity", _FROM_ONE),
        },
    ),
    "Jazz 120": _Amp(
        "Jazz 120",
        "2x12-120",
        {
            "amp_bright": ("AMP-JC120-Bright", _MINUS),
            "amp_volume": ("AMP-JC120-Volume", _TEN),
            "amp_treble": ("AMP-JC120-Treble", _TEN),
            "amp_mid": ("AMP-JC120-Mid", _TEN),
            "amp_bass": ("AMP-JC120-Bass", _TEN),
            "amp_master": ("AMP-JC120-Master", _TEN),
            "amp_distortion": ("AMP-JC120-Distortion", _TEN),
            "amp_chorus": ("AMP-JC120-Chorus", _ZERO),
            "amp_chorus_speed": ("AMP-JC120-Speed", _TEN),
            "amp_chorus_depth": ("AMP-JC120-Depth", _TEN),
        },
    ),
    "Lead 800": _Amp(
        "Lead 800",
        "4x12-60A",
        {
            "amp_preamp": ("AMP-Rock800-Preamp", _TEN),
            "amp_master": ("AMP-Rock800-Master", _TEN),
            "amp_treble": ("AMP-Rock800-Treble", _TEN),
            "amp_mid": ("AMP-Rock800-Mid", _TEN),
            "amp_bass": ("AMP-Rock800-Bass", _TEN),
            "amp_presence": ("AMP-Rock800-Presence", _TEN),
            "amp_predrive": ("AMP-Rock800-PreODEnabled", _MINUS),
        },
    ),
    "Metal Treble": _Amp(
        "Metal Treble",
        "4x12-Ro",
        {
            **_channels("Triple"),
            "amp_predrive_type": (
                "AMP-Triple-PreODType",
                _Named({"Deluxe": "delux", "Champ": "champ", "TS808": "ts808", "HM-2": "bossHm2"}),
            ),
        },
    ),
    "Metal Double": _Amp(
        "Mesa Double",
        "4x12-Ri",
        # Nothing tells the names of these four.
        {**_channels("Double"), "amp_predrive_type": ("AMP-Double-PreODType", _Numbered("0", "1", "2", "3"))},
    ),
}
_AMP: _Settings = {
    "amp": ("AMP-Type-Index", _Named({name: amp.kept for name, amp in _AMPS.items()})),
    "amp_on": ("AMP-Enabled", _MINUS),
}
_CABINETS = ("1x12-57D", "1x12-65D", "2x12-65T", "2x12-120", "4x12-60A", "4x12-60B", "4x12-Ro", "4x12-Ri")
_MICS = ("Dyn57", "Dyn421", "Dyn609", "Con87", "Con414", "Con414s", "Rib121", "Rib160")


def _same(names: Sequence[str]) -> _Named:
    return _Named({name: name for name in names})


_CABINET: _Settings = {
    "cabinet": ("AMP-Cabinet Type Index", _same(_CABINETS)),
    "cabinet_volume": ("AMP-Cabinet Master", _GAIN),
    "cabinet_pan": ("AMP-Cabinet Pan", _PAN),
}
for _name, _kept in (("mic1", "Mic1"), ("mic2", "Mic2"), ("room", "Room"), ("di", "DI")):
    if _name in ("mic1", "mic2"):
        _CABINET[f"cabinet_{_name}"] = (f"AMP-Cabinet {_kept} Index", _same(_MICS))
    _CABINET[f"cabinet_{_name}_volume"] = (f"AMP-Cabinet {_kept} Gain", _GAIN)
    if _name == "di":
        _CABINET["cabinet_di_delay"] = ("AMP-Cabinet DI Delay", Number(0, 5, "ms"))
    else:
        _CABINET[f"cabinet_{_name}_pan"] = (f"AMP-Cabinet {_kept} Pan", _PAN)
    _CABINET[f"cabinet_{_name}_mute"] = (f"AMP-Cabinet {_kept} Mute", _MINUS)
    _CABINET[f"cabinet_{_name}_invert"] = (f"AMP-Cabinet {_kept} Inverted", _MINUS)

_NOTES = ("1/1", "1/2", "1/4", "1/8", "1/16", "1/32")

_EFFECTS: _Settings = {
    "effects_on": ("FX-Bypassed", _MINUS),  # 1 is on, whatever its name
    "compressor_on": ("FX-Comp-Toggle", _MINUS),
    "compressor_threshold": ("FX-Comp-Thres", Number(-59.9, 0, "dB")),
    "compressor_ratio": ("FX-Comp-Ratio", Number(1, 8)),
    "compressor_attack": ("FX-Comp-AttackTime", Number(0.1, 100, "ms")),
    "compressor_release": ("FX-Comp-ReleaseTime", Number(10, 1000, "ms")),
    "compressor_auto_release": ("FX-Comp-AutoRelease", _ZERO),
    "compressor_soft_knee": ("FX-Comp-SoftKnee", _ZERO),
    "compressor_rms": ("FX-Comp-RMSDetection", _ZERO),
    "compressor_gain": ("FX-Comp-MakeupGain", Number(0, 24, "dB")),
    "compressor_auto_gain": ("FX-Comp-AutoGain", _ZERO),
    "eq_on": ("FX-EQ-Toggle", _MINUS),
    "eq_gain": ("FX-EQ-MakeupGain", _EQ),
}
_FILTERS = ("Low Cut", "Low Shelf", "Peak", "High Shelf", "High Cut", "Band Pass")
for _n in range(1, 9):
    _EFFECTS |= {
        f"eq{_n}_on": (f"FX-EQ-Enabled{_n}", _MINUS),
        f"eq{_n}_type": (f"FX-EQ-FilterType{_n}", _Numbered(*_FILTERS)),
        f"eq{_n}_frequency": (f"FX-EQ-Freq{_n}", _HERTZ),
        f"eq{_n}_gain": (f"FX-EQ-Gain{_n}", _EQ),
        f"eq{_n}_q": (f"FX-EQ-Q{_n}", Number(0.1, 40)),
        f"eq{_n}_slope": (
            f"FX-EQ-Order{_n}",
            Number(6, 36, "dB/octave", step=6, show=lambda order: 6 * order, keep=lambda slope: slope / 6),
        ),
        f"eq{_n}_high_frequency": (f"FX-EQ-Freq-Ex{_n}", _HERTZ),
    }
_EFFECTS |= {
    "delay_on": ("FX-Delay-Toggle", _MINUS),
    "delay_send": ("FX-Delay-Send", _SEND),
    "delay_reverb_send": ("FX-Delay-Send-Reverb", _SEND),
    "delay_sync": ("FX-Delay-BPMSync", _MINUS),
    "delay_bpm": ("FX-Delay-BPM", Number(1, 300)),
    "delay_grid": ("FX-Delay-Grid", _Numbered(*(note + suffix for suffix in ("", "T", "D") for note in _NOTES))),
}
for _n in range(1, 7):
    _dash = "-" if _n < 3 else ""  # the first two taps are kept under other names than the rest
    _EFFECTS |= {
        f"delay{_n}_on": (f"FX-Delay-Enabled{_n}", _MINUS),
        f"delay{_n}_time": (f"FX-Delay-Time{_n}", Number(1, 8, "times delay_grid", step=1)),
        f"delay{_n}_volume": (f"FX-Delay-VolumeGain{_n}", _SEND),
        f"delay{_n}_pan": (f"FX-Delay-Pan{_n}", _PAN),
        f"delay{_n}_feedback": (f"FX-Delay-Feedback{_n}", Number(0, 95, "%")),
        f"delay{_n}_low_cut_on": (f"FX-Delay-Lowcut{_dash}Enabled{_n}", _MINUS),
        f"delay{_n}_low_cut": (f"FX-Delay-Lowcut{_dash}Freq{_n}", Number(20, 800, "Hz")),
        f"delay{_n}_high_cut_on": (f"FX-Delay-Highcut{_dash}Enabled{_n}", _MINUS),
        f"delay{_n}_high_cut": (f"FX-Delay-Highcut{_dash}Freq{_n}", Number(1200, 20000, "Hz")),
    }
_EFFECTS |= {
    "reverb_on": ("FX-Reverb-Toggle", _MINUS),
    "reverb_type": ("FX-Reverb-IRType", _Numbered("Room", "Small Hall", "Hall", "Large Hall")),
    "reverb_send": ("FX-Reverb-Send", _SEND),
    "reverb_volume": ("FX-Reverb-VolumeGain", Number(-60, 20, "dB")),
    "reverb_size": ("FX-Reverb-Size", Number(1, 150)),
    "reverb_pre_delay": ("FX-Reverb-PreDelay", Number(0, 500, "ms")),
    "reverb_bass_on": ("FX-Reverb-BassGainEnabled", _MINUS),
    "reverb_bass": ("FX-Reverb-BassGain", _EQ),
    "reverb_treble_on": ("FX-Reverb-TrebleGainEnabled", _MINUS),
    "reverb_treble": ("FX-Reverb-TrebleGain", _EQ),
}
# Bands and taps that are not in the window are not Activated, and are not heard even while they are Enabled.
_ACTIVATED = {f"eq{n}_on": f"FX-EQ-Activated{n}" for n in range(1, 9)} | {
    f"delay{n}_on": f"FX-Delay-Activated{n}" for n in range(1, 7)
}

_TABLES = (_GUITAR, _AMP, _CABINET, _EFFECTS, *(amp.settings for amp in _AMPS.values()))

_ROOTS = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_CHORD_TYPES = (
    "Maj", "min", "7", "M7", "m7", "sus2", "sus4", "6", "5", "oct", "aug", "dim", "madd11", "sus2add11", "add9",
    "add9add11", "madd9add11", "6add11", "madd9", "m9", "add11", "m7add11", "M9", "M7b5", "M7add#11", "M7add13", "7#9",
    "7b5", "7b9", "7sus2", "7sus4", "9", "m11", "7add13", "dim7", "m6", "m7b5", "mM7", "aug7", "7add11", "6/9", "User",
)  # fmt: skip
_AS_MAJOR = ("m7add11", "7add13")  # as rendered
_FRETS = 22

# What the files hold, by their extension: the root, and how the names of the Parameters begin.
_FILES = {
    ".agscstate": ("AEG_STATE", ""),
    ".gamp": ("amp", "AMP-"),
    ".fxcompstate": ("Compressor", "FX-Comp-"),
    ".fxeqstate": ("EQ", "FX-EQ-"),
    ".fxechostate": ("Delay", "FX-Delay-"),
    ".fxreverbstate": ("Reverb", "FX-Reverb-"),
    ".chords": ("Chords", ""),
}


@dataclass(frozen=True)
class Chord:
    """One of the 24 chords that the strummer plays.

    frets are those of the 6th string to the 1st, where None is a string that is not played. Only the type "User" has
    them: Ample Guitar SC chooses those of the others.
    """

    root: str
    type: str
    frets: tuple[int | None, ...] | None = None


class Guitar:
    """The whole sound of an Ample Guitar SC. Its settings are read and changed by name:

        guitar["pickups"] = "Bridge"
        guitar["amp"] = "Lead 800"
        guitar["amp_preamp"] = 6

    guitar.parameters() tells the settings. Those that begin with "amp_" depend on the amplifier.
    """

    def __init__(self, root: ElementTree.Element) -> None:
        self._root = root
        self._parameters = {element.get("Name"): element for element in root.iter("Parameter")}

    def __getitem__(self, name: str) -> Value:
        key, kind = self._setting(name)
        value = kind.read(self._text(key))
        if name in _ACTIVATED:
            return value and _MINUS.read(self._text(_ACTIVATED[name]))
        return value

    def __setitem__(self, name: str, value: Value) -> None:
        key, kind = self._setting(name)
        text = kind.write(name, value)
        if name == "amp" and text != self._text(key):
            self["cabinet"] = _AMPS[value].cabinet  # as the window does
        self._set_text(key, text)
        if name in _ACTIVATED and value:
            self._set_text(_ACTIVATED[name], "1")

    def __iter__(self) -> Iterator[str]:
        return iter(self._settings())

    def __contains__(self, name: object) -> bool:
        return name in self._settings()

    def parameters(self, start: str = "") -> list[Parameter]:
        """The settings whose names begin with start, such as "vibrato", "amp" or "eq1"."""
        return [
            describe(name, self[name], kind) for name, (_, kind) in self._settings().items() if name.startswith(start)
        ]

    @property
    def chords(self) -> dict[int, Chord]:
        """The chords of the strummer, by their numbers from 1 to 24."""
        result = {}
        for element in self._child("Chords").findall("Chord"):
            type_ = element.get("Type")
            frets = None
            if type_ == "User":
                kept = {string.get("ID"): int(string.get("Fret")) for string in element.findall("String")}
                frets = tuple(fret if (fret := kept[str(n)]) >= 0 else None for n in range(6, 0, -1))
            result[int(element.get("ID"))] = Chord(element.get("Root"), type_, frets)
        return result

    def set_chord(
        self, number: int, root: str, type: str | None = None, *, frets: Sequence[int | None] | None = None
    ) -> None:
        """Changes a chord of the strummer, which has the numbers 1 to 24.

            guitar.set_chord(1, "A", "min")
            guitar.set_chord(2, "D", frets=(None, None, 0, 2, 3, 0))  # of the 6th string to the 1st
        """
        check_number("the number of a chord", number, 1, 24, step=1)
        check_choice("the root of a chord", root, _ROOTS)
        if (type is None) == (frets is None):
            raise ValueError("a chord has either a type or frets")
        if type is None:
            type = "User"
        elif type in _AS_MAJOR:
            raise ValueError(f"Ample Guitar SC plays {type} as a major chord: give its frets")
        else:
            check_choice("the type of a chord", type, [t for t in _CHORD_TYPES[:-1] if t not in _AS_MAJOR])
        if frets is not None:
            if len(frets) != 6:
                raise ValueError(f"a chord has 6 frets, not {len(frets)}")
            for fret in frets:
                if fret is not None:
                    check_number("a fret", fret, 0, _FRETS, step=1)
        element = self._child("Chords").find(f"Chord[@ID='{number}']")
        element.set("Root", root)
        element.set("Type", type)
        if frets is not None:
            for string, fret in zip(range(6, 0, -1), frets):
                element.find(f"String[@ID='{string}']").set("Fret", str(-1 if fret is None else int(fret)))
        self._show_chords()

    def load(self, path: str | os.PathLike[str]) -> None:
        """Takes over a file of Ample Guitar SC, which keeps them in Documents/Ample Sound.

        An .agscstate is the whole sound. A .gamp is an amplifier, an .fxcompstate, .fxeqstate, .fxechostate or
        .fxreverbstate one of the effects, and .chords the 24 chords. The path is one of the machine this program
        runs on. ValueError is raised, and nothing is changed, if it is not such a file.
        """
        path = Path(path)
        try:
            tag, start = _FILES[path.suffix.lower()]
        except KeyError:
            raise ValueError(f"{path} is none of {', '.join(_FILES)}") from None
        try:
            file = ElementTree.fromstring(path.read_bytes())
        except ElementTree.ParseError as e:
            raise ValueError(f"{path} is not a file of Ample Guitar SC: {e}") from None
        if file.tag != tag:
            raise ValueError(f"{path} is not what its extension says: it holds {file.tag!r}, not {tag!r}")
        new = Guitar(ElementTree.fromstring(ElementTree.tostring(self._root)))
        try:
            new._take_parameters(file, start)
            if tag == "Chords":
                new._take_child(file)
            elif tag == "AEG_STATE":
                new._take_sound(file)
            new._check()
        except (KeyError, ValueError, TypeError, AttributeError) as e:
            raise ValueError(f"{path} is not a whole file of Ample Guitar SC: {e}") from None
        self.__init__(new._root)

    def __repr__(self) -> str:
        return f"<Guitar {self['pickups']}, {self['amp']}>"

    # Where each setting is kept

    def _settings(self) -> _Settings:
        amp = _AMPS[_AMP["amp"][1].read(self._text("AMP-Type-Index"))]
        return {
            **_GUITAR,
            **_AMP,
            **amp.settings,
            **_CABINET,
            **_EFFECTS,
        }

    def _setting(self, name: str) -> tuple[str, _Kind]:
        try:
            return self._settings()[name]
        except KeyError:
            amp = f" with the amplifier {self['amp']}" if str(name).startswith("amp") else ""
            raise KeyError(f"Ample Guitar SC has no {name!r}{amp}; see parameters()") from None

    def _child(self, tag: str) -> ElementTree.Element:
        element = self._root.find(tag)
        if element is None:
            raise ValueError(f"the sound has no {tag}")
        return element

    def _text(self, key: str) -> str:
        return self._child("DBName").get("Value") if key == "DBName" else self._parameters[key].get("Value")

    def _set_text(self, key: str, text: str) -> None:
        if key != "DBName":
            self._parameters[key].set("Value", text)
            return
        self._child("DBName").set("Value", text)
        tune = self._child("Tune-Path")  # Ample Guitar SC has one for each of the pickups
        tune.set("Value", re.sub(r"\.AGSC\w+$", f".{text}", tune.get("Value")))

    # What a file brings

    def _take_parameters(self, file: ElementTree.Element, start: str) -> None:
        found = 0
        for element in file.iter("Parameter"):
            name = element.get("Name")
            if start == "FX-Delay-":
                name = _delay_name(name)
            if name in self._parameters and name.startswith(start):
                self._parameters[name].set("Value", element.get("Value"))
                found += 1
        if not found and file.tag != "Chords":
            raise ValueError("it has no settings")

    def _take_child(self, new: ElementTree.Element) -> None:
        """Puts an element in the place of the one of the same kind and number, which keeps the folder of this machine."""
        old = next(e for e in self._root if e.tag == new.tag and e.get("ID") == new.get("ID"))
        for name in ("Path", "Name"):
            if name in old.attrib and (name == "Path" or name not in new.attrib):
                new.set(name, old.get(name))
        self._root[list(self._root).index(old)] = new
        if new.tag == "Chords":
            self._show_chords()

    def _take_sound(self, file: ElementTree.Element) -> None:
        for element in list(file):
            if element.tag in ("Chords", "Pattern", "Riff", "Layer"):
                self._take_child(element)
        self._set_text("DBName", file.find("DBName").get("Value"))
        self._root.set("Name", file.get("Name"))

    def _show_chords(self) -> None:
        """The window shows other values than those that are played."""
        for number, chord in self.chords.items():
            self._set_text(f"S-Chord Root {number}", str(_ROOTS.index(chord.root)))
            self._set_text(f"S-Chord Type {number}", str(_CHORD_TYPES.index(chord.type)))

    def _check(self) -> None:
        """Raises an error if a choice is not one that Ample Guitar SC has, which can end REAPER.

        Numbers are brought into the range of their knob: the files that come with Ample Guitar SC have gains of 36 dB
        at cuts, which have no gain.
        """
        for table in _TABLES:
            for name, (key, kind) in table.items():
                value = kind.read(self._text(key))
                if isinstance(kind, Number) and not kind.low <= value <= kind.high:
                    self._set_text(key, kind.write(name, min(max(value, kind.low), kind.high)))
                else:
                    kind.write(name, value)
        if sorted(self.chords) != list(range(1, 25)):
            raise ValueError("it has not 24 chords")


def _delay_name(name: str) -> str:
    """The name in the state of a Parameter in an .fxechostate."""
    if match := re.fullmatch(r"FX-Delay-(Highcut|Lowcut)( Enable)?(\d)", name):
        cut, enable, n = match.groups()
        return f"FX-Delay-{cut}{'-' if int(n) < 3 else ''}{'Enabled' if enable else 'Freq'}{n}"
    return name.replace("Volume Gain", "VolumeGain")


_HEADER = 16


def guitar_of(state: EffectState) -> Guitar:
    """The guitar in the state of an Ample Guitar SC. ValueError is raised if it is not of one."""
    return Guitar(_unwrap(state)[1])


def state_with(state: EffectState, guitar: Guitar) -> EffectState:
    """The state of an Ample Guitar SC with another guitar."""
    before, root, after = _unwrap(state)
    tree = ElementTree.tostring(guitar._root)
    if tree == ElementTree.tostring(root):
        return state
    data = bytearray(before + tree + after)
    for offset in (0, 12):
        (size,) = struct.unpack_from("<I", data, offset)
        struct.pack_into("<I", data, offset, size + len(data) - len(state.data))
    return EffectState(state.effect, bytes(data))


def _unwrap(state: EffectState) -> tuple[bytes, ElementTree.Element, bytes]:
    if not re.search(r": Ample Guitar SC \(", state.effect):
        raise ValueError(f"{state.effect!r} is not Ample Guitar SC")
    data, end_tag = state.data, b"</AEG_STATE>"
    try:
        if data[8:12] != b"VC2!":
            raise ValueError
        start, end = data.index(b"<AEG_STATE", _HEADER), data.rindex(end_tag) + len(end_tag)
        root = ElementTree.fromstring(data[start:end])
        guitar = Guitar(root)
        if not all(key in (*guitar._parameters, "DBName") for table in _TABLES for key, _ in table.values()):
            raise ValueError
        _ = guitar["pickups"], guitar["amp"], guitar.chords
    except (ValueError, ElementTree.ParseError):
        raise ValueError("the state of Ample Guitar SC is not as expected; its version may be too new") from None
    return data[:start], root, data[end:]
