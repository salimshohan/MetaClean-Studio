"""Safe file handling, backup management, temp files, and external tool discovery."""

from contextlib import contextmanager
from datetime import datetime
import os
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Iterator, Optional

from app.constants import SUPPORTED_EXTENSIONS, get_app_data_dir
from app.utils.logger import get_logger

logger = get_logger("file_handler")


def get_bundle_root() -> Path:
    """Return the root directory for bundled assets (supports PyInstaller and source runs)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent.parent


def find_external_tool(tool_name: str, custom_path: str = "") -> Optional[Path]:
    """Locate an external CLI binary (custom path -> bundled tools -> system PATH)."""
    if custom_path:
        candidate = Path(custom_path).expanduser()
        if candidate.is_file():
            return candidate.resolve()

    exe_names = [tool_name]
    if os.name == "nt" and not tool_name.lower().endswith(".exe"):
        exe_names.insert(0, f"{tool_name}.exe")

    bundle_root = get_bundle_root()
    search_dirs = [
        bundle_root / "tools",
        bundle_root / "tools" / tool_name,
        Path(sys.executable).resolve().parent / "tools",
    ]
    for directory in search_dirs:
        for exe_name in exe_names:
            candidate = directory / exe_name
            if candidate.is_file():
                return candidate.resolve()

    for exe_name in exe_names:
        found = shutil.which(exe_name)
        if found:
            return Path(found).resolve()

    return None


def build_safe_output_path(
    input_path: Path,
    output_dir: Optional[Path] = None,
    suffix: str = "_cleaned",
    target_extension: Optional[str] = None,
) -> Path:
    """Generate a non-destructive output path that will not overwrite existing files."""
    target_parent = output_dir if output_dir is not None else input_path.parent
    target_parent.mkdir(parents=True, exist_ok=True)
    ext = target_extension if target_extension else input_path.suffix.lower()
    if not ext.startswith("."):
        ext = f".{ext}"

    stem = input_path.stem
    candidate = target_parent / f"{stem}{suffix}{ext}"
    counter = 1
    while candidate.exists() or candidate.resolve() == input_path.resolve():
        candidate = target_parent / f"{stem}{suffix}_{counter}{ext}"
        counter += 1
    return candidate


def create_backup(source_path: Path, backup_dir: Optional[Path] = None) -> Path:
    """Create a timestamped backup copy of an original image before processing."""
    target_dir = backup_dir or (get_app_data_dir() / "backups")
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup_path = target_dir / f"{source_path.stem}_{stamp}{source_path.suffix}"
    shutil.copy2(source_path, backup_path)
    logger.info("Created backup: %s -> %s", source_path, backup_path)
    return backup_path


@contextmanager
def safe_temp_file(suffix: str = ".tmp", directory: Optional[Path] = None) -> Iterator[Path]:
    """Create and automatically clean up a temporary file."""
    base_dir = directory or (get_app_data_dir() / "tmp")
    base_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix="mcs_", suffix=suffix, dir=str(base_dir))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        yield tmp_path
    finally:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError as exc:
            logger.warning("Failed to remove temp file %s: %s", tmp_path, exc)


def collect_supported_images(folder: Path, recursive: bool = True) -> tuple[list[Path], list[Path]]:
    """Return (supported_files, skipped_files) inside a directory."""
    supported: list[Path] = []
    skipped: list[Path] = []
    iterator = folder.rglob("*") if recursive else folder.iterdir()
    for item in iterator:
        if not item.is_file():
            continue
        if item.suffix.lower() in SUPPORTED_EXTENSIONS:
            supported.append(item)
        else:
            skipped.append(item)
    supported.sort()
    skipped.sort()
    return supported, skipped


def format_file_size(num_bytes: int) -> str:
    """Format byte counts into human-readable strings."""
    size = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0 or unit == "GB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.2f} {unit}"
        size /= 1024.0
    return f"{num_bytes} B"
