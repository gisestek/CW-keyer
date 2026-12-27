# PyInstaller spec for CW Station.  Build:  pyinstaller --noconfirm packaging/cwstation.spec
# Produces dist/CWStation/ (one-folder build: fast start, easy to inspect).
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH).resolve().parent
MODEL = ROOT / "third_party" / "deepcw-engine"
if not (MODEL / "model.onnx").exists():
    raise SystemExit(f"DeepCW model missing: {MODEL / 'model.onnx'}")

datas = [
    (str(ROOT / "cwstation" / "i18n"), "cwstation/i18n"),
    (str(ROOT / "cwstation" / "assets"), "cwstation/assets"),
    (str(MODEL / "model.onnx"), "models/deepcw-engine"),
    (str(MODEL / "model.onnx.json"), "models/deepcw-engine"),
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "README.md"), "."),
]
if (MODEL / "LICENSE").exists():
    datas.append((str(MODEL / "LICENSE"), "models/deepcw-engine"))
datas += collect_data_files("_sounddevice_data")
datas += collect_data_files("_soundfile_data")
datas += collect_data_files("onnxruntime")
binaries = collect_dynamic_libs("onnxruntime") + collect_dynamic_libs("soxr")
hiddenimports = collect_submodules("websockets") + ["soxr", "sounddevice", "soundfile"]

excludes = [
    "tkinter", "matplotlib", "scipy", "pandas", "IPython", "pytest",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick", "PySide6.QtQuick",
    "PySide6.QtQml", "PySide6.Qt3DCore", "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtMultimedia",
    "PySide6.QtPdf", "PySide6.QtQuick3D", "PySide6.QtSql", "PySide6.QtBluetooth", "PySide6.QtLocation",
]

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)
# Parts that PyInstaller collects but the program never loads (about a third of the Windows package).
# The build's self-test shows that the program works without them.
DROP = (
    "opengl32sw.dll",                          # software OpenGL: the window is drawn without OpenGL
    "Qt6Quick", "Qt6Qml", "Qt6Pdf", "Qt6VirtualKeyboard", "Qt6OpenGL", "Qt6Network", "QtNetwork",
    "libQt6Quick", "libQt6Qml", "libQt6Pdf", "libQt6VirtualKeyboard", "libQt6Network", "libQt6EglF",
    "qpdf.dll", "libqpdf.so", "qtvirtualkeyboardplugin", "libqtvirtualkeyboardplugin",
    "qtiff.dll", "libqtiff.so", "qtga.dll", "libqtga.so", "qwbmp.dll", "libqwbmp.so", "qicns.dll", "libqicns.so",
    "qdirect2d.dll", "libqeglfs", "libqlinuxfb", "libqminimalegl", "libqvnc", "libqvkkhrdisplay",
    # second copy of the runtime: the Python module (onnxruntime_pybind11_state) has it built in
    "onnxruntime.dll", "libonnxruntime.so", "onnxruntime_providers_shared", "libonnxruntime_providers_shared",
)
DROP_FOLDERS = {"translations", "tls", "networkinformation", "generic", "egldeviceintegrations"}   # under PySide6
if sys.platform.startswith("linux"):
    # Linux: use the system's sound stack (PortAudio -> ALSA / PipeWire / PulseAudio). Bundled copies of
    # these are found first and then fail to load the system's ALSA plugins, so no sound devices show up.
    # The GTK theme integration drags in GTK itself and clashes with the system's GTK.
    DROP += (
        "libasound.so", "libjack.so", "libportaudio.so", "libpulse", "libpipewire", "libqgtk3.so",
        "libgtk-3.so", "libgdk-3.so", "libatk-", "libatk-bridge", "libgdk_pixbuf", "libpango", "libcairo",
    )


def _keep(entry):
    parts = entry[0].replace("\\", "/").split("/")
    return not (parts[-1].startswith(DROP) or (parts[0] == "PySide6" and DROP_FOLDERS & set(parts[1:-1])))


a.binaries = [b for b in a.binaries if _keep(b)]
a.datas = [d for d in a.datas if _keep(d)]

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CWStation",
    console=False,
    icon=str(ROOT / "cwstation" / "assets" / "icon.ico"),  # packaging/make_icon.py
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="CWStation")
