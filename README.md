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

## Development

`mise run setup` makes the environment in `.dev/`, and `mise run test` runs the tests.
