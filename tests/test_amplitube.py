"""The rig of an AmpliTube 5, with states made as it makes them."""

import math
import struct
import xml.etree.ElementTree as ET

import pytest
from reabridge import EffectState

from reabridge_kit._juce import Node
from reabridge_kit.amplitube import Rig, rig_of, state_with
from reabridge_kit.amplitube.rig import _AMPS, _CABINETS, _EFFECTS, _SOUND, _SPEAKERS, meaning
from reabridge_kit.amplitube.state import EMPTY, plain

NAME = "VST3: AmpliTube 5 (IK Multimedia)"
SLOTS = {"StompStereo": 3, **{f"LoopFx{x}": 4 for x in "ABC"}, **{f"Rack{x}": 2 for x in ("A", "B", "C", "DI")}}


def program(guid="1", tag="Program"):
    root = ET.Element(tag, Format="at5p", GUID=guid)
    for place in _SOUND:
        element = ET.SubElement(root, place, Bypass="0", Mute="0", OutputVolume="1")
        if place.startswith(("Stomp", "LoopFx", "Rack")):
            for i in range(SLOTS.get(place, 6)):
                element.set(f"Stomp{i}", EMPTY)
                ET.SubElement(element, f"Slot{i}")
        elif place.startswith("Amp"):
            element.set("Model", _AMPS["Brit 8000"].guid)
            ET.SubElement(element, "Amp", {key: first for key, first, _ in _AMPS["Brit 8000"].knobs.values()})
            element.set("Mute", "0" if place == "AmpA" else "1")
        elif place.startswith("Cab"):
            element.set("CabModel", _CABINETS["4x12 Brit 8000"].guid)
            for i in range(4):
                element.set(f"SpeakerModel{i}", _SPEAKERS["Brit 80"])
            ET.SubElement(element, "Cab", RoomType="Hall", Mic0Speaker="3", Mic1Speaker="1")
    root.find("Chain").attrib.update(Preset="Chain11")
    root.find("Studio").attrib.update(Cab1_Mic1_Level="-6", Cab1_Bus_Pan="0.5", DI_Level="-201", DI_Pan="1")
    ET.SubElement(root, "MidiAssignments", Kept="yes")
    return root


def state(guid="1", name=NAME, root=None):
    data = b'<?xml version="1.0" encoding="UTF-8" ?>' + ET.tostring(root if root is not None else program(guid)) + b"\0"
    tree = Node("State", {"PresetData": (8, data)}).to_bytes()
    bank = b"CcnK" + struct.pack(">I", 152 + len(tree)) + b"FBCh" + bytes(144) + struct.pack(">I", len(tree))
    body = b"VstW" + bytes(12) + bank + tree + b"JUCEPrivateData"
    return EffectState(name, struct.pack("<II", len(body), 1) + body)


@pytest.fixture
def rig():
    return rig_of(state())


def test_a_state_is_read_and_written_back(rig):
    rig["amp1_pre_amp"] = 7.5
    again = rig_of(state_with(state(), rig))
    assert again["amp1_pre_amp"] == 7.5
    assert [p.value for p in again.parameters()] == [p.value for p in rig.parameters()]


def test_what_amplitube_changes_by_itself_has_no_meaning():
    prepared = program("2")
    prepared.find("CabB").set("IRDecimation", "1")
    prepared.find("CabB/Cab").set("GUILoadComplete", "1")
    assert meaning(state("1")) == meaning(state(root=prepared))
    prepared.find("CabB").set("Bypass", "1")
    assert meaning(state("1")) != meaning(state(root=prepared))


def test_the_display_of_an_amplifier_follows_its_knobs(rig):
    rig["amp1"] = "Brit Valve Pre"
    rig["amp1_gain"] = 15
    amp = rig._program.find("AmpA/Amp")
    assert amp.get("DataValue21_MarshallJMP1") == "15"
    amp.set("DataParam_MarshallJMP1", "Middle")
    rig["amp1_mid"] = 2
    assert (amp.get("DataValue21_MarshallJMP1"), amp.get("DataValue13_MarshallJMP1")) == ("15", "2")


def test_another_plug_in_is_refused():
    with pytest.raises(ValueError, match="is not AmpliTube 5"):
        rig_of(state(name="VST3: AmpliTube 4 (IK Multimedia)"))


def test_every_gear_can_be_put_in_unless_it_is_locked(rig):
    for slot, gears in (("amp1", _AMPS), ("pedal2", _EFFECTS), ("cabinet1", _CABINETS)):
        for name, gear in gears.items():
            if gear.locked:
                with pytest.raises(ValueError, match="is one of"):
                    rig[slot] = name
            else:
                rig[slot] = name
                assert rig[slot] == name


def test_all_knobs_take_their_first_value_and_their_limits():
    for gears in (_AMPS, _EFFECTS, _CABINETS):
        for gear in gears.values():
            for name, (_, first, kind) in gear.knobs.items():
                ends = (kind.low, kind.high) if hasattr(kind, "low") else getattr(kind, "choices", (True, False))
                for value in (kind.read(first), *ends):
                    assert kind.read(kind.write(name, value)) == pytest.approx(value, abs=1e-3)


def test_gear_comes_with_its_first_settings(rig):
    rig["pedal1"] = "EchoMan"
    assert (rig["pedal1_on"], rig["pedal1_delay"], rig["pedal1_mode"]) == (True, 500, "Chorus")
    rig["pedal1_delay"] = 300
    rig["pedal1"] = "EchoMan"  # is there already
    assert rig["pedal1_delay"] == 300
    rig["pedal1"] = "Empty"
    assert "pedal1_delay" not in rig and "pedal1_on" not in rig


def test_a_cabinet_comes_with_its_speakers_and_keeps_the_microphones(rig):
    rig["cabinet1_mic1"] = "Ribbon 121"
    rig["cabinet1"] = "2x12 BM 30 Blue"
    assert rig["cabinet1_speaker1"] == rig["cabinet1_speaker2"] == "Brit Alnico B"
    assert "cabinet1_speaker3" not in rig
    assert (rig["cabinet1_mic1"], rig["cabinet1_mic1_speaker"], rig["cabinet1_mic2_speaker"]) == ("Ribbon 121", 2, 2)
    rig["cabinet1"] = "SVX-810E"
    assert "cabinet1_speaker1" not in rig  # they cannot be changed
    rig["cabinet1"] = "122"
    assert "cabinet1_mic1" not in rig and "cabinet1_horn_level" in rig


def test_the_layout_decides_what_there_is(rig):
    assert "amp2" not in rig and "stereo1" not in rig
    rig["layout"] = "two amps"
    rig["amp2"] = "MiniPlex 20"
    rig["amp2_gain"] = 4
    assert "stereo3" in rig and "right_pedal1" not in rig and "cabinet2_effect2" in rig
    assert rig._program.find("AmpB").get("Mute") == "0"
    rig["layout"] = "one amp"
    with pytest.raises(KeyError, match="with this layout"):
        rig["amp2"]


def test_the_other_way_to_have_two_cabinets_is_read_as_one():
    root = program()
    root.find("Chain").set("MonoChainDualCab", "1")
    rig = rig_of(state(root=root))
    assert rig["layout"] == "one amp, two cabinets"
    assert "MonoChainDualCab" not in rig._program.find("Chain").attrib


def test_levels_are_in_decibels_and_pans_from_left_to_right(rig):
    assert rig["cabinet1_mic1_level"] == -6
    assert rig["di_level"] == -math.inf
    assert (rig["cabinet1_pan"], rig["di_pan"]) == (0, 1)
    rig["di_level"], rig["cabinet1_pan"], rig["output_level"] = -3, -1, -20
    assert rig._program.find("Studio").get("Cab1_Bus_Pan") == "0.0"
    assert float(rig._program.find("Output").get("Output")) == pytest.approx(0.1)
    rig["output_level"] = -math.inf
    assert rig["output_level"] == -math.inf


@pytest.mark.parametrize(
    ("name", "value", "error"),
    [
        ("amp1", "Marshall", ValueError),
        ("amp1_pre_amp", 11, ValueError),
        ("amp1_pre_amp", True, TypeError),
        ("amp1_on", 1, TypeError),
        ("cabinet1_mic1_speaker", 5, ValueError),
        ("cabinet1_mic1_speaker", 1.5, ValueError),
        ("layout", "four amps", ValueError),
        ("gain", 1, KeyError),
    ],
)
def test_what_amplitube_does_not_have_is_refused(rig, name, value, error):
    with pytest.raises(error):
        rig[name] = value


def test_locked_gear_stays_but_shows_no_knobs():
    root = program()
    root.find("StompA1").set("Stomp0", _EFFECTS["X-DRIVE"].guid.upper())
    root.find("StompA1/Slot0").attrib.update(Bypass="0", MODERN_DRIVE="5")
    rig = rig_of(state(root=root))
    assert rig["pedal1"] == "X-DRIVE"
    assert [p.name for p in rig.parameters("pedal1")] == ["pedal1_on", "pedal1"]
    rig["pedal1_on"] = False
    assert rig._program.find("StompA1/Slot0").attrib == {"Bypass": "1", "MODERN_DRIVE": "5"}


def test_a_preset_replaces_the_sound_only(rig, tmp_path):
    root = program(tag="Preset")
    root.find("Chain").set("Preset", "Chain12")
    root.find("MidiAssignments").set("Kept", "no")
    root.find("AmpA").set("Model", _AMPS["OR-120"].guid)
    path = tmp_path / "a.at5p"
    path.write_bytes(ET.tostring(root))
    rig.load(path)
    assert (rig["layout"], rig["amp1"]) == ("two amps", "OR-120")
    assert rig._program.find("AmpA/Amp").get("FAC") == "1"  # missing in the file
    assert rig._program.find("Studio").get("Cab1_Mic2_Level") == "0"
    assert (rig["cabinet1_pan"], rig["cabinet2_pan"]) == (0, 0)
    assert rig._program.find("MidiAssignments").get("Kept") == "yes"
    assert rig._program.get("GUID") == "1"


def test_files_that_are_no_presets_are_refused(tmp_path):
    path = tmp_path / "a.at5p"
    for text in (b"no", b"<Preset Format='at4p'/>", ET.tostring(program()).replace(b"AmpA", b"AmpZ")):
        path.write_bytes(text)
        with pytest.raises(ValueError, match="a.at5p"):
            Rig.open(path)
    root = program()
    root.find("AmpA").set("Model", "of a newer version")
    path.write_bytes(ET.tostring(root))
    with pytest.raises(ValueError, match="unknown here"):
        Rig.open(path)


def test_identifiers_are_one_however_they_are_written():
    assert plain(EMPTY.upper()) == plain(EMPTY.replace("-", ""))
