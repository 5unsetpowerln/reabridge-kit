"""Reading and making the sounds of the electric guitar Ample Guitar SC, and what its riffer and strummer play."""

from .chords import Chord
from .effect import edit_guitar, read_guitar
from .files import MidiSetup, Sample, SampleEdits
from .guitar import Guitar, Parameter, guitar_of, state_with
from .riff import Pattern, Riff, RiffChord, RiffNoise, RiffNote, RiffPoint, RiffSlideOut, RiffStrum, Stroke
from .tab import Tab

__all__ = [
    "Chord",
    "Guitar",
    "MidiSetup",
    "Parameter",
    "Pattern",
    "Riff",
    "RiffChord",
    "RiffNoise",
    "RiffNote",
    "RiffPoint",
    "RiffSlideOut",
    "RiffStrum",
    "Sample",
    "SampleEdits",
    "Stroke",
    "Tab",
    "edit_guitar",
    "guitar_of",
    "read_guitar",
    "state_with",
]
