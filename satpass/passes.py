"""Find satellite overpasses (with Skyfield) and measure everything about each one."""

from __future__ import annotations

import math
from dataclasses import dataclass, field, fields
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from typing import Callable

import numpy as np

from .orbit import (C_KM_S, GroundStation, ground, is_sunlit, look, sun_elevation, to_time,
                    to_unix)
from .tle import Satellite

COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
           "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]  # fmt: skip
CHUNK = 50_000  # instants per Skyfield call
SAMPLES = 41  # points measured along each pass
EDGE_PADDING = 86400.0  # search beyond the window so passes are never cut in half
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


def _find_windows(sat: Satellite, station: GroundStation, start: float, end: float,
                  threshold: float) -> list[tuple]:
    """Return (aos, tca, los, max_el, partial) tuples in unix seconds."""
    times, events = sat.sky.find_events(
        station.topos(), to_time(start)[0], to_time(end)[0], altitude_degrees=threshold)
    stamps = to_unix(times) if len(times) else []

    found: list[tuple] = []  # (aos, culminations, los, partial)
    aos, peaks, partial = None, [], False
    # Skyfield reports no "rise" for a pass that is already running when the search starts.
    if look(sat.sky, station, start).elevation[0] > threshold:
        aos, partial = start, True
    for moment, event in zip(stamps, events):
        if event == 0:
            aos, peaks, partial = moment, [], False
        elif event == 1:
            peaks.append(moment)
        elif aos is not None:
            found.append((aos, peaks, moment, partial))
            aos, peaks = None, []
    if aos is not None:
        found.append((aos, peaks, end, True))
    if not found:
        return []

    # A pass can have several culminations (high orbits): keep the highest.
    candidates = []
    for aos, peaks, los, partial in found:
        extra = np.linspace(aos, los, 500).tolist() if partial else [(aos + los) / 2]
        candidates.append([t for t in peaks if aos <= t <= los] + extra)
    elevation = look(sat.sky, station, np.concatenate(candidates)).elevation

    windows, offset = [], 0
    for (aos, _, los, partial), times_here in zip(found, candidates):
        here = elevation[offset : offset + len(times_here)]
        offset += len(times_here)
        best = int(np.argmax(here))
        windows.append((aos, times_here[best], los, float(here[best]), partial))
    return windows


def _doppler_khz(range_rate: float, mhz: float) -> float:
    return -range_rate / C_KM_S * mhz * 1000.0


def _measure(sat: Satellite, station: GroundStation, unix: np.ndarray,
             tick: Callable[[float], None]):
    """Look angles and Earth position for many instants, in batches."""
    looks, grounds = [], []
    for i in range(0, len(unix), CHUNK):
        tick(min(1.0, i / len(unix)))
        looks.append(look(sat.sky, station, unix[i : i + CHUNK]))
        grounds.append(ground(sat.sky, unix[i : i + CHUNK]))

    def join(parts):
        return type(parts[0])(
            **{f.name: np.concatenate([getattr(p, f.name) for p in parts]) for f in fields(parts[0])})

    return join(looks), join(grounds)


def _describe(sat: Satellite, station: GroundStation, windows: list[tuple], options: Options,
              tz: tzinfo, tick: Callable[[float], None]) -> list[Pass]:
    if not windows:
        return []
    # All instants of all passes are computed together: much faster than one pass at a time.
    blocks = []
    for aos, tca, los, _, _ in windows:
        track_times = []
        if options.track_step > 0:
            steps = np.arange(math.ceil(aos), los, options.track_step, dtype=float)
            track_times = np.unique(np.concatenate([[aos], steps, [los]]).round())
        blocks.append((np.array([aos, tca, los, tca - 0.5, tca + 0.5]), np.linspace(aos, los, SAMPLES),
                       np.asarray(track_times, dtype=float)))
    unix = np.concatenate([part for block in blocks for part in block])
    view, earth = _measure(sat, station, unix, tick)
    lit = is_sunlit(earth.xyz, unix)
    sun = sun_elevation(station, unix)

    def local(t: float) -> datetime:
        return datetime.fromtimestamp(round(float(t)), timezone.utc).astimezone(tz)

    passes, start = [], 0
    for (aos, tca, los, max_el, partial), (key, samples, track_times) in zip(windows, blocks):
        start_of_pass = start
        rise, top, setting = start, start + 1, start + 2
        fine = slice(start + len(key), start + len(key) + len(samples))
        tail = slice(fine.stop, fine.stop + len(track_times))
        start = tail.stop

        # Visible to the eye: satellite in sunlight, sky dark, and reasonably above the horizon.
        visible = bool(np.any(lit[fine] & (sun[fine] < -6) & (view.elevation[fine] > 10)))
        track = [
            TrackPoint(
                local(unix[i]), float(view.azimuth[i]), float(view.elevation[i]),
                float(view.range_km[i]), float(view.range_rate[i]),
                _doppler_khz(float(view.range_rate[i]), options.downlink_mhz), bool(lit[i]),
            )
            for i in range(tail.start, tail.stop)
        ]
        # Azimuth speed: the instantaneous value is meaningless straight overhead (it tends to
        # infinity), so near the zenith use the change over one second at the highest point.
        overhead_turn = abs((view.azimuth[start_of_pass + 4] - view.azimuth[start_of_pass + 3] + 180) % 360 - 180)
        low = view.elevation[fine] < 80
        az_rate = max(float(overhead_turn), float(np.abs(view.azimuth_rate[fine][low]).max(initial=0.0)))
        passes.append(Pass(
            satellite=sat.name,
            norad=sat.norad,
            intl_designator=sat.intl_designator,
            aos=local(aos),
            tca=local(tca),
            los=local(los),
            max_elevation=max_el,
            aos_azimuth=float(view.azimuth[rise]),
            tca_azimuth=float(view.azimuth[top]),
            los_azimuth=float(view.azimuth[setting]),
            aos_range=float(view.range_km[rise]),
            tca_range=float(view.range_km[top]),
            los_range=float(view.range_km[setting]),
            tca_range_rate=float(view.range_rate[top]),
            altitude_km=float(earth.altitude_km[top]),
            sub_latitude=float(earth.latitude[top]),
            sub_longitude=float(earth.longitude[top]),
            aos_doppler_khz=_doppler_khz(float(view.range_rate[rise]), options.downlink_mhz),
            los_doppler_khz=_doppler_khz(float(view.range_rate[setting]), options.downlink_mhz),
            max_az_rate=az_rate,
            max_el_rate=float(np.abs(view.elevation_rate[fine]).max()),
            direction="Northbound" if earth.northward[top] else "Southbound",
            sunlit=bool(lit[top]),
            sun_elevation=float(sun[top]),
            visible=visible,
            tle_age_days=(tca - sat.epoch.timestamp()) / 86400.0,
            continuous=partial,
            track=track,
        ))
    return passes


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
        errors = look(sat.sky, station, np.linspace(begin, end, 200)).error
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
                                options.min_elevation)
        tick(0.5)
        wanted = []
        for window in windows:
            aos, tca, los, max_el, partial = window
            if not begin <= aos < end:
                if not (partial and aos < begin < los):
                    continue
                window = (begin, min(max(tca, begin), end), min(los, end), max_el, partial)
            if max_el < options.min_max_elevation:
                continue
            wanted.append(window)
            if partial:
                warnings.append(
                    f"{sat.name}: stays above {options.min_elevation:g} deg for longer than the "
                    "search period (geostationary or similar), so AOS/LOS are period limits."
                )
        items = _describe(sat, station, wanted, options, tz, lambda f: tick(0.5 + 0.5 * f))
        passes += [p for p in items if p.visible or not options.visible_only]
        if not windows:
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
