"""Writes src/reabridge_kit/surge_xt/parameters.json: what Surge XT's patches can hold.

Surge XT loads whatever a patch says, so reabridge_kit checks patches against this table. It is made
by asking Surge XT's own Python module, surgepy, which is needed for this only. Run it again for
another version of Surge XT:

    python tools/surge_xt_parameters.py <directory of surgepy> <version of Surge XT>
"""

import json
import re
import sys
import tempfile
import xml.etree.ElementTree as ElementTree
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import surgepy  # noqa: E402

OUTPUT = Path(__file__).parent.parent / "src/reabridge_kit/surge_xt/parameters.json"
# The numbers of the modulation sources are the places in this list. The names are those of Surge XT's OSC messages.
SOURCES = """off vel keytrk pat at pb mw macro_1 macro_2 macro_3 macro_4 macro_5 macro_6 macro_7 macro_8 aeg feg
vlfo_1 vlfo_2 vlfo_3 vlfo_4 vlfo_5 vlfo_6 slfo_1 slfo_2 slfo_3 slfo_4 slfo_5 slfo_6 timbre rel_vel
rand_bi rand_uni alt_bi alt_uni breath expr sus lowest_key highest_key latest_key""".split()
UNUSED = 2**31  # the greatest value of a parameter that the chosen type does not use

surge = surgepy.createSurge(48000)
patch = surge.getPatch()
groups: list[list[str]] = []  # the sets of sources that occur


def settle() -> None:
    for _ in range(20):
        surge.process()


def revision() -> int:
    """The format Surge XT saves patches in."""
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory, "patch.fxp")
        surge.savePatch(str(path))
        return int(re.search(rb'<patch revision="(\d+)"', path.read_bytes())[1])


def saved(change=None) -> list[ElementTree.Element]:
    """The parameters as Surge XT saves them, in the order of their numbers while every effect slot is used.

    change is made to the elements, and Surge XT is given the result.
    """
    with tempfile.TemporaryDirectory() as directory:
        path = str(Path(directory, "patch.fxp"))
        surge.savePatch(path)
        data = Path(path).read_bytes()
        size = int.from_bytes(data[64:68], "little")
        root = ElementTree.fromstring(data[92 : 92 + size])
        parameters = list(root.find("parameters"))
        if change:
            for parameter in parameters:
                change(parameter)
            text = ElementTree.tostring(root)
            body = data[60:64] + len(text).to_bytes(4, "little") + data[68:92] + text + data[92 + size :]
            Path(path).write_bytes(data[:56] + len(body).to_bytes(4, "big") + body)
            surge.loadPatch(path)
            settle()
    return parameters


def present_value(parameter) -> int | float:
    present = surge.getParamVal(parameter)
    return round(present) if surge.getParamValType(parameter) == "int" else present


def describe(parameter, element: ElementTree.Element, syncable: bool) -> dict | None:
    integer = surge.getParamValType(parameter) == "int"
    low, high, default = (f(parameter) for f in (surge.getParamMin, surge.getParamMax, surge.getParamDef))
    if integer:
        low, high, default = round(low), round(high), round(default)
    if high >= UNUSED:
        return None
    present = surge.getParamVal(parameter)
    shown = []
    for value in (low, default, high):
        surge.setParamVal(parameter, value)
        shown.append(surge.getParamDisplay(parameter))
    choices = None
    if integer and high - low < 100 and not element.tag.endswith("subtype"):  # those depend on the type
        choices = []
        for value in range(low, high + 1):
            surge.setParamVal(parameter, value)
            choices.append(surge.getParamDisplay(parameter))
        if all(choice == str(value) for choice, value in zip(choices, range(low, high + 1))):
            choices = None
    surge.setParamVal(parameter, present)
    sources = [s for i, s in enumerate(SOURCES) if i and surge.isValidModulation(parameter, surge.getModSource(i))]
    if sources and sources not in groups:
        groups.append(sources)
    result = {
        "label": surge.getParameterName(parameter.getId()),
        "integer": integer,
        "min": low,
        "max": high,
        "default": default,
        "shown": shown,
        "sources": groups.index(sources) if sources else None,
        # Besides its value, as they are to begin with. Surge XT writes temposync only when it is on.
        "attributes": {k: v for k, v in element.attrib.items() if k not in ("type", "value", "temposync")},
        "syncable": syncable,
    }
    if choices:
        result["choices"] = choices
    return result


def describe_all(parameters: list) -> dict[str, dict]:
    """The given parameters by their names in a patch."""
    plain = [surge.getParamDisplay(p) for p in parameters]
    elements = saved(lambda element: element.set("temposync", "1"))
    synced = [surge.getParamDisplay(p) for p in parameters]
    saved(lambda element: element.attrib.pop("temposync", None))
    result = {}
    for parameter, before, after in zip(parameters, plain, synced):
        element = elements[parameter.getId().getSynthSideId()]
        result[element.tag] = describe(parameter, element, before != after)
    return result


def all_parameters(of) -> list:
    """The parameters in a part of the patch, which is made of dictionaries and lists."""
    if isinstance(of, (dict, list)):
        return [p for part in (of.values() if isinstance(of, dict) else of) for p in all_parameters(part)]
    return [of]


def by_type(type_parameter, numbered: list, skip_first: bool) -> list:
    """What the numbered parameters are for every type of an oscillator or effect."""
    result = []
    for number in range(round(surge.getParamMax(type_parameter)) + 1):
        surge.setParamVal(type_parameter, number)
        settle()
        name = surge.getParamDisplay(type_parameter)
        entry = {"name": name, "parameters": []}
        if number or not skip_first:
            for parameter, description in zip(numbered, describe_all(numbered).values()):
                if description:
                    description["label"] = re.sub(r"^(A Osc 1|FX A1) ", "", description["label"])
                    description["default"] = present_value(parameter)  # what choosing the type sets
                entry["parameters"].append(description)
        result.append(entry)
        print(name, [p and p["label"] for p in entry["parameters"]])
    return result


for slot in patch["fx"]:  # Surge XT does not save the parameters of empty slots
    surge.setParamVal(slot["type"], 1)
settle()

oscillator, slot = patch["scene"][0]["osc"][0], patch["fx"][0]
everything = describe_all([p for key, part in patch.items() if key != "scene" for p in all_parameters(part)])
everything |= describe_all(all_parameters(patch["scene"][0]))
for number in "34":  # which surgepy leaves out
    everything["a_send_fx_" + number] = everything["a_send_fx_1"] | {"label": f"A Send FX {number} Level"}
table = {
    "version": sys.argv[2],
    "revision": revision(),
    "sources": SOURCES,
    "parameters": {n: p for n, p in everything.items() if p and not re.fullmatch(r"a_osc\d_param\d|fx\d+_p\d+", n)},
    "oscillators": by_type(oscillator["type"], oscillator["p"], skip_first=False),
}
surge.setParamVal(oscillator["type"], 0)
table["effects"] = by_type(slot["type"], slot["p"], skip_first=True)
names = [effect["name"] for effect in table["effects"]]
for name, parameter in table["parameters"].items():
    if re.fullmatch(r"fx\d+_type", name):  # Surge XT shows the effect that runs, not the one just chosen
        parameter |= {"choices": names, "shown": [names[0], names[0], names[-1]]}
table["source_sets"] = groups
OUTPUT.write_text(json.dumps(table, separators=(",", ":")).replace('},"', '},\n"').replace("},{", "},\n{") + "\n")
print(len(table["parameters"]), "parameters,", len(groups), "sets of sources,", OUTPUT.stat().st_size, "bytes")
