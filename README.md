# reabridge-kit

Tools for making music in REAPER, on top of [reabridge](../reabridge). reabridge does REAPER's basic
operations one by one; what puts several of them together, or knows about music, is here.

Install it together with reabridge, which is not on PyPI:

```sh
pip install "git+file:///path/to/reabridge#subdirectory=python" "git+file:///path/to/reabridge-kit"
```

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

## Development

`mise run setup` makes the environment in `.dev/`, and `mise run test` runs the tests.
