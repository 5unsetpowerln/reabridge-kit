import math
import struct
from xml.etree import ElementTree

import pytest
from reabridge import EffectState

from reabridge_kit.modo_drum import Kit, kit_of, state_with
from reabridge_kit.modo_drum.kit import _DRUMS, _SIZES, _children, _table
from reabridge_kit.modo_drum.state import Node, _node_bytes

NAME = "VST3i: MODO DRUM (IK Multimedia) (32 out)"


def node(type_, *children, **values):
    result = Node(type_, {}, list(children))
    for name, value in values.items():
        result[name] = value
    return result


def strip():
    bands = {f"Band{i}{key}": value for i in range(1, 9) for key, value in
             (("Enable", "0.0"), ("Mode", "2.0"), ("Gain", "0.0"), ("Freq", "1000.0"), ("Q", "0.7"), ("ShelfQ", "0.7"))}
    return node(
        "MIXER_CHANNEL",
        node("EFFECT", node("PARAMETERS", **bands), effectId="Equalizer", effectEnabled="0"),
        node("EFFECT_LIST", *(node("EFFECT", node("PARAMETERS"), effectId="", effectEnabled="0") for _ in range(4))),
        node("SEND_LIST", *(node("SEND", sendEnabled="0", gain="-90.0") for _ in range(2))),
        pan="0.0", gain="1.00000000000000000000", mute="0", solo="0", invertPhase="0", outputIndex="0",
    )  # fmt: skip


def slot(part, type_):
    kind = type_.removeprefix("Slot").lstrip("0123456789").removeprefix("Right").removeprefix("Left")
    if part in _SIZES:
        values = dict.fromkeys(("BatterDamp", "BatterTuning", "BatterVolume", "ShellDiameter", "ShellHeight", "ShellWidth",
                                "CarryDamp", "CarryTuning", "CarryVolume", "SnaresTension"), "5.0")  # fmt: skip
        values |= dict.fromkeys(("BatterSkinType", "ShellEdgeType", "SnaresType", "BeaterType", "Technique"), "0.0")
        model = f"{kind}_Studio"
    else:
        values = {"Damp": "0.0", "Tuning": "5.0"}
        model = _table()["models"][type_][0]
    sends = dict.fromkeys(("roomGain", "OHGain", "buzzSendTomGain", "buzzSendSnareGain"), "-10.0")
    return node(type_, node("ELEMENT", node("PARAMETERS", **values), referencedElementId=model, **sends), strip(), isEnabled="1")


def state():
    project = node(
        "PROJECT",
        strip(),
        node("OVERHEAD_BUS", strip()),
        node("ROOM_BUS", strip()),
        node("FX_BUS_LIST", strip(), strip()),
        node("BUS_LIST", strip()),
        *(slot(part, type_) for part, type_ in _DRUMS.items()),
        presetName="Caf\u00e9", drumRoomId="StudioIK", TomsLinked="1", SnareStickTypeL="2", SnaresBeatingAngleL="0.0",
    )  # fmt: skip
    notes = node("MIDI_MAP", node("Slot8RightKick", node("Beater", MIDINote="36")))
    gui = Node("GUIState", {"BPM": (4, struct.pack("<d", 120)), "Open": (2, b""), "Page": (1, struct.pack("<i", 4)), "None": (None, b"")})
    tree = b"".join(_node_bytes(node("SESSION_STATE", project, gui, notes))) + b"\0" * 60
    bank = b"CcnK" + struct.pack(">I", 152 + len(tree)) + b"FBCh" + bytes(144) + struct.pack(">I", len(tree))
    body = b"VstW" + bytes(12) + bank + tree + b"JUCEPrivateData"
    return EffectState(NAME, struct.pack("<II", len(body), 1) + body)


@pytest.fixture
def kit():
    return kit_of(state())


def test_keeps_what_it_does_not_change():
    before = state()
    kit = kit_of(before)
    assert kit.name == "Caf\u00e9"
    assert state_with(before, kit) == before
    kit["kick_diameter"] = 28
    after = state_with(before, kit)
    assert kit_of(after)["kick_diameter"] == 28
    grown = len(after.data) - len(before.data)
    for offset, form in ((0, "<I"), (28, ">I"), (180, ">I")):
        assert struct.unpack_from(form, after.data, offset)[0] - struct.unpack_from(form, before.data, offset)[0] == grown
    assert after.data.endswith(b"\0" * 60 + b"JUCEPrivateData")
    kit["kick_diameter"] = 22
    assert dict((name, kit[name]) for name in kit) == dict((name, kit_of(before)[name]) for name in kit_of(before))


def test_shows_values_as_modo_drum_does(kit):
    assert (kit["kick_diameter"], kit["kick_depth"], kit["snare_depth"], kit["floortom2_diameter"]) == (22, 18, 5, 19)
    assert (kit["kick_head_damp"], kit["kick_head_tuning"], kit["kick_head"], kit["kick_tom_buzz"]) == (50, 0, "Clear", 0)
    assert (kit["snare_left_stick"], kit["kick_volume"], kit["kick_output"]) == ("Teardrop Wood", 0, "Master")
    assert kit.notes == {"kick": {"Beater": 36}}


@pytest.mark.parametrize(
    ("name", "value", "kept"),
    [
        ("kick_head_tuning", -10, "0"),
        ("kick_head_damp", 25, "2.5"),
        ("snare_edge", "Rounded", "2"),
        ("snare_model", "Metal", "Snare_Metal"),
        ("cymbal5_model", "Crash17_IK", "Crash17_IK"),
        ("kick_volume", 6, "1.99526"),
        ("kick_volume", -math.inf, "0"),
        ("kick_output", "Bus 1", "1"),
        ("kick_output", "3-4", "100"),
        ("kick_output", "31-32", "114"),
        ("snare_eq3_type", "Hi Shelf", "3"),
        ("snare_left_angle", 90, "1.570796"),
        ("master_mute", True, "1"),
        ("bus1_pan", -1, "-1"),
        ("room_type", "Cathedral", "Cathedral"),
    ],
)
def test_keeps_values_as_modo_drum_does(kit, name, value, kept):
    kit[name] = value
    text = kit._knob(name).text()
    assert text == kept or float(text) == pytest.approx(float(kept), abs=1e-5)
    assert kit[name] == pytest.approx(value)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("kick_diameter", 40),
        ("kick_diameter", 20.5),
        ("kick_depth", 24),  # MODO DRUM has it, but bursts
        ("kick2_depth", 24),
        ("kick_head_damp", math.nan),
        ("kick_volume", 12),
        ("kick_model", "Nope"),
        ("kick_model", "Kick_Studio"),
        ("cymbal1_model", "Crash17_IK"),  # only another place has it
        ("kick_output", "Bus 2"),
        ("snare_eq1_gain", 1000000),
        ("snare_fx1", "Nope"),
        ("snare_edge", 1),
    ],
)
def test_refuses_what_modo_drum_does_not_have(kit, name, value):
    with pytest.raises(ValueError, match=name):
        kit[name] = value


def test_reads_a_kick_as_deep_as_it_is(kit):
    knob = kit._knob("kick_depth")
    knob.node[knob.key] = "10"
    assert kit["kick_depth"] == 24
    assert kit.parameters("kick_depth")[0].high == 23
    kit["kick_depth"] = 23
    assert float(knob.text()) == pytest.approx(10 * 11 / 12)


def test_refuses_other_types_and_names(kit):
    for name, value in (("kick_mute", 1), ("kick_volume", True), ("kick_volume", "loud")):
        with pytest.raises(TypeError, match=name):
            kit[name] = value
    for name in ("nope_volume", "kick_nope", "master_output", "snare_resonant_damp", "kick_fx1_gain"):
        with pytest.raises(KeyError):
            kit[name]
    with pytest.raises(ValueError, match="not MODO DRUM"):
        kit_of(EffectState("VST3i: Surge XT (x)", state().data))
    with pytest.raises(ValueError, match="not as expected"):
        kit_of(EffectState(NAME, state().data[:1000]))


def test_linked_toms_stay_the_same(kit):
    kit["tom3_diameter"] = 14
    kit["tom1_room"] = -20
    assert (kit["tom1_diameter"], kit["floortom2_diameter"], kit["floortom1_room"]) == (8, 20, -20)
    kit["tom2_volume"] = -6  # the mixer and the model are of each tom
    kit["tom2_model"] = "Metal"
    assert (kit["tom1_volume"], kit["tom1_model"]) == (0, "Studio")
    assert kit.toms_are_same()
    kit._knob("tom3_room").node["roomGain"] = "-20.000001907348633"  # MODO DRUM rounds some values
    assert kit.toms_are_same()
    kit["toms_linked"] = False
    kit["tom3_diameter"] = 12
    assert kit["tom1_diameter"] == 8
    assert not kit.toms_are_same()


def test_both_kicks_share_the_pedal(kit):
    assert kit["kick_beater"] == "Felt"  # a new MODO DRUM has it in the drums only
    kit["kick_beater"] = "Wood"
    assert kit["kick2_beater"] == "Wood"
    assert kit._project["KickBeaterType"] == "2"


def test_puts_effects_into_the_mixer(kit):
    kit["snare_fx2"] = "Comp76"
    assert kit["snare_fx2_on"] is True
    assert {p.name for p in kit.parameters("snare_fx2_")} == {
        f"snare_fx2_{knob}" for knob in ("on", "attack", "release", "ratio", "input", "output")
    }
    kit["snare_fx2_input"] = -20
    kit["snare_fx2"] = "Comp76"  # the same again changes nothing
    assert kit["snare_fx2_input"] == -20
    with pytest.raises(ValueError, match="steps of 1"):
        kit["snare_fx2_ratio"] = 1.5
    kit["snare_fx2"] = "None"
    assert "snare_fx2_on" not in kit


def test_spells_the_effects_it_changes_as_modo_drum_never_does(kit):
    knobs = kit._strip("kick").child("EFFECT", "PARAMETERS")
    for name, text in (("Band1Enable", "1"), ("Band2Enable", "1.00000000000000000000"), ("Band2Freq", "320.5")):
        knobs[name] = text
    untouched = dict(kit._strip("snare").child("EFFECT", "PARAMETERS").values)
    kit["kick_eq1_on"] = True
    assert knobs["Band1Enable"] == knobs["Band2Enable"] == "1." + 21 * "0"
    assert knobs["Band2Freq"] == "320.5" + 20 * "0"
    kit["kick_eq2_gain"] = 3
    assert knobs["Band2Gain"] == "3." + 21 * "0"
    knobs["Band3Enable"], knobs["Band3Process"] = "1", "0"  # a band switched off but still there
    assert kit["kick_eq3_on"] is False
    kit["kick_eq3_on"] = True
    assert kit["kick_eq3_on"] is True and float(knobs["Band3Process"]) == 1
    assert kit._strip("snare").child("EFFECT", "PARAMETERS").values == untouched
    kit["snare_fx1"] = "Comp"
    kit["snare_fx1_on"] = True
    comp = _children(kit._strip("snare"), "EFFECT_LIST")[0].child("PARAMETERS")
    assert all(len(comp[key].partition(".")[2]) == 21 for key in comp.values)


def test_every_setting_takes_back_its_value(kit):
    for effect in _table()["effects"]:
        if effect != "Equalizer":
            kit["kick_fx1"] = effect
            for parameter in kit.parameters("kick_fx1"):
                kit[parameter.name] = parameter.value
                for end in (parameter.low, parameter.high):
                    if end is not None:
                        kit[parameter.name] = end
                        assert kit[parameter.name] == pytest.approx(end, abs=1e-3)
    for parameter in kit.parameters("snare"):
        kit[parameter.name] = parameter.value


def write_kit(path, kit, **master):
    """Writes the .mdrp file MODO DRUM would, with values of the master's channel replaced."""

    def element(node):
        result = ElementTree.Element(node.type, {name: node[name] for name in node.values})
        result.extend(element(child) for child in node.children)
        return result

    root = element(kit._project)
    root.find("MIXER_CHANNEL").attrib.update(master)
    path.write_bytes(b'<?xml version="1.0" encoding="UTF-8"?>\r\n\r\n' + ElementTree.tostring(root, "utf-8") + b"\r\n\0")


def test_opens_kits_of_files(kit, tmp_path):
    path = tmp_path / "kit.mdrp"
    other = kit_of(state())
    other["snare_model"], other["snare_head_damp"], other["room_type"] = "Jazzy", 25, "Club"
    write_kit(path, other)
    opened = Kit.open(path)
    assert {name: opened[name] for name in opened} == {name: other[name] for name in other}
    notes = kit.notes
    kit.load(path)
    assert (kit.name, kit["snare_model"], kit.notes) == ("Caf\u00e9", "Jazzy", notes)


def test_refuses_files_that_are_not_whole(tmp_path):
    path = tmp_path / "kit.mdrp"
    for text in ('<MIXER presetName="x"/>', '<PROJECT presetName="x"/>'):
        path.write_text(text)
        with pytest.raises(ValueError, match="not a whole kit"):
            Kit.open(path)


@pytest.mark.parametrize("gain", ["1000000", "-1", "nan", "loud"])
def test_refuses_files_with_wild_values(kit, tmp_path, gain):
    write_kit(tmp_path / "kit.mdrp", kit, gain=gain)
    with pytest.raises(ValueError, match="kit.mdrp is damaged: its master_volume"):
        kit.load(tmp_path / "kit.mdrp")
    assert kit["master_volume"] == 0


def test_takes_files_a_little_out_of_range(tmp_path, kit):
    write_kit(tmp_path / "kit.mdrp", kit, gain="2.35")  # as in some kits MODO DRUM comes with
    assert Kit.open(tmp_path / "kit.mdrp")["master_volume"] == pytest.approx(7.42, abs=0.01)
