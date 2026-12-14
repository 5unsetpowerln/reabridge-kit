import struct
from xml.etree import ElementTree

import pytest
from reabridge import EffectState

from reabridge_kit._settings import Number
from reabridge_kit.ample_guitar import Chord, guitar_of, state_with
from reabridge_kit.ample_guitar.guitar import _ACTIVATED, _AMPS, _TABLES

NAME = "VST3i: Ample Guitar SC (Ample Sound)"
FOLDER = "C:\\Users\\me\\Ample Sound"


def sound(folder=FOLDER, values=None):
    """What Ample Guitar SC keeps, with every setting at its lowest or first."""
    root = ElementTree.Element("AEG_STATE", Name="Default", Ver="4.1.0")
    ElementTree.SubElement(root, "Chord-Path", Value=folder)
    chords = ElementTree.SubElement(root, "Chords", Key="C", Path=folder, Name="Default")
    for number in range(1, 25):
        chord = ElementTree.SubElement(chords, "Chord", ID=str(number), Root="C", Type="Maj", Pos="1")
        for string, fret in zip(range(6, 0, -1), (-1, 3, 2, 0, 1, 0)):
            ElementTree.SubElement(chord, "String", ID=str(string), Fret=str(fret))
    for number in (1, 2):
        ElementTree.SubElement(root, "Pattern", ID=str(number), Path=folder, Name=f"Default{number}")
    kept = {}
    for table in _TABLES:
        for name, (key, kind) in table.items():
            low = kind.low if isinstance(kind, Number) else kind.choices[0] if hasattr(kind, "choices") else False
            kept.setdefault(key, kind.write(name, low))
    kept |= {key: "-1" for key in _ACTIVATED.values()}
    kept |= {f"S-Chord {part} {number}": "0" for part in ("Root", "Type") for number in range(1, 25)}
    kept |= {"R-Metronome": "0"} | (values or {})
    pickups = kept.pop("DBName")
    for index, (key, value) in enumerate(kept.items()):
        ElementTree.SubElement(root, "Parameter", Name=key, Value=value, Index=str(index))
    ElementTree.SubElement(root, "DBName", Value=pickups)
    ElementTree.SubElement(root, "Tune-Path", Value=f"{folder}\\Tune_Default.{pickups}")
    return root


def state(root=None):
    text = b'<?xml version="1.0" encoding="UTF-8"?> ' + ElementTree.tostring(sound() if root is None else root) + b"\0"
    tail = b"JUCEPrivateData\0\1\2"
    body = b"VC2!" + struct.pack("<I", len(text) - 1) + text + tail
    return EffectState(NAME, struct.pack("<II", len(body), 1) + body)


def after(guitar, before=None):
    return guitar_of(state_with(before or state(), guitar))


def write(path, root):
    path.write_bytes(b'<?xml version="1.0" encoding="UTF-8"?>\n\n' + ElementTree.tostring(root))
    return path


def test_an_unchanged_guitar_is_the_same_state():
    before = state()
    assert state_with(before, guitar_of(before)) is before


def test_a_changed_guitar_keeps_what_is_around_it():
    before = state()
    guitar = guitar_of(before)
    guitar["master_tune"] = 442.5
    data = state_with(before, guitar).data
    assert data.endswith(b"JUCEPrivateData\0\1\2")
    assert struct.unpack_from("<I", data)[0] == len(data) - 8
    size = struct.unpack_from("<I", data, 12)[0]
    assert data[16 : 16 + size].endswith(b"</AEG_STATE>") and data[16 + size] == 0


@pytest.mark.parametrize("amp", _AMPS)
def test_every_setting_keeps_its_ends_and_choices(amp):
    guitar = guitar_of(state())
    guitar["amp"] = amp
    for parameter in guitar.parameters():
        if parameter.name == "amp":
            continue
        values = parameter.choices or ((parameter.low, parameter.high) if parameter.low is not None else (False, True))
        for value in values:
            guitar[parameter.name] = value
            assert guitar[parameter.name] == value, parameter.name
            assert after(guitar)[parameter.name] == value


def test_values_that_the_plug_in_does_not_have_are_refused():
    guitar = guitar_of(state())
    for name, value, error in (
        ("reverb_type", "Cathedral", ValueError),
        ("delay_bpm", 301, ValueError),
        ("capo", 1.5, ValueError),
        ("eq1_slope", 8, ValueError),
        ("strum", 1, TypeError),
        ("pan", "left", TypeError),
    ):
        with pytest.raises(error, match=name):
            guitar[name] = value
    with pytest.raises(KeyError, match="amp_preamp.*57 Delight"):
        guitar["amp_preamp"] = 5


def test_an_amplifier_comes_with_its_cabinet():
    guitar = guitar_of(state())
    guitar["amp"] = "Metal Double"
    assert guitar["cabinet"] == "4x12-Ri"
    guitar["cabinet"] = "2x12-120"
    guitar["amp"] = "Metal Double"
    assert guitar["cabinet"] == "2x12-120"
    assert "amp_ch3_gain" in guitar and "amp_tone" not in guitar


def test_the_knobs_of_the_65_delight_are_those_of_its_window():
    guitar = guitar_of(state())
    guitar["amp"] = "65 Delight"
    guitar["amp_predrive_drive"], guitar["amp_predrive_level"], guitar["amp_master"] = 7, 8, 9
    data = state_with(state(), guitar).data
    for kept, value in (("Reverb", "7.0"), ("Speed", "8.0"), ("Intensity", "9.0")):
        assert f'Name="AMP-65Delux-{kept}" Value="{value}"'.encode() in data


def test_the_pickups_take_their_tuning_along():
    guitar = guitar_of(state())
    guitar["pickups"] = "Middle+Bridge"
    data = state_with(state(), guitar).data
    assert b'<DBName Value="AGSCMB"' in data and b"Tune_Default.AGSCMB" in data


def test_switching_a_band_on_puts_it_in():
    guitar = guitar_of(state(sound(values={"FX-EQ-Enabled1": "1", "FX-EQ-Activated1": "-1"})))
    assert guitar["eq1_on"] is False
    guitar["eq1_on"] = True
    assert guitar["eq1_on"] is True
    assert b'Name="FX-EQ-Activated1" Value="1"' in state_with(state(), guitar).data


def test_chords():
    guitar = guitar_of(state())
    assert guitar.chords[1] == Chord("C", "Maj") and len(guitar.chords) == 24
    guitar.set_chord(1, "A", "min")
    guitar.set_chord(24, "D", frets=(None, None, 0, 2, 3, 22))
    changed = after(guitar)
    assert changed.chords[1] == Chord("A", "min")
    assert changed.chords[24] == Chord("D", "User", (None, None, 0, 2, 3, 22))
    data = state_with(state(), guitar).data
    assert b'Name="S-Chord Root 1" Value="9"' in data and b'Name="S-Chord Type 24" Value="41"' in data


def test_chords_that_cannot_be_played_are_refused():
    guitar = guitar_of(state())
    for arguments, frets, error in (
        ((0, "C", "Maj"), None, "number"),
        ((1, "H", "Maj"), None, "root"),
        ((1, "C", "major"), None, "type"),
        ((1, "C", "User"), None, "type"),
        ((1, "C", "7add13"), None, "give its frets"),
        ((1, "C"), None, "either"),
        ((1, "C", "Maj"), (0,) * 6, "either"),
        ((1, "C"), (0,) * 5, "6 frets"),
        ((1, "C"), (23, 0, 0, 0, 0, 0), "fret"),
    ):
        with pytest.raises(ValueError, match=error):
            guitar.set_chord(*arguments, frets=frets)
    assert state_with(state(), guitar) == state()


def test_loading_a_whole_sound(tmp_path):
    file = sound("D:\\Someone", {"DBName": "AGSCBt", "M-Capo": "3.0000", "R-Metronome": "1"})
    file.set("Name", "Another")
    file.find("Chords/Chord").set("Type", "min")
    file.find("Pattern").set("Name", "Another pattern")
    file.remove(next(e for e in file.iter("Parameter") if e.get("Name") == "M-Pan"))  # as older ones lack some
    before = guitar_of(state())
    before["pan"] = 20
    before.load(write(tmp_path / "a.agscstate", file))
    assert (before["pickups"], before["capo"], before["pan"]) == ("Neck+Middle", 3, 20)
    assert before.chords[1] == Chord("C", "min")
    data = state_with(state(), before).data
    assert b"Someone" not in data and b"Another pattern" in data and b"Tune_Default.AGSCBt" in data
    assert b'Name="S-Chord Type 1" Value="1"' in data and b'Name="R-Metronome" Value="1"' in data


def part(tag, **values):
    root = ElementTree.Element(tag, Author="me")
    for name, value in values.items():
        ElementTree.SubElement(root, "Parameter", Name=name, Value=value)
    return root


def test_loading_an_amplifier_changes_nothing_else(tmp_path):
    guitar = guitar_of(state())
    guitar.load(write(tmp_path / "a.gamp", part("amp", **{"AMP-Type-Index": "Lead 800", "M-Pan": "50"})))
    assert (guitar["amp"], guitar["pan"]) == ("Lead 800", -100)


def test_loading_a_delay_knows_its_other_names(tmp_path):
    values = {"Highcut1": "3000.0", "Highcut Enable2": "1.0", "Lowcut3": "150.0", "Lowcut Enable4": "1", "Volume Gain5": "-6"}
    file = part("Delay", **{f"FX-Delay-{name}": value for name, value in values.items()})
    guitar = guitar_of(state())
    guitar.load(write(tmp_path / "a.fxechostate", file))
    names = ("delay1_high_cut", "delay2_high_cut_on", "delay3_low_cut", "delay4_low_cut_on", "delay5_volume")
    assert [guitar[name] for name in names] == [3000, True, 150, True, -6]


def test_loading_brings_numbers_into_the_range_of_their_knobs(tmp_path):
    guitar = guitar_of(state())
    guitar.load(write(tmp_path / "a.fxeqstate", part("EQ", **{"FX-EQ-Gain1": "36.0", "FX-EQ-Order1": "3.0"})))
    assert (guitar["eq1_gain"], guitar["eq1_slope"]) == (18, 18)


def test_loading_chords(tmp_path):
    file = sound().find("Chords")
    del file.attrib["Path"], file.attrib["Name"]
    file.find("Chord").set("Root", "G")
    guitar = guitar_of(state())
    guitar.load(write(tmp_path / "a.chords", file))
    assert guitar.chords[1] == Chord("G", "Maj")
    assert state_with(state(), guitar).data.count(FOLDER.encode()) == state().data.count(FOLDER.encode())


def test_a_file_that_is_refused_changes_nothing(tmp_path):
    guitar = guitar_of(state())
    for name, root in (
        ("a.fxreverbstate", part("Reverb", **{"FX-Reverb-IRType": "4", "FX-Reverb-Size": "20"})),  # this ends REAPER
        ("b.fxreverbstate", part("Delay", **{"FX-Reverb-Size": "20"})),
        ("c.fxreverbstate", part("Reverb")),
        ("d.gamp", part("amp", **{"AMP-Type-Index": "Another"})),
        ("e.wav", part("amp")),
        ("f.agscstate", part("AEG_STATE", **{"M-Pan": "0"})),
    ):
        with pytest.raises(ValueError):
            guitar.load(write(tmp_path / name, root))
    (tmp_path / "g.gamp").write_bytes(b"no XML")
    with pytest.raises(ValueError):
        guitar.load(tmp_path / "g.gamp")
    assert state_with(state(), guitar) == state()


def test_other_states_are_refused():
    with pytest.raises(ValueError, match="is not Ample Guitar SC"):
        guitar_of(EffectState("VST3i: MODO BASS 2 (IK Multimedia)", state().data))
    with pytest.raises(ValueError, match="version"):
        guitar_of(EffectState(NAME, b"something else"))
    root = sound()
    root.remove(root.find("Parameter"))
    with pytest.raises(ValueError, match="version"):
        guitar_of(state(root))
