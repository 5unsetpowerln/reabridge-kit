"""Reading and making the guitar and bass sounds of AmpliTube 5."""

from .._settings import Parameter
from .effect import edit_rig, read_rig
from .impulse import ImpulseResponse
from .rig import Rig, rig_of, state_with
from .tone_models import ToneModel, ToneModels

__all__ = [
    "ImpulseResponse",
    "Parameter",
    "Rig",
    "ToneModel",
    "ToneModels",
    "edit_rig",
    "read_rig",
    "rig_of",
    "state_with",
]
