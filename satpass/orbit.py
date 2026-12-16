"""Satellite tracking with Skyfield, plus a small Sun position model.

Skyfield turns the TLE into positions and gives azimuth, elevation, range and the point
below the satellite. Sunlight uses a short Sun formula, which avoids shipping a 17 MB
planetary ephemeris.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from skyfield.api import EarthSatellite, load, wgs84
from skyfield.framelib import itrs

EARTH_RADIUS = 6378.137  # km
C_KM_S = 299792.458
UNIX_JD = 2440587.5
AU_KM = 149597870.7

TIMESCALE = load.timescale()  # uses the tables shipped inside Skyfield, no download


def to_time(unix_seconds):
    """Unix timestamps to a Skyfield Time array."""
    unix_seconds = np.atleast_1d(np.asarray(unix_seconds, dtype=float))
    # Passing days and seconds-of-day separately keeps leap seconds right.
    days, seconds = np.divmod(unix_seconds, 86400.0)
    return TIMESCALE.utc(1970, 1, 1 + days, 0, 0, seconds)


def to_unix(times) -> list[float]:
    return [moment.timestamp() for moment in times.utc_datetime()]


@dataclass(frozen=True)
class GroundStation:
    latitude: float  # degrees, north positive
    longitude: float  # degrees, east positive
    altitude_m: float = 0.0
    name: str = "Ground station"

    def __post_init__(self):
        if not -90 <= self.latitude <= 90:
            raise ValueError("Latitude must be between -90 and 90 degrees.")
        if not -180 <= self.longitude <= 180:
            raise ValueError("Longitude must be between -180 and 180 degrees.")
        if not -500 <= self.altitude_m <= 9000:
            raise ValueError("Altitude must be between -500 and 9000 metres.")

    def topos(self):
        return wgs84.latlon(self.latitude, self.longitude, self.altitude_m)


@dataclass
class Look:
    """What the ground station sees at each requested instant."""

    azimuth: np.ndarray  # degrees clockwise from true north
    elevation: np.ndarray  # degrees above the horizon (geometric)
    range_km: np.ndarray
    range_rate: np.ndarray  # km/s, negative while approaching
    azimuth_rate: np.ndarray  # degrees/s
    elevation_rate: np.ndarray
    error: np.ndarray  # True where the orbit model fails


def look(satellite: EarthSatellite, station: GroundStation, unix_seconds) -> Look:
    place = station.topos()
    seen = (satellite - place).at(to_time(unix_seconds))
    alt, az, distance, alt_rate, az_rate, range_rate = seen.frame_latlon_and_rates(place)
    elevation = np.atleast_1d(alt.degrees)
    error = ~np.isfinite(elevation)
    return Look(
        azimuth=np.atleast_1d(az.degrees),
        elevation=np.where(error, -90.0, elevation),  # decayed / invalid orbit is never "up"
        range_km=np.atleast_1d(distance.km),
        range_rate=np.atleast_1d(range_rate.km_per_s),
        azimuth_rate=np.atleast_1d(az_rate.degrees.per_second),
        elevation_rate=np.atleast_1d(alt_rate.degrees.per_second),
        error=error,
    )


@dataclass
class Ground:
    """Where the satellite is relative to the Earth."""

    xyz: np.ndarray  # km, Earth-fixed (ITRS), shape (n, 3)
    latitude: np.ndarray  # of the point below the satellite
    longitude: np.ndarray
    altitude_km: np.ndarray
    northward: np.ndarray  # True while moving north


def ground(satellite: EarthSatellite, unix_seconds) -> Ground:
    position = satellite.at(to_time(unix_seconds))
    xyz, velocity = position.frame_xyz_and_velocity(itrs)
    below = wgs84.geographic_position_of(position)
    return Ground(
        xyz=xyz.km.T,
        latitude=np.atleast_1d(below.latitude.degrees),
        longitude=np.atleast_1d(below.longitude.degrees),
        altitude_km=np.atleast_1d(below.elevation.km),
        northward=np.atleast_1d(velocity.km_per_s[2]) > 0,
    )


def _gmst(unix_seconds: np.ndarray) -> np.ndarray:
    d = unix_seconds / 86400.0 + UNIX_JD - 2451545.0
    return np.radians((280.46061837 + 360.98564736629 * d) % 360.0)


def sun_ecef(unix_seconds) -> np.ndarray:
    """Sun position, km, Earth-fixed (Astronomical Almanac low-precision series, ~0.01 deg)."""
    unix_seconds = np.atleast_1d(np.asarray(unix_seconds, dtype=float))
    d = unix_seconds / 86400.0 + UNIX_JD - 2451545.0
    g = np.radians((357.529 + 0.98560028 * d) % 360)
    q = (280.459 + 0.98564736 * d) % 360
    lam = np.radians(q + 1.915 * np.sin(g) + 0.020 * np.sin(2 * g))
    eps = np.radians(23.439 - 3.6e-7 * d)
    dist = (1.00014 - 0.01671 * np.cos(g) - 0.00014 * np.cos(2 * g)) * AU_KM
    x = dist * np.cos(lam)
    y = dist * np.cos(eps) * np.sin(lam)
    z = dist * np.sin(eps) * np.sin(lam)
    theta = _gmst(unix_seconds)
    c, s = np.cos(theta), np.sin(theta)
    return np.stack([c * x + s * y, -s * x + c * y, z], axis=1)


def sun_elevation(station: GroundStation, unix_seconds) -> np.ndarray:
    rel = sun_ecef(unix_seconds) - station.topos().itrs_xyz.km
    lat, lon = np.radians(station.latitude), np.radians(station.longitude)
    up = np.array([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])
    return np.degrees(np.arcsin(rel @ up / np.linalg.norm(rel, axis=1)))


def is_sunlit(sat_xyz: np.ndarray, unix_seconds) -> np.ndarray:
    """True where the satellite is outside Earth's (cylindrical) shadow."""
    sun = sun_ecef(unix_seconds)
    sun_hat = sun / np.linalg.norm(sun, axis=1)[:, None]
    along = np.einsum("ij,ij->i", sat_xyz, sun_hat)
    across = np.linalg.norm(sat_xyz - along[:, None] * sun_hat, axis=1)
    return (along > 0) | (across > EARTH_RADIUS)
