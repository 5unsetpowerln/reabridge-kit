"""Reading and making the sounds of the synthesizer Surge XT."""

from .effect import edit_patch, read_patch
from .lfo import CURVES, MSEG, Formula, Segment, Steps
from .patch import SOURCES, Macro, Parameter, Patch, Routing, patch_of, state_with
from .wavetable import Wavetable

__all__ = [
    "CURVES",
    "MSEG",
    "SOURCES",
    "Formula",
    "Macro",
    "Parameter",
    "Patch",
    "Routing",
    "Segment",
    "Steps",
    "Wavetable",
    "edit_patch",
    "patch_of",
    "read_patch",
    "state_with",
]
