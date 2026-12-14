import struct
from xml.etree import ElementTree

import pytest
from reabridge import EffectState

from reabridge_kit._settings import Number
from reabridge_kit.ample_guitar import (
    Chord,
    MidiSetup,
    Pattern,
    Riff,
    RiffChord,
    RiffNoise,
    RiffNote,
    RiffPoint,
    RiffSlideOut,
    RiffStrum,
    Sample,
    SampleEdits,
    Stroke,
    guitar_of,
    state_with,
)
from reabridge_kit.ample_guitar.guitar import _ACTIVATED, _AMPS, _ELEMENTS, _TABLES

NAME = "VST3i: Ample Guitar SC (Ample Sound)"
FOLDER = "C:\\Users\\me\\Ample Sound"


def riff(folder):
    about = {
        "Author": "", "Category": "Pop", "Measures": "2", "Time-Signature": "4/4", "Quantize": "1/16", "Tempo": "90",
        "Type": "Riff", "Key": "Am", "loopMode": "true", "loopStart": "0", "loopEnd": "3840", "Path": folder,
        "Name": "Birthday", "Ext": ".griff",
    }  # fmt: skip
    root = ElementTree.Element("Riff", about)
    note = {"Velocity": "100", "Off-Velocity": "80", "Begin": "240", "End": "480", "Articulation": "PM", "Fret": "3"}
    note |= {"NoteID": "48", "Legato": "No Legato", "Muted": "False"}
    ElementTree.SubElement(ElementTree.SubElement(root, "String", ID="5"), "Note", note)
    return root


def sound(folder=FOLDER, values=None):
    """What Ample Guitar SC keeps, with every setting at its lowest or first."""
    root = ElementTree.Element("AEG_STATE", Name="Default", Ver="4.1.0")
    ElementTree.SubElement(root, "Chord-Path", Value=folder)
    chords = ElementTree.SubElement(root, "Chords", Key="C", Path=folder, Name="Default")
    for number in range(1, 25):
        chord = ElementTree.SubElement(chords, "Chord", ID=str(number), Root="C", Type="Maj", Pos="1")
        for string, fret in zip(range(6, 0, -1), (-1, 3, 2, 0, 1, 0)):
            ElementTree.SubElement(chord, "String", ID=str(string), Fret=str(fret))
    for number in range(1, 9):
        about = {"Author": "", "Category": "Pop", "Time-Signature": "4/4", "Quantize": "1/16", "BPM": "120"}
        pattern = ElementTree.SubElement(root, "Pattern", about, ID=str(number), Path=folder, Name=f"Default{number}")
        ElementTree.SubElement(pattern, "Note", Note="72", Velocity="90", Begin="1", End="2")
    root.append(riff(folder))
    for id_, key in ((4, "M-Pitch Bend"), (12, "M-Master Vol")):
        ElementTree.SubElement(root, "Control", ID=str(id_), Parameter=key)
    kept = {}
    for table in _TABLES:
        for name, (key, kind) in table.items():
            if key in _ELEMENTS and key != "DBName":
                continue
            low = kind.low if isinstance(kind, Number) else kind.choices[0] if hasattr(kind, "choices") else False
            kept.setdefault(key, kind.write(name, low))
    kept |= {key: "-1" for key in _ACTIVATED.values()}
    kept |= {f"S-Chord {part} {number}": "0" for part in ("Root", "Type", "Pos") for number in range(1, 25)}
    kept |= values or {}
    pickups = kept.pop("DBName")
    for index, (key, value) in enumerate(kept.items()):
        ElementTree.SubElement(root, "Parameter", Name=key, Value=value, Index=str(index))
    ElementTree.SubElement(root, "DBName", Value=pickups)
    ElementTree.SubElement(root, "Tune-Path", Value=f"{folder}\\Tune_Default.{pickups}")
    ElementTree.SubElement(root, "Tab-Path", Value=f"{folder}\\Welcome.gp")
    for id_, value in ((1, 95), (2, 63), (3, 31)):
        ElementTree.SubElement(root, "Layer", ID=str(id_), Value=str(value))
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
    parameters = [p for p in guitar.parameters() if p.name != "amp" and not p.name.endswith("_file")]
    ends = {p.name: p.choices or ((False, True) if p.low is None else (p.low, p.high)) for p in parameters}
    for place in range(max(map(len, ends.values()))):
        for name, values in ends.items():
            guitar[name] = values[place % len(values)]
            assert guitar[name] == values[place % len(values)], name
        changed = after(guitar)
        assert [changed[name] for name in ends] == [guitar[name] for name in ends]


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
        ((1, "C"), None, "both"),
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
    values = {"Highcut1": "3000.0", "Highcut Enable2": "1.0", "Lowcut3": "150.0"}
    values |= {"Lowcut Enable4": "1", "Volume Gain5": "-6"}
    file = part("Delay", **{f"FX-Delay-{name}": value for name, value in values.items()})
    guitar = guitar_of(state())
    guitar.load(write(tmp_path / "a.fxechostate", file))
    names = ("delay1_high_cut", "delay2_high_cut_on", "delay3_low_cut", "delay4_low_cut_on", "delay5_volume")
    assert [guitar[name] for name in names] == [3000, True, 150, True, -6]
    guitar.save(tmp_path / "b.fxechostate")  # with the names that the window reads
    kept = {e.get("Name"): e.get("Value") for e in ElementTree.parse(tmp_path / "b.fxechostate").iter("Parameter")}
    assert kept["FX-Delay-Highcut-Freq1"] == "3000.0" and kept["FX-Delay-LowcutFreq3"] == "150.0"
    assert "FX-Delay-Highcut1" not in kept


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


def test_a_riff_is_kept():
    guitar = guitar_of(state())
    assert guitar.riff.notes == [RiffNote(5, 3, 0.5, 0.5, articulation="Palm Mute")]
    made = Riff(
        "Mine",
        measures=2,
        time_signature="7/8",
        notes=[
            RiffNote(6, 0, 0, 0.5),
            RiffNote(1, 12, 1, 2, 64, "Natural Harmonic"),
            RiffNote(4, 5, 3, 0.25, legato="Slide", release_velocity=0, muted=True),
        ],
        strums=[
            RiffStrum(4, 1, (None, 3, 2, 0, 1, 0), "Up", 90, -20, 30, "Palm Mute", None, True, False, ("C", "Maj", 1)),
            RiffStrum(5, 0.5, None, "Mute 1"),
        ],
        noises=[RiffNoise(6, 0.5, "Scratch")],
        slide_outs=[RiffSlideOut(2.5, 0.5)],
        chords=[RiffChord(0, 7, "A", "min", "7", None, "G", 2, (5, 7, 5, 5, 5, 5))],
        curves={"bend": [RiffPoint(0, 0, (0.5, 0.1)), RiffPoint(1, -100)], 2: [RiffPoint(0, 127)]},
        tempo=90.5,
        key="F#m",
        loop=False,
        loop_end=7,
    )
    guitar.riff = made
    assert after(guitar).riff == made
    data = state_with(state(), guitar).data
    assert b'ccName-4="2.Breath"' in data and b'ccName-0="Bend"' in data and b'NoteID="74"' in data
    assert data.count(FOLDER.encode()) == state().data.count(FOLDER.encode())


def test_natural_harmonics_follow_the_tuning():
    guitar = guitar_of(state())  # whose strings are all tuned down by 2
    guitar.riff = Riff("Mine", notes=[RiffNote(5, 7, 0, 1, articulation="Natural Harmonic")])
    tuned_down = state_with(state(), guitar)
    assert b'NoteID="50"' in tuned_down.data
    other = guitar_of(tuned_down)
    other["string5_tune"] = 0  # without a look at the riff
    tuned = state_with(tuned_down, other)
    assert b'NoteID="52"' in tuned.data and guitar_of(tuned).riff.notes == guitar.riff.notes
    guitar.riff.notes.append(RiffNote(6, 1, 1, 1, articulation="Natural Harmonic"))
    with pytest.raises(ValueError, match="the lowest one is at fret 2"):
        state_with(state(), guitar)


def test_a_riff_and_a_pattern_are_changed_in_place():
    guitar = guitar_of(state())
    guitar.riff.notes.append(RiffNote(6, 1, 1, 1))
    guitar.patterns[8].strokes.append(Stroke("Damped Up", 16, velocity=1))
    changed = after(guitar)
    assert len(changed.riff.notes) == 2 and changed.patterns[8].strokes[1] == Stroke("Damped Up", 16, 1, 1)
    assert changed.patterns[7] == Pattern("Default7", [Stroke("Down", 1, 2, 90)], category="Pop")


@pytest.mark.parametrize(
    "wrong",
    [
        dict(notes=[RiffNote(7, 0, 0, 1)]),
        dict(notes=[RiffNote(1, 23, 0, 1)]),
        dict(notes=[RiffNote(1, 0, 16, 1)]),
        dict(notes=[RiffNote(1, 0, 0, 0)]),
        dict(notes=[RiffNote(1, 0, 0, 1, 0)]),
        dict(notes=[RiffNote(1, 0, 0, 1, articulation="PM")]),
        dict(strums=[RiffStrum(0, 1, None)]),
        dict(strums=[RiffStrum(0, 1, (None,) * 6)]),
        dict(noises=[RiffNoise(0, 1, "Cough")]),
        dict(curves={"bend": [RiffPoint(0, 101)]}),
        dict(curves={11: [RiffPoint(0, 1)]}),
        dict(curves={n: [RiffPoint(0, 1)] for n in (1, 2, 3, 4, 7)}),
        dict(time_signature="4/3"),
        dict(loop_end=17),
    ],
)
def test_riffs_that_the_window_does_not_have_are_refused(wrong):
    guitar = guitar_of(state())
    with pytest.raises(ValueError):
        guitar.riff = Riff(**wrong)
    assert state_with(state(), guitar) == state()


def test_files_of_riffs_and_patterns(tmp_path):
    riff = Riff("Mine", notes=[RiffNote(6, 0, 0, 0.5)], loop_end=16)
    riff.save(tmp_path / "Mine.griff")
    assert Riff.load(tmp_path / "Mine.griff") == riff
    pattern = Pattern("Mine", [Stroke("Mute 2", 1), Stroke("String 1", 2, 15)], "6/8", "1/8")
    pattern.save(tmp_path / "Mine.strumseq")
    assert Pattern.load(tmp_path / "Mine.strumseq") == pattern
    for wrong in (Stroke("Up", 16, 2), Stroke("Up", 0), Stroke("Left", 1)):
        with pytest.raises(ValueError):
            Pattern("Mine", [wrong]).save(tmp_path / "no.strumseq")
    with pytest.raises(ValueError, match="griff"):
        Riff.load(tmp_path / "Mine.strumseq")


def test_a_riff_of_another_instrument_is_read_as_the_window_does(tmp_path):
    root = riff(FOLDER)
    root.find("String/Note").set("Articulation", "Tap")
    ElementTree.SubElement(
        root, "Note", FX="1", Velocity="1", Begin="0", End="9", Articulation="Hit Rim", Muted="False"
    )
    made = Riff.load(write(tmp_path / "a.griff", root))
    assert made.notes[0].articulation == "Sustain" and made.noises[0].kind == "Scratch"


def test_a_riff_that_cannot_be_read_leaves_the_rest_to_change():
    root = sound()
    root.find("Riff").set("Measures", "unknown")
    guitar = guitar_of(state(root))
    guitar["capo"] = 2
    assert after(guitar, state(root))["capo"] == 2
    with pytest.raises(ValueError):
        _ = guitar.riff


def test_a_pattern_becomes_strums_of_a_chord():
    riff = Riff(measures=3)
    strokes = [Stroke("Down", 1, 4, 127), Stroke("Damped Up", 5, 2, 50), Stroke("Mute 1", 7)]
    pattern = Pattern(strokes=[*strokes, Stroke("String 5", 9, 1, 80)])
    riff.add_pattern(pattern, Chord("A", "min"), 4, times=2, strum_time=20)
    assert pattern.beats == 4
    assert [(s.start, s.length, s.stroke, s.articulation) for s in riff.strums[:3]] == [
        (4, 1, "Down", "Sustain"),
        (5, 0.5, "Up", "Palm Mute"),
        (5.5, 0.25, "Mute 1", "Sustain"),
    ]
    assert [s.frets for s in riff.strums[:3]] == [(None, 0, 2, 2, 1, 0), (None, None, None, 2, 1, 0), None]
    assert riff.strums[0].chord == ("A", "min", 1) and riff.strums[0].time == 20
    assert riff.notes == [RiffNote(5, 0, 6, 2, 80), RiffNote(5, 0, 10, 2, 80)]  # until it is strummed again
    assert len(riff.strums) == 6
    root = sound()
    guitar = guitar_of(state(root))
    guitar.riff = riff
    assert after(guitar, state(root)).riff.strums == riff.strums


def test_the_measure_of_a_pattern_tells_when_it_starts_again():
    for signature, quantize, beats in (("4/4", "1/8", 8), ("6/8", "1/16", 3), ("3/4Tri", "1/16", 1.5)):
        assert Pattern(time_signature=signature, quantize=quantize).beats == pytest.approx(beats)
    riff = Riff()
    riff.add_pattern(Pattern(strokes=[Stroke("Down", 12), Stroke("Down", 13)], time_signature="6/8"), Chord("E", "min"))
    assert [s.start for s in riff.strums] == [2.75]


@pytest.mark.parametrize(
    ("kind", "velocity", "strings"),
    [("Down", 40, "65 4"), ("Down", 70, "65 4 3"), ("Up", 20, "4 3 2"), ("Up", 40, "3 2 1"), ("Up", 90, "4 3 2 1")]
    + [("Down High", 40, "4 3 2"), ("Down High", 80, "5 4 3 2"), ("Down High", 100, "4 3 2 1"), ("Up", 96, "654321")],
)
def test_soft_strokes_have_fewer_strings(kind, velocity, strings):
    riff = Riff()
    riff.add_pattern(Pattern(strokes=[Stroke(kind, 1, 1, velocity)]), Chord("F", "Maj"))
    (strum,) = riff.strums
    assert "".join(str(6 - n) for n, fret in enumerate(strum.frets) if fret is not None) == strings.replace(" ", "")


def test_chords_tell_their_frets():
    assert Chord("A", "min").fingering == (None, 0, 2, 2, 1, 0)
    assert Chord("A", "min", position=2).fingering == (5, 7, 7, 5, 5, 5)
    assert Chord("D", "User", (None, None, 0, 2, 3, 2)).fingering == (None, None, 0, 2, 3, 2)
    for chord in (Chord("H", "min"), Chord("A", "m7add11"), Chord("A", "min", position=4)):
        with pytest.raises(ValueError):
            _ = chord.fingering


def test_what_is_after_the_last_bar_of_a_file_is_left_out(tmp_path):
    root = riff(FOLDER)
    root.set("Measures", "1")
    root.set("Time-Signature", "2/16")
    assert Riff.load(write(tmp_path / "a.griff", root)).notes == []


def test_the_cabinet_is_muted_as_by_its_buttons():
    guitar = guitar_of(state())
    mutes = [f"cabinet_{name}_mute" for name in ("mic1", "mic2", "room", "di")]
    guitar["cabinet_mic1_solo"] = True
    assert [guitar[name] for name in mutes] == [False, True, True, True]
    guitar["cabinet_di_solo"] = True
    assert [guitar[name] for name in mutes] == [False, True, True, False]
    guitar["cabinet_mic1_solo"] = guitar["cabinet_di_solo"] = False
    assert not any(guitar[name] for name in mutes)
    guitar["cabinet_mute"] = True
    assert all(guitar[name] for name in mutes)


def test_playing_with_reaper_takes_its_tempo():
    guitar = guitar_of(state())
    guitar["riff_play"] = guitar["tab_play"] = True
    assert guitar["riff_sync"] and guitar["tab_sync"]


def test_controllers():
    guitar = guitar_of(state())
    assert guitar.controllers == {7: ("volume",)}
    guitar.set_controller(20, "cabinet_volume", "capo")
    guitar.set_controller(7)
    changed = after(guitar)
    assert set(changed.controllers[20]) == {"cabinet_volume", "capo"} and 7 not in changed.controllers
    data = state_with(state(), guitar).data
    assert b'ID="25" Parameter="M-Capo"' in data and b'ID="4" Parameter="M-Pitch Bend"' in data
    with pytest.raises(ValueError):
        guitar.set_controller(20, "pickups")
    with pytest.raises(ValueError):
        guitar.set_controller(128, "pan")


def test_positions_of_chords():
    guitar = guitar_of(state())
    guitar.set_chord(1, "C", "Maj", position=3)
    assert after(guitar).chords[1] == Chord("C", "Maj", position=3)
    assert b'Name="S-Chord Pos 1" Value="2"' in state_with(state(), guitar).data
    guitar.set_chord(2, "G", "7add13", frets=(3, None, 3, 4, 5, None))
    assert after(guitar).chords[2] == Chord("G", "7add13", (3, None, 3, 4, 5, None))
    assert b'Name="S-Chord Pos 2" Value="3"' in state_with(state(), guitar).data
    with pytest.raises(ValueError):
        guitar.set_chord(1, "C", "Maj", position=4)
    with pytest.raises(ValueError):
        guitar.set_chord(1, "C", position=2, frets=(0,) * 6)


def test_files_that_the_plug_in_opens():
    guitar = guitar_of(state())
    guitar["tab_file"] = "C:\\Tabs\\Mine.gp5"
    guitar["sample_file"] = "C:\\Tune_Mine.AGSCNk"
    assert after(guitar)["tab_file"] == "C:\\Tabs\\Mine.gp5"
    for name, value in (("tab_file", "a.mid"), ("sample_file", "a.wav"), ("sample_file", "Tune_Mine.AGSCBg")):
        with pytest.raises(ValueError):
            guitar[name] = value


@pytest.mark.parametrize(
    "name", ["a.agscstate", "a.gamp", "a.fxcompstate", "a.fxeqstate", "a.fxechostate", "a.fxreverbstate", "a.chords"]
)
def test_a_saved_file_brings_everything_back(tmp_path, name):
    guitar = guitar_of(state())
    guitar["amp"], guitar["amp_preamp"] = "Lead 800", 7
    guitar["compressor_ratio"], guitar["eq1_gain"], guitar["reverb_size"] = 4, 3, 50
    guitar["delay1_high_cut"], guitar["delay3_low_cut_on"], guitar["delay4_volume"] = 5000, True, -6
    guitar.set_chord(1, "A", "min", position=2)
    if name == "a.agscstate":
        guitar.riff.notes.append(RiffNote(6, 1, 1, 1))
        guitar.patterns[2] = Pattern("Mine", [Stroke("Up", 3)])
        guitar.set_controller(20, "pan")
    guitar.save(tmp_path / name, author="me", category="Rock")
    loaded = guitar_of(state())
    loaded.load(tmp_path / name)
    starts = {".gamp": "amp", ".fxcompstate": "comp", ".fxeqstate": "eq", ".fxechostate": "delay",
              ".fxreverbstate": "reverb", ".agscstate": "", ".chords": "none"}  # fmt: skip
    start = starts[name.removeprefix("a")]
    assert loaded.parameters(start) == guitar.parameters(start)
    if name in ("a.agscstate", "a.chords"):
        assert loaded.chords == guitar.chords
    if name == "a.agscstate":
        assert (loaded.riff, loaded.patterns) == (guitar.riff, guitar.patterns)
        assert loaded.controllers == guitar.controllers


def test_the_sample_editor(tmp_path):
    root = ElementTree.Element("Infos")
    samples = ElementTree.SubElement(root, "SampleInfo")
    for number, (played, note) in enumerate((("Sus6", 40), ("Sus5", 45), ("PM6", 40))):
        about = {"Articulation": played, "RootNote": str(note), "VelLayer": "0", "Cycle": "0", "Tune": "-10"}
        ElementTree.SubElement(samples, "Sample", about, ID=str(number), DBName="AGSCNk", Gain="1")
    path = write(tmp_path / "Tune_Default.AGSCNk", root)
    edits = SampleEdits.load(path)
    assert edits.pickups == "Neck" and edits.samples[2] == Sample("Palm Mute", 6, 40, 1, 1, -10, 1)
    edits.save(tmp_path / "Tune_Same.AGSCNk")
    assert (tmp_path / "Tune_Same.AGSCNk").read_bytes() == path.read_bytes()

    # those that the file leaves out are there too, as they were recorded
    assert len(edits.samples) == 1324 and Sample("Sustain", 6, 43, 4, 1, 0, 1) in edits.samples
    assert edits.change(tune=5, gain=0.5, string=6, note=40, articulation="Sustain") == 6
    edits.save(tmp_path / "Tune_Mine.AGSCNk")
    kept = ElementTree.parse(tmp_path / "Tune_Mine.AGSCNk").getroot().findall("SampleInfo/Sample")
    assert len(kept) == 8 and len({element.get("ID") for element in kept}) == 8
    again = SampleEdits.load(tmp_path / "Tune_Mine.AGSCNk").samples
    assert len(again) == 1324 and sum((sample.tune, sample.gain) == (5, 0.5) for sample in again) == 6
    for wrong in (dict(tune=101), dict(gain=-1), dict(string=3, note=40, gain=1), dict(string=6)):
        with pytest.raises(ValueError):
            edits.change(**wrong)


def test_the_midi_setup(tmp_path):
    root = ElementTree.Element("PROPERTIES")
    ElementTree.SubElement(root, "VALUE", name="Language", val="English")
    path = write(tmp_path / "AGSC_info.xml", root)
    assert MidiSetup.load(path) == MidiSetup()
    setup = MidiSetup(out=True, export="MIDI Guitar Channels", guitar_mode=True, channels=(1, 2, 3, 4, 5, 6))
    setup.save(path)
    assert MidiSetup.load(path) == setup and b"Language" in path.read_bytes()
    with pytest.raises(ValueError):
        MidiSetup(channels=(0, 2, 3, 4, 5, 6)).save(path)
