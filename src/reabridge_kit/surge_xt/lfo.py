"""What is drawn or programmed in an LFO of Surge XT.

Surge XT reads these parts of a patch without checks, and a wrong count or place makes it read and
write beyond its arrays. So they are checked when they are written.
"""

from __future__ import annotations

import base64
import binascii
import math
import re
import xml.etree.ElementTree as ElementTree
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

Element = ElementTree.Element

STEPS = 16
MAX_SEGMENTS = 128
# The numbers of the curves are the places in this list.
CURVES = ("", "Linear", "Bezier", "S-Curve", "Sine", "Stairs", "Brownian Bridge", "Square", "Triangle", "Hold", "Sawtooth", "")
CURVES += ("Bump", "Smooth Stairs")
_LUA = "1001"


@dataclass(frozen=True)
class Steps:
    """A step sequence, whose steps last one period of the LFO's rate each: 1 second at a rate of 0.

    The LFO's phase is the swing of the steps, and its deform smooths them.
    """

    values: tuple[float, ...]  # up to 16, from -1 to 1. An LFO set to unipolar takes those below 0 for 0
    loop: tuple[int, int] | None = None  # the first and last step to repeat, from 0. None repeats all values given
    restarts_amp: frozenset[int] = frozenset()  # the steps that start the amp envelope again; not for scene LFOs
    restarts_filter: frozenset[int] = frozenset()  # and those that do so to the filter envelope


@dataclass(frozen=True)
class Segment:
    """A part of an MSEG, from its value to that of the next segment.

    What control does depends on the curve: Linear and S-Curve bend up or down, a Bezier passes
    through that value, a Bump has that value in the middle, Stairs and the waves repeat more often
    (about 7 times at 0, 100 times at 1), and a Brownian Bridge strays further, in steps below 0.
    """

    duration: float  # 0 jumps to the next segment
    value: float  # from -1 to 1, at the beginning
    curve: str = "Linear"  # one of CURVES
    control: float = 0.0  # from -1 to 1
    control_time: float = 0.5  # from 0 to 1: where a Bezier passes through control, or how rough a Brownian Bridge is
    deform: bool = True  # whether the LFO's deform changes the curve
    invert_deform: bool = False
    restarts_amp: bool = False  # whether the segment starts the amp envelope again
    restarts_filter: bool = False


@dataclass(frozen=True)
class MSEG:
    """A curve of up to 128 segments.

    Durations count periods of the LFO's rate: seconds at a rate of 0. With one_cycle, the whole
    curve is one period instead, its durations must add up to 1, and it repeats in any case.
    """

    segments: tuple[Segment, ...]
    end: float | None = None  # the value at the end; None returns to that of the beginning
    loop: tuple[int, int] | None = None  # the first and last segment to repeat, from 0. None plays the curve once
    until_release: bool = False  # whether the loop is left when the note is released
    one_cycle: bool = False


@dataclass(frozen=True)
class Formula:
    """A program in Lua, with a function process(state) that sets state.output from state.phase.

    Surge XT tells whether it is right only on its screen, and gives 0 if it is not.
    """

    code: str


Shape = Steps | MSEG | Formula
# For each kind of shape: its name among the choices of an LFO's shape, and where patches keep it.
KINDS: dict[type, tuple[str, str, str]] = {
    Steps: ("Step Sequencer", "stepsequences", "sequence"),
    MSEG: ("MSEG", "msegs", "mseg"),
    Formula: ("Formula", "formulae", "formula"),
}


def write(shape: Shape, element: Element, voice: bool) -> None:
    """Fills an element. voice tells whether the LFO belongs to a voice, whose envelopes it can start again."""
    if isinstance(shape, Steps):
        _write_steps(shape, element, voice)
    elif isinstance(shape, MSEG):
        _write_mseg(shape, element, voice)
    elif isinstance(shape, Formula):
        if not isinstance(shape.code, str) or not re.search(r"\bfunction\s+process\s*\(", shape.code):
            raise ValueError("the code of a Formula must have a function process(state)")
        element.set("formula", base64.b64encode(shape.code.encode()).decode())
        element.set("interpreter", _LUA)
    else:
        raise TypeError(f"{shape!r} is not a Steps, MSEG or Formula")


def read(kind: type, element: Element) -> Shape:
    if kind is Steps:
        return _read_steps(element)
    if kind is MSEG:
        return _read_mseg(element)
    try:
        code = base64.b64decode(element.get("formula", ""))
    except binascii.Error as e:
        raise ValueError(f"the formula in the patch is damaged: {e}") from None
    return Formula(code.decode(errors="replace"))


# Step sequences


def _write_steps(steps: Steps, element: Element, voice: bool) -> None:
    if not 1 <= len(steps.values) <= STEPS:
        raise ValueError(f"a step sequence has from 1 to {STEPS} values, not {len(steps.values)}")
    for i, value in enumerate(steps.values):
        element.set(f"s{i}", _text("a step", value, -1, 1))
    first, last = _loop(steps.loop or (0, len(steps.values) - 1), STEPS)
    amp, filter_ = (_bits(places) for places in (steps.restarts_amp, steps.restarts_filter))
    if (amp or filter_) and not voice:
        raise ValueError("an LFO of a scene cannot start the envelopes of the voices again")
    element.attrib.update(loop_start=str(first), loop_end=str(last), shuffle="0.0")
    if voice:
        masks = {"0to15": amp & filter_, "16to31": filter_ & ~amp, "32to47": amp & ~filter_}
        element.set("trigmask", str(amp & filter_ | filter_ & ~amp | amp & ~filter_))  # for old versions
        for places, mask in masks.items():
            element.set("trigmask_" + places, str(mask))


def _read_steps(element: Element) -> Steps:
    both, filter_, amp = (int(element.get("trigmask_" + places, 0)) for places in ("0to15", "16to31", "32to47"))
    return Steps(
        tuple(_number(element, f"s{i}") for i in range(STEPS)),
        (int(element.get("loop_start", 0)), int(element.get("loop_end", STEPS - 1))),
        _places(both | amp),
        _places(both | filter_),
    )


def _bits(places: Iterable[int]) -> int:
    places = set(places)
    if not all(isinstance(place, int) and 0 <= place < STEPS for place in places):
        raise ValueError(f"steps are numbered from 0 to {STEPS - 1}, not {sorted(places)}")
    return sum(1 << place for place in places)


def _places(bits: int) -> frozenset[int]:
    return frozenset(i for i in range(STEPS) if bits >> i & 1)


# MSEGs


def _write_mseg(mseg: MSEG, element: Element, voice: bool) -> None:
    count = len(mseg.segments)
    if not 1 <= count <= MAX_SEGMENTS:
        raise ValueError(f"an MSEG has from 1 to {MAX_SEGMENTS} segments, not {count}")
    for segment in mseg.segments:
        if not _is_number(segment.duration) or segment.duration < 0:
            raise ValueError(f"the duration of a segment must be at least 0, not {segment.duration!r}")
    if mseg.one_cycle:
        if mseg.loop is not None or mseg.until_release:
            raise ValueError("an MSEG of one_cycle repeats as a whole and has no loop")
        total = sum(segment.duration for segment in mseg.segments)
        if not math.isclose(total, 1, abs_tol=1e-5):
            raise ValueError(f"the durations of an MSEG of one_cycle must add up to 1, not {total}")
    elif mseg.loop is None and mseg.until_release:
        raise ValueError("until_release needs a loop")
    first, last = (0, count - 1) if mseg.loop is None else _loop(mseg.loop, count)
    if mseg.until_release and last == MAX_SEGMENTS - 1:  # Surge XT looks at the segment after the loop
        raise ValueError(f"a loop until_release must end before the last of {MAX_SEGMENTS} segments")
    if first <= last and not sum(segment.duration for segment in mseg.segments[first : last + 1]) > 0:
        raise ValueError("the durations of an MSEG, or of its loop, must add up to more than 0")

    mode = 2 if mseg.one_cycle else 1 if mseg.loop is None else 3 if mseg.until_release else 2
    element.attrib.update(
        activeSegments=str(count),
        endpointMode="1" if mseg.end is None else "2",
        editMode="1" if mseg.one_cycle else "0",
        loopMode=str(mode),
        loopStart=str(first),
        loopEnd=str(last),
        # How the editor shows it, as Surge XT has it at first
        hSnapDefault="0.125",
        vSnapDefault="0.25",
        hSnap="0.0",
        vSnap="0.0",
        axisWidth="-1.0",
        axisStart="-1.0",
    )
    parent = ElementTree.SubElement(element, "segments")
    ends = [segment.value for segment in mseg.segments[1:]] + [mseg.segments[0].value if mseg.end is None else mseg.end]
    for segment, end in zip(mseg.segments, ends, strict=True):
        if segment.curve not in CURVES or not segment.curve:
            raise ValueError(f"the curve of a segment must be one of {[c for c in CURVES if c]}, not {segment.curve!r}")
        if (segment.restarts_amp or segment.restarts_filter) and not voice:
            raise ValueError("an LFO of a scene cannot start the envelopes of the voices again")
        ElementTree.SubElement(
            parent,
            "segment",
            duration=f"{segment.duration:.14f}",
            v0=_text("the value of a segment", segment.value, -1, 1),
            nv1=_text("the end of an MSEG", end, -1, 1),
            cpduration=_text("the control_time of a segment", segment.control_time, 0, 1),
            cpv=_text("the control of a segment", segment.control, -1, 1),
            type=str(CURVES.index(segment.curve)),
            useDeform=str(int(segment.deform)),
            invertDeform=str(int(segment.invert_deform)),
            retriggerFEG=str(int(segment.restarts_filter)),
            retriggerAEG=str(int(segment.restarts_amp)),
        )


def _read_mseg(element: Element) -> MSEG:
    elements = element.findall("segments/segment")
    segments = tuple(
        Segment(
            _number(e, "duration"),
            _number(e, "v0"),
            CURVES[int(e.get("type", 0))],
            _number(e, "cpv"),
            _number(e, "cpduration"),
            e.get("useDeform", "1") != "0",
            e.get("invertDeform", "0") != "0",
            e.get("retriggerAEG", "0") != "0",
            e.get("retriggerFEG", "0") != "0",
        )
        for e in elements
    )
    free, cycle, mode = element.get("endpointMode") != "1", element.get("editMode") == "1", element.get("loopMode", "2")
    first, last = int(element.get("loopStart", -1)), int(element.get("loopEnd", -1))
    return MSEG(
        segments,
        _number(elements[-1], "nv1") if free and elements else None,
        None if cycle or mode == "1" else (max(first, 0), len(segments) - 1 if last < 0 else last),
        mode == "3" and not cycle,
        cycle,
    )


# Values


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _text(what: str, value: float, least: float, most: float) -> str:
    if not _is_number(value) or not least <= value <= most:
        raise ValueError(f"{what} must be from {least} to {most}, not {value!r}")
    return f"{value:.14f}"


def _number(element: Element, name: str) -> float:
    return float(element.get(name, 0))


def _loop(loop: tuple[int, int], count: int) -> tuple[int, int]:
    first, last = loop
    if not all(isinstance(place, int) and 0 <= place < count for place in loop):
        raise ValueError(f"the loop must be from 0 to {count - 1}, not {loop!r}")
    return first, last
