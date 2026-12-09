"""Input, image, and path validation utilities for MetaClean Studio."""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from PIL import Image

from app.constants import (
    DEFAULT_MAX_FILE_SIZE_MB,
    DEFAULT_MAX_IMAGE_PIXELS,
    SUPPORTED_EXTENSIONS,
    SUPPORTED_FORMAT_NAMES,
)


class ValidationError(Exception):
    """Raised when an image or path fails security or integrity validation."""


@dataclass(slots=True)
class ImageValidationResult:
    """Result of validating a candidate image file."""

    valid: bool
    path: Path
    detected_format: Optional[str] = None
    extension: str = ""
    file_size: int = 0
    width: int = 0
    height: int = 0
    mode: str = ""
    has_transparency: bool = False
    error_message: str = ""


def detect_magic_format(header: bytes) -> Optional[str]:
    """Identify JPEG, PNG, or WebP from file magic bytes."""
    if len(header) >= 3 and header[:3] == b"\xff\xd8\xff":
        return "JPEG"
    if len(header) >= 8 and header[:8] == b"\x89PNG\r\n\x1a\n":
        return "PNG"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "WEBP"
    return None


def validate_safe_path(path_like: str | Path) -> Path:
    """Validate and resolve a file path, rejecting empty or null-byte paths."""
    raw = str(path_like)
    if not raw or "\x00" in raw:
        raise ValidationError("Invalid file path.")
    return Path(raw).expanduser().resolve()


def validate_output_path(
    output_path: str | Path,
    source_path: Optional[str | Path] = None,
    allow_overwrite_original: bool = False,
) -> Path:
    """Validate an output destination path and protect the original file by default."""
    resolved_out = validate_safe_path(output_path)
    if source_path is not None:
        resolved_src = validate_safe_path(source_path)
        if resolved_out == resolved_src and not allow_overwrite_original:
            raise ValidationError(
                "Output path matches original file. Overwriting originals is disabled by default."
            )
    if resolved_out.exists() and resolved_out.is_dir():
        raise ValidationError("Output path points to a directory instead of a file.")
    return resolved_out


def validate_image_file(
    path_like: str | Path,
    max_file_size_mb: int = DEFAULT_MAX_FILE_SIZE_MB,
    max_pixels: int = DEFAULT_MAX_IMAGE_PIXELS,
) -> ImageValidationResult:
    """Validate that a file exists, is a supported format, and decodes cleanly."""
    try:
        path = validate_safe_path(path_like)
    except ValidationError as exc:
        return ImageValidationResult(valid=False, path=Path(str(path_like)), error_message=str(exc))

    if not path.exists():
        return ImageValidationResult(
            valid=False, path=path, error_message="File does not exist."
        )
    if not path.is_file():
        return ImageValidationResult(
            valid=False, path=path, error_message="Path is not a regular file."
        )

    ext = path.suffix.lower()
    file_size = path.stat().st_size
    if file_size == 0:
        return ImageValidationResult(
            valid=False, path=path, extension=ext, error_message="File is empty (0 bytes)."
        )

    max_bytes = max_file_size_mb * 1024 * 1024
    if file_size > max_bytes:
        return ImageValidationResult(
            valid=False,
            path=path,
            extension=ext,
            file_size=file_size,
            error_message=f"File exceeds maximum allowed size ({max_file_size_mb} MB).",
        )

    try:
        with path.open("rb") as fh:
            header = fh.read(16)
    except OSError as exc:
        return ImageValidationResult(
            valid=False,
            path=path,
            extension=ext,
            file_size=file_size,
            error_message=f"Unable to read file header: {exc}",
        )

    magic_fmt = detect_magic_format(header)
    if magic_fmt is None:
        if ext not in SUPPORTED_EXTENSIONS:
            return ImageValidationResult(
                valid=False,
                path=path,
                extension=ext,
                file_size=file_size,
                error_message=f"Unsupported file format '{ext or 'unknown'}'. Supported: JPEG, PNG, WebP.",
            )
        return ImageValidationResult(
            valid=False,
            path=path,
            extension=ext,
            file_size=file_size,
            error_message="File signature does not match a valid JPEG, PNG, or WebP image (corrupted or unsupported).",
        )

    previous_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with Image.open(path) as img:
            img.verify()

        with Image.open(path) as img:
            detected_fmt = (img.format or magic_fmt).upper()
            if detected_fmt not in SUPPORTED_FORMAT_NAMES:
                return ImageValidationResult(
                    valid=False,
                    path=path,
                    detected_format=detected_fmt,
                    extension=ext,
                    file_size=file_size,
                    error_message=f"Unsupported image format: {detected_fmt}.",
                )
            width, height = img.size
            if width <= 0 or height <= 0:
                return ImageValidationResult(
                    valid=False,
                    path=path,
                    detected_format=detected_fmt,
                    extension=ext,
                    file_size=file_size,
                    error_message="Image has invalid zero dimensions.",
                )
            if width * height > max_pixels:
                return ImageValidationResult(
                    valid=False,
                    path=path,
                    detected_format=detected_fmt,
                    extension=ext,
                    file_size=file_size,
                    width=width,
                    height=height,
                    error_message=f"Image resolution ({width}x{height}) exceeds safety pixel limit.",
                )
            # Trigger pixel decode check to catch truncated/corrupted image streams
            img.load()
            has_alpha = (
                img.mode in ("RGBA", "LA", "PA")
                or (img.mode == "P" and "transparency" in img.info)
            )
            return ImageValidationResult(
                valid=True,
                path=path,
                detected_format=detected_fmt,
                extension=ext,
                file_size=file_size,
                width=width,
                height=height,
                mode=img.mode,
                has_transparency=has_alpha,
            )
    except Image.DecompressionBombError:
        return ImageValidationResult(
            valid=False,
            path=path,
            detected_format=magic_fmt,
            extension=ext,
            file_size=file_size,
            error_message="Image rejected due to decompression bomb / excessive pixel count protection.",
        )
    except Exception as exc:
        return ImageValidationResult(
            valid=False,
            path=path,
            detected_format=magic_fmt,
            extension=ext,
            file_size=file_size,
            error_message=f"Corrupted or unreadable image data: {exc}",
        )
    finally:
        Image.MAX_IMAGE_PIXELS = previous_limit
