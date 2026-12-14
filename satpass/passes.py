"""Find satellite overpasses and measure everything about each one."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from typing import Callable

import numpy as np

from .orbit import C_KM_S, GroundStation, Look, is_sunlit, look, subpoint, sun_elevation
from .tle import Satellite

COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
           "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]  # fmt: skip
CHUNK = 100_000  # samples per propagation batch
EDGE_PADDING = 86400.0  # search beyond the window so passes are never cut in half
GOLDEN = (math.sqrt(5) - 1) / 2
MAX_DAYS = 370


def compass(azimuth: float) -> str:
    return COMPASS[int((azimuth + 11.25) // 22.5) % 16]


def quality(max_elevation: float) -> str:
    if max_elevation >= 60:
        return "Excellent"
    if max_elevation >= 30:
        return "Good"
    if max_elevation >= 10:
        return "Fair"
    return "Poor"


def reliability(tle_age_days: float) -> str:
    """How much to trust the predicted times, given how old the TLE is at pass time."""
    age = abs(tle_age_days)
    if age <= 3:
        return "High"
    if age <= 7:
        return "Medium"
    if age <= 14:
        return "Low"
    return "Very low - refresh TLE"


@dataclass
class Options:
    start_date: date
    days: int = 7
    min_elevation: float = 0.0  # a pass starts/ends when the satellite crosses this
    min_max_elevation: float = 0.0  # drop passes that never climb this high
    visible_only: bool = False
    downlink_mhz: float = 437.0
    track_step: int = 0  # seconds between pointing-table rows; 0 = no table

    def __post_init__(self):
        if not 1 <= self.days <= MAX_DAYS:
            raise ValueError(f"Number of days must be between 1 and {MAX_DAYS}.")
        if not -5 <= self.min_elevation < 90:
            raise ValueError("Minimum elevation must be between -5 and 90 degrees.")


@dataclass
class TrackPoint:
    time: datetime
    azimuth: float
    elevation: float
    range_km: float
    range_rate: float
    doppler_khz: float
    sunlit: bool


@dataclass
class Pass:
    satellite: str
    norad: str
    intl_designator: str
    aos: datetime  # all datetimes are in the chosen local time zone
    tca: datetime
    los: datetime
    max_elevation: float
    aos_azimuth: float
    tca_azimuth: float
    los_azimuth: float
    aos_range: float
    tca_range: float
    los_range: float
    tca_range_rate: float
    altitude_km: float
    sub_latitude: float
    sub_longitude: float
    aos_doppler_khz: float
    los_doppler_khz: float
    max_az_rate: float  # deg/s, for antenna rotators
    max_el_rate: float
    direction: str  # satellite moving north or south
    sunlit: bool
    sun_elevation: float
    visible: bool
    tle_age_days: float
    continuous: bool = False  # AOS or LOS lies outside the searched period
    number: int = 0  # 1-based counter within the local day, all satellites
    track: list[TrackPoint] = field(default_factory=list, repr=False)

    @property
    def duration(self) -> int:
        return int(round((self.los - self.aos).total_seconds()))

    @property
    def quality(self) -> str:
        return quality(self.max_elevation)

    @property
    def reliability(self) -> str:
        return reliability(self.tle_age_days)

    @property
    def day(self) -> date:
        return self.aos.date()


def _local_midnight(day: date, tz: tzinfo) -> float:
    return datetime.combine(day, time(), tzinfo=tz).timestamp()


def _bisect(satrec, station, below: float, above: float, threshold: float) -> float:
    """Time where elevation crosses the threshold, between a time below and a time above it."""
    for _ in range(20):
        times = np.linspace(below, above, 9)
        el = look(satrec, station, times).elevation
        higher = np.nonzero(el > threshold)[0]
        if len(higher) == 0:
            return above
        i = max(int(higher[0]), 1)
        below, above = times[i - 1], times[i]
        if abs(above - below) < 0.05:
            break
    return (below + above) / 2


def _peak(satrec, station, lo: float, hi: float) -> tuple[float, float]:
    """Golden-section search for the highest elevation between lo and hi."""
    def el(t):
        return float(look(satrec, station, t).elevation[0])

    a, b = lo, hi
    c, d = b - GOLDEN * (b - a), a + GOLDEN * (b - a)
    fc, fd = el(c), el(d)
    while b - a > 0.2:
        if fc > fd:
            b, d, fd = d, c, fc
            c = b - GOLDEN * (b - a)
            fc = el(c)
        else:
            a, c, fc = c, d, fd
            d = a + GOLDEN * (b - a)
            fd = el(d)
    t = (a + b) / 2
    return t, el(t)


def _find_windows(sat: Satellite, station: GroundStation, start: float, end: float,
                  threshold: float, tick: Callable[[float], None]) -> list[tuple]:
    """Return (aos, tca, los, max_el, partial) tuples in unix seconds."""
    period = 2 * math.pi / sat.satrec.no_kozai * 60.0
    step = min(max(period / 240.0, 10.0), 60.0)
    times = np.arange(start, end + step, step)
    elevation = np.empty_like(times)
    for i in range(0, len(times), CHUNK):
        elevation[i : i + CHUNK] = look(sat.satrec, station, times[i : i + CHUNK]).elevation
        tick(0.6 * min(1.0, (i + CHUNK) / len(times)))

    inner = elevation[1:-1]
    is_peak = (inner >= elevation[:-2]) & (inner > elevation[2:]) & (inner > threshold - 10)
    peaks = np.nonzero(is_peak)[0] + 1
    below = np.nonzero(elevation <= threshold)[0]

    windows: list[list] = []
    last = len(times) - 1
    # Passes already running at the edges of the search have no local maximum of their own.
    candidates = sorted(set(peaks.tolist()) | {i for i in (0, last) if elevation[i] > threshold})
    for count, i in enumerate(candidates):
        tick(0.6 + 0.4 * count / max(len(candidates), 1))
        tca, max_el = _peak(sat.satrec, station, times[max(i - 1, 0)], times[min(i + 1, last)])
        if elevation[i] > max_el:
            tca, max_el = float(times[i]), float(elevation[i])
        if max_el <= threshold:
            continue
        if windows and windows[-1][0] <= tca <= windows[-1][2]:
            if max_el > windows[-1][3]:
                windows[-1][1], windows[-1][3] = tca, max_el
            continue

        pos = int(np.searchsorted(below, i, side="right"))
        partial = False
        # rising edge: last sample at or before the peak that is below the threshold
        k = int(np.searchsorted(below, i, side="right")) - 1
        while k >= 0 and times[below[k]] > tca:
            k -= 1
        if k >= 0:
            j = int(below[k])
            aos = _bisect(sat.satrec, station, times[j], min(times[j + 1], tca), threshold)
        else:
            aos, partial = float(times[0]), True
        # falling edge: first sample after the peak that is below the threshold
        while pos < len(below) and times[below[pos]] < tca:
            pos += 1
        if pos < len(below):
            j = int(below[pos])
            los = _bisect(sat.satrec, station, times[j], max(times[j - 1], tca), threshold) \
                if j > 0 else float(times[0])
        else:
            los, partial = float(times[last]), True
        windows.append([aos, tca, los, max_el, partial])
    return [tuple(w) for w in windows]


def _angle_rate(angles: np.ndarray, step: float) -> float:
    if len(angles) < 2:
        return 0.0
    delta = (np.diff(angles) + 180) % 360 - 180
    return float(np.max(np.abs(delta)) / step)


def _doppler_khz(range_rate: float, mhz: float) -> float:
    return -range_rate / C_KM_S * mhz * 1000.0


def _describe(sat: Satellite, station: GroundStation, window: tuple, options: Options,
              tz: tzinfo) -> Pass:
    aos, tca, los, max_el, partial = window
    key = np.array([aos, tca, los])
    at: Look = look(sat.satrec, station, key)
    lat, lon, alt = subpoint(at.sat_ecef[1])

    n = int(min(max(math.ceil(los - aos) + 1, 3), 2000))
    fine_t = np.linspace(aos, los, n)
    fine = look(sat.satrec, station, fine_t)
    spacing = (los - aos) / (n - 1) or 1.0

    lit_fine = is_sunlit(fine.sat_ecef, fine_t)
    sun_fine = sun_elevation(station, fine_t)
    # Visible to the eye: satellite in sunlight, sky dark, and reasonably above the horizon.
    visible = bool(np.any(lit_fine & (sun_fine < -6) & (fine.elevation > 10)))

    local = [datetime.fromtimestamp(round(t), timezone.utc).astimezone(tz) for t in key]
    track: list[TrackPoint] = []
    if options.track_step > 0:
        ts = np.arange(math.ceil(aos), los, options.track_step, dtype=float)
        ts = np.unique(np.concatenate([[aos], ts, [los]]).round())
        tr = look(sat.satrec, station, ts)
        lit = is_sunlit(tr.sat_ecef, ts)
        track = [
            TrackPoint(
                datetime.fromtimestamp(float(t), timezone.utc).astimezone(tz),
                float(tr.azimuth[i]), float(tr.elevation[i]), float(tr.range_km[i]),
                float(tr.range_rate[i]), _doppler_khz(float(tr.range_rate[i]), options.downlink_mhz),
                bool(lit[i]),
            )
            for i, t in enumerate(ts)
        ]

    return Pass(
        satellite=sat.name,
        norad=sat.norad,
        intl_designator=sat.intl_designator,
        aos=local[0],
        tca=local[1],
        los=local[2],
        max_elevation=max_el,
        aos_azimuth=float(at.azimuth[0]),
        tca_azimuth=float(at.azimuth[1]),
        los_azimuth=float(at.azimuth[2]),
        aos_range=float(at.range_km[0]),
        tca_range=float(at.range_km[1]),
        los_range=float(at.range_km[2]),
        tca_range_rate=float(at.range_rate[1]),
        altitude_km=alt,
        sub_latitude=lat,
        sub_longitude=lon,
        aos_doppler_khz=_doppler_khz(float(at.range_rate[0]), options.downlink_mhz),
        los_doppler_khz=_doppler_khz(float(at.range_rate[2]), options.downlink_mhz),
        max_az_rate=_angle_rate(fine.azimuth, spacing),
        max_el_rate=_angle_rate(fine.elevation, spacing),
        direction="Northbound" if at.sat_velocity[1][2] > 0 else "Southbound",
        sunlit=bool(is_sunlit(at.sat_ecef[1:2], key[1:2])[0]),
        sun_elevation=float(sun_elevation(station, key[1:2])[0]),
        visible=visible,
        tle_age_days=(tca - sat.epoch.timestamp()) / 86400.0,
        continuous=partial,
        track=track,
    )


@dataclass
class Result:
    passes: list[Pass]
    station: GroundStation
    options: Options
    satellites: list[Satellite]
    timezone_name: str
    generated: datetime
    warnings: list[str]

    def days(self) -> list[date]:
        return [self.options.start_date + timedelta(d) for d in range(self.options.days)]

    def by_day(self) -> dict[date, list[Pass]]:
        grouped: dict[date, list[Pass]] = {d: [] for d in self.days()}
        for p in self.passes:
            grouped[p.day].append(p)
        return grouped


class Cancelled(Exception):
    pass


def predict(satellites: list[Satellite], station: GroundStation, options: Options, tz: tzinfo,
            progress: Callable[[float, str], None] | None = None,
            cancelled: Callable[[], bool] | None = None) -> Result:
    """All passes whose AOS falls on one of the requested local calendar days."""
    begin = _local_midnight(options.start_date, tz)
    end = _local_midnight(options.start_date + timedelta(options.days), tz)
    passes: list[Pass] = []
    warnings: list[str] = []

    for index, sat in enumerate(satellites):
        def tick(fraction: float, index=index, name=sat.name):
            if cancelled and cancelled():
                raise Cancelled
            if progress:
                progress((index + fraction) / len(satellites), f"Calculating {name}...")

        tick(0.0)
        errors = look(sat.satrec, station, np.linspace(begin, end, 500)).error
        if np.any(errors):
            warnings.append(
                f"{sat.name}: the orbit model fails for part of this period "
                "(the satellite may have decayed or the TLE is too old)."
            )
        oldest = max(abs(begin - sat.epoch.timestamp()), abs(end - sat.epoch.timestamp())) / 86400
        if oldest > 14:
            warnings.append(
                f"{sat.name}: parts of this period are {oldest:.0f} days from the TLE date. "
                "Times may be wrong by minutes. Download a fresh TLE closer to the day."
            )
        if not sat.checksum_ok:
            warnings.append(f"{sat.name}: TLE checksum is wrong - check the data was copied correctly.")

        windows = _find_windows(sat, station, begin - EDGE_PADDING, end + EDGE_PADDING,
                                options.min_elevation, tick)
        found = 0
        for window in windows:
            aos, _, _, max_el, partial = window
            if not begin <= aos < end:
                if not (partial and aos < begin < window[2]):
                    continue
                window = (begin, min(max(window[1], begin), end), min(window[2], end), *window[3:])
            if max_el < options.min_max_elevation:
                continue
            tick(1.0)
            item = _describe(sat, station, window, options, tz)
            if options.visible_only and not item.visible:
                continue
            passes.append(item)
            found += 1
            if partial:
                warnings.append(
                    f"{sat.name}: stays above {options.min_elevation:g} deg for longer than the "
                    "search period (geostationary or similar), so AOS/LOS are period limits."
                )
        if not found and not windows:
            warnings.append(f"{sat.name}: never rises above {options.min_elevation:g} deg here.")

    passes.sort(key=lambda p: (p.aos, p.satellite))
    counter: dict[date, int] = {}
    for p in passes:
        counter[p.day] = counter.get(p.day, 0) + 1
        p.number = counter[p.day]

    if progress:
        progress(1.0, "Done")
    return Result(
        passes=passes,
        station=station,
        options=options,
        satellites=list(satellites),
        timezone_name=str(tz),
        generated=datetime.now(tz),
        warnings=list(dict.fromkeys(warnings)),
    )
