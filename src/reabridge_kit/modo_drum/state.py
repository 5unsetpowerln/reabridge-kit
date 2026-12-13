"""The state of a MODO DRUM: a tree of named values in JUCE's binary form, inside headers of VST 2."""

from __future__ import annotations

import re
import struct
import xml.etree.ElementTree as ElementTree
from collections.abc import Iterator
from dataclasses import dataclass, field

from reabridge import EffectState

# REAPER's 8 bytes, 16 of VST 3's wrapper for VST 2, and the 160 of an .fxb bank.
_SIZE = 184


@dataclass
class Node:
    type: str
    values: dict[str, tuple[int | None, bytes]]  # JUCE's number of the type, and the bytes
    children: list[Node] = field(default_factory=list)

    def child(self, *types: str) -> Node | None:
        node: Node | None = self
        for type_ in types:
            node = next((child for child in node.children if child.type == type_), None) if node else None
        return node

    def __contains__(self, name: str) -> bool:
        return name in self.values

    def __getitem__(self, name: str) -> str:
        """A value as text, whichever type it has: MODO DRUM reads both."""
        type_, data = self.values[name]
        match type_:
            case 1:
                return str(struct.unpack("<i", data)[0])
            case 2 | 3:
                return "1" if type_ == 2 else "0"
            case 4:
                return repr(struct.unpack("<d", data)[0])
            case 5:
                return data.rstrip(b"\0").decode()
            case 6:
                return str(struct.unpack("<q", data)[0])
        raise ValueError(f"{self.type} {name} of MODO DRUM is of an unknown type")

    def __setitem__(self, name: str, text: str) -> None:
        self.values[name] = (5, text.encode() + b"\0")


def read_preset(data: bytes) -> Node:
    """The tree of a .mdrp file, which is XML."""
    try:
        root = ElementTree.fromstring(data.rstrip(b"\0"))
    except ElementTree.ParseError as e:
        raise ValueError(f"this is not a kit of MODO DRUM: {e}") from None
    if root.tag != "PROJECT":
        raise ValueError("this is not a whole kit of MODO DRUM")

    def node(element: ElementTree.Element) -> Node:
        values = {name: (5, text.encode() + b"\0") for name, text in element.attrib.items()}
        return Node(element.tag, values, [node(child) for child in element])

    return node(root)


def unwrap(state: EffectState) -> tuple[bytes, Node, bytes]:
    """What is before the tree, the tree, and what is after it."""
    if not re.search(r": MODO DRUM \(", state.effect):
        raise ValueError(f"{state.effect!r} is not MODO DRUM")
    data = state.data
    try:
        if (data[8:12], data[24:28], data[32:36]) != (b"VstW", b"CcnK", b"FBCh"):
            raise ValueError
        (size,) = struct.unpack_from(">I", data, _SIZE - 4)
        if _SIZE + size > len(data):
            raise ValueError
        root, end = _read_node(data, _SIZE)
        if root.type != "SESSION_STATE" or end > _SIZE + size or root.child("PROJECT") is None:
            raise ValueError
    except (ValueError, IndexError, struct.error):
        raise ValueError("the state of MODO DRUM is not as expected; its version may be too new") from None
    return data[:_SIZE], root, data[end:]


def wrap(before: bytes, root: Node, after: bytes, old: bytes) -> bytes:
    """The state with another tree, where old is the state that before and after come from."""
    tree = b"".join(_node_bytes(root))
    grown = _SIZE + len(tree) + len(after) - len(old)
    header = bytearray(before)
    for offset, form in ((0, "<I"), (28, ">I"), (_SIZE - 4, ">I")):
        (size,) = struct.unpack_from(form, header, offset)
        struct.pack_into(form, header, offset, size + grown)
    return bytes(header) + tree + after


# JUCE's ValueTree::writeToStream. A number is the count of its bytes, with the sign in the top bit, and the bytes.


def _read_node(data: bytes, at: int) -> tuple[Node, int]:
    type_, at = _read_text(data, at)
    count, at = _read_int(data, at)
    values: dict[str, tuple[int | None, bytes]] = {}
    for _ in range(count):
        name, at = _read_text(data, at)
        size, at = _read_int(data, at)
        values[name] = (data[at], data[at + 1 : at + size]) if size else (None, b"")
        at += size
    count, at = _read_int(data, at)
    children = []
    for _ in range(count):
        child, at = _read_node(data, at)
        children.append(child)
    return Node(type_, values, children), at


def _read_text(data: bytes, at: int) -> tuple[str, int]:
    end = data.index(0, at)
    return data[at:end].decode(), end + 1


def _read_int(data: bytes, at: int) -> tuple[int, int]:
    size = data[at] & 0x7F
    if size > 4 or data[at] & 0x80:  # only counts are read here
        raise ValueError
    return int.from_bytes(data[at + 1 : at + 1 + size], "little"), at + 1 + size


def _node_bytes(node: Node) -> Iterator[bytes]:
    yield node.type.encode() + b"\0" + _int_bytes(len(node.values))
    for name, (type_, data) in node.values.items():
        yield name.encode() + b"\0"
        yield _int_bytes(0) if type_ is None else _int_bytes(len(data) + 1) + bytes([type_]) + data
    yield _int_bytes(len(node.children))
    for child in node.children:
        yield from _node_bytes(child)


def _int_bytes(value: int) -> bytes:
    size = (value.bit_length() + 7) // 8
    return bytes([size]) + value.to_bytes(size, "little")
