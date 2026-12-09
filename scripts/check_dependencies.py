"""Verify runtime Python dependencies and optional external CLI tools."""

import importlib
from pathlib import Path
import shutil
import sys


REQUIRED_MODULES = [
    ("PySide6", "PySide6 GUI framework"),
    ("PySide6.QtWidgets", "PySide6 QtWidgets"),
    ("PySide6.QtSvg", "PySide6 QtSvg"),
    ("PIL", "Pillow image processing"),
    ("piexif", "piexif EXIF parser/writer"),
    ("pytest", "pytest test runner"),
    ("PyInstaller", "PyInstaller Windows packager"),
]

OPTIONAL_MODULES = [
    ("c2pa", "c2pa-python Content Credentials library"),
]


def main() -> int:
    print(f"Python: {sys.version}")
    missing_required = False
    for mod_name, label in REQUIRED_MODULES:
        try:
            mod = importlib.import_module(mod_name)
            ver = getattr(mod, "__version__", "installed")
            print(f"[OK] {label} ({mod_name}): {ver}")
        except ImportError as exc:
            print(f"[MISSING] {label} ({mod_name}): {exc}")
            missing_required = True

    for mod_name, label in OPTIONAL_MODULES:
        try:
            mod = importlib.import_module(mod_name)
            ver = getattr(mod, "__version__", "installed")
            print(f"[OK] {label} ({mod_name}): {ver}")
        except ImportError:
            print(f"[INFO] Optional module not installed: {label} ({mod_name})")

    repo_root = Path(__file__).resolve().parent.parent
    for tool in ("exiftool", "c2patool"):
        bundled = repo_root / "tools" / f"{tool}.exe"
        system = shutil.which(tool) or shutil.which(f"{tool}.exe")
        loc = bundled if bundled.is_file() else (Path(system) if system else None)
        print(f"[{'OK' if loc else 'INFO'}] External CLI {tool}: {loc or 'Not found (fallback mode available)'}")

    iscc_candidates = [
        Path.home() / "AppData" / "Local" / "Programs" / "Inno Setup 6" / "ISCC.exe",
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
    ]
    iscc = next((p for p in iscc_candidates if p.is_file()), None)
    print(f"[{'OK' if iscc else 'INFO'}] Inno Setup 6 ISCC: {iscc if iscc else 'Not installed'}")

    return 1 if missing_required else 0


if __name__ == "__main__":
    sys.exit(main())
