"""Coordinate transforms and Sun position (vectorised with numpy).

SGP4 returns positions in the TEME frame. We rotate by Greenwich sidereal time into the
Earth-fixed frame (polar motion and UT1-UTC are ignored: errors are far below TLE accuracy)
and express the satellite relative to the ground station.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from sgp4.api import Satrec

WGS84_A = 6378.137
WGS84_F = 1 / 298.257223563
WGS84_E2 = WGS84_F * (2 - WGS84_F)
EARTH_OMEGA = 7.2921150e-5  # rad/s
C_KM_S = 299792.458
UNIX_JD = 2440587.5
AU_KM = 149597870.7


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

    def ecef(self) -> np.ndarray:
        lat, lon = np.radians(self.latitude), np.radians(self.longitude)
        h = self.altitude_m / 1000.0
        n = WGS84_A / np.sqrt(1 - WGS84_E2 * np.sin(lat) ** 2)
        return np.array(
            [
                (n + h) * np.cos(lat) * np.cos(lon),
                (n + h) * np.cos(lat) * np.sin(lon),
                (n * (1 - WGS84_E2) + h) * np.sin(lat),
            ]
        )

    def enu_matrix(self) -> np.ndarray:
        """Rows are the local East, North and Up unit vectors."""
        lat, lon = np.radians(self.latitude), np.radians(self.longitude)
        sl, cl, so, co = np.sin(lat), np.cos(lat), np.sin(lon), np.cos(lon)
        return np.array([[-so, co, 0.0], [-sl * co, -sl * so, cl], [cl * co, cl * so, sl]])


def julian(unix_seconds: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    days = np.asarray(unix_seconds, dtype=float) / 86400.0
    whole = np.floor(days)
    return UNIX_JD + whole, days - whole


def gmst(unix_seconds: np.ndarray) -> np.ndarray:
    """Greenwich mean sidereal time (IAU 1982), radians."""
    t = (np.asarray(unix_seconds, dtype=float) / 86400.0 + UNIX_JD - 2451545.0) / 36525.0
    sec = 67310.54841 + (876600 * 3600 + 8640184.812866) * t + 0.093104 * t**2 - 6.2e-6 * t**3
    return np.radians((sec % 86400.0) / 240.0)


def _rotate_z(vec: np.ndarray, theta: np.ndarray) -> np.ndarray:
    c, s = np.cos(theta), np.sin(theta)
    return np.stack(
        [c * vec[:, 0] + s * vec[:, 1], -s * vec[:, 0] + c * vec[:, 1], vec[:, 2]], axis=1
    )


def propagate_ecef(satrec: Satrec, unix_seconds: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (position km, velocity km/s, error codes) in the Earth-fixed frame."""
    unix_seconds = np.atleast_1d(np.asarray(unix_seconds, dtype=float))
    jd, fr = julian(unix_seconds)
    err, r, v = satrec.sgp4_array(jd, fr)
    theta = gmst(unix_seconds)
    r_ecef = _rotate_z(r, theta)
    v_ecef = _rotate_z(v, theta)
    v_ecef[:, 0] += EARTH_OMEGA * r_ecef[:, 1]
    v_ecef[:, 1] -= EARTH_OMEGA * r_ecef[:, 0]
    return r_ecef, v_ecef, err


@dataclass
class Look:
    """What the ground station sees at each requested instant."""

    azimuth: np.ndarray  # degrees clockwise from true north
    elevation: np.ndarray  # degrees above the horizon (geometric)
    range_km: np.ndarray
    range_rate: np.ndarray  # km/s, negative while approaching
    sat_ecef: np.ndarray
    sat_velocity: np.ndarray
    error: np.ndarray


def look(satrec: Satrec, station: GroundStation, unix_seconds: np.ndarray) -> Look:
    r, v, err = propagate_ecef(satrec, unix_seconds)
    rel = r - station.ecef()
    enu = rel @ station.enu_matrix().T
    rng = np.linalg.norm(rel, axis=1)
    elevation = np.degrees(np.arcsin(np.clip(enu[:, 2] / rng, -1, 1)))
    azimuth = np.degrees(np.arctan2(enu[:, 0], enu[:, 1])) % 360.0
    range_rate = np.einsum("ij,ij->i", rel, v) / rng
    elevation = np.where(err == 0, elevation, -90.0)  # decayed / invalid orbit is never "up"
    return Look(azimuth, elevation, rng, range_rate, r, v, err)


def subpoint(r_ecef: np.ndarray) -> tuple[float, float, float]:
    """Geodetic latitude, longitude (degrees) and altitude (km) below the satellite."""
    x, y, z = r_ecef
    lon = np.degrees(np.arctan2(y, x))
    p = np.hypot(x, y)
    lat = np.arctan2(z, p * (1 - WGS84_E2))
    for _ in range(6):
        n = WGS84_A / np.sqrt(1 - WGS84_E2 * np.sin(lat) ** 2)
        lat = np.arctan2(z + WGS84_E2 * n * np.sin(lat), p)
    n = WGS84_A / np.sqrt(1 - WGS84_E2 * np.sin(lat) ** 2)
    if abs(np.cos(lat)) > 1e-6:
        alt = p / np.cos(lat) - n
    else:
        alt = abs(z) - n * (1 - WGS84_E2)
    return float(np.degrees(lat)), float(lon), float(alt)


def sun_ecef(unix_seconds: np.ndarray) -> np.ndarray:
    """Sun position, km, Earth-fixed (Astronomical Almanac low-precision series, ~0.01 deg)."""
    unix_seconds = np.atleast_1d(np.asarray(unix_seconds, dtype=float))
    d = unix_seconds / 86400.0 + UNIX_JD - 2451545.0
    g = np.radians((357.529 + 0.98560028 * d) % 360)
    q = (280.459 + 0.98564736 * d) % 360
    lam = np.radians(q + 1.915 * np.sin(g) + 0.020 * np.sin(2 * g))
    eps = np.radians(23.439 - 3.6e-7 * d)
    dist = (1.00014 - 0.01671 * np.cos(g) - 0.00014 * np.cos(2 * g)) * AU_KM
    eci = np.stack(
        [dist * np.cos(lam), dist * np.cos(eps) * np.sin(lam), dist * np.sin(eps) * np.sin(lam)],
        axis=1,
    )
    return _rotate_z(eci, gmst(unix_seconds))


def sun_elevation(station: GroundStation, unix_seconds: np.ndarray) -> np.ndarray:
    rel = sun_ecef(unix_seconds) - station.ecef()
    up = station.enu_matrix()[2]
    return np.degrees(np.arcsin(rel @ up / np.linalg.norm(rel, axis=1)))


def is_sunlit(sat_ecef: np.ndarray, unix_seconds: np.ndarray) -> np.ndarray:
    """True where the satellite is outside Earth's (cylindrical) shadow."""
    sun = sun_ecef(unix_seconds)
    sun_hat = sun / np.linalg.norm(sun, axis=1)[:, None]
    along = np.einsum("ij,ij->i", sat_ecef, sun_hat)
    across = np.linalg.norm(sat_ecef - along[:, None] * sun_hat, axis=1)
    return (along > 0) | (across > WGS84_A)
