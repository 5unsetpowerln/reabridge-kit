import math
import struct
from xml.etree import ElementTree

import pytest
from reabridge import EffectState

from reabridge_kit._juce import Node, from_base64, to_base64
from reabridge_kit._settings import Number, Switch
from reabridge_kit.modo_bass import Bass, Control, bass_of, state_with
from reabridge_kit.modo_bass.bass import (
    _AMPS,
    _CONTROLS,
    _DOUBLE,
    _DOUBLE_SETTINGS,
    _ELECTRIC,
    _ELECTRIC_SETTINGS,
    _FIRST,
    _LAST,
    _STOMPS,
    meaning,
)

NAME = "VST3i: MODO BASS 2 (IK Multimedia)"


def kept(tree, garbage=b""):
    return to_base64(tree.to_bytes() + garbage)


def app_state(garbage=b"", is_preset=False):
    root = Node("AppState", {})
    for table in (_FIRST, _ELECTRIC_SETTINGS, _DOUBLE_SETTINGS, _LAST):
        for name, (key, kind) in table.items():
            number = isinstance(kind, Number) or not hasattr(kind, "choices") and not isinstance(kind, Switch)
            root[key] = "1.0" if number else "0" if isinstance(kind, Switch) else kind.write(name, kind.choices[0])
    root["VelocityScaler"], root["NumStrings"], root["StringA4Ref"], root["DBStringA4Ref"] = "0.0", "0", "440.0", "440.0"
    root["PluckPositionSlap"], root["_name"] = "5.0", "Caf\u00e9"
    for i, type_ in enumerate(("CompState", "DistortionState", "DelayState", "EnvFilterState")):
        tree = Node(type_, {})
        for name, (key, kind, first) in next(gear for gear in _STOMPS.values() if gear.type == type_).knobs.items():
            if not (name == "mix" and is_preset):
                tree[key] = kind.write(name, first)
        root[f"Stomp{i}"], root[f"Stomp{i}IsOn"] = kept(tree, garbage), "0"
    amp = Node("AmpSSState", {})
    for name, (key, kind, first) in _AMPS["Solid State"].knobs.items():
        amp[key] = kind.write(name, first)
    root["AmpNode"] = kept(amp, garbage)
    return root


def state(garbage=b""):
    root = app_state(garbage)
    controls = Node("ControlsState", {})
    for key, types, latches in _CONTROLS.values():
        tree = Node("Control", {})
        tree["Type"] = types[-1]
        tree["ValueCC"], tree["ValueKS"] = "7", "29"
        if latches:
            tree["Latch"] = "0"
        controls[key] = kept(tree, garbage)
    controls["SlideRange"], controls["VibratoRate"] = "2.0", "240.0"
    root["ControlsSettings"] = kept(controls, garbage)
    root.values["_preset_name"] = (None, b"")
    tree = root.to_bytes()
    bank = b"CcnK" + struct.pack(">I", 152 + len(tree)) + b"FBCh" + bytes(144) + struct.pack(">I", len(tree))
    body = b"VstW" + bytes(12) + bank + tree + b"JUCEPrivateData"
    return EffectState(NAME, struct.pack("<II", len(body), 1) + body)


def preset(path, **changes):
    root = app_state(is_preset=True)
    del root.values["VelocityScaler"]
    root.values |= {key: (5, text.encode() + b"\0") for key, text in changes.items()}
    element = ElementTree.Element("AppState", {key: root[key] for key in root.values})
    path.write_bytes(ElementTree.tostring(element))
    return path


@pytest.fixture
def bass():
    return bass_of(state())


def test_base_64_of_juce():
    assert to_base64(b"CompState") == "9.C8VavMEcgQWY"
    for data in (b"", b"a", bytes(range(256))):
        assert from_base64(to_base64(data)) == data
    with pytest.raises(ValueError):
        from_base64("abc")


def test_keeps_what_it_does_not_change(bass):
    assert state_with(state(), bass) == state()
    bass["muting"] = 25
    after = state_with(state(), bass)
    assert bass_of(after)["muting"] == 25
    assert after.data.endswith(b"JUCEPrivateData")
    bass["muting"] = bass_of(state())["muting"]
    assert state_with(state(), bass) == state()


def test_pieces_of_memory_mean_nothing():
    assert state(b"\x07piece") != state(b"another\x80")
    assert meaning(state(b"\x07piece")) == meaning(state(b"another\x80")) == state()


def test_every_setting_takes_what_it_tells(bass):
    for model in ("Metal Bass", "Horn Bass", "Rockabilly"):
        bass["model"] = model
        for circuit in bass.parameters():
            for value in circuit.choices or ([True, False] if circuit.low is None else [circuit.low, circuit.high]):
                if circuit.name != "model":
                    bass[circuit.name] = value
                    assert bass[circuit.name] == pytest.approx(value), circuit.name


def test_refuses_what_the_window_does_not_have(bass):
    for name, value in {"muting": 101, "tone": math.nan, "strings": 4.5, "model": "Bass", "amp": "Comp", "volume": 1}.items():
        with pytest.raises(ValueError):
            bass[name] = value
    for name, value in (("muting", True), ("let_ring", 1), ("muting", "10")):
        with pytest.raises(TypeError):
            bass[name] = value
    for model in ("Flame Bass", "Punk Bass"):  # ignores it, as rendered
        bass["model"] = model
        assert "tone" not in bass
        with pytest.raises(KeyError, match="use treble"):
            bass["tone"] = 2
    with pytest.raises(KeyError, match="electric"):
        bass["mic_x"]
    bass["model"] = "Studio Upright"
    with pytest.raises(KeyError, match="double"):
        bass["neck_volume"] = 3


def test_shows_the_scales_of_the_window(bass):
    bass["stomp2_volume"], bass["stomp4_freq"], bass["vibrato_rate"], bass["volume"], bass["strings"] = -10, 5000, 4, -18, 6
    root = bass._root
    assert float(Node.from_bytes(from_base64(root["Stomp1"]))[0]["Volume"]) == 5
    assert float(Node.from_bytes(from_base64(root["Stomp3"]))[0]["Freq"]) == pytest.approx(10)
    assert float(Node.from_bytes(from_base64(root["ControlsSettings"]))[0]["VibratoRate"]) == 240
    assert float(root["MasterGain"]) == pytest.approx(0.5, abs=2e-3)
    assert root["NumStrings"] == "2"


def test_a_pickup_is_not_left_at_a_0_that_is_overlooked(bass):
    bass["neck_volume"] = 0
    assert float(bass._root["ElecNeckVolume"]) == 0.01
    assert bass["neck_volume"] == 0


def test_a_model_brings_its_own_pickups(bass):
    for model in (*_ELECTRIC, *_DOUBLE):
        bass["model"] = model
        assert bass.is_double == (model in _DOUBLE)
    bass["model"] = "Bass Man 5"
    assert (bass["strings"], bass["circuit"], bass["bridge_on"], bass["neck_on"]) == (5, "Active", True, False)
    assert bass["bridge_pickup"] == "Bass Man 5 HB"
    bass["bridge_pickup"] = "Alm SC"
    assert bass["bridge_pickup"] == "Alm SC"


def test_changing_the_gear(bass):
    bass["stomp1_comp"] = 7
    bass["stomp1"] = "Comp"  # what it is already
    assert bass["stomp1_comp"] == 7
    bass["stomp1"] = "Graphic EQ"
    assert "stomp1_comp" not in bass
    assert bass["stomp1_eq_4500"] == 0
    assert [parameter.name for parameter in bass.parameters("stomp1")] == [
        "stomp1_on", *(f"stomp1_eq_{hz}" for hz in (50, 120, 400, 500, 800, 1200, 4500, 10000)), "stomp1_gain", "stomp1"
    ]  # fmt: skip


def test_controls(bass):
    assert bass.controls["harmonics"] == Control("KS", 29)
    bass.assign("harmonics", Control("CC", 20, latch=True))
    bass.assign("slide", Control("PW"))
    again = bass_of(state_with(state(), bass))
    assert again.controls["harmonics"] == Control("CC", 20, latch=True)
    assert again.controls["slide"] == Control("PW")
    for name, control in (
        ("harmonics", Control("PW")),
        ("harmonics", Control("CC", 120)),
        ("slide", Control("PW", 3)),
        ("finger", Control("KS", 3, latch=True)),
    ):
        with pytest.raises(ValueError):
            bass.assign(name, control)
    with pytest.raises(TypeError):
        bass.assign("harmonics", Control("KS"))
    with pytest.raises(KeyError):
        bass.assign("solo", Control("Off"))


def test_presets(bass, tmp_path):
    bass["velocity"], bass["slide_range"] = 0.5, 12
    bass.load(preset(tmp_path / "a.mb2", BassModel="Horn Bass", ElecTone="0.0", Muting="20.0"))
    assert (bass["model"], bass["tone"], bass["muting"]) == ("Horn Bass", 0, 20)
    assert float(bass._root["ElecTone"]) == 0.01
    assert (bass["velocity"], bass["slide_range"], bass["stomp2_mix"]) == (0.5, 12, 100)
    assert "velocity" not in Bass.open(tmp_path / "a.mb2")
    with pytest.raises(ValueError):
        state_with(state(), Bass.open(tmp_path / "a.mb2"))


@pytest.mark.parametrize(
    "changes",
    [{"Muting": "300"}, {"BassModel": "Nope"}, {"Stomp0": kept(Node("Nope", {}))}, {"Stomp0": "x"}, {"ElecTone": "loud"}],
)
def test_damaged_presets_are_refused(tmp_path, changes):
    with pytest.raises(ValueError):
        Bass.open(preset(tmp_path / "b.mb2", **changes))


def test_other_files_and_effects_are_refused(tmp_path):
    for text in ("no xml", "<PROJECT/>", "<AppState/>"):
        (tmp_path / "c.mb2").write_text(text)
        with pytest.raises(ValueError):
            Bass.open(tmp_path / "c.mb2")
    with pytest.raises(ValueError, match="not MODO BASS 2"):
        bass_of(EffectState("VST3i: MODO DRUM (x)", state().data))
    with pytest.raises(ValueError, match="too new"):
        bass_of(EffectState(NAME, state().data[:1000]))
