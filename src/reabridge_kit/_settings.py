"""What the named settings of the plug-ins have in common."""

from __future__ import annotations

import math
from collections.abc import Callable, Collection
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


def describe(name: str, value: Value, kind: object) -> Parameter:
    """The parameter of a kind, which has those of low, high, step, unit and choices that it is limited by."""
    limits = {key: getattr(kind, key) for key in ("low", "high", "step", "unit", "choices") if hasattr(kind, key)}
    return Parameter(name, value, **limits)


def check_number(
    name: str, value: Value, low: float, high: float, unit: str = "", step: float | None = None, why: str = ""
) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} is a number, not {value!r}")
    if not low <= value <= high:  # nor NaN
        limits = f"{name} goes from {low:g} to {high:g} {unit}".rstrip()
        raise ValueError(f"{limits}, not {value}" + (f": {why}" if why else ""))
    if step and abs((value - low) / step - round((value - low) / step)) > 1e-6:
        raise ValueError(f"{name} goes in steps of {step:g} from {low:g}, not {value}")


def check_switch(name: str, value: Value) -> None:
    if not isinstance(value, bool):
        raise TypeError(f"{name} is True or False, not {value!r}")


def check_choice(name: str, value: Value, choices: Collection[str]) -> None:
    if not isinstance(value, str) or value not in choices:
        raise ValueError(f"{name} is one of {', '.join(map(repr, choices))}, not {value!r}")


class Number:
    """A number shown from low to high, kept as what keep makes of it."""

    def __init__(
        self,
        low: float,
        high: float,
        unit: str = "",
        step: float | None = None,
        *,
        show: Callable[[float], float] = float,
        keep: Callable[[float], float] = float,
        least: float = -math.inf,
    ) -> None:
        """least is what low is kept as, where the plug-in does not take the true one."""
        self.low, self.high, self.unit, self.step = low, high, unit, step
        self._show, self._keep = show, keep
        self._least = least

    def read(self, text: str) -> float:
        if float(text) <= self._least:
            return self.low
        value = self._show(float(text))
        return round(value) if self.step else round(value, 4)

    def write(self, name: str, value: Value) -> str:
        check_number(name, value, self.low, self.high, self.unit, self.step)
        kept = max(self._keep(value), self._least)
        return str(round(kept)) if self.step else repr(float(kept))


class Switch:
    def read(self, text: str) -> bool:
        return text == "1"

    def write(self, name: str, value: Value) -> str:
        check_switch(name, value)
        return str(int(value))


class Choice:
    """One of some texts. The line breaks in them are told as spaces."""

    def __init__(self, *kept: str) -> None:
        self._kept = {text.replace("\n", " "): text for text in kept}
        self.choices = tuple(self._kept)

    def read(self, text: str) -> str:
        return text.replace("\n", " ")

    def write(self, name: str, value: Value) -> str:
        check_choice(name, value, self.choices)
        return self._kept[value]


async def replace_state(
    project: Project,
    effect: Effect,
    name: str,
    before: EffectState,
    after: EffectState,
    plug_in: str,
    meaning: Callable[[EffectState], EffectState] | None = None,
) -> None:
    """Puts after where before is, as one step of the undo history. Error is raised if before is no longer there.

    meaning is for a plug-in whose state is never the same twice: it leaves out what differs without a change.
    """
    changed_elsewhere = Error(f"{plug_in} was changed elsewhere meanwhile")
    if meaning is None:
        if after == before:
            return

        def change(state: EffectState) -> EffectState:
            if state != before:
                raise changed_elsewhere
            return after

        async with project.edit(name) as edit:
            edit.change_state(effect, change)
        return
    if meaning(after) == meaning(before):
        return
    # REAPER cannot be told to check this together with the change, as change_state does with the whole state.
    if meaning(await effect.state()) != meaning(before):
        raise changed_elsewhere
    async with project.edit(name) as edit:
        edit.set_state(effect, after)
