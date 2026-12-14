"""Check our pass finder against Skyfield, an independent implementation."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from skyfield.api import EarthSatellite, load, wgs84

from satpass.orbit import GroundStation
from satpass.passes import Options, predict
from satpass.tle import TLEError, load_tle_file, normalise_source, parse_tle

DATA = Path(__file__).parent / "data" / "spnex.tle"
STATIONS = [(27.7172, 85.3240, 1400), (69.65, 18.96, 10), (-33.87, 151.21, 30), (0.0, -78.5, 2850)]


def skyfield_passes(sat, station, start, end, threshold):
    ts = load.timescale()
    body = EarthSatellite(sat.line1, sat.line2, sat.name, ts)
    place = wgs84.latlon(station.latitude, station.longitude, station.altitude_m)
    times, events = body.find_events(place, ts.from_datetime(start), ts.from_datetime(end),
                                     altitude_degrees=threshold)
    out, current = [], {}
    for t, e in zip(times, events):
        if e == 0:
            current = {"aos": t.utc_datetime()}
        elif e == 1 and current:
            alt = (body - place).at(t).altaz()[0].degrees
            current["max"] = max(current.get("max", -90), alt)
        elif e == 2 and current:
            current["los"] = t.utc_datetime()
            out.append(current)
            current = {}
    return out


@pytest.mark.parametrize("lat,lon,alt", STATIONS)
@pytest.mark.parametrize("threshold", [0.0, 10.0])
def test_matches_skyfield(lat, lon, alt, threshold):
    sat = load_tle_file(DATA)[-1]
    station = GroundStation(lat, lon, alt)
    result = predict([sat], station, Options(date(2026, 12, 14), 20, threshold), timezone.utc)
    start = datetime(2026, 12, 14, tzinfo=timezone.utc)
    reference = skyfield_passes(sat, station, start - timedelta(hours=1),
                                start + timedelta(days=20, hours=1), threshold)
    reference = [r for r in reference if start <= r["aos"] < start + timedelta(days=20)]

    def near(p):
        return [r for r in reference if abs((p.aos - r["aos"]).total_seconds()) < 60]

    for p in result.passes:
        matches = near(p)
        if not matches:
            # Only grazing passes may differ between implementations.
            assert p.max_elevation < threshold + 0.2, p
            continue
        r = matches[0]
        if p.max_elevation > threshold + 1:
            assert abs((p.aos - r["aos"]).total_seconds()) <= 3
            assert abs((p.los - r["los"]).total_seconds()) <= 3
            assert abs(p.max_elevation - r["max"]) < 0.1
    for r in reference:
        if r["max"] > threshold + 0.2:
            assert any(abs((p.aos - r["aos"]).total_seconds()) < 60 for p in result.passes), r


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
    from satpass.orbit import propagate_ecef, subpoint

    r, _, _ = propagate_ecef(geo[0].satrec, geo[0].epoch.timestamp())
    lon = subpoint(r[0])[1]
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
