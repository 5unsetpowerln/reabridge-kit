"""Reading and making the guitar and bass sounds of AmpliTube 5."""

from .._settings import Parameter
from .effect import edit_rig, read_rig
from .rig import Rig, rig_of, state_with

__all__ = ["Parameter", "Rig", "edit_rig", "read_rig", "rig_of", "state_with"]
