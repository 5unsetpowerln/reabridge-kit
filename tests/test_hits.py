"""Tests on made-up kicks, for which the answers are known."""

import numpy as np
import pytest
import soundfile
from reabridge import Audio

from reabridge_kit import Sound, compare_hits, find_hits, read_sound

RATE = 44100
TIMES = [0.1, 0.6, 0.95, 1.5, 2.0]


def kicks(times, *, low=1.0, click=1.0, bump=0.0, rate=RATE, seconds=2.5):
    """Kicks with a click of 3 kHz and a tone falling to 60 Hz, which may swell again after 60 ms."""
    samples = np.zeros(round(seconds * rate))
    t = np.arange(round(0.25 * rate)) / rate
    tone = np.sin(2 * np.pi * np.cumsum(60 + 100 * np.exp(-t / 0.01)) / rate) * np.exp(-t / 0.06)
    again = np.where(t > 0.06, np.sin(2 * np.pi * 200 * (t - 0.06)) * np.exp(-(t - 0.06) / 0.02), 0)
    tick = np.sin(2 * np.pi * 3000 * t) * np.exp(-t / 0.004)
    kick = 0.4 * low * tone + 0.2 * click * tick + bump * again
    for time in times:
        i = round(time * rate)
        samples[i : i + len(kick)] += kick[: len(samples) - i]
    return Sound(samples, rate)


def test_finds_where_hits_begin():
    assert find_hits(kicks(TIMES)) == pytest.approx(TIMES, abs=0.002)


def test_a_swell_after_a_hit_is_not_a_hit():
    assert find_hits(kicks(TIMES, bump=0.1)) == pytest.approx(TIMES, abs=0.002)


def test_finds_quiet_hits_near_given_times():
    loud, quiet = kicks([0.5, 1.5]), kicks([1.0])
    sound = Sound(loud.samples + 0.1 * quiet.samples, RATE)
    assert find_hits(sound) == pytest.approx([0.5, 1.5], abs=0.002)
    assert find_hits(sound, near=[0.52, 0.97, 1.5, 2.1]) == pytest.approx([0.5, 1.0, 1.5], abs=0.002)


def test_silence_has_no_hits():
    assert find_hits(Sound(np.zeros(RATE), RATE)) == []
    with pytest.raises(ValueError, match="0 and 5 hits"):
        compare_hits(Sound(np.zeros(RATE), RATE), kicks(TIMES))


def test_tells_where_two_sounds_differ():
    late = [t + d for t, d in zip(TIMES, (0.02, 0.0, 0.04, 0.01, 0.03))]
    result = compare_hits(kicks(late, low=0.5), kicks(TIMES))
    assert len(result.pairs) == 5
    assert [a - b for a, b in result.pairs] == pytest.approx([0.02, 0.0, 0.04, 0.01, 0.03], abs=0.001)
    assert result.bands[50, 90].mean == pytest.approx(-6, abs=0.3)
    assert result.bands[2000, 5000].mean == pytest.approx(0, abs=0.3)
    assert result.moments[0.06, 0.1].mean == pytest.approx(-6, abs=0.3)
    assert result.bands[50, 90].low == pytest.approx(result.bands[50, 90].high, abs=0.5)  # alike for every hit
    assert "50-90 Hz" in str(result)


def test_levels_are_those_of_the_sound():
    tone = Sound(np.sin(2 * np.pi * 1000 * np.arange(RATE) / RATE), RATE)
    result = compare_hits(tone, tone, hits=([0.1], [0.1]), seconds=0.4)
    assert result.peak.first == pytest.approx(0, abs=0.01)
    assert result.rms.first == pytest.approx(-3.01, abs=0.01)
    assert result.bands[800, 2000].first == pytest.approx(-3.01, abs=0.2)
    assert result.loudness.first == pytest.approx(-3.01, abs=0.05)  # as BS.1770 has it


def test_leaves_out_hits_that_run_into_the_next():
    result = compare_hits(kicks(TIMES), kicks(TIMES), seconds=0.4)
    assert [a for a, _ in result.pairs] == pytest.approx([0.1, 0.95, 1.5, 2.0], abs=0.002)


def test_compares_sounds_of_different_rates():
    result = compare_hits(kicks(TIMES), kicks(TIMES, rate=48000))
    assert len(result.pairs) == 5
    assert abs(result.rms.mean) < 0.1 and abs(result.bands[2000, 5000].mean) < 0.3


def test_reads_what_an_item_plays(tmp_path):
    path = tmp_path / "ramp.wav"
    ramp = np.linspace(0, 0.5, RATE)
    soundfile.write(path, np.column_stack([ramp, ramp]), RATE, subtype="FLOAT")

    assert read_sound(path).samples == pytest.approx(ramp, abs=1e-6)
    item = read_sound(Audio(str(path), 0.5, 1.0, False, -20.0), seconds=0.1)
    assert item.seconds == pytest.approx(0.1)
    assert item.samples[0] == pytest.approx(0.025, abs=1e-4)
    backwards = read_sound(Audio(str(path), 0.5, 1.0, True, 0.0))
    assert backwards.samples[0] == pytest.approx(0.25, abs=1e-4) and backwards.samples[-1] == pytest.approx(0)
    with pytest.raises(ValueError, match="render it"):
        read_sound(Audio(str(path), 0.0, 1.5, False, 0.0))
