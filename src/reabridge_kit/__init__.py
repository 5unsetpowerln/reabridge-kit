"""Tools for making music in REAPER, on top of reabridge."""

from .hits import Difference, HitComparison, compare_hits, find_hits
from .sound import Sound, read_sound

__all__ = ["Difference", "HitComparison", "Sound", "compare_hits", "find_hits", "read_sound"]
