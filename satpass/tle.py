"""Load and parse Two-Line Element sets from a URL, a file or pasted text."""

from __future__ import annotations

import hashlib
import math
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sgp4.api import Satrec
from skyfield.api import EarthSatellite

from . import __version__
from .orbit import EARTH_RADIUS, TIMESCALE

MU_EARTH = 398600.4418  # km^3/s^2
# CelesTrak only refreshes data every 2 hours and blocks clients that re-download sooner.
CACHE_FRESH_SECONDS = 2 * 3600
MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024


class TLEError(Exception):
    """A problem the user can fix; the message is shown as-is."""


@dataclass
class Satellite:
    name: str
    line1: str
    line2: str
    sky: EarthSatellite = field(repr=False)
    checksum_ok: bool = True

    @property
    def satrec(self) -> Satrec:
        return self.sky.model  # the raw orbit values inside Skyfield

    @property
    def norad(self) -> str:
        return self.line1[2:7].strip()

    @property
    def intl_designator(self) -> str:
        raw = self.line1[9:17].strip()
        if len(raw) < 5 or not raw[:5].isdigit():
            return raw
        year = int(raw[:2])
        year += 1900 if year >= 57 else 2000
        return f"{year}-{raw[2:]}"

    @property
    def epoch(self) -> datetime:
        year = self.satrec.epochyr
        year += 1900 if year >= 57 else 2000
        return datetime(year, 1, 1, tzinfo=timezone.utc) + timedelta(days=self.satrec.epochdays - 1)

    def age_days(self, when: datetime) -> float:
        return (when - self.epoch).total_seconds() / 86400.0

    def elements(self) -> dict:
        """Every orbital parameter that can be read or derived from the TLE."""
        s = self.satrec
        rev_per_day = s.no_kozai * 1440.0 / (2 * math.pi)
        n_rad_s = s.no_kozai / 60.0
        sma = (MU_EARTH / n_rad_s**2) ** (1 / 3)
        ecc = s.ecco
        try:
            rev_number = int(self.line2[63:68])
        except ValueError:
            rev_number = 0
        return {
            "Satellite": self.name,
            "NORAD ID": self.norad,
            "Intl designator": self.intl_designator,
            "Classification": self.line1[7:8],
            "TLE epoch (UTC)": self.epoch.strftime("%Y-%m-%d %H:%M:%S"),
            "Inclination (deg)": round(math.degrees(s.inclo), 4),
            "RAAN (deg)": round(math.degrees(s.nodeo), 4),
            "Eccentricity": round(ecc, 7),
            "Argument of perigee (deg)": round(math.degrees(s.argpo), 4),
            "Mean anomaly (deg)": round(math.degrees(s.mo), 4),
            "Mean motion (rev/day)": round(rev_per_day, 8),
            "Period (min)": round(1440.0 / rev_per_day, 3),
            "Semi-major axis (km)": round(sma, 1),
            "Apogee altitude (km)": round(sma * (1 + ecc) - EARTH_RADIUS, 1),
            "Perigee altitude (km)": round(sma * (1 - ecc) - EARTH_RADIUS, 1),
            "B* drag term (1/earth radii)": float(f"{s.bstar:.6g}"),
            "Rev number at epoch": rev_number,
            "TLE checksum": "OK" if self.checksum_ok else "BAD - data may be corrupted",
            "TLE line 1": self.line1,
            "TLE line 2": self.line2,
        }


def _checksum_ok(line: str) -> bool:
    if len(line) < 69 or not line[68].isdigit():
        return False
    total = sum(int(c) if c.isdigit() else (1 if c == "-" else 0) for c in line[:68])
    return total % 10 == int(line[68])


def parse_tle(text: str) -> list[Satellite]:
    """Parse 2-line or 3-line element sets. Unrelated lines are ignored."""
    lines = [ln.rstrip() for ln in text.replace("﻿", "").splitlines() if ln.strip()]
    satellites: list[Satellite] = []
    seen: set[tuple[str, str]] = set()
    i = 0
    while i < len(lines) - 1:
        l1, l2 = lines[i], lines[i + 1]
        if not (l1.startswith("1 ") and l2.startswith("2 ") and len(l1) >= 68 and len(l2) >= 68):
            i += 1
            continue
        if l1[2:7] != l2[2:7]:
            raise TLEError(f"TLE lines do not match: catalog number {l1[2:7]} vs {l2[2:7]}.")
        name = ""
        if i > 0 and not lines[i - 1].startswith(("1 ", "2 ")):
            name = lines[i - 1].strip()
            if name.startswith("0 "):
                name = name[2:].strip()
        name = name or f"NORAD {l1[2:7].strip()}"
        try:
            sky = EarthSatellite(l1, l2, name, TIMESCALE)
        except ValueError as exc:
            raise TLEError(f"Could not read the TLE for {name}: {exc}") from exc
        if not sky.model.no_kozai > 0:
            raise TLEError(f"The TLE for {name} has no usable mean motion.")
        if (l1, l2) not in seen:
            seen.add((l1, l2))
            ok = _checksum_ok(l1) and _checksum_ok(l2)
            satellites.append(Satellite(name, l1, l2, sky, ok))
        i += 2
    if not satellites:
        first = lines[0][:120] if lines else "(empty)"
        raise TLEError(
            "No TLE data found. Expected lines starting with '1 ' and '2 '.\n"
            f"The text starts with: {first}"
        )
    return satellites


def normalise_source(text: str) -> str:
    """Accept a URL, a NORAD catalog number or a launch designator like 2025-292."""
    text = text.strip()
    base = "https://celestrak.org/NORAD/elements/gp.php?"
    if text.isdigit() and len(text) <= 9:
        return f"{base}CATNR={text}&FORMAT=tle"
    if len(text) == 8 and text[:4].isdigit() and text[4] == "-" and text[5:].isdigit():
        return f"{base}INTDES={text}&FORMAT=tle"
    if text.startswith(("celestrak.org", "www.celestrak.org")):
        text = "https://" + text
    parts = urllib.parse.urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise TLEError("Enter a web link (https://...), a NORAD number, or a launch ID like 2025-292.")
    if parts.netloc.endswith("celestrak.org") and parts.path.endswith("gp.php"):
        query = dict(urllib.parse.parse_qsl(parts.query))
        query["FORMAT"] = "tle"
        text = urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query)))
    return text


def _ssl_context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    try:  # packaged apps often cannot see the system certificate store
        import certifi

        context.load_verify_locations(certifi.where())
    except (ImportError, OSError):
        pass
    return context


def fetch_tle(source: str, cache_dir: Path | None = None, timeout: int = 30) -> tuple[list[Satellite], str]:
    """Download TLEs. Returns (satellites, human readable note about where they came from)."""
    url = normalise_source(source)
    cache = None
    if cache_dir:
        cache = Path(cache_dir) / (hashlib.sha256(url.encode()).hexdigest()[:24] + ".tle")
        if cache.exists() and time.time() - cache.stat().st_mtime < CACHE_FRESH_SECONDS:
            minutes = int((time.time() - cache.stat().st_mtime) / 60)
            return (
                parse_tle(cache.read_text(encoding="utf-8")),
                f"Using copy downloaded {minutes} min ago (CelesTrak updates every 2 hours).",
            )

    request = urllib.request.Request(url, headers={"User-Agent": f"SatPassPlanner/{__version__}"})
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=_ssl_context()) as response:
            raw = response.read(MAX_DOWNLOAD_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        if cache and cache.exists():
            age = (time.time() - cache.stat().st_mtime) / 86400
            return (
                parse_tle(cache.read_text(encoding="utf-8")),
                f"Download failed, using saved copy from {age:.1f} days ago.",
            )
        if isinstance(exc, urllib.error.HTTPError) and exc.code == 403:
            raise TLEError(
                "The server refused the download (HTTP 403). CelesTrak blocks repeated downloads "
                "of the same data within 2 hours. Wait, or load a saved TLE file."
            ) from exc
        raise TLEError(f"Could not download the TLE data: {exc}") from exc

    if len(raw) > MAX_DOWNLOAD_BYTES:
        raise TLEError("That link returns more than 20 MB, which is not a TLE file.")
    text = raw.decode("utf-8", errors="replace")
    satellites = parse_tle(text)
    if cache:
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(text, encoding="utf-8")
        except OSError:
            pass  # caching is a convenience only
    return satellites, "Downloaded fresh data."


def load_tle_file(path: str | Path) -> list[Satellite]:
    try:
        path = Path(path)
        if path.stat().st_size > MAX_DOWNLOAD_BYTES:
            raise TLEError("That file is larger than 20 MB, which is not a TLE file.")
        return parse_tle(path.read_text(encoding="utf-8", errors="replace"))
    except OSError as exc:
        raise TLEError(f"Could not open the file: {exc}") from exc
