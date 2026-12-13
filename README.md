# reabridge-kit

Tools for making music in REAPER, on top of [reabridge](../reabridge). reabridge does REAPER's basic
operations one by one; what puts several of them together, or knows about music, is here.

Install it together with reabridge, which is not on PyPI:

```sh
pip install "git+file:///path/to/reabridge#subdirectory=python" "git+file:///path/to/reabridge-kit"
```

What it changes inside of a synthesizer depends on how that keeps its sound, which another version may do
differently. These were tried:

| | Version | With |
|---|---|---|
| Surge XT (VST3) | 1.3.4 | REAPER 7.86 on Linux and Windows |
| MODO DRUM (VST3) | 1.5.0 | REAPER 7.86 on Windows |

With another version, try it on a copy of your project first. MODO DRUM does not tell its version to
REAPER, so no warning is given. On Windows it is in the properties of `MODO DRUM.vst3`.

## Comparing two sounds hit by hit

For telling in numbers why one kick (or snare, or bass note) sounds heavier than another:

```python
from reabridge_kit import compare_hits, read_sound

mine = read_sound(await my_item.audio())       # what a reabridge AudioItem plays
reference = read_sound("/music/reference.wav")  # or a file
print(compare_hits(mine, reference))
```

`compare_hits` finds the hits of both sounds, pairs those that fall together, lines each pair up where
it begins, and measures the same stretch of both: peak, RMS, loudness, the level of each frequency band,
and the level of each moment after the hit. Every difference is the first sound minus the second,
with its range over the hits, so one that holds for every hit can be told from a chance one. A
pair is left out when another hit falls into the stretch; give a shorter `seconds` to keep more.

Read `hits` of the result first: when `find_hits` took something else for a hit, give it roughly
where the hits are (`near=`, from the notes of a MIDI item for example), and pass what it returns to
`compare_hits`.

Both sounds must begin at the same place of the music. They are compared as their files are: what the
track and the master do to them is not included, unless the file was rendered through them.

## Making sounds with Surge XT

REAPER shows only some of the knobs of the synthesizer [Surge XT](https://surge-synthesizer.github.io/),
and nothing of what modulates them. `reabridge_kit.surge_xt` changes its whole sound, called a
patch. It works with Surge XT 1.3 as it is distributed, and needs nothing built or switched on in it:

```python
from reabridge_kit.surge_xt import edit_patch

async with edit_patch(project, synth, "make a kick") as patch:  # synth is a reabridge Effect
    patch["a_osc1_type"] = "Sine"
    patch["a_env2_decay"] = -4                # 2 ** -4 seconds
    patch["a_env2_sustain"] = 0
    patch.route("feg", "a_osc1_pitch", 7)     # the filter envelope bends the pitch by 7 semitones
```

The block is one step of the undo history. To hear the change, play or render the project.

- `patch.parameters("a_osc1")` tells the parameters of a part: what they are called in Surge XT, their
  value, their range and how Surge XT shows it, the choices, and what can modulate them. Names begin
  with the scene (`a_`, `b_`) or the effect slot (`fx1_`), and those of an oscillator or effect depend
  on its type.
- `patch.route()`, `unroute()` and `routings()` deal with modulation, and `set_macro()` with the macros.
- `patch.set_lfo_shape("a_lfo0", ...)` draws what an LFO does, and `patch.lfo_shape()` reads it: a step
  sequence (`Steps`), a curve of segments (`MSEG`) or a program in Lua (`Formula`). `a_lfo0` to `a_lfo5`
  are the LFOs of a voice, which routings call `vlfo_1` to `vlfo_6`, and `a_lfo6` to `a_lfo11` those of
  the scene, `slfo_1` to `slfo_6`:

  ```python
  from reabridge_kit.surge_xt import MSEG, Segment, Steps

  patch.set_lfo_shape("a_lfo0", Steps((1, 0.5, 0, -0.5)))     # repeats, one step for each second / 2 ** rate
  patch.set_lfo_shape("a_lfo1", MSEG((Segment(0.01, 1), Segment(0.3, 0.2)), end=0))  # once: 1 to 0.2 to 0
  patch.route("vlfo_2", "a_osc1_pitch", 12)
  ```
- `patch.set_wavetable("a_osc1", ...)` gives an oscillator waves of your own, and `patch.wavetable()` reads
  them. `Wavetable.open(path)` opens a `.wt` or `.wav` file, such as those Surge XT comes with:

  ```python
  import numpy as np
  from reabridge_kit.surge_xt import Wavetable

  t = np.arange(2048) / 2048
  patch.set_wavetable("a_osc1", Wavetable(np.stack([np.sin(2 * np.pi * t), 1 - 2 * t]), "sine to saw"))
  patch["a_osc1_param0"] = 0.5  # Morph: halfway from the first wave to the last
  ```
- `patch.load(path)` takes over the sound of a `.fxp` file and `patch.save(path)` writes one. Those files
  are on the machine the program runs on. `Patch.open(path)` reads one without REAPER.
  Surge XT converts files that an older version saved, as are most it comes with, only when it loads them.
  So do not change such a patch in the block that loads it, which is refused, but in the next one.
- `read_patch(synth)` gives the patch without changing anything.

Surge XT does not check what it is given, so values out of range and modulation it does not have are
refused here.
For the Airwindows effect, which is many effects in one, names and ranges are right only for the first of them.

`parameters.json` holds what Surge XT's own Python module, surgepy, says of its parameters. For another
version of Surge XT, make it again with `tools/surge_xt_parameters.py`.

## Making drum kits with MODO DRUM

REAPER shows none of the knobs of [MODO DRUM](https://www.ikmultimedia.com/products/mododrum/).
`reabridge_kit.modo_drum` changes its drums, how they are played, the room and the mixer:

```python
from reabridge_kit.modo_drum import edit_kit

async with edit_kit(project, drums, "a lower kick") as kit:  # drums is a reabridge Effect
    kit["kick_model"] = "Metal"
    kit["kick_diameter"] = 26        # inches
    kit["kick_head_tuning"] = -3
    kit["kick_beater"] = "Felt"
    kit["kick_eq_on"] = kit["kick_eq1_on"] = True
    kit["kick_eq1_freq"] = 60
    kit["kick_eq1_gain"] = 4
    kit["snare_fx1"] = "Comp76"
    kit["kick_output"] = "3-4"       # channels of the plug-in, past the mixer's master
```

The block is one step of the undo history. Names and units are those of MODO DRUM's window.

- `kit.parameters("kick")` tells the settings of a part, or of all whose names begin so: their value, range,
  steps, unit and choices. `kit.parts` tells the parts: the drums, `toms` (the sticks, and whether the toms
  are linked), and the rest of the mixer: `overhead`, `room`, `fx1`, `fx2`, `bus1` and on, `master`.
- Each of the nine cymbals has models of its own: `cymbal1` the 16-inch crashes, `cymbal2` the 18-inch ones and
  so on. `kit.parameters("cymbal1_model")` tells them.
- `kit.notes` tells which MIDI note plays what.
- `kit.load(path)` takes over the kit of a `.mdrp` file, which MODO DRUM keeps in
  `Documents/IK Multimedia/MODO DRUM/PresetsGlobal`. `Kit.open(path)` reads one without REAPER. Both
  refuse a file with a part missing or a value far out of range.
- `read_kit(drums)` gives the kit without changing anything.

MODO DRUM plays the mixer's values however extreme they are, and can stay silent afterwards until it is
loaded again, so values out of range are refused here. It does not tell the ranges of its effects: they go only as far as
in the kits it comes with. The effect Chorus, saving `.mdrp` files and adding buses are not covered.

**A new MODO DRUM does not play all that it shows.** It leaves out knobs of the effects and equalizers that still
have the value it begins with, also when REAPER loads it again. Changing any knob of an effect here makes MODO
DRUM take all knobs of that one, so it may change more than that knob, and `kit.load` does so for the whole kit: the kit it
comes with gets about 7 dB louder. Effects that are not touched stay as they sound.

**Kicks are at most 23 inches deep here.** MODO DRUM goes to 24, but then lets out a very loud burst now and then
when it starts to play, so 24 is refused. Many of the kits that come with MODO DRUM have such a kick. `kit.load`
takes it as it is, so make it shallower afterwards.

**Toms that differ do not survive opening the project again.** While `toms_linked` is True, as in a new MODO DRUM,
a change to one tom goes to all. After setting it to False each tom can have its own head, shell and
sends to the room, but MODO DRUM itself makes them all the same when REAPER loads it again. Their model,
volume and the rest of the mixer are kept. Unlinking the toms and changing one in the same block makes two
steps of the undo history.

`table.json` holds what the kits that come with MODO DRUM use. Make it again with `tools/modo_drum_table.py`.

## Development

`mise run setup` makes the environment in `.dev/`, and `mise run test` runs the tests.
