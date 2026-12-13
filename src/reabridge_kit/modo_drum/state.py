"""The tree of a MODO DRUM, in its state and in its presets."""

from __future__ import annotations

import re
from xml.etree.ElementTree import ParseError

from reabridge import EffectState

from .. import _juce
from .._juce import Node


def read_preset(data: bytes) -> Node:
    """The tree of a .mdrp file, which is XML."""
    try:
        root = Node.from_xml(data)
    except ParseError as e:
        raise ValueError(f"this is not a kit of MODO DRUM: {e}") from None
    if root.type != "PROJECT":
        raise ValueError("this is not a whole kit of MODO DRUM")
    return root


def unwrap(state: EffectState) -> tuple[bytes, Node, bytes]:
    """What is before the tree, the tree, and what is after it."""
    if not re.search(r": MODO DRUM \(", state.effect):
        raise ValueError(f"{state.effect!r} is not MODO DRUM")
    try:
        before, root, after = _juce.unwrap(state)
        if root.type != "SESSION_STATE" or root.child("PROJECT") is None:
            raise ValueError
    except ValueError:
        raise ValueError("the state of MODO DRUM is not as expected; its version may be too new") from None
    return before, root, after
