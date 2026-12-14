"""AmpliTube 5 in a project open in REAPER."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator

from reabridge import Effect, Error, Project

from .._settings import replace_state
from .rig import Rig, meaning, rig_of, state_with
from .state import plain
from .tone_models import ToneModel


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
    exception, and Error is raised if the effect was changed elsewhere meanwhile, or if AmpliTube 5
    cannot play a tone model, which is then taken back.
    """
    before = await effect.state()
    rig = rig_of(before)
    yield rig
    await replace_state(project, effect, name, before, state_with(before, rig), "AmpliTube 5", meaning)
    if refused := await _refused(effect, rig):
        if await project.undo() != name:  # someone else did something since
            await project.redo()
        raise Error(f"AmpliTube 5 cannot play the tone model {refused!r}, though TONEX may; choose another")


async def _refused(effect: Effect, rig: Rig) -> str | None:
    """The tone model that AmpliTube 5 did not take, which it tells only by showing another."""
    wanted = {slot: model for slot in rig._slots() if (model := rig.tone_model(slot))}
    for wait in (0, 0.2, 0.5, 1):
        await asyncio.sleep(wait)
        if not wanted:
            return None
        now = await read_rig(effect)
        wanted = {slot: model for slot, model in wanted.items() if not _plays(now, slot, model)}
    return next(iter(wanted.values())).name if wanted else None


def _plays(rig: Rig, slot: str, model: ToneModel) -> bool:
    return slot in rig and (playing := rig.tone_model(slot)) is not None and plain(playing.guid) == plain(model.guid)
