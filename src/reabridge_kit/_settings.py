"""What the named settings of the plug-ins have in common."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from reabridge import Effect, EffectState, Error, Project

Value = float | str | bool


@dataclass(frozen=True)
class Parameter:
    """One setting of a plug-in, as parameters() tells it."""

    name: str
    value: Value
    low: float | None = None
    high: float | None = None
    step: float | None = None
    unit: str = ""
    choices: tuple[str, ...] = ()


def check_number(name: str, value: Value, low: float, high: float, unit: str = "", step: float | None = None, why: str = "") -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} is a number, not {value!r}")
    if not low <= value <= high:  # nor NaN
        raise ValueError(f"{name} goes from {low:g} to {high:g} {unit}".rstrip() + f", not {value}" + (f": {why}" if why else ""))
    if step and abs((value - low) / step - round((value - low) / step)) > 1e-6:
        raise ValueError(f"{name} goes in steps of {step:g} from {low:g}, not {value}")


def check_switch(name: str, value: Value) -> None:
    if not isinstance(value, bool):
        raise TypeError(f"{name} is True or False, not {value!r}")


def check_choice(name: str, value: Value, choices: Collection[str]) -> None:
    if not isinstance(value, str) or value not in choices:
        raise ValueError(f"{name} is one of {', '.join(map(repr, choices))}, not {value!r}")


async def replace_state(project: Project, effect: Effect, name: str, before: EffectState, after: EffectState, plug_in: str) -> None:
    """Puts after where before is, as one step of the undo history. Error is raised if before is no longer there."""
    if after == before:
        return

    def change(state: EffectState) -> EffectState:
        if state != before:
            raise Error(f"{plug_in} was changed elsewhere meanwhile")
        return after

    async with project.edit(name) as edit:
        edit.change_state(effect, change)
