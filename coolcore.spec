# PyInstaller build spec for CoolCore.  Build with:  pyinstaller coolcore.spec --noconfirm
# Produces dist\CoolCore\CoolCore.exe (one-folder build: fast start-up, fewer antivirus false positives).
import sys
from pathlib import Path

ROOT = Path(SPECPATH)
ONEFILE = "--onefile" in sys.argv or False

datas = [(str(ROOT / "coolcore" / "assets"), "coolcore/assets")]
hiddenimports = ["win32com.client", "pythoncom", "pywintypes"] if sys.platform == "win32" else []

# Qt modules CoolCore does not use; excluding them keeps the build small.
excludes = [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.Qt3DCore",
    "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtPdf",
    "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtSql", "PySide6.QtTest",
    "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtDesigner", "PySide6.QtHelp",
    "tkinter", "unittest", "pydoc",
]

a = Analysis(
    [str(ROOT / "run_coolcore.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe_kwargs = dict(
    name="CoolCore",
    icon=str(ROOT / "coolcore" / "assets" / "coolcore.ico"),
    version=str(ROOT / "tools" / "version_info.txt") if sys.platform == "win32" else None,
    console=False,
    uac_admin=False,          # runs as a normal user; asks for admin only when needed
    upx=False,
)

exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **exe_kwargs)
coll = COLLECT(exe, a.binaries, a.datas, name="CoolCore", upx=False)
