"""Surge XT in a project open in REAPER."""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator

from reabridge import Effect, Project

from .._settings import replace_state
from .patch import Patch, patch_of, state_with


async def read_patch(effect: Effect) -> Patch:
    """What a Surge XT plays now. Changing the patch does not change the effect; see edit_patch."""
    return patch_of(await effect.state())


@contextlib.asynccontextmanager
async def edit_patch(project: Project, effect: Effect, name: str) -> AsyncIterator[Patch]:
    """Gives the patch of a Surge XT to change, and puts it back at the end of the block.

        async with edit_patch(project, synth, "make a kick") as patch:
            patch["a_osc1_type"] = "Sine"
            patch.route("feg", "a_osc1_pitch", 7)

    This is one step of the undo history, called name. Nothing happens if the block raises an
    exception, and Error is raised if the effect was changed elsewhere meanwhile. The notes
    Surge XT is playing stop.
    """
    before = await effect.state()
    patch = patch_of(before)
    yield patch
    await replace_state(project, effect, name, before, state_with(before, patch), "Surge XT")
