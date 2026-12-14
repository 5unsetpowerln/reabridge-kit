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
| MODO BASS 2 (VST3) | 2.0.5 | REAPER 7.86 on Windows |
| Ample Guitar SC (VST3) | 4.1.0 | REAPER 7.86 on Windows |
| AmpliTube 5 (VST3) | 5.11.0 | REAPER 7.86 on Windows |

With another version, try it on a copy of your project first. MODO DRUM, MODO BASS 2, Ample Guitar SC and
AmpliTube 5 do not tell their version to REAPER, so no warning is given. On Windows it is in the properties of their
`.vst3` files.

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

### Sounds that differ each time

MODO DRUM has several versions of each hit and plays them in turn: five of a kick or tom and ten of a
snare, up to 2 dB apart. So the same note does not always sound the same, and a single render may make the
worse setting look better. Judge them by several takes:

```python
from reabridge_kit import compare_takes, render_takes

takes = await render_takes(project, "C:/Temp", 5)  # loads the instruments once and renders five times
result = compare_takes(takes, reference, near=times_of_the_notes)
print(result)
```

It gives the mean difference of the takes from the reference, how far a single take strays from it
(`deviation`), and how sure the mean is (`error`). Two settings differ when their means do by clearly
more than their errors. `strays` lists loud sounds that only some of the takes have, such
as the pops some settings produce now and then, or that all have where no hit is.

Use `render_takes` rather than `project.render()` again and again: MODO DRUM begins with its first version
whenever it is loaded, so that gives exactly the same sound once more. Five takes give each note of a kick
every version, and ten each of a snare; more only repeat them. Takes are the same from the beginning
when a drum has as many notes as it has versions, or a multiple of that; every version is in each then.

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
- The stroke `Catch` of cymbals 1 to 6 stops them by hand, nearly to silence within one second. Play it with a
  velocity of 1. A harder one stops them no better, and adds a sound of its own, at 100 about as loud as a
  hit. One model does not stop at any velocity, `Crash18_IK` of `cymbal2`: choose another to catch it.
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

## Making bass sounds with MODO BASS 2

REAPER shows none of the knobs of [MODO BASS 2](https://www.ikmultimedia.com/products/modobass2/) either.
`reabridge_kit.modo_bass` changes the instrument, how it is played, its strings and pickups, the amplifier and the pedals:

```python
from reabridge_kit.modo_bass import edit_bass

async with edit_bass(project, synth, "a picked metal bass") as bass:  # synth is a reabridge Effect
    bass["model"] = "Metal Bass"     # with its own pickups, circuit, strings and fingerboard
    bass["play_style"] = "PICK"
    bass["pluck_position"] = 4       # inches from the bridge
    bass["muting"] = 15
    bass["amp"] = "Tube"
    bass["amp_gain"] = 6
    bass["stomp1"] = "Distortion"
    bass["stomp1_on"] = True
    bass["stomp1_drive"] = 3
```

The block is one step of the undo history. Names, choices and units are those of MODO BASS 2's window.

- `bass.parameters()` tells the settings: their value, range, steps, unit and choices, or those whose names begin with
  `bass.parameters("string")`. They depend on the model: the double basses, `Studio Upright` and `Rockabilly`, have
  microphones instead of pickups, and some settings that differ. Those of the amplifier (`amp_...`) and the four pedals
  (`stomp1_...` to `stomp4_...`) depend on what `amp` and `stomp1` are.
- Setting `model` also sets what belongs to that instrument, so set the model first. `tone` works while
  `circuit` is `Passive`, and only on half of the instruments: on others MODO BASS 2 ignores it, though its window
  shows the knob, so `tone` is none of their settings. `bass`, `middle` and `treble` while it is `Active`.
- `bass.controls` tells what plays the articulations, such as the key to hold for `harmonics` or `ghost_mode`, and
  `bass.assign("harmonics", Control("KS", 29))` changes that. `KS` is a key and `CC` a controller.
- `bass.load(path)` takes over a `.mb2` file, which MODO BASS 2 keeps in `Documents/IK Multimedia/MODO BASS 2/Presets`.
  `Bass.open(path)` reads one without REAPER.
- `read_bass(synth)` gives the bass without changing anything.

**MODO BASS 2 sounds an octave lower than the notes.** The lowest string of a bass with 4 strings, 41 Hz, is the MIDI
note 40, and with 5 or 6 strings it is 35. Lower notes are keys for articulations.

**Slides by pitch bend.** MODO BASS 2 slides with the pitch wheel, as far as `slide_range` says, from 1 to 24 semitones.
Write the way there as a short ramp: one of 45 milliseconds arrives within about 80, while a bend that comes in one jump
takes up to a second.

```python
edit.change_controllers(item, lambda _: [
    Controller(0, "pitch bend", -2400, shape="linear"),  # with a slide_range of 2, 0.6 semitones below the first note
    Controller(0.15, "pitch bend", 0),
])
```

When REAPER loads MODO BASS 2, it overlooks a pickup volume or `tone` of 0 and plays as at 10. So 0 is kept as 0.01
here, which sounds like 0. One set to 0 in the window is not mended.

The patterns, and saving `.mb2` files, are not covered.

## Playing the electric guitar of Ample Guitar SC

[Ample Guitar SC](https://www.amplesound.net/) shows REAPER half of its settings, under names of its own.
`reabridge_kit.ample_guitar` changes all of the guitar, how it is played, its amplifier and its effects by the names of
its window, and writes what its riffer and strummer play, where it can be edited by hand afterwards:

```python
from reabridge_kit.ample_guitar import edit_guitar

async with edit_guitar(project, synth, "a crunchy bridge pickup") as guitar:  # synth is a reabridge Effect
    guitar["pickups"] = "Bridge"
    guitar["amp"] = "Lead 800"       # with the cabinet the window puts under it
    guitar["amp_preamp"] = 6
    guitar["cabinet_mic1"] = "Rib121"
    guitar["doubling"] = True
    guitar["eq1_on"] = True
    guitar["eq1_type"] = "Low Cut"
    guitar["eq1_frequency"] = 90
    guitar["reverb_type"] = "Room"
```

The block is one step of the undo history.

- `guitar.parameters()` tells the settings: their value, range, steps, unit and choices, or those whose names begin with
  `guitar.parameters("vibrato")`. Those of the amplifier (`amp_...`) depend on `amp`. On `Metal Treble` and
  `Metal Double` only the knobs of the channel in `amp_channel` are heard.
- The effects are the compressor, an equalizer with 8 bands (`eq1_...`), a delay with 6 taps (`delay1_...`) and the
  reverb, each with a switch such as `reverb_on`. `effects_on` switches all of them. The time of a tap is a number of
  `delay_grid`, where `1/8T` is a triplet and `1/8D` is dotted.
- `guitar.load(path)` takes over a file that Ample Guitar SC keeps in `Documents/Ample Sound`: a whole sound
  (`.agscstate`), an amplifier (`.gamp`), an effect (`.fxcompstate`, `.fxeqstate`, `.fxechostate`, `.fxreverbstate`)
  or the 24 chords of the strummer (`.chords`). `guitar.save(path)` writes one, which the window lists if it is in the
  folder of its kind.
- `cabinet_mic1_solo` and the like, `cabinet_mute` and `cabinet_solo` change the mutes of the four sources as the
  buttons do. The end of the last solo ends all the mutes.
- `guitar.set_controller(20, "cabinet_volume")` lets the MIDI controller 20 move a setting from one end to the other,
  and `guitar.controllers` tells what is assigned. A controller moves one setting, and `None` takes it away.
- `read_guitar(synth)` gives the guitar without changing anything.

**Notes.** The notes 40 to 86 sound as written. The manual calls them E1 to D5, an octave lower than REAPER. Those below
choose how the next ones are played, and stay chosen until another is played, but for those marked with a star:

| Note | |
|---|---|
| 23 | pinch harmonic |
| 24 | sustain, which is the normal way. A velocity of 127 on a note plays what `accent` says |
| 25 | natural harmonic |
| 26 | palm mute, deeper with a lower velocity of the note |
| 27* | slide into the next note, or out of one that sounds |
| 28*, 29* | slide, or hammer-on and pull-off, to the next note, which has to overlap on the same string |
| 30 | slide guitar |
| 31* to 36* | the next note on the 6th to the 1st string. It is silent if that string does not have it |
| 89 to 96 | scratch, slap, muting, strum mute, strokes down, up, down, up |
| 98 | the last note again |
| 100 to 103 | rake, pick scrape, two slides down |

With `auto_legato`, overlapping notes on one string slide or are hammered without the keys.

**Riffs.** `guitar.riff` is what the riffer holds: notes on strings and frets, strums, noises and curves, which a person
sees and edits in its piano roll or tablature. Times are in beats, which are quarter notes:

```python
from reabridge_kit.ample_guitar import Riff, RiffNoise, RiffNote, RiffPoint, RiffStrum

async with edit_guitar(project, synth, "a riff") as guitar:
    guitar.riff = Riff(
        "Verse",
        measures=2,
        key="Am",
        notes=[
            RiffNote(string=5, fret=0, start=0, length=1),
            RiffNote(5, 3, 1, 1, articulation="Palm Mute"),
            RiffNote(4, 2, 2, 1.25, velocity=80, legato="Slide"),        # into the next note, which it overlaps
            RiffNote(4, 5, 3, 1),
        ],
        strums=[RiffStrum(4, 2, (None, 0, 2, 2, 1, 0)), RiffStrum(6, 1, (None, 0, 2, 2, 1, 0), "Up")],
        noises=[RiffNoise(7.5, 0.5, "Scratch")],
        curves={"bend": [RiffPoint(3, 0, (0.5, 0.5)), RiffPoint(4, 100), RiffPoint(4.01, 0)]},
    )
    guitar["riff_play"] = True
```

- With `riff_play`, the riff sounds while REAPER plays or renders. Its first bar is the start of the project, and the
  tempo is that of REAPER. It is played once even if `loop` is on, so write the repetitions as notes.
- `guitar.riff.notes` and the rest can be changed in place. `Riff.load(path)` and `riff.save(path)` are for the `.griff`
  files in `Riff4`. Those made for instruments with more strings or frets are read, but refused by this guitar.
- `curves` are the bend, in percent of `bend_range`, and up to three others of the MIDI controllers 1 (vibrato), 2, 3, 4,
  7 (volume), 8, 64 and 118. The bend leaves open strings as they are, unless `poly_bend` is on.
- `legato` (`Slide` or `Hammer-On & Pull-Off`) leads into the next note on the same string. It is heard only if the note
  lasts until after the next one has started: notes that just touch are picked.
- A note or a strum has one of the articulations `Sustain`, `Palm Mute`, `Natural Harmonic`, `Pinch Harmonic`, `Slide In`
  and `Slide Guitar`. Other ones, which riffs for other instruments have, are read as `Sustain`.
- The pitch follows the tuning of the string and the capo. A `Natural Harmonic` sounds an octave above its fret. There is
  none below the open sixth string of the usual tuning, so a lowered sixth string has none at its first frets.
- `chords` is the lane above the notes. It tells the harmony and does not sound.

**Tabs.** `guitar["tab_file"]` is a Guitar Pro file (`.gp`, `.gpx`, `.gp3` to `.gp5`), by its path on the machine REAPER
runs on, and `tab_play` plays its `tab_track` with REAPER. If there is no such file, Ample Guitar SC keeps the one before.

To have a tab where it can be changed, turn it into a riff, or one of its measures into a strum pattern:

```python
from reabridge_kit.ample_guitar import Tab

tab = Tab.load("song.gp")                      # on the machine this program runs on
print(tab.tracks)                              # their names, of which the first one is track 1
async with edit_guitar(project, synth, "the second track") as guitar:
    guitar.riff = tab.riff(track=2, first=9, last=16)
    guitar.patterns[1] = tab.pattern(measure=9, track=2)
```

It does what the buttons in the window do: dynamics, ties, slides, hammer-ons, palm mutes, harmonics, dead notes, vibrato
and bends are kept, and grace notes, trills, tremolo picking and repeats are not. Files of Guitar Pro 3 to 8 are read
(`.gp`, `.gpx`, `.gp5`, `.gp4` and `.gp3`), also those that the guitar does not: its `tab_file` keeps the tab it had before
when it cannot read one. The frets are taken as they are, so give the guitar the tuning and the capo of the tab. It can be
tuned down by two semitones at most:

```python
    for name, value in tab.tuning(track=2).items():            # string1_tune to string6_tune, and capo
        guitar[name] = value
```

**Chords.** While `strum` is on, the notes 36 to 59 choose one of 24 chords, and others strum it:

```python
async with edit_guitar(project, synth, "chords to strum") as guitar:
    guitar["strum"] = True
    guitar.set_chord(1, "A", "min")                            # note 36
    guitar.set_chord(2, "D", frets=(None, None, 0, 2, 3, 2))   # note 37; of the 6th string to the 1st
    guitar.set_chord(3, "A", "min", position=2)                # note 38; there are three positions along the neck
```

| Note | |
|---|---|
| 62, 64, 65, 67, 69, 71 | the 6th to the 1st string alone |
| 72, 74, 76 | down, down on the high strings, up |
| 77, 78 | muted strokes |
| 79, 81, 83 | down, down on the high strings, up, damped so that they end sooner |

Ample Guitar SC plays `m7add11` and `7add13` as major chords, so these have to be given as frets.

**Patterns.** `guitar.patterns` are the 8 strum patterns, each of strokes in 16 cells. The notes 60, 61, 63, 66, 68, 70,
73 and 75 play them with the chord chosen last:

```python
from reabridge_kit.ample_guitar import Pattern, Stroke

async with edit_guitar(project, synth, "a strum pattern") as guitar:
    guitar.patterns[1] = Pattern("Mine", [Stroke("Down", 1, 4), Stroke("Up", 7, 2, velocity=80), Stroke("Mute 1", 9)])
```

A pattern starts again after 16 cells in 4/4, 12 in 3/4, 6/8 and 4/4Tri, 9 in 3/4Tri and 8 in 2/4.
`Pattern.load(path)` and `pattern.save(path)` are for the `.strumseq` files in `Strum Patterns`.

To have the strokes where each can be changed, put the pattern into a riff, with a chord for each part:

```python
from reabridge_kit.ample_guitar import Chord, Pattern, Riff

pattern = Pattern.load(folder / "Strum Patterns/060-16-44-Pop01.strumseq")
riff = Riff("Verse", measures=4)
for bar, (root, type) in enumerate([("A", "min"), ("F", "Maj"), ("C", "Maj"), ("G", "Maj")]):
    riff.add_pattern(pattern, Chord(root, type), start=4 * bar)     # in beats
```

It sounds as the strummer does, where soft strokes have fewer strings. `Chord("A", "min", position=2).fingering` tells the
frets of a chord, for strums of your own.

**Samples.** What the sample editor changes is kept in a file for each choice of `pickups`, and a guitar uses the one that
`sample_file` names, by its path on the machine REAPER runs on:

```python
from reabridge_kit.ample_guitar import SampleEdits

edits = SampleEdits.load(folder / "AGSC/Tune/Tune_Default.AGSCNk")
edits.change(gain=0.8, string=6, articulation="Palm Mute")
edits.save(folder / "AGSC/Tune/Tune_Mine.AGSCNk")
```

**MIDI output and MIDI guitars.** These settings are no part of a project. Ample Guitar SC keeps them for all projects of a
user in `AGSC/Configs/AGSC_info.xml`, and reads them when it is added or a project is opened:

```python
from reabridge_kit.ample_guitar import MidiSetup

MidiSetup(out=True, export="MIDI Guitar Channels").save(folder / "AGSC/Configs/AGSC_info.xml")
```

Giving the number of a choice that does not exist makes Ample Guitar SC throw an error or end REAPER, so other values
than those of `parameters()` are refused, and so are such files. Nothing tells the names of the four `amp_predrive_type`
of `Metal Double`, so they are numbers. All of this is for the VST3 version.

## Making guitar and bass sounds with AmpliTube 5

[AmpliTube 5](https://www.ikmultimedia.com/products/amplitube5/) shows REAPER 16 parameters that nothing is assigned to.
`reabridge_kit.amplitube` changes the pedals, the amplifiers, the cabinets with their microphones, and the mixer:

```python
from reabridge_kit.amplitube import edit_rig

async with edit_rig(project, effect, "a crunchy guitar") as rig:  # effect is a reabridge Effect
    rig["layout"] = "one amp"
    rig["pedal1"] = "OverScream"        # with the settings it first has in AmpliTube 5
    rig["pedal1_drive"] = 3
    rig["amp1"] = "Brit 8000"
    rig["amp1_pre_amp"] = 6
    rig["amp1_loop1"] = "Digital Delay"
    rig["cabinet1"] = "4x12 Closed Vintage"
    rig["cabinet1_mic1"] = "Ribbon 121"
    rig["cabinet1_mic1_distance"] = 0.3
    rig["cabinet1_room_level"] = -20    # decibels
```

The block is one step of the undo history. The gear has the names of AmpliTube 5's window.

- `rig.parameters()` tells the settings: their value, range, steps, unit and choices, or those whose names begin with
  `rig.parameters("amp1")`. They depend on the layout and on the gear. The knobs have the names AmpliTube 5 keeps them
  under, which are nearly those in the window; a delay follows `bpm_meter` while `bpm_sync` is on.
- `layout` is `one amp`, `one amp, two cabinets`, `two amps`, `three amps` or `two inputs`, which has an amplifier for the
  left and another for the right. Set it first, as it decides which places there are. The sound goes through them in this
  order, and those of an amplifier or cabinet are there for each:

  | Places | Where |
  |---|---|
  | `pedal1` to `pedal6` | at the input (`right_pedal1` to `right_pedal6` at the right one of two) |
  | `stereo1` to `stereo3` | after the sound is split, with more than one amplifier |
  | `amp1_pedal1` to `amp1_pedal6`, `amp1`, `amp1_loop1` to `amp1_loop4` | at an amplifier |
  | `cabinet1`, `cabinet1_effect1`, `cabinet1_effect2` | at a cabinet |
  | `di_effect1`, `di_effect2` | on the sound without an amplifier, heard while `di_mute` is off |
  | `master1` to `master6` | at the end |

  Any effect fits in any of them, and `Empty` takes it out. `pedal1_on`, `amp1_on` and `cabinet1_on` switch them.
- A cabinet comes with the speakers the presets of AmpliTube 5 mostly have in it. `cabinet1_speaker1` and the others are
  there if they can be changed, which is so with 12-inch speakers.
- The mixer has `_level`, `_pan`, `_mute`, `_solo` and `_phase` for `cabinet1_mic1`, `cabinet1_mic2`, `cabinet1` and `di`,
  and `_width` instead of `_pan` for `cabinet1_room`.
- `rig.load(path)` takes over a `.at5p` file, which AmpliTube 5 keeps in `Documents/IK Multimedia/AmpliTube 5/Presets`.
  `Rig.open(path)` reads one without REAPER. Presets of older versions (`.at4p`, and some of the `.at5p`) are refused.
- `read_rig(effect)` gives the rig without changing anything.

A TONEX plays the tone models in the library of TONEX, which has to be installed:

```python
from reabridge_kit.amplitube import ToneModels

models = ToneModels.open("C:/Users/me/Documents/IK Multimedia/TONEX")  # on the machine this program runs on
for model in models.search("clean", "fender"):
    print(model.name, model.category, model.amp, model.cabinet)

async with edit_rig(project, effect, "a tone model") as rig:
    rig.set_tone_model("amp1", models["Portable Clean V2"])  # puts in a TONEX, or at a pedal a TONEX Stomp
    rig["amp1_gain"] = 6
    rig["cabinet1_on"] = False  # most tone models have a cabinet in them
```

Tone models added later are found when the library is opened again. AmpliTube 5 cannot play every one that TONEX has: of
1975 it refused 276, all of the second version, and nothing in the library tells which. `edit_rig` then raises an error
and takes the change back. `amp1_cab_vir` chooses between the cabinet in the tone model (`Cab`) and `amp1_cab_model`
(`VIR`), which is heard only with tone models without a cabinet. A TONEX without a tone model is silent.

The four X-GEAR pedals have 16 algorithms each, with knobs of their own:

```python
rig["pedal1"] = "X-TIME"
rig["pedal1_algorithm"] = "Ping Pong"  # rig.parameters("pedal1") tells all of them, and the knobs of this one
rig["pedal1_bpm_sync"] = True
rig["pedal1_time_note"] = "1/8d"  # dotted; 1/8t is a triplet
```

An impulse response of your own is a cabinet too:

```python
from reabridge_kit.amplitube import ImpulseResponse

rig.set_impulse_response("cabinet1", ImpulseResponse.open("my cabinet.wav"))
rig["cabinet1_volume"] = -6  # it begins at -20 decibels
```

AmpliTube 5 takes 2048 samples of it, about 43 milliseconds. A longer one is faded out there.

AmpliTube 5 prepares a cabinet and a tone model for some seconds after the project is opened. `project.render()` waits for
it since reabridge 11056be; before, the first seconds lacked the microphones, or were silent with a TONEX.

Not covered yet are the tuner, the noise gate at the input, MIDI assignments (with the ends of an expression pedal of the
X-GEAR pedals) and saving `.at5p` files.

`table.json` holds the gear with its knobs, as AmpliTube 5 told them. Make it again with `tools/amplitube_table.py`.

## Development

`mise run setup` makes the environment in `.dev/`, and `mise run test` runs the tests.
