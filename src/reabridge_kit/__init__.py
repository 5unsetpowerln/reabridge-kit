"""Tools for making music in REAPER, on top of reabridge."""

from .hits import Difference, HitComparison, compare_hits, find_hits
from .sound import Sound, read_sound
from .takes import Spread, Stray, TakesComparison, compare_takes, render_takes

__all__ = [
    "Difference",
    "HitComparison",
    "Sound",
    "Spread",
    "Stray",
    "TakesComparison",
    "compare_hits",
    "compare_takes",
    "find_hits",
    "read_sound",
    "render_takes",
]
