"""init.fxp is Surge XT 1.3.4's initial patch, which its authors put under the CC0 license."""

import asyncio
import contextlib
import re
import struct
from pathlib import Path

import numpy as np
import pytest
import soundfile
from reabridge import EffectState, Error

from reabridge_kit.surge_xt import (
    MSEG,
    SOURCES,
    Formula,
    Patch,
    Routing,
    Segment,
    Steps,
    Wavetable,
    edit_patch,
    patch_of,
    read_patch,
    state_with,
)

INIT = Path(__file__).with_name("init.fxp")


@pytest.fixture
def patch():
    return Patch.open(INIT)


def test_saves_what_it_opened(patch, tmp_path):
    patch["a_osc1_type"] = "Sine"
    patch.name = "Kick \u00e9"
    patch.route("feg", "a_osc1_pitch", 7)
    patch.save(tmp_path / "kick.fxp")
    again = Patch.open(tmp_path / "kick.fxp")
    assert again == patch and again.name == "Kick \u00e9"
    assert again != Patch.open(INIT)
    with pytest.raises(FileExistsError):
        patch.save(tmp_path / "kick.fxp")


def test_tells_and_sets_parameters(patch):
    pitch = patch.parameter("a_osc1_pitch")
    assert (pitch.label, pitch.value, pitch.min, pitch.max, pitch.extended, pitch.active) == ("A Osc 1 Pitch", 0, -7, 7, False, None)
    assert patch.parameter("b_osc1_pitch").label == "B Osc 1 Pitch"
    assert patch["a_osc1_type"] == "Classic" and "Sine" in patch.parameter("a_osc1_type").choices
    patch["a_osc1_pitch"] = 3.5
    patch.set("a_osc1_pitch", extended=True)
    assert patch["a_osc1_pitch"] == 3.5 and patch.parameter("a_osc1_pitch").extended
    patch.set("a_lfo0_rate", 2, synced=True, active=False)
    rate = patch.parameter("a_lfo0_rate")
    assert (rate.value, rate.synced, rate.active) == (2, True, False)
    names = [p.name for p in patch.parameters()]
    assert len(names) == len(set(names)) > 500


@pytest.mark.parametrize(
    ("name", "value", "problem"),
    [
        ("a_osc1_pitch", 7.1, "from -7.0 to 7.0"),
        ("a_osc1_pitch", float("nan"), "from -7.0 to 7.0"),
        ("a_osc1_pitch", "high", "must be one of"),
        ("a_osc1_octave", 0.5, "a whole number"),
        ("a_osc1_type", "Sinus", "'Sine'"),
        ("a_osc9_pitch", 1, "no parameter"),
        ("a_osc1_param7", 1, "no parameter"),
        ("fx1_p0", 1, "no parameter"),  # the effect is off
        ("modrouting", 1, "no parameter"),
    ],
)
def test_refuses_what_surge_xt_would_not_take(patch, name, value, problem):
    with pytest.raises(ValueError, match=re.escape(problem)):
        patch[name] = value
    assert patch == Patch.open(INIT)


def test_a_type_brings_its_own_parameters(patch):
    assert [p.name for p in patch.parameters("fx1_")] == ["fx1_type"]
    patch["fx1_type"] = "Delay"
    parameters = {p.label: p for p in patch.parameters("fx1_")}
    assert parameters["FX A1 Mix"].value == 0.5 and parameters["FX A1 Left"].synced is False
    patch["fx1_p0"] = -1
    patch["fx1_type"] = "Delay"  # the type it has
    assert patch["fx1_p0"] == -1
    patch["fx1_type"] = "Off"
    assert patch == Patch.open(INIT)

    patch.route("feg", "a_osc1_param1", 0.5)
    patch.route("feg", "a_osc1_pitch", 1)
    patch["a_osc1_type"] = "Sine"
    assert patch.parameter("a_osc1_param1").label == "A Osc 1 Feedback"
    assert [r.target for r in patch.routings()] == ["a_osc1_pitch"]


def test_routes_sources_to_parameters(patch):
    patch.route("feg", "a_osc1_pitch", 7)
    patch.route("vlfo_1", "a_osc1_pitch", 1)
    patch.route("vlfo_1", "a_osc1_pitch", 2, output=2)
    patch.route("feg", "a_osc1_pitch", -5, muted=True)
    patch.route("mw", "volume", -10, scene="b")
    assert patch.routings() == [
        Routing("mw", "volume", -10, scene="b"),
        Routing("feg", "a_osc1_pitch", -5, muted=True),
        Routing("vlfo_1", "a_osc1_pitch", 1),
        Routing("vlfo_1", "a_osc1_pitch", 2, output=2),
    ]
    patch.unroute("vlfo_1", "a_osc1_pitch")
    with pytest.raises(ValueError, match="does not modulate"):
        patch.unroute("vlfo_1", "a_osc1_pitch")
    assert len(patch.routings()) == 3


@pytest.mark.parametrize(
    ("arguments", "options", "problem"),
    [
        (("lfo", "a_osc1_pitch", 1), {}, "no source"),
        (("off", "a_osc1_pitch", 1), {}, "no source"),
        (("feg", "a_osc1_type", 1), {}, "nothing can"),
        (("feg", "volume", -1), {}, "what can is"),  # one envelope for each voice, one volume for all
        (("feg", "a_env2_decay", 1), {}, "what can is"),
        (("feg", "a_osc1_pitch", 15), {}, "extended=True"),
        (("feg", "a_osc1_pitch", 0), {}, "not 0"),
        (("feg", "a_osc1_pitch", 1), {"output": 1}, "from 0 to 0"),
        (("vlfo_1", "a_osc1_pitch", 1), {"output": 3}, "from 0 to 2"),
        (("feg", "a_osc1_pitch", 1), {"scene": "b"}, "must be 'a'"),
    ],
)
def test_refuses_routings_surge_xt_does_not_have(patch, arguments, options, problem):
    with pytest.raises(ValueError, match=re.escape(problem)):
        patch.route(*arguments, **options)
    assert patch.routings() == []


SHAPES = [
    Steps(tuple(i / 16 for i in range(16)), loop=(12, 3), restarts_amp=frozenset({0, 2}), restarts_filter=frozenset({2, 15})),
    MSEG((Segment(1, 0), Segment(0, 1, "Bezier", -0.5, 0.25, restarts_amp=True), Segment(0.5, -1)), end=1, loop=(0, 1), until_release=True),
    MSEG((Segment(0.25, 0, "S-Curve"), Segment(0.75, 1, "Brownian Bridge", deform=False, invert_deform=True)), one_cycle=True),
    Formula("-- caf\u00e9\nfunction process(state)\n    state.output = 0.5\n    return state\nend"),
]


@pytest.mark.parametrize("shape", SHAPES)
def test_draws_lfos(patch, shape):
    assert patch.lfo_shape("a_lfo0") is None
    patch.set_lfo_shape("a_lfo0", Steps((1,)))
    patch.set_lfo_shape("b_lfo5", Steps((-1, 1)))
    patch.set_lfo_shape("a_lfo0", shape)
    again = Patch(patch.to_bytes())
    assert again.lfo_shape("a_lfo0") == shape and again == patch
    assert again.lfo_shape("b_lfo5").values[:3] == (-1, 1, 0) and again.lfo_shape("b_lfo5").loop == (0, 1)
    patch["a_lfo0_shape"] = "Sine"
    assert patch.lfo_shape("a_lfo0") is None and patch != again


@pytest.mark.parametrize(
    ("lfo", "shape", "problem"),
    [
        ("a_lfo12", Steps((1,)), "no parameter"),
        ("a_lfo0", Steps(()), "from 1 to 16"),
        ("a_lfo0", Steps((0,) * 17), "from 1 to 16"),
        ("a_lfo0", Steps((1.5,)), "from -1 to 1"),
        ("a_lfo0", Steps((1,), loop=(0, 16)), "from 0 to 15"),
        ("a_lfo0", Steps((1,), restarts_amp=frozenset({16})), "from 0 to 15"),
        ("a_lfo6", Steps((1,), restarts_amp=frozenset({0})), "scene"),
        ("a_lfo0", MSEG(()), "from 1 to 128"),
        ("a_lfo0", MSEG((Segment(1, 0),) * 129), "from 1 to 128"),
        ("a_lfo0", MSEG((Segment(0, 0),)), "more than 0"),
        ("a_lfo0", MSEG((Segment(0, 0), Segment(1, 0)), loop=(0, 0)), "more than 0"),
        ("a_lfo0", MSEG((Segment(-1, 0), Segment(2, 0))), "at least 0"),
        ("a_lfo0", MSEG((Segment(float("nan"), 0),)), "at least 0"),
        ("a_lfo0", MSEG((Segment(1, 2),)), "from -1 to 1"),
        ("a_lfo0", MSEG((Segment(1, 0),), end=-2), "from -1 to 1"),
        ("a_lfo0", MSEG((Segment(1, 0, "Spike"),)), "'Linear'"),
        ("a_lfo0", MSEG((Segment(1, 0),), loop=(0, 1)), "from 0 to 0"),
        ("a_lfo0", MSEG((Segment(1, 0),), until_release=True), "needs a loop"),
        ("a_lfo0", MSEG((Segment(0.5, 0),), one_cycle=True), "add up to 1"),
        ("a_lfo0", MSEG((Segment(1, 0),), loop=(0, 0), one_cycle=True), "no loop"),
        ("a_lfo6", MSEG((Segment(1, 0, restarts_filter=True),)), "scene"),
        ("a_lfo0", Formula("state.output = 1"), "function process"),
    ],
)
def test_refuses_lfo_shapes_surge_xt_would_fail_on(patch, lfo, shape, problem):
    with pytest.raises(ValueError, match=re.escape(problem)):
        patch.set_lfo_shape(lfo, shape)
    assert patch == Patch.open(INIT)


SINE = np.sin(2 * np.pi * np.arange(64) / 64)


def test_gives_oscillators_wavetables(patch):
    waves = Wavetable(np.round([SINE * 16384, -SINE * 8192]) / 16384, "two sines")
    assert patch.wavetable("a_osc1") is None
    patch.set_wavetable("a_osc1", waves)
    assert patch["a_osc1_type"] == "Wavetable" and patch.wavetable("a_osc1") == waves
    patch["b_osc3_type"] = "Window"
    assert patch.wavetable("b_osc3") is None
    once = Wavetable(np.zeros((4, 8)), "silence", one_shot=True)
    patch.set_wavetable("b_osc3", once)
    again = Patch(patch.to_bytes())
    assert again == patch and again["b_osc3_type"] == "Window"
    assert again.wavetable("a_osc1") == waves and again.wavetable("b_osc3") == once
    patch["a_osc1_type"] = "Sine"
    assert patch.wavetable("a_osc1") is None and patch.wavetable("b_osc3") == once
    with pytest.raises(ValueError, match="no parameter"):
        patch.set_wavetable("a_osc4", waves)


@pytest.mark.parametrize(
    ("frames", "one_shot", "problem"),
    [
        (np.zeros((1, 100)), False, "power of 2"),
        (np.zeros((1, 8192)), False, "power of 2"),
        (np.zeros((513, 2)), False, "from 1 to 512"),
        (np.zeros((0, 2)), False, "from 1 to 512"),
        (np.zeros((3, 64)), True, "at least 4"),
        (np.full((1, 64), np.nan), False, "from -1 to 1"),
        (np.full((1, 64), 2.5), False, "from -1 to 1"),
        (np.zeros((2, 2, 2)), False, "rows"),
    ],
)
def test_refuses_wavetables_surge_xt_would_fail_on(frames, one_shot, problem):
    with pytest.raises(ValueError, match=problem):
        Wavetable(frames, one_shot=one_shot)


def test_opens_wavetable_files(tmp_path):
    (tmp_path / "a.wt").write_bytes(struct.pack("<4sIHH", b"vawt", 64, 2, 0) + np.tile(SINE, 2).astype("<f4").tobytes())
    table = Wavetable.open(tmp_path / "a.wt")
    assert table.name == "a" and table.frames.shape == (2, 64) and np.allclose(table.frames[1], SINE)

    sound = tmp_path / "b.wav"
    soundfile.write(sound, np.tile(SINE, 8), 48000, subtype="FLOAT")
    table = Wavetable.open(sound, size=64)
    assert table.frames.shape == (8, 64) and not table.one_shot and np.allclose(table.frames[7], SINE)
    assert Wavetable.open(sound).one_shot and not Wavetable.open(sound).frames[-3:].any()
    sound.write_bytes(sound.read_bytes() + b"clm " + struct.pack("<I", 7) + b"<!>0064" + bytes(1))
    assert Wavetable.open(sound).frames.shape == (8, 64)


def test_sets_macros(patch):
    patch.set_macro(2, value=0.25, label="Punch", bipolar=True)
    macro = patch.macros()[1]
    assert (macro.value, macro.label, macro.bipolar) == (0.25, "Punch", True)
    assert "macro_2" in SOURCES and len(patch.macros()) == 8
    for bad in ({"value": 2}, {"label": "x" * 20}):
        with pytest.raises(ValueError):
            patch.set_macro(1, **bad)


def test_keeps_characters_xml_does_not_allow(patch):
    patch.set_macro(1, label="LABEL")
    data = patch.to_bytes()
    # Both are in patches Surge XT comes with: a reference to a control character, and Latin-1.
    for odd in (b"a&#x10;", b"a\xe9"):
        size = int.from_bytes(data[4:8], "little") + len(odd) - len(b"LABEL")
        odd_data = data[:4] + size.to_bytes(4, "little") + data[8:].replace(b"LABEL", odd)
        again = Patch(odd_data)
        assert again["a_osc1_type"] == "Classic" and again.to_bytes() == odd_data


def test_only_carries_patches_of_other_formats(patch, tmp_path):
    patch._root.set("revision", "20")
    patch.save(tmp_path / "old.fxp")
    old = Patch.open(tmp_path / "old.fxp")
    assert old == patch and old != Patch.open(INIT)
    for use in (lambda: old["a_osc1_type"], lambda: old.route("feg", "a_osc1_pitch", 7), old.routings, old.parameters):
        with pytest.raises(ValueError, match="format 20"):
            use()
    now = Patch.open(INIT)
    now.load(old)
    assert now == old


def wrapped(patch, effect="VST3i: Surge XT (Surge Synth Team) (2->6ch)"):
    """As REAPER gives the state of Surge XT."""
    inner = patch.to_bytes() + bytes(16) + b"JUCEPrivateData"
    return EffectState(effect, len(inner).to_bytes(4, "little") + b"\1\0\0\0" + inner + bytes(8))


def test_works_on_the_state_of_the_effect(patch):
    state = wrapped(patch)
    assert patch_of(state) == patch
    other = Patch.open(INIT)
    other["a_osc1_type"] = "Sine"
    assert state_with(state, other) == wrapped(other)
    with pytest.raises(ValueError, match="is not Surge XT"):
        patch_of(wrapped(patch, "VST3i: Vital (Vital Audio)"))
    with pytest.raises(ValueError, match="not a patch"):
        patch_of(EffectState(state.effect, bytes(100)))


def test_loading_a_sound_keeps_the_settings_of_the_effect(patch, tmp_path):
    patch._root.find("dawExtraState").set("populated", "1")
    other = Patch.open(INIT)
    other["a_osc1_type"] = "Sine"
    other.save(tmp_path / "sine.fxp")
    patch.load(tmp_path / "sine.fxp")
    assert patch["a_osc1_type"] == "Sine" and patch._root.find("dawExtraState").get("populated") == "1"
    patch["a_osc1_type"] = "Classic"
    assert other["a_osc1_type"] == "Sine"


def test_refuses_other_files(tmp_path):
    for data in (b"", b"CcnK" + bytes(100), INIT.read_bytes()[:500]):
        (tmp_path / "x.fxp").write_bytes(data)
        with pytest.raises(ValueError, match="not a patch"):
            Patch.open(tmp_path / "x.fxp")


class FakeSurge:
    """An effect, and the project it is in."""

    def __init__(self, patch):
        self.now = wrapped(patch)
        self.steps = []

    async def state(self):
        return self.now

    @contextlib.asynccontextmanager
    async def edit(self, name):
        yield self
        self.steps.append(name)

    def change_state(self, effect, change):
        self.now = change(self.now)


def test_edits_the_patch_of_the_effect(patch):
    async def test():
        surge = FakeSurge(patch)
        async with edit_patch(surge, surge, "kick") as changing:
            changing["a_osc1_type"] = "Sine"
            assert (await read_patch(surge))["a_osc1_type"] == "Classic"
        assert (await read_patch(surge))["a_osc1_type"] == "Sine" and surge.steps == ["kick"]

        with pytest.raises(ValueError, match="from -7.0 to 7.0"):
            async with edit_patch(surge, surge, "wrong") as changing:
                changing["a_osc1_type"] = "Classic"
                changing["a_osc1_pitch"] = 50
        with pytest.raises(Error, match="changed elsewhere"):
            async with edit_patch(surge, surge, "late") as changing:
                changing["a_osc1_type"] = "Classic"
                surge.now = wrapped(patch)
        assert surge.now == wrapped(patch) and surge.steps == ["kick"]

    asyncio.run(test())


@pytest.mark.parametrize(("value", "taken"), [("nan", False), ("-inf", False), ("1.0e+16", True)])
def test_refuses_files_with_broken_numbers(tmp_path, value, taken):
    # Values out of range are in many of the patches Surge XT comes with.
    data, old = INIT.read_bytes(), b'<a_osc1_pitch type="2" value="0.00000000000000"'
    assert data.count(old) == 1
    path = tmp_path / "broken.fxp"
    path.write_bytes(data.replace(old, old.replace(b"0.00000000000000", value.ljust(16).encode())))
    if taken:
        assert Patch.open(path)["a_osc1_pitch"] == 1e16
    else:
        with pytest.raises(ValueError, match="broken.fxp is damaged: the value of its a_osc1_pitch"):
            Patch.open(path)
