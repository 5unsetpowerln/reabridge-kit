"""Makes src/reabridge_kit/modo_drum/table.json from the kits that come with MODO DRUM.

    python tools/modo_drum_table.py "/mnt/c/Users/<name>/Documents/IK Multimedia/MODO DRUM/PresetsGlobal"

MODO DRUM tells nowhere which drums, rooms and effects it has, nor the ranges of its effects, and
goes silent for good when it is given extreme values. So what its own kits use is taken as allowed.
"""

import collections
import json
import math
import pathlib
import re
import sys
import xml.etree.ElementTree as ET

TABLE = pathlib.Path(__file__).parents[1] / "src/reabridge_kit/modo_drum/table.json"
# The kits do not go as far as this knob does.
WIDER = {("Comp", "Threshold"): (-20.0, 20.0)}
FACTORY = ("Studio.mdrp", "Custom/*.mdrp", "Extreme/*.mdrp", "Natural/*.mdrp")


def _limits(values: collections.Counter) -> list:
    usual = round(values.most_common(1)[0][0], 4)
    return [math.floor(min(values) * 100) / 100, math.ceil(max(values) * 100) / 100, usual, _steps(values)]


def _steps(values: collections.Counter) -> bool:
    return max(values) <= 10 and len(values) >= 4 and all(value.is_integer() for value in values)


def main(presets: pathlib.Path) -> None:
    files = sorted(path for pattern in FACTORY for path in presets.glob(pattern))
    models = collections.defaultdict(set)
    rooms = set()
    effects = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    strips = collections.defaultdict(set)
    for path in files:
        kit = ET.fromstring(path.read_bytes().rstrip(b"\0"))
        rooms.add(kit.get("drumRoomId"))
        for slot in kit:
            if (element := slot.find("ELEMENT")) is not None:
                models[slot.tag].add(element.get("referencedElementId"))
        for effect in kit.iter("EFFECT"):
            for knobs in effect.iter("PARAMETERS"):
                if effect.get("effectId"):  # an empty place may still hold knobs of the last effect
                    for name, value in knobs.attrib.items():
                        effects[effect.get("effectId")][re.sub(r"^Band\d", "", name)][float(value)] += 1
        for node in ("MIXER_CHANNEL", "SEND", "ELEMENT"):
            for found in kit.iter(node):
                for name, value in found.attrib.items():
                    if re.fullmatch(r"[-+.\de]+", value):
                        strips[f"{node} {name}"].add(float(value))
    kinds = collections.defaultdict(set)  # slots of the same kind hold the same drums
    for slot, names in models.items():
        kinds["Cymbal" if slot.endswith("Cymbal") else "Kick" if slot.endswith("Kick") else slot] |= names
    table = {
        "models": {kind: sorted(names) for kind, names in sorted(kinds.items())},
        "rooms": sorted(rooms),
        # For each knob: the lowest and highest value in the kits, the most common one, and whether it has steps.
        "effects": {
            name: {knob: _limits(values) for knob, values in knobs.items()}
            for name, knobs in sorted(effects.items())
        },
    }
    for (effect, knob), limits in WIDER.items():
        table["effects"][effect][knob][:2] = limits
    TABLE.write_text(json.dumps(table, indent=1) + "\n")
    print(len(files), "kits")
    for name, values in strips.items():
        print(name, min(values), max(values), len(values))


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]))
