"""Tests on made-up kicks, for which the answers are known."""

import numpy as np
import pytest
from test_hits import RATE, TIMES, kicks

from reabridge_kit import Sound, compare_takes


def with_pop(sound, time, size):
    samples = sound.samples.copy()
    first = round(time * RATE)
    samples[first : first + 400] += size * np.random.default_rng(1).uniform(-1, 1, 400)
    return Sound(samples, RATE)


def louder(sound, db):
    return Sound(sound.samples * 10 ** (db / 20), RATE)


def test_gives_the_mean_and_the_spread():
    result = compare_takes([louder(kicks(TIMES), db) for db in (1, 2, 3)], kicks(TIMES))
    for spread in (result.peak, result.rms, result.loudness, *result.bands.values(), *result.moments.values()):
        assert spread.takes == pytest.approx((1, 2, 3), abs=0.01)
        assert (spread.mean, spread.deviation, spread.error) == pytest.approx((2, 1, 3**-0.5), abs=0.01)
    assert result.strays == [] and "WARNING" not in str(result)


@pytest.mark.parametrize("near", [None, TIMES])
@pytest.mark.parametrize("size", [0.3, 3.0])  # quieter than a hit, and far louder than any
def test_reports_pops_away_from_the_hits(near, size):
    plain = kicks(TIMES)
    result = compare_takes([plain, with_pop(plain, 1.25, size), plain], plain, near=near)
    [stray] = result.strays
    assert (stray.take, stray.seconds) == (1, pytest.approx(1.25, abs=0.002))
    assert stray.peak_db == pytest.approx(20 * np.log10(size), abs=1)
    assert "WARNING: take 1" in str(result)
    assert result.peak.takes == pytest.approx((0, 0, 0), abs=0.01)  # the hits are still told from the pop


def test_the_ringing_of_a_hit_is_not_reported():
    plain = kicks(TIMES, bump=0.1)
    assert compare_takes([plain, plain], plain).strays == []
    assert [s.take for s in compare_takes([plain, with_pop(plain, 0.68, 2.0)], plain, near=TIMES).strays] == [1]


def test_reports_what_all_takes_have_where_no_hit_is():
    with_another = kicks([*TIMES, 1.25])
    strays = compare_takes([with_another] * 3, kicks(TIMES), near=TIMES).strays
    assert [(s.take, round(s.seconds, 2)) for s in strays] == [(0, 1.25), (1, 1.25), (2, 1.25)]
    assert compare_takes([with_another] * 3, kicks(TIMES)).strays == []


def test_needs_more_than_one_take():
    with pytest.raises(ValueError, match="two takes"):
        compare_takes([kicks(TIMES)], kicks(TIMES))
