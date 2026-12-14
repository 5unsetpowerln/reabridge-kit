"""MODO BASS 2 in a project open in REAPER."""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator

from reabridge import Effect, Project

from .._settings import replace_state
from .bass import Bass, bass_of, meaning, state_with


async def read_bass(effect: Effect) -> Bass:
    """What a MODO BASS 2 plays now. Changing the bass does not change the effect; see edit_bass."""
    return bass_of(await effect.state())


@contextlib.asynccontextmanager
async def edit_bass(project: Project, effect: Effect, name: str) -> AsyncIterator[Bass]:
    """Gives the bass of a MODO BASS 2 to change, and puts it back at the end of the block.

        async with edit_bass(project, effect, "a picked bass") as bass:
            bass["play_style"] = "PICK"
            bass["muting"] = 20

    This is one step of the undo history, called name. Nothing happens if the block raises an
    exception, and Error is raised if the effect was changed elsewhere meanwhile.
    """
    before = await effect.state()
    bass = bass_of(before)
    yield bass
    await replace_state(project, effect, name, before, state_with(before, bass), "MODO BASS 2", meaning)
