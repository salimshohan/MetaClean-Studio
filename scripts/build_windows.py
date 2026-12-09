"""Windows 11 64-bit PyInstaller build, portable ZIP, Inno Setup, and SHA256 packager."""

import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.constants import APP_NAME, APP_VERSION  # noqa: E402
from scripts.generate_icons import generate_icons  # noqa: E402


VERSION_INFO_TEMPLATE = """# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=(1, 0, 0, 0),
    prodvers=(1, 0, 0, 0),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
      StringTable(
        '040904B0',
        [StringStruct('CompanyName', 'salimshohan'),
        StringStruct('FileDescription', 'MetaClean Studio - Offline Image Metadata Analyzer & Cleaner'),
        StringStruct('FileVersion', '1.0.0.0'),
        StringStruct('InternalName', 'MetaClean-Studio'),
        StringStruct('LegalCopyright', 'Copyright (c) 2026 salimshohan (MIT License)'),
        StringStruct('OriginalFilename', 'MetaClean-Studio.exe'),
        StringStruct('ProductName', 'MetaClean Studio'),
        StringStruct('ProductVersion', '1.0.0.0')])
      ]
    ),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_windows_release() -> int:
    output_dir = REPO_ROOT / "output"
    build_dir = REPO_ROOT / "build"
    dist_dir = REPO_ROOT / "dist"
    tools_dir = REPO_ROOT / "tools"
    output_dir.mkdir(parents=True, exist_ok=True)

    ico_path = generate_icons()
    ver_file = build_dir / "version_info.txt"
    build_dir.mkdir(parents=True, exist_ok=True)
    ver_file.write_text(VERSION_INFO_TEMPLATE, encoding="utf-8")

    # Clean previous dist
    target_dist = dist_dir / "MetaClean-Studio"
    if target_dist.exists():
        shutil.rmtree(target_dist)

    sep = ";" if sys.platform == "win32" else ":"
    pyinstaller_cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onedir",
        "--name",
        "MetaClean-Studio",
        "--icon",
        str(ico_path),
        "--version-file",
        str(ver_file),
        "--add-data",
        f"{REPO_ROOT / 'app' / 'resources'}{sep}app/resources",
        "--add-data",
        f"{REPO_ROOT / 'LICENSE'}{sep}.",
        "--add-data",
        f"{REPO_ROOT / 'THIRD_PARTY_NOTICES.md'}{sep}.",
        "--collect-all",
        "c2pa",
        "--hidden-import",
        "piexif",
        str(REPO_ROOT / "main.py"),
    ]

    if tools_dir.is_dir() and any(tools_dir.iterdir()):
        pyinstaller_cmd.extend(["--add-data", f"{tools_dir}{sep}tools"])

    print("Running PyInstaller...")
    proc = subprocess.run(pyinstaller_cmd, cwd=str(REPO_ROOT))
    if proc.returncode != 0:
        print("PyInstaller failed.")
        return proc.returncode

    exe_path = target_dist / "MetaClean-Studio.exe"
    if not exe_path.is_file():
        print(f"Expected executable not found: {exe_path}")
        return 1

    # Smoke-test built executable launch/exit check via headless Python or verify binary exists
    print(f"Built executable: {exe_path} ({exe_path.stat().st_size:,} bytes)")

    # Package Portable ZIP
    zip_name = f"MetaClean-Studio-v{APP_VERSION}-Windows-x64-Portable.zip"
    zip_path = output_dir / zip_name
    if zip_path.exists():
        zip_path.unlink()

    print(f"Creating portable ZIP: {zip_path}")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(target_dist.rglob("*")):
            if file_path.is_file():
                arcname = Path("MetaClean-Studio") / file_path.relative_to(target_dist)
                zf.write(file_path, arcname=str(arcname))
        for doc_name in ("README.md", "LICENSE", "THIRD_PARTY_NOTICES.md", "CHANGELOG.md"):
            doc_path = REPO_ROOT / doc_name
            if doc_path.is_file():
                zf.write(doc_path, arcname=f"MetaClean-Studio/{doc_name}")

    artifacts: list[Path] = [zip_path]

    # Build Inno Setup Installer if ISCC.exe is installed
    iscc_candidates = [
        Path.home() / "AppData" / "Local" / "Programs" / "Inno Setup 6" / "ISCC.exe",
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
    ]
    iscc = next((p for p in iscc_candidates if p.is_file()), None)
    iss_script = REPO_ROOT / "installer" / "MetaCleanStudio.iss"
    if iscc and iss_script.is_file():
        print(f"Compiling Windows installer using {iscc}...")
        iss_proc = subprocess.run([str(iscc), str(iss_script)], cwd=str(REPO_ROOT))
        if iss_proc.returncode == 0:
            installer_exe = output_dir / f"MetaClean-Studio-v{APP_VERSION}-Windows-x64-Setup.exe"
            if installer_exe.is_file():
                artifacts.append(installer_exe)
        else:
            print("Warning: Inno Setup compilation failed; continuing with portable ZIP.")
    else:
        print("Inno Setup 6 not installed; skipping setup.exe installer (portable ZIP created).")

    # Write SHA256SUMS.txt
    checksums_path = output_dir / "SHA256SUMS.txt"
    checksum_lines = [f"{sha256_file(art)}  {art.name}" for art in artifacts]
    checksums_path.write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")
    print("Checksums:\n" + "\n".join(checksum_lines))
    return 0


if __name__ == "__main__":
    sys.exit(build_windows_release())
