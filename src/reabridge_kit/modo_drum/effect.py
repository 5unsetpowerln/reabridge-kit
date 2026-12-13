"""MODO DRUM in a project open in REAPER."""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator

from reabridge import Effect, Project

from .._settings import replace_state
from .kit import Kit, kit_of, state_with


async def read_kit(effect: Effect) -> Kit:
    """What a MODO DRUM plays now. Changing the kit does not change the effect; see edit_kit."""
    return kit_of(await effect.state())


@contextlib.asynccontextmanager
async def edit_kit(project: Project, effect: Effect, name: str) -> AsyncIterator[Kit]:
    """Gives the kit of a MODO DRUM to change, and puts it back at the end of the block.

        async with edit_kit(project, drums, "a lower kick") as kit:
            kit["kick_diameter"] = 26
            kit["kick_beater"] = "Felt"

    This is one step of the undo history, called name. Nothing happens if the block raises an
    exception, and Error is raised if the effect was changed elsewhere meanwhile.

    Unlinking the toms and making them differ takes two steps: MODO DRUM makes linked toms the same
    once more while it takes over a kit, so they are unlinked first. It also does so when REAPER loads
    it again with the project, where toms that differ are lost.
    """
    before = await effect.state()
    kit = kit_of(before)
    yield kit
    if kit_of(before)["toms_linked"] and not (kit["toms_linked"] or kit.toms_are_same()):
        unlinked = kit_of(before)
        unlinked["toms_linked"] = False
        await replace_state(project, effect, f"{name} (unlink the toms)", before, state_with(before, unlinked), "MODO DRUM")
        before = await effect.state()
    await replace_state(project, effect, name, before, state_with(before, kit), "MODO DRUM")
