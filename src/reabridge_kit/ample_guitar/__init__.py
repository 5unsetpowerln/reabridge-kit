"""Reading and making the sounds of the electric guitar Ample Guitar SC."""

from .effect import edit_guitar, read_guitar
from .guitar import Chord, Guitar, Parameter, guitar_of, state_with

__all__ = ["Chord", "Guitar", "Parameter", "edit_guitar", "guitar_of", "read_guitar", "state_with"]
