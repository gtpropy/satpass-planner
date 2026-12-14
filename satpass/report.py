"""Column definitions shared by the screen table and the Excel / PDF / CSV exports."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from .passes import Pass, Result, compass


@dataclass(frozen=True)
class Column:
    title: str
    value: Callable[[Pass, dict], object]
    kind: str  # text, date, time, datetime, int, f1, f2, duration
    width: int  # Excel column width
    help: str


def utc(value: datetime) -> datetime:
    return value.astimezone(timezone.utc)


def offset_text(value: datetime) -> str:
    total = int(value.utcoffset().total_seconds() // 60)
    sign = "+" if total >= 0 else "-"
    return f"{sign}{abs(total) // 60:02d}:{abs(total) % 60:02d}"


def duration_text(seconds: float) -> str:
    seconds = int(round(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def overlaps(passes: list[Pass]) -> dict[int, str]:
    """For each pass, which other satellites are up at the same time (antenna conflicts)."""
    found: dict[int, set[str]] = {}
    active: list[Pass] = []
    for p in passes:  # already sorted by AOS
        active = [a for a in active if a.los > p.aos]
        for a in active:
            found.setdefault(id(p), set()).add(a.satellite)
            found.setdefault(id(a), set()).add(p.satellite)
        active.append(p)
    return {key: ", ".join(sorted(names)) for key, names in found.items()}


COLUMNS: list[Column] = [
    Column("Date", lambda p, x: p.aos.date(), "date", 12, "Local date when the pass starts."),
    Column("Day", lambda p, x: p.aos.strftime("%a"), "text", 6, "Day of the week."),
    Column("Pass # of day", lambda p, x: p.number, "int", 8, "1 = first pass of that day (all satellites)."),
    Column("Passes that day", lambda p, x: x["per_day"][p.day], "int", 9, "Total overpasses on that date."),
    Column("Satellite", lambda p, x: p.satellite, "text", 22, "Satellite name from the TLE."),
    Column("NORAD ID", lambda p, x: p.norad, "text", 10, "Catalog number."),
    Column("Intl designator", lambda p, x: p.intl_designator, "text", 12, "Launch year, number and piece."),
    Column("AOS", lambda p, x: p.aos, "time", 10, "Acquisition of signal: satellite rises (local time)."),
    Column("Max elevation time", lambda p, x: p.tca, "time", 11, "Time the satellite is highest (local)."),
    Column("LOS", lambda p, x: p.los, "time", 10, "Loss of signal: satellite sets (local time)."),
    Column("Duration (m:ss)", lambda p, x: duration_text(p.duration), "text", 10, "Length of the pass."),
    Column("Duration (s)", lambda p, x: p.duration, "int", 9, "Length of the pass in seconds."),
    Column("Max elevation (deg)", lambda p, x: p.max_elevation, "f1", 11, "Highest angle above the horizon. 90 = overhead."),
    Column("Quality", lambda p, x: p.quality, "text", 10, "Excellent >= 60, Good >= 30, Fair >= 10, else Poor (deg)."),
    Column("AOS azimuth (deg)", lambda p, x: p.aos_azimuth, "f1", 9, "Compass bearing where it rises (0 = true north)."),
    Column("AOS dir", lambda p, x: compass(p.aos_azimuth), "text", 6, "Rise direction."),
    Column("Max azimuth (deg)", lambda p, x: p.tca_azimuth, "f1", 9, "Bearing at highest point."),
    Column("Max dir", lambda p, x: compass(p.tca_azimuth), "text", 6, "Direction at highest point."),
    Column("LOS azimuth (deg)", lambda p, x: p.los_azimuth, "f1", 9, "Bearing where it sets."),
    Column("LOS dir", lambda p, x: compass(p.los_azimuth), "text", 6, "Set direction."),
    Column("Travel", lambda p, x: p.direction, "text", 11, "Satellite moving north or south at highest point."),
    Column("AOS range (km)", lambda p, x: p.aos_range, "int", 9, "Distance from station at rise."),
    Column("Min range (km)", lambda p, x: p.tca_range, "int", 9, "Distance at highest point."),
    Column("LOS range (km)", lambda p, x: p.los_range, "int", 9, "Distance at set."),
    Column("Altitude (km)", lambda p, x: p.altitude_km, "int", 9, "Satellite height above Earth at highest point."),
    Column("Sub-point lat", lambda p, x: p.sub_latitude, "f2", 9, "Latitude directly below the satellite at highest point."),
    Column("Sub-point lon", lambda p, x: p.sub_longitude, "f2", 9, "Longitude directly below the satellite."),
    Column("Range rate at max (km/s)", lambda p, x: p.tca_range_rate, "f2", 10, "Negative = approaching."),
    Column("Doppler at AOS (kHz)", lambda p, x: p.aos_doppler_khz, "f2", 11, "Frequency shift of the downlink at rise."),
    Column("Doppler at LOS (kHz)", lambda p, x: p.los_doppler_khz, "f2", 11, "Frequency shift of the downlink at set."),
    Column("Max azimuth speed (deg/s)", lambda p, x: p.max_az_rate, "f2", 11, "How fast an antenna rotator must turn."),
    Column("Max elevation speed (deg/s)", lambda p, x: p.max_el_rate, "f2", 11, "How fast an antenna must tilt."),
    Column("Satellite sunlit", lambda p, x: "Yes" if p.sunlit else "No (eclipse)", "text", 12, "Is the satellite in sunlight at highest point (solar power)."),
    Column("Sun elevation at station (deg)", lambda p, x: p.sun_elevation, "f1", 11, "Above 0 = daytime; below -6 = dark sky."),
    Column("Visible to eye", lambda p, x: "Yes" if p.visible else "No", "text", 8, "Sunlit satellite above 10 deg in a dark sky. Small satellites may still be too faint."),
    Column("Overlaps with", lambda p, x: x["overlaps"].get(id(p), ""), "text", 22, "Other selected satellites up at the same time."),
    Column("TLE age at pass (days)", lambda p, x: p.tle_age_days, "f1", 10, "Days between the TLE date and this pass."),
    Column("Time reliability", lambda p, x: p.reliability, "text", 14, "High <= 3 days of TLE age, Medium <= 7, Low <= 14."),
    Column("UTC offset", lambda p, x: offset_text(p.aos), "text", 8, "Local time minus UTC."),
    Column("AOS (UTC)", lambda p, x: utc(p.aos), "datetime", 19, "Rise time in UTC."),
    Column("Max elevation (UTC)", lambda p, x: utc(p.tca), "datetime", 19, "Highest point time in UTC."),
    Column("LOS (UTC)", lambda p, x: utc(p.los), "datetime", 19, "Set time in UTC."),
    Column("Note", lambda p, x: "Always above limit (AOS/LOS = period limits)" if p.continuous else "", "text", 18, "Special cases."),
]  # fmt: skip

_BY_TITLE = {c.title: c for c in COLUMNS}

# The short list used for the on-screen table, the Excel "Schedule" sheet and the PDF.
SCHEDULE_TITLES = [
    "Date", "Pass # of day", "Satellite", "AOS", "Max elevation time", "LOS", "Duration (m:ss)",
    "Max elevation (deg)", "Quality", "AOS azimuth (deg)", "AOS dir", "LOS azimuth (deg)",
    "LOS dir", "Visible to eye", "Time reliability",
]  # fmt: skip


def schedule_columns() -> list[Column]:
    return [_BY_TITLE[t] for t in SCHEDULE_TITLES]


def context(result: Result) -> dict:
    return {
        "per_day": {day: len(items) for day, items in result.by_day().items()},
        "overlaps": overlaps(result.passes),
    }


def text_value(column: Column, p: Pass, ctx: dict) -> str:
    value = column.value(p, ctx)
    if column.kind == "date":
        return value.isoformat()
    if column.kind == "time":
        # Passes can cross midnight: mark times that fall on a later day than the AOS.
        days = (value.date() - p.aos.date()).days
        return value.strftime("%H:%M:%S") + (f" (+{days}d)" if days else "")
    if column.kind == "datetime":
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if column.kind == "f1":
        return f"{value:.1f}"
    if column.kind == "f2":
        return f"{value:.2f}"
    if column.kind == "int":
        return str(int(round(value)))
    return str(value)


def daily_summary(result: Result) -> list[dict]:
    rows = []
    for day, items in result.by_day().items():
        best = max(items, key=lambda p: p.max_elevation, default=None)
        rows.append(
            {
                "date": day,
                "day": day.strftime("%a"),
                "passes": len(items),
                "good": sum(p.max_elevation >= 30 for p in items),
                "visible": sum(p.visible for p in items),
                "first_aos": items[0].aos if items else None,
                "last_los": max((p.los for p in items), default=None),
                "best_elevation": best.max_elevation if best else None,
                "best_pass": f"{best.satellite} at {best.tca:%H:%M}" if best else "",
                "contact": sum(p.duration for p in items),
            }
        )
    return rows


def header_lines(result: Result) -> list[tuple[str, str]]:
    st, opt = result.station, result.options
    end = opt.start_date + timedelta(opt.days - 1)
    names = [s.name for s in result.satellites]
    shown = ", ".join(names[:8]) + (f" and {len(names) - 8} more" if len(names) > 8 else "")
    return [
        ("Ground station", st.name),
        ("Location", f"Latitude {st.latitude:.5f}, Longitude {st.longitude:.5f}, Altitude {st.altitude_m:.0f} m"),
        ("Time zone", f"{result.timezone_name} (UTC{offset_text(result.generated)})"),
        ("Period", f"{opt.start_date.isoformat()} to {end.isoformat()} ({opt.days} days)"),
        ("Satellites", shown),
        ("Filters", f"Horizon {opt.min_elevation:g} deg, peak at least {opt.min_max_elevation:g} deg"
                    + (", visible passes only" if opt.visible_only else "")),
        ("Downlink for Doppler", f"{opt.downlink_mhz:g} MHz"),
        ("Total overpasses", str(len(result.passes))),
        ("Generated", result.generated.strftime("%Y-%m-%d %H:%M")),
    ]  # fmt: skip


ACCURACY_NOTE = (
    "Predictions use the SGP4 model. A TLE is accurate to roughly 1 km on its epoch date and drifts "
    "after that: expect seconds of error within 3 days and possibly minutes after 2 weeks "
    "(more for low orbits during solar storms or after manoeuvres). Download a fresh TLE and "
    "re-run before an important pass. Elevations are geometric (no atmospheric refraction, no "
    "local hills or buildings)."
)
