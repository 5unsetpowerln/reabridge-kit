"""Reading and making the sounds of the bass synthesizer MODO BASS 2."""

from .bass import Bass, Control, Parameter, bass_of, state_with
from .effect import edit_bass, read_bass

__all__ = ["Bass", "Control", "Parameter", "bass_of", "edit_bass", "read_bass", "state_with"]
