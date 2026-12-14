"""Makes src/reabridge_kit/amplitube/table.json by asking AmpliTube 5 itself.

    python tools/amplitube_table.py "/mnt/c/Program Files/IK Multimedia/AmpliTube 5" \
        "/mnt/c/Users/<name>/Documents/IK Multimedia/AmpliTube 5/Presets" "C:\\path\\of\\a\\new.rpp" --port 47801

AmpliTube 5 lists its gear in its package, but not the knobs. When it loads gear without knobs it
puts them in, and it moves values that are too far to the nearest allowed, so writing states and
reading them back tells all of them. This takes some minutes. Values that are wrong may crash REAPER,
so use one without work in it, such as another portable installation.
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import json
import math
import pathlib
import re
import struct
import xml.etree.ElementTree as ET

import reabridge

from reabridge_kit.amplitube.state import EMPTY, plain, program_of, state_with_program

TABLE = pathlib.Path(__file__).parents[1] / "src/reabridge_kit/amplitube/table.json"

# Each has 16 algorithms with knobs of their own. A number of an algorithm that is far off crashes REAPER.
ALGORITHMIC = ("X-DRIVE", "X-SPACE", "X-TIME", "X-VIBE")
ALGORITHMS = 16
# What the window needs, what follows from other knobs, and what a mere number or text cannot tell.
HIDDEN = re.compile(
    r"Bypass|FullScreen|GUILoadComplete|.*DSP.*|Led.*_CarvinV3M|Data.*_MarshallJMP1|CurrentTap|.*CurrentPageSelected"
    r"|Mode_(Graphic|Parametric)EQ|Mic[01].*|Room(Mic)?Type|HighLevel|ToneModel(GUID|Name)|CustomIR.*"
    # Of the pedals with algorithms: the ends of an expression pedal, and a tempo that REAPER's goes before.
    r"|Algo|PresetName|[A-Z0-9_-]+(_ts)?_[AB]|cab_model_[AB]|bpm|bpm_mode|expression_enable"
)
# The speakers to choose from are of 12 inches. In these cabinets they change nothing, as rendering showed.
OWN_SPEAKERS = (
    "4x10+tw Bass", "1x18 Horn Bass", "4x10+tw TE Bass", "SVX-500", "SVX-15R", "SVX-410B", "SVX-212H", "SVX-410S",
    "SVX-810E", "SVX-810 AV", "SVX-212 AV", "SVX-15N", "1x6 BM DK", "Pro Junior", "'64 Vibroverb Custom", "Vibro-King",
    "'59 Bassman", "Bass 810 Pro", "Champion 600", "'65 Princeton", "'57 Champ", "1x8 '57 Custom Champ",
    "1x15 '57 Custom Pro-Amp", "3x10 '57 Bandmaster", "4x10 '65 Super Reverb", "1x15 '53 Bassman", "2x15 Closed B J130",
    "2x15 Closed D J130", "1x15 OBC 115", "4x10 OBC 410", "8x10 OBC 810", "1x15 Bass Vintage", "4x10 Open Vintage",
    "4x10 NY410", "122", "122A", "147", "3300W", "G37", "Studio 12",
)  # fmt: skip
FIXED = {"Boston Cab Sim": "fixed", "Custom IR": "none"}  # without microphones to place, or without any
ROTARY = ("122", "122A", "147", "3300W", "G37", "Studio 12")

BEATS = [f"1/{length}{kind}" for length in (1, 2, 4, 8, 16, 32) for kind in ("d", "", "t")]
INTERVALS = ["LowOct", *(f"Low{i}th" for i in range(7, 1, -1)), "Unison", "2nd"]
INTERVALS += ["3nd", "4nd", "5nd", "6nd", "7nd", "OctUp"]
# The lengths of notes that a number stands for, as the delays in the sound showed.
NOTES = [f"1/{length}{kind}" for length in (32, 16, 8, 4, 2, 1) for kind in ("", "d", "t")]
HERTZ = [f"{i} Hz" for i in (27, 33, 47, 56, 82, 100, 150, 180, 220, 270, 330, 390, 470, 560, 680, 820, 1000, 1200)]
HERTZ += [f"{i} kHz" for i in (1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2, 10, 12, 15, 18)]
# What the knobs with texts may take. Those that go with its first value are tried on each.
TEXTS = [
    ["Off", "On", "Auto"], ["Mono", "Stereo"], ["Mono", "ST", "LR", "LCR", "Doubl"], ["Chorus", "Vibrato"],
    ["Off", "Chrous", "Vibrato"], ["Vibrato", "Tremolo"], ["Free", "Strike"], ["LP", "BP", "HP", "MP"],
    ["LowPass", "BandPass", "HighPass", "Notch", "Peak"], ["Sine", "Triangle", "Square"], INTERVALS, BEATS,
    ["Off", *HERTZ],
    ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"], ["A", "B", "C"],
    ["Major", "Dorian", "Phrygian", "Lydian", "Mixolydian", "Minor", "Locrian"],
    ["Deep", "Shallow", "v5th ^4th", "v4th ^3rd", "vOct ^Oct", "^2nd ^3rd", "^b3d ^3rd", "^3rd ^4th", "^4th ^5th",
     "^5th ^6th", "^5th ^7th"],
    ["v2Oct", "vOct", "v2nd", "^Oct", "^2Oct"], ["Bend", "Harm"], ["S", "H"], ["RS", "SingleCoil", "Humbucker"],
    ["Normal", "Contour"], ["Normal", "Thick", "Intense", "Bright"], ["Mod1", "Mod2"], ["Full", "Mid", "Hiss"],
    ["Off", "Low", "Medium", "Mid", "High", "Hi", "EvenHigher"], ["_4", "_8", "_12", "_20", "All"],
    ["Original", "1N4148", "Asymmetric", "LEDs"], [f"{i}W" for i in (2, 7, 10, 15, 20, 22, 30, 40, 50, 60, 100)],
    ["10 W", "45 W", "90 W"], ["Ch1", "Ch2", "Combine"], ["Off", "UltraLo"], ["Clean1", "Clean2", "OD1", "OD2"],
    ["Rhy1", "Rhy2", "Lead"], ["Raw", "Vintage", "Modern"], ["Ch 1", "Ch 2", "Ch 3"], ["HI1", "HI2", "Tweed"],
    ["Clean", "Crunch", "OD1", "OD2"], ["Green", "Orange", "Red"], ["Clean", "Fat", "Tweed"],
    ["CLN 1", "CLN 2", "EDGE", "DIST"], ["-10 dB", "-6 dB", "MAX"],
    [f"{i:+d} dB" if i else "0 dB" for i in range(-20, 22, 2)],
    ["LEFT", "CENTER", "RIGHT"], [f"Ch{i}Switch" for i in (1, 2, 3, 4)], ["CH1", "CH2", "CH3"], ["N", "B1", "B2"],
    ["Pre", "Post"], ["Cab", "VIR"], ["Condenser 414", "Dynamic 57", "Ribbon 121"],
    ["Spring 1", "Spring 2", "Spring 3", "Room", "Plate"],
    ["16 DK", "18 CHAMP", "110 TONE", "112 DLX", "112 MARK", "112 CALI", "112 MAZ", "112 TINY", "115 BMAN",
     "115 SVX", "212 TWIN", "212 BLUE", "212 H70", "212 JAZZ", "212 OPEN", "212 PPC", "212 REHO", "212 DZ",
     "410 SVX", "412 1960", "412 B30", "412 B8000", "412 B9000", "412 DBAG", "412 PPC", "412 RETS", "412 RKB",
     "412 RKV", "412 PIG", "412 GRN", "412 XXL", "412 STD", "412 BS", "412 HW", "412 F1", "412 T1", "412 V1",
     "412 M1", "810 SVX", "810 OBC"],
    ["Edge", "Crunch", "Mark 1"], ["MK 2", "MK 4", "Extreme"], ["180 Degrees", "90 Degrees"],
]  # fmt: skip
NUMBERS = [str(i) for i in (*range(25), 50, 70, 80, 90, 100)]
EFFECT_PLACES = [("StompA1", 6), ("StompB1", 6), ("LoopFxA", 4), ("RackA", 2), ("RackMaster", 6)]
EFFECT_SLOTS = [(place, i) for place, count in EFFECT_PLACES for i in range(count)]
CHAIN = {
    "amps": [("AmpA", None), ("AmpB", None), ("AmpC", None)],
    "effects": EFFECT_SLOTS,
    "cabinets": [("CabA", None)],
}


def read_package(folder: pathlib.Path) -> dict[str, bytes]:
    """The files of AmpliTube 5.pak that tell the gear."""
    found = {}
    with open(folder / "AmpliTube 5.pak", "rb") as f:
        count, end = struct.unpack("<QQ", f.read(26)[10:])
        listing, at = f.read(end), 0
        for _ in range(count):
            stop = listing.index(b"\0", at)
            name, (start, size) = listing[at:stop].decode(), struct.unpack_from("<QQ", listing, stop + 1)
            at = stop + 17
            if name.startswith("GearInfo/") or name == "Utils/CabInfo.xml":
                f.seek(start)
                found[name.split("/")[1].split(".")[0]] = f.read(size)
    return found


def models(text: bytes) -> list[dict]:
    """The gear of one of the lists, some of which have a comma after the last."""
    return json.loads(re.sub(r",(\s*[\]}])", r"\1", text.decode("utf-8-sig")))["Models"]


def stock_speakers(presets: pathlib.Path) -> dict[str, collections.Counter]:
    """How often the presets have which speakers in a cabinet."""
    found: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for path in presets.rglob("*.at5p"):
        for place in ("CabA", "CabB", "CabC"):
            cabinet = ET.fromstring(path.read_bytes().rstrip(b"\0")).find(place)
            if cabinet is not None and cabinet.get("SpeakerModel0"):
                speakers = tuple(plain(cabinet.get(f"SpeakerModel{i}", "")) for i in range(4))
                found[plain(cabinet.get("CabModel", ""))][speakers] += 1
    return found


class Asker:
    """Writes gear and knobs into an AmpliTube 5, and reads back what it makes of them."""

    def __init__(self, project: reabridge.Project, effect: reabridge.Effect, program: ET.Element) -> None:
        self._project, self._effect, self._program = project, effect, program

    async def __call__(self, gear: dict[tuple, str], knobs: dict[tuple, dict[str, str]]) -> dict[tuple, dict[str, str]]:
        program = ET.fromstring(ET.tostring(self._program))
        program.find("Chain").set("Preset", "Chain13")
        for place in gear:
            _gear_at(program, place, gear[place], knobs.get(place, {}))
        state = await self._effect.state()
        async with self._project.edit("ask AmpliTube 5") as edit:
            edit.set_state(self._effect, state_with_program(state, program))
        last = None
        while True:
            now = program_of(await self._effect.state())
            now.set("GUID", "")
            if last == (last := ET.tostring(now)) and all(_guid(now, place) == plain(gear[place]) for place in gear):
                return {place: dict(_knobs(now, place).attrib) for place in gear}
            await asyncio.sleep(0.2)


def _guid_key(place: tuple) -> str:
    return "CabModel" if place[0].startswith("Cab") else "Model" if place[1] is None else f"Stomp{place[1]}"


def _guid(program: ET.Element, place: tuple) -> str:
    return plain(program.find(place[0]).get(_guid_key(place), ""))


def _knobs(program: ET.Element, place: tuple) -> ET.Element:
    inner = "Cab" if place[0].startswith("Cab") else "Amp" if place[1] is None else f"Slot{place[1]}"
    return program.find(f"{place[0]}/{inner}")


def _gear_at(program: ET.Element, place: tuple, guid: str, knobs: dict[str, str]) -> None:
    program.find(place[0]).set(_guid_key(place), guid)
    element = _knobs(program, place)
    element.attrib.clear()
    element.attrib.update(knobs)


async def ask_knobs(ask: Asker, gear: dict[tuple, str], algorithm: int | None = None) -> dict[tuple, dict[str, list]]:
    """The knobs of each gear as [first value, kind], by the name they are kept under."""
    chosen = {} if algorithm is None else {"Algo": str(algorithm)}
    first = await ask(gear, {place: chosen for place in gear})
    shown = {place: {k: v for k, v in knobs.items() if not HIDDEN.fullmatch(k)} for place, knobs in first.items()}
    still = {"BPMSync": "0"} | chosen  # if synchronized, the times follow the beats

    async def with_numbers(value) -> dict[tuple, dict[str, str]]:
        asked = {p: {k: value(p, k) if is_number(v) else v for k, v in knobs.items()} for p, knobs in shown.items()}
        for knobs in asked.values():
            if "Gain_MarshallJMP1" in knobs:  # its display has the gain again, and that is what counts
                knobs["DataValue21_MarshallJMP1"] = knobs["Gain_MarshallJMP1"]
        return await ask(gear, {p: knobs | still for p, knobs in asked.items()})

    low, high = await with_numbers(lambda p, k: "-1000000"), await with_numbers(lambda p, k: "1000000")
    between = await with_numbers(lambda p, k: repr(_between(float(low[p][k]), float(high[p][k]))))
    taken: dict[tuple, dict[str, list[str]]] = {p: collections.defaultdict(list) for p in gear}
    unclear = {p: [k for k, v in knobs.items() if not is_number(v) or low[p][k] == high[p][k]]
               for p, knobs in shown.items()}  # fmt: skip
    for i in range(max(map(len, (NUMBERS, *TEXTS))) * 3):
        tried = {p: {k: c[i] for k in unclear[p] if i < len(c := _candidates(k, shown[p][k]))} for p in gear}
        if not any(tried.values()):
            break
        back = await ask(gear, {p: first[p] | tried[p] for p in gear})
        for p in gear:
            for k, value in tried[p].items():
                if back[p][k] == value:
                    taken[p][k].append(value)
    result: dict[tuple, dict[str, list]] = {p: {} for p in gear}
    for p, knobs in shown.items():
        for k, v in knobs.items():
            kind = _kind(k, v, low[p][k], high[p][k], between[p][k], taken[p].get(k, []))
            if k.endswith("_ts") and kind == {"low": 0, "high": len(NOTES) - 1, "step": 1}:
                kind = {"numbered": NOTES}
            if kind is not None:
                result[p][k] = [v if v in kind.get("choices", [v]) else kind["choices"][0], kind]
    return result


async def ask_algorithms(ask: Asker, gear: dict[tuple, str]) -> dict[tuple, dict]:
    """What the table has for pedals with algorithms: the knobs of all, and those of each."""
    told: dict[tuple, dict] = {place: {"knobs": {}, "algorithms": {}} for place in gear}
    for number in range(ALGORITHMS):
        for place, knobs in (await ask_knobs(ask, gear, number)).items():
            start = next(key for key in knobs if key.endswith("_X-MODE")).removesuffix("X-MODE")
            name = start.replace("_", " ").strip().title()
            own = {key: knob for key, knob in knobs.items() if key.startswith(start)}
            told[place]["algorithms"][name] = {
                key.removeprefix(start).removesuffix("_ts").replace("-", "_").lower()
                + "_note" * key.endswith("_ts"): [key, *knob]
                for key, knob in own.items()
            }
            common = {key: knob for key, knob in knobs.items() if key not in own}
            names = readable(list(common))
            told[place]["knobs"] = {names[key]: [key, *knob] for key, knob in common.items()}
    for entry in told.values():
        numbers = {"numbered": list(entry["algorithms"])}
        entry["knobs"] = {"algorithm": ["Algo", "0", numbers]} | entry["knobs"]
    return told


def _candidates(key: str, value: str) -> list[str]:
    if key == "LeslieII_MicSetup":  # which is 0 until it is chosen
        value = "180 Degrees"
    if is_number(value):
        return NUMBERS
    return list(dict.fromkeys(text for texts in TEXTS if value in texts for text in texts))


def _between(low: float, high: float) -> float:
    return low + 0.3717 * (high - low)  # whole for no usual limits


def _kind(key: str, value: str, low: str, high: str, between: str, taken: list[str]) -> dict | None:
    if taken and not is_number(taken[0]):
        return {"choices": taken} if len(taken) > 1 else None
    if not is_number(value):
        return None
    if low == high:
        if taken in (["0", "1"], ["1"] if value == "1" else None):
            return {"switch": True}
        steps = [int(v) for v in taken]
        if len(steps) < 2:
            return None
        if steps == list(range(steps[0], steps[-1] + 1)):
            return {"low": steps[0], "high": steps[-1], "step": 1}
        return {"choices": taken}
    bottom, top = float(low), float(high)
    if _is_amplitude(key, bottom, top):
        return {"low": _decibels(bottom), "high": _decibels(top), "decibels": True}
    kind = {"low": bottom, "high": top}
    if float(between).is_integer() and abs(float(between) - _between(bottom, top)) > 1e-3 and float(value).is_integer():
        kind["step"] = 1
        if (bottom, top) == (0, 1):
            return {"switch": True}
    return kind


def _is_amplitude(key: str, low: float, high: float) -> bool:
    """Whether the limits are whole decibels, and no limits that other knobs have too."""
    if not 0 < low < 1 or any(abs(20 * math.log10(end) - _decibels(end)) > 1e-4 for end in (low, high)):
        return False
    return re.search("Gain|Threshold", key) is not None or any(len(f"{end:g}") > 5 for end in (low, high))


def _decibels(amplitude: float) -> int:
    return round(20 * math.log10(amplitude))


def is_number(text: str) -> bool:
    return re.fullmatch(r"[-+]?[\d.]+(e[-+]?\d+)?", text) is not None


def readable(keys: list[str]) -> dict[str, str]:
    """Names for the knobs: those they are kept under, without the gear at their ends."""
    ends = collections.Counter(key.rsplit("_", 1)[1] for key in keys if "_" in key)
    enough = min(len(keys), max(2, 0.4 * len(keys)))
    cut = {end for end, count in ends.items() if count >= enough and not end.isdigit()}
    names = {}
    for key in keys:
        name = key.removeprefix("LeslieII_")
        if key.startswith("Volume_Amp"):
            name = "Volume"
        elif "_" in name and name.rsplit("_", 1)[1] in cut:
            name = name.rsplit("_", 1)[0]
        name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", name)
        names[key] = re.sub(r"_+", "_", name.replace("-", "_")).strip("_").lower()
    if len(set(names.values())) != len(names):
        raise SystemExit(f"two knobs have one name: {names}")
    return names


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=pathlib.Path, help="where AmpliTube 5 is installed")
    parser.add_argument("presets", type=pathlib.Path, help="its presets")
    parser.add_argument("project", help="a new project to ask in, as a path of the machine of REAPER")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=47800)
    parser.add_argument("--only", help="ask only about the gear with this in its name, and print it")
    arguments = parser.parse_args()
    package, stock = read_package(arguments.folder), stock_speakers(arguments.presets)
    lists = {name: [m for m in models(package[name]) if m["Name"] not in ("Empty", "None")]
             for name in ("Amps", "Stomps", "Racks", "Cabs", "Speakers", "Mics")}  # fmt: skip
    pedals = {m["Name"] for m in lists["Stomps"]}
    named = {
        "amps": {m["Name"]: m["Guid"] for m in lists["Amps"]},
        "effects": {m["Name"]: m["Guid"] for m in lists["Stomps"]}
        | {m["Name"] + " (rack)" * (m["Name"] in pedals): m["Guid"] for m in lists["Racks"]},
        "cabinets": {m["Name"]: m["Guid"] for m in lists["Cabs"]},
    }
    speakers = {plain(m["Guid"]): m["Name"] for m in lists["Speakers"]}
    # This XML is not well-formed.
    drawn = re.findall(rb'ModelIDs="(\d+)"(.*?)</Cabinet>', package["CabInfo"], re.DOTALL)
    cones = {int(number): cabinet.count(b"<Cone ") for number, cabinet in drawn}
    table: dict = {kind: {} for kind in named}
    async with reabridge.connect(arguments.project, create=True, host=arguments.host, port=arguments.port) as project:
        async with project.edit("ask AmpliTube 5") as edit:
            effect = edit.add_effect(edit.add_track("AmpliTube 5"), "AmpliTube 5")
        await asyncio.sleep(10)
        ask = Asker(project, effect, program_of(await effect.state()))
        for kind, gear in named.items():
            todo = [n for n in gear if n not in ALGORITHMIC and (not arguments.only or arguments.only in n)]
            for start in range(0, len(todo), len(CHAIN[kind])):
                placed = dict(zip(CHAIN[kind], todo[start:]))
                if kind != "cabinets" or placed[CHAIN[kind][0]] in (*ROTARY, "Vibratone", *FIXED):
                    for place, knobs in (await ask_knobs(ask, {p: gear[n] for p, n in placed.items()})).items():
                        names = readable(list(knobs))
                        table[kind][placed[place]] = {"knobs": {names[k]: [k, *knob] for k, knob in knobs.items()}}
                print(kind, start + len(placed), "of", len(todo), flush=True)
        if not arguments.only or arguments.only in ALGORITHMIC:
            placed = dict(zip(EFFECT_SLOTS, ALGORITHMIC))
            for place, told in (await ask_algorithms(ask, {p: named["effects"][n] for p, n in placed.items()})).items():
                table["effects"][placed[place]] = told
    if not arguments.only:
        for kind, gear in named.items():
            table[kind] = {name: {"guid": guid.lower()} | table[kind].get(name, {}) for name, guid in gear.items()}
    for model in lists["Cabs"]:
        if model["Name"] in table["cabinets"]:
            count, cabinet = cones.get(model["Model"], 1), table["cabinets"][model["Name"]]
            cabinet["cones"] = count
            cabinet["mics"] = "rotary" if model["Name"] in ROTARY else FIXED.get(model["Name"], "free")
            if model["Name"] not in (*OWN_SPEAKERS, *FIXED):
                usual: collections.Counter = collections.Counter()
                for found, times in stock.get(plain(model["Guid"]), {}).items():
                    usual[found[:count]] += times
                most = usual.most_common(1)
                cabinet["speakers"] = [speakers[s] for s in most[0][0]] if most else ["Brit 80"] * count
    if arguments.only:
        print(json.dumps(table, indent=1))
        return
    table["speakers"] = {m["Name"]: plain(m["Guid"]) for m in lists["Speakers"]}
    table["mics"] = {m["Name"]: m["Guid"].lower() for m in lists["Mics"]}
    TABLE.write_text(_text(table))


def _text(table: dict) -> str:
    """JSON with one line for each gear, so that a change is easy to see."""
    kinds = []
    for kind, gear in table.items():
        lines = [f"  {json.dumps(name)}: {json.dumps(entry)}" for name, entry in gear.items()]
        kinds.append(f" {json.dumps(kind)}: {{\n" + ",\n".join(lines) + "\n }")
    return "{\n" + ",\n".join(kinds) + "\n}\n"


if __name__ == "__main__":
    asyncio.run(main())
