"""The program in the state of an AmpliTube 5: the same XML as in its presets."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from reabridge import EffectState

from .._juce import Node, unwrap, wrap

EMPTY = "773b8ea7-b54a-4a3c-99df-ffbbf6d29271"  # what a slot without an effect has
_KEY = "PresetData"
_START = b'<?xml version="1.0" encoding="UTF-8" ?>'


def plain(guid: str) -> str:
    """AmpliTube 5 writes the same identifier with and without hyphens, and in both cases."""
    return guid.replace("-", "").lower()


def program_of(state: EffectState) -> ET.Element:
    """ValueError is raised if the state is not of an AmpliTube 5."""
    root = _unwrap(state)[1]
    return ET.fromstring(root.values[_KEY][1].rstrip(b"\0"))


def state_with_program(state: EffectState, program: ET.Element) -> EffectState:
    before, root, after = _unwrap(state)
    type_, _ = root.values[_KEY]
    root.values[_KEY] = (type_, _START + ET.tostring(program) + b"\0")
    return EffectState(state.effect, wrap(before, root, after, state.data))


def _unwrap(state: EffectState) -> tuple[bytes, Node, bytes]:
    if not re.search(r": AmpliTube 5 \(", state.effect):
        raise ValueError(f"{state.effect!r} is not AmpliTube 5")
    try:
        before, root, after = unwrap(state)
        if root.type != "State" or not root.values[_KEY][1].startswith(b"<?xml"):
            raise ValueError
    except (KeyError, ValueError):
        raise ValueError("the state of AmpliTube 5 is not as expected; its version may be too new") from None
    return before, root, after
