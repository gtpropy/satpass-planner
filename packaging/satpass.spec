# PyInstaller recipe. Run from the project folder:
#   pyinstaller --noconfirm packaging/satpass.spec
# Windows and Linux: one single file.  macOS: a normal .app bundle.
import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

sys.path.insert(0, os.path.dirname(SPECPATH))
from satpass import __version__

ROOT = os.path.dirname(SPECPATH)
MAC = sys.platform == "darwin"
ICON = os.path.join(ROOT, "assets", "icon.png")

a = Analysis(
    [os.path.join(ROOT, "run.py")],
    pathex=[ROOT],
    datas=[(ICON, "assets")] + collect_data_files("tzdata") + collect_data_files("certifi") + collect_data_files("skyfield"),
    hiddenimports=collect_submodules("tzdata"),
    excludes=["tkinter", "pytest", "matplotlib", "IPython"],
)
pyz = PYZ(a.pure)

if MAC:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="SatPassPlanner",
              console=False, icon=ICON)
    coll = COLLECT(exe, a.binaries, a.datas, name="SatPassPlanner")
    app = BUNDLE(
        coll,
        name="SatPass Planner.app",
        icon=ICON,
        bundle_identifier="org.satpass.planner",
        version=__version__,
        info_plist={"NSHighResolutionCapable": True, "CFBundleShortVersionString": __version__},
    )
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="SatPassPlanner",
              console=False, icon=ICON, upx=False)
