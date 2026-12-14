"""AmpliTube 5 in a project open in REAPER."""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator

from reabridge import Effect, Project

from .._settings import replace_state
from .rig import Rig, meaning, rig_of, state_with


async def read_rig(effect: Effect) -> Rig:
    """What an AmpliTube 5 is set to. Changing the rig does not change the effect; see edit_rig."""
    return rig_of(await effect.state())


@contextlib.asynccontextmanager
async def edit_rig(project: Project, effect: Effect, name: str) -> AsyncIterator[Rig]:
    """Gives the rig of an AmpliTube 5 to change, and puts it back at the end of the block.

        async with edit_rig(project, effect, "a crunchy guitar") as rig:
            rig["amp1"] = "Brit 8000"
            rig["amp1_pre_amp"] = 6

    This is one step of the undo history, called name. Nothing happens if the block raises an
    exception, and Error is raised if the effect was changed elsewhere meanwhile.
    """
    before = await effect.state()
    rig = rig_of(before)
    yield rig
    await replace_state(project, effect, name, before, state_with(before, rig), "AmpliTube 5", meaning)
