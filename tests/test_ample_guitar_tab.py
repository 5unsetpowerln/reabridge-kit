import zipfile

import pytest

from reabridge_kit.ample_guitar import RiffNoise, RiffPoint, RiffSlideOut, Stroke, Tab

_TUNING = "40 45 50 55 59 64"


def has(name, value="<Enable />"):
    return f'<Property name="{name}">{value}</Property>'


def note(string, fret, properties="", more=""):
    return (
        f'<Note id="%d">{more}<Properties>{has("String", f"<String>{6 - string}</String>")}'
        f"{has('Fret', f'<Fret>{fret}</Fret>')}{properties}</Properties></Note>"
    )


def beat(value, notes=(), dynamic="F", properties="", more="", rhythm=""):
    return value, notes, dynamic, properties, more, rhythm


def slide(flags):
    return has("Slide", f"<Flags>{flags}</Flags>")


def tie(origin, destination):
    return f'<Tie origin="{str(origin).lower()}" destination="{str(destination).lower()}" />'


DEAD, MUTED = has("Muted"), has("PalmMuted")
DOWN, UP = (has("Brush", f"<Direction>{way}</Direction>") for way in ("Down", "Up"))


def tab(tmp_path, *measures, tuning=_TUNING, time="4/4"):
    parts = {tag: [] for tag in ("MasterBars", "Bars", "Voices", "Beats", "Notes", "Rhythms")}
    for place, measure in enumerate(measures):
        voices = []
        for voice in measure if isinstance(measure, tuple) else (measure,):
            beats = []
            for value, notes, dynamic, properties, more, rhythm in voice:
                ids = []
                for element in notes:
                    ids.append(str(len(parts["Notes"])))
                    parts["Notes"].append(element % len(parts["Notes"]))
                id_ = len(parts["Beats"])
                beats.append(str(id_))
                parts["Rhythms"].append(f'<Rhythm id="{id_}"><NoteValue>{value}</NoteValue>{rhythm}</Rhythm>')
                played = f"<Notes>{' '.join(ids)}</Notes>" if ids else ""
                parts["Beats"].append(
                    f'<Beat id="{id_}"><Dynamic>{dynamic}</Dynamic>{more}<Rhythm ref="{id_}" />{played}'
                    f"<Properties>{properties}</Properties></Beat>"
                )
            voices.append(str(len(parts["Voices"])))
            parts["Voices"].append(f'<Voice id="{voices[-1]}"><Beats>{" ".join(beats)}</Beats></Voice>')
        parts["Bars"].append(f'<Bar id="{place}"><Voices>{" ".join(voices)} -1 -1</Voices></Bar>')
        parts["MasterBars"].append(f"<MasterBar><Time>{time}</Time><Bars>{place}</Bars></MasterBar>")
    score = (
        "<GPIF><Score><Title>Mine</Title></Score><MasterTrack><Automations><Automation><Type>Tempo</Type>"
        "<Value>90 2</Value></Automation></Automations></MasterTrack>"
        f'<Tracks><Track id="0"><Name>Lead</Name>{has("Tuning", f"<Pitches>{tuning}</Pitches>")}</Track></Tracks>'
        + "".join(f"<{tag}>{''.join(elements)}</{tag}>" for tag, elements in parts.items())
        + "</GPIF>"
    )
    with zipfile.ZipFile(tmp_path / "mine.gp", "w") as file:
        file.writestr("Content/score.gpif", score)
    return Tab.load(tmp_path / "mine.gp")


def heard(riff):
    return [(n.string, n.fret, n.start, n.length) for n in riff.notes]


def test_notes_come_with_their_places_and_dynamics(tmp_path):
    dot = '<AugmentationDot count="1" />'
    triplet = '<PrimaryTuplet num="3" den="2" />'
    made = tab(
        tmp_path,
        [beat("Quarter", [note(6, 3)], "PPP"), beat("Half", [note(1, 0)], "MF", rhythm=dot)],
        [beat("Eighth", [note(2, 5)], rhythm=triplet), beat("Eighth", [note(2, 6)], rhythm=triplet)],
    )
    riff = made.riff()
    assert (made.tracks, made.measures(), riff.name, riff.tempo, riff.measures) == (["Lead"], 2, "Mine", 90, 2)
    third = pytest.approx(1 / 3)
    assert heard(riff) == [(6, 3, 0, 1), (1, 0, 1, 3), (2, 5, 4, third), (2, 6, pytest.approx(13 / 3), third)]
    assert [n.velocity for n in riff.notes] == [15, 80, 100, 100]


def test_a_part_starts_at_the_beginning_of_the_riff(tmp_path):
    made = tab(tmp_path, [beat("Whole", [note(1, 1)])], [beat("Whole", [note(1, 2)])], [beat("Whole", [note(1, 3)])])
    assert heard(made.riff(first=2, last=2)) == [(1, 2, 0, 4)]
    assert heard(made.riff(first=2)) == [(1, 2, 0, 4), (1, 3, 4, 4)]
    for first, last in ((0, 1), (2, 1), (1, 4)):
        with pytest.raises(ValueError):
            made.riff(first=first, last=last)


def test_ties_and_ringing_notes_are_longer(tmp_path):
    rings = "<LetRing />"
    riff = tab(
        tmp_path,
        [beat("Half", [note(1, 1, more=tie(True, False))]), beat("Half", [note(1, 1, more=tie(False, True))])],
        [
            beat("Quarter", [note(2, 1, more=rings)]),
            beat("Quarter", [note(3, 1, more=rings)]),
            beat("Quarter", [note(2, 2)]),
        ],
        [beat("Quarter", [note(4, 1, more=rings)]), beat("Quarter", [note(5, 1)]), beat("Quarter")],
    ).riff()
    assert heard(riff) == [(1, 1, 0, 4), (2, 1, 4, 2), (3, 1, 5, 3), (2, 2, 6, 1), (4, 1, 8, 2), (5, 1, 9, 1)]


def test_ways_to_play(tmp_path):
    natural, pinch = (has("HarmonicType", f"<HType>{kind}</HType>") for kind in ("Natural", "Pinch"))
    riff = tab(
        tmp_path,
        [
            beat("Quarter", [note(4, 2, MUTED), note(5, 2)]),
            beat("Quarter", [note(3, 12, natural)]),
            beat("Quarter", [note(3, 5, pinch)]),
            beat("Quarter", [note(3, 5, slide(16))], more="<GraceNotes>BeforeBeat</GraceNotes>"),
            beat("Quarter", [note(3, 5, slide(16), "<Accent>8</Accent>")]),
        ],
    ).riff()
    ways = ["Palm Mute", "Palm Mute", "Natural Harmonic", "Pinch Harmonic", "Slide In"]
    assert [n.articulation for n in riff.notes] == ways
    assert [n.velocity for n in riff.notes][-2:] == [100, 126]


def test_slides_and_hammer_ons_overlap_the_next_note(tmp_path):
    riff = tab(
        tmp_path,
        [
            beat("Quarter", [note(3, 5, has("HopoOrigin"))]),
            beat("Quarter", [note(3, 7, slide(2))]),
            beat("Quarter", [note(3, 9, slide(1))]),  # leads nowhere
            beat("Quarter", [note(2, 5, slide(4))]),
        ],
    ).riff()
    assert [n.legato for n in riff.notes] == ["Hammer-On & Pull-Off", "Slide", None, None]
    assert riff.notes[0].start + riff.notes[0].length > riff.notes[1].start
    assert riff.notes[2].length == 1
    assert riff.slide_outs == [RiffSlideOut(3.5, 0.125, 30)]


def test_voices_sound_together(tmp_path):
    upper = [beat("Half", [note(1, 3, slide(1))]), beat("Half", [note(1, 5)])]
    riff = tab(tmp_path, (upper, [beat("Whole", [note(6, 3)])])).riff()
    assert heard(riff) == [(6, 3, 0, 4), (1, 3, 0, pytest.approx(2, abs=0.05)), (1, 5, 2, 2)]
    assert [n.legato for n in riff.notes] == [None, "Slide", None]


def test_vibrato_and_bends_are_curves(tmp_path):
    numbers = {"OriginOffset": 0, "OriginValue": 0, "MiddleOffset1": 50, "MiddleOffset2": 50, "MiddleValue": 50}
    numbers |= {"DestinationOffset": 100, "DestinationValue": 100}
    bend = has("Bended") + "".join(has(f"Bend{name}", f"<Float>{value}</Float>") for name, value in numbers.items())
    shaken = note(3, 5, more="<Vibrato>Slight</Vibrato>")
    made = tab(tmp_path, [beat("Half", [shaken]), beat("Half", [note(3, 5, bend)])])
    curves = made.riff().curves
    assert curves[1] == [RiffPoint(0, 93), RiffPoint(2, 0)]
    assert [(p.at, p.value) for p in curves["bend"]] == [(2, 0), (3, 50), (pytest.approx(4, abs=0.02), 100), (4, 0)]
    assert [p.shape is None for p in curves["bend"]] == [False, False, True, True]
    assert [p.value for p in made.riff(bend_range=4).curves["bend"]][1] == 25
    with pytest.raises(ValueError, match="bend_range"):
        made.riff(bend_range=1)


def test_a_brush_goes_over_the_strings(tmp_path):
    chord = [note(4, 2), note(3, 2), note(2, 1)]
    riff = tab(tmp_path, [beat("Half", chord, properties=DOWN), beat("Half", chord, properties=UP)]).riff()
    assert [n.string for n in riff.notes] == [4, 3, 2, 2, 3, 4]
    assert 0 < riff.notes[1].start < riff.notes[2].start < 0.1
    assert all(n.start + n.length == pytest.approx(2) for n in riff.notes[:3])


def test_dead_beats_are_noises(tmp_path):
    riff = tab(
        tmp_path,
        [
            beat("Quarter", [note(3, 0, DEAD)], properties=has("Slapped")),
            beat("Quarter", [note(3, 0, DEAD)], "P"),
            beat("Quarter", [note(1, 0, DEAD, "<AntiAccent>Normal</AntiAccent>")]),
            beat("Quarter", [note(1, 0, DEAD), note(2, 3)]),
        ],
    ).riff()
    assert riff.noises == [
        RiffNoise(0, 1, "Scratch", 100),
        RiffNoise(1, 1, "Upstroke Noise 1", 50),
        RiffNoise(2, 1, "Silent Press", 100),
    ]
    assert heard(riff) == [(2, 3, 3, 1)]


def test_a_measure_becomes_a_pattern(tmp_path):
    chord = [note(4, 2), note(3, 2), note(2, 1)]
    damped = [note(4, 2, MUTED), note(3, 2)]
    made = tab(
        tmp_path,
        [beat("Whole", [note(1, 1)])],
        [
            beat("Quarter", chord, properties=DOWN),
            beat("Eighth", damped, "MF", properties=UP),
            beat("Eighth"),
            beat("Quarter", [note(6, 0, DEAD)]),
            beat("Quarter", [note(6, 0), note(1, 0)]),
        ],
    )
    assert made.pattern(2).strokes == [
        Stroke("Down", 1, 4, 100),
        Stroke("Damped Up", 5, 2, 80),
        Stroke("Mute 2", 7, 2, 30),
        Stroke("Mute 1", 9, 4, 100),
        Stroke("String 6", 13, 4, 100),
        Stroke("String 1", 13, 4, 100),
    ]


def test_what_is_no_tab_for_a_guitar_is_refused(tmp_path):
    bass = tab(tmp_path, [beat("Whole", [note(6, 1)])], tuning="28 33 38 43")
    with pytest.raises(ValueError, match="4 strings"):
        bass.riff()
    with pytest.raises(ValueError, match="tracks"):
        bass.riff(track=2)
    (tmp_path / "other.gp").write_bytes(b"no tab")
    with pytest.raises(ValueError, match="other.gp"):
        Tab.load(tmp_path / "other.gp")
