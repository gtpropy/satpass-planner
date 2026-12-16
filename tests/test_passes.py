"""Check the Skyfield-based pass finder against independently written orbit math."""

from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from satpass.orbit import GroundStation, ground, to_time, to_unix
from satpass.passes import Options, predict
from satpass.tle import TLEError, load_tle_file, normalise_source, parse_tle

from . import reference_math

DATA = Path(__file__).parent / "data" / "spnex.tle"
STATIONS = [(27.7172, 85.3240, 1400), (69.65, 18.96, 10), (-33.87, 151.21, 30), (0.0, -78.5, 2850)]
STEP = 5.0  # seconds between brute force samples


@pytest.mark.parametrize("lat,lon,alt", STATIONS)
@pytest.mark.parametrize("threshold", [0.0, 10.0])
def test_matches_independent_math(lat, lon, alt, threshold):
    sat = load_tle_file(DATA)[-1]
    result = predict([sat], GroundStation(lat, lon, alt), Options(date(2026, 12, 14), 20, threshold),
                     timezone.utc)
    station = reference_math.GroundStation(lat, lon, alt)

    def elevation(times):
        return reference_math.look(sat.satrec, station, times).elevation

    # Every reported time and angle must be right according to the other math.
    for p in result.passes:
        at = elevation([p.aos.timestamp(), p.tca.timestamp(), p.los.timestamp()])
        assert abs(at[0] - threshold) < 0.3, p
        assert abs(at[2] - threshold) < 0.3, p
        assert abs(at[1] - p.max_elevation) < 0.3, p
        assert 0 < p.max_az_rate <= 180, p

    # And no pass may be missing: compare with brute force sampling.
    start = datetime(2026, 12, 14, tzinfo=timezone.utc).timestamp()
    times = np.arange(start, start + 20 * 86400, STEP)
    above = elevation(times) > threshold
    rises = times[1:][above[1:] & ~above[:-1]]
    sets = times[1:][~above[1:] & above[:-1]]
    assert len(rises) > 10
    for rise in rises:
        setting = sets[sets > rise]
        if not len(setting) or elevation(np.arange(rise, setting[0], 1.0)).max() < threshold + 0.2:
            continue
        assert any(abs(p.aos.timestamp() - rise) <= STEP + 3 for p in result.passes), rise


def test_matches_sample_schedule():
    """First rows of a schedule supplied for OBJECT J near Kathmandu."""
    sample = [("09:55:59", "10:06:04", 13.9), ("11:29:59", "11:41:05", 25.3),
              ("22:06:18", "22:18:09", 55.8), ("23:43:12", "23:50:47", 5.5)]  # fmt: skip
    result = predict([load_tle_file(DATA)[-1]], GroundStation(27.7172, 85.3240, 1400),
                     Options(date(2026, 12, 14), 1), ZoneInfo("Asia/Kathmandu"))
    assert len(result.passes) == len(sample)
    for p, (aos, los, peak) in zip(result.passes, sample):
        for got, want in ((p.aos, aos), (p.los, los)):
            expected = datetime.fromisoformat(f"2026-12-14T{want}+05:45")
            assert abs((got - expected).total_seconds()) <= 5
        assert abs(p.max_elevation - peak) < 0.3


def test_time_conversion_keeps_leap_seconds():
    stamps = [0.0, 1_000_000_000.0, 1_797_000_000.0]
    assert to_unix(to_time(stamps)) == pytest.approx(stamps, abs=1e-3)


def test_all_satellites_and_day_numbering():
    sats = load_tle_file(DATA)
    assert len(sats) == 9
    result = predict(sats, GroundStation(27.7, 85.3), Options(date(2026, 12, 14), 3),
                     ZoneInfo("Asia/Kathmandu"))
    for day, passes in result.by_day().items():
        assert [p.number for p in passes] == list(range(1, len(passes) + 1))
        assert all(p.aos.date() == day for p in passes)
        assert all(p.aos < p.tca < p.los for p in passes)


def test_geostationary_is_reported_as_continuous():
    geo = parse_tle(
        "GEO TEST\n"
        "1 99999U 20001A   26348.00000000  .00000000  00000+0  00000+0 0  9990\n"
        "2 99999   0.0100   0.0000 0001000   0.0000   0.0000  1.00270000    10\n"
    )
    # Put the station right below wherever this satellite sits.
    lon = float(ground(geo[0].sky, geo[0].epoch.timestamp()).longitude[0])
    result = predict(geo, GroundStation(0, lon), Options(date(2026, 12, 14), 2), timezone.utc)
    assert len(result.passes) == 1 and result.passes[0].continuous


def test_bad_input():
    with pytest.raises(TLEError):
        parse_tle("No GP data found")
    with pytest.raises(TLEError):
        normalise_source("file:///etc/passwd")
    with pytest.raises(ValueError):
        GroundStation(91, 0)


def test_shortcuts():
    assert "CATNR=67001" in normalise_source("67001")
    assert "INTDES=2025-292" in normalise_source("2025-292")
    assert "FORMAT=tle" in normalise_source("https://celestrak.org/NORAD/elements/gp.php?CATNR=1&FORMAT=json")
