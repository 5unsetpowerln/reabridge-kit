"""Ample Guitar SC in a project open in REAPER."""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator

from reabridge import Effect, Project

from .._settings import replace_state
from .guitar import Guitar, guitar_of, state_with


async def read_guitar(effect: Effect) -> Guitar:
    """What an Ample Guitar SC plays now. Changing the guitar does not change the effect; see edit_guitar."""
    return guitar_of(await effect.state())


@contextlib.asynccontextmanager
async def edit_guitar(project: Project, effect: Effect, name: str) -> AsyncIterator[Guitar]:
    """Gives the guitar of an Ample Guitar SC to change, and puts it back at the end of the block.

        async with edit_guitar(project, effect, "a crunchy guitar") as guitar:
            guitar["pickups"] = "Bridge"
            guitar["amp"] = "Lead 800"

    This is one step of the undo history, called name. Nothing happens if the block raises an
    exception, and Error is raised if the effect was changed elsewhere meanwhile.
    """
    before = await effect.state()
    guitar = guitar_of(before)
    yield guitar
    await replace_state(project, effect, name, before, state_with(before, guitar), "Ample Guitar SC")
