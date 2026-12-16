# SatPass Planner

Give it a TLE link and your ground station position. It gives you a ready-to-use list of satellite
overpasses as **Excel, PDF or CSV**. Runs on Windows, macOS and Linux.

## Download

Get the ready-made program from the [Releases page](https://github.com/gtpropy/satpass-planner/releases/latest):

| System | File |
|---|---|
| Windows | `SatPassPlanner-Windows-x64.exe` |
| Mac (M1 or newer) | `SatPassPlanner-macOS-AppleSilicon.zip` |
| Mac (Intel) | `SatPassPlanner-macOS-Intel.zip` |
| Linux | `SatPassPlanner-Linux-x64.tar.gz` |

See [first start](#first-start-of-an-unsigned-program) for the one-time security warning.

Full instructions with screenshots: [manual.pdf](manual.pdf).

## Use it

1. **Satellites** - paste a link such as
   `https://celestrak.org/NORAD/elements/gp.php?INTDES=2025-292&FORMAT=tle`
   (or type `67001`, or `2025-292`), press **Load**, tick the satellites.
2. **Ground station** - latitude, longitude, altitude, time zone.
3. **Period** - start date, number of days (up to 370), optional filters.
4. **Results** - check the table and sky plot, then save.

A guided tutorial starts the first time; **Show tutorial** replays it. **F1** opens help.

## What you get

| Excel sheet | Contents |
|---|---|
| Schedule | Passes grouped by day with the day's overpass count. Prints on A4 landscape. |
| All pass data | 43 columns per pass: AOS / max / LOS (local and UTC), duration, elevation, azimuths and compass directions, range, altitude, sub-satellite point, Doppler, antenna speeds, sunlight, visibility, overlaps, TLE age and reliability. |
| Daily summary | Overpasses per day, good passes, first AOS, last LOS, best elevation, total contact time. |
| Pointing table | Optional: azimuth, elevation, range, Doppler every N seconds. |
| Satellites | Every orbit parameter in the TLE, plus period, apogee and perigee. |
| Read me | Meaning of each column, accuracy notes, warnings. |

PDF has the daily schedule, pass details and orbit elements. CSV comes as *simple*
(`satellite,norad,aos_local,los_local,duration_s,max_elevation_deg,...`), *all columns*, or *pointing*.

## Build the programs (Windows .exe, Mac, Linux)

A program can only be built on the system it is for, so GitHub Actions builds all of them
(`.github/workflows/build.yml`). Pushing a tag publishes a new release:

```bash
git tag v1.1.1 && git push origin v1.1.1
```

To build on your own machine (makes a program for that system only):

```bash
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt        # Windows: .venv\Scripts\pip
.venv/bin/pyinstaller --noconfirm packaging/satpass.spec
```

The result is in `dist/`.

## First start of an unsigned program

The programs are not code-signed, so the system warns once.

- **Windows:** "Windows protected your PC" > **More info** > **Run anyway**.
- **macOS:** open it once, then **System Settings > Privacy & Security > Open Anyway**.
- **Linux:** `tar -xzf SatPassPlanner-Linux-x64.tar.gz`, then run `./SatPassPlanner/SatPassPlanner`
  (or `./SatPassPlanner/install-linux.sh` to add it to the menu). Needs a 2022 or newer
  distribution; on a bare system install `libxcb-cursor0`.

## Run from source

```bash
.venv/bin/pip install -r requirements.txt
.venv/bin/python run.py
.venv/bin/python -m pytest          # needs requirements-dev.txt
```

## Accuracy

Satellite tracking uses [Skyfield](https://rhodesmill.org/skyfield/) (SGP4). The tests check its
results against separately written orbit math at four latitudes: elevation at every reported AOS,
peak and LOS agrees within 0.3 degrees and no pass is missed. The bigger error is the
TLE itself: it is good to seconds for a few days and can drift by minutes after a couple of weeks.
Download a fresh TLE before an important pass.

## Licence note

GPL v3 (see [LICENSE](LICENSE)), as required by PyQt6.
