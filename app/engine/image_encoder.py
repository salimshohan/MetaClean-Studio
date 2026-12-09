"""Image re-encoder using Pillow with transparency protection and post-export verification."""

from dataclasses import dataclass, field
from pathlib import Path
import shutil
from typing import Optional

from PIL import Image, ImageOps

from app.constants import DEFAULT_MAX_FILE_SIZE_MB, DEFAULT_MAX_IMAGE_PIXELS
from app.engine.metadata_reader import MetadataReport, read_image_metadata
from app.engine.verification import VerificationReport, verify_processed_image
from app.utils.file_handler import build_safe_output_path, create_backup, safe_temp_file
from app.utils.logger import get_logger
from app.utils.validators import validate_image_file, validate_output_path

logger = get_logger("image_encoder")

FORMAT_EXTENSIONS = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "WEBP": ".webp",
}


@dataclass(slots=True)
class EncodeOptions:
    """Configuration for image decoding, resizing, and re-encoding."""

    target_format: str = "JPEG"  # JPEG, PNG, WEBP
    jpeg_quality: int = 90
    webp_quality: int = 90
    webp_lossless: bool = False
    png_compress_level: int = 6
    png_optimize: bool = True
    resize_enabled: bool = False
    target_width: Optional[int] = None
    target_height: Optional[int] = None
    preserve_aspect_ratio: bool = True
    transparency_policy: str = "block"  # "block" | "flatten"
    flatten_background: tuple[int, int, int] = (255, 255, 255)
    preserve_color_profile: bool = True
    include_metadata: bool = False  # False = strip metadata during re-encode
    allow_c2pa_removal: bool = False
    create_backup: bool = False
    backup_dir: Optional[Path] = None
    output_path: Optional[Path] = None
    output_dir: Optional[Path] = None
    allow_overwrite_original: bool = False
    custom_exiftool_path: str = ""
    max_file_size_mb: int = DEFAULT_MAX_FILE_SIZE_MB
    max_pixels: int = DEFAULT_MAX_IMAGE_PIXELS


@dataclass(slots=True)
class EncodeResult:
    """Result of an image re-encoding operation with verification."""

    success: bool
    original_path: Path
    output_path: Optional[Path] = None
    backup_path: Optional[Path] = None
    transparency_blocked: bool = False
    c2pa_blocked: bool = False
    warnings: list[str] = field(default_factory=list)
    verification: Optional[VerificationReport] = None
    error_message: str = ""


def assess_conversion_warnings(
    source_format: str,
    has_transparency: bool,
    options: EncodeOptions,
) -> list[str]:
    """Generate clear user explanations whenever conversion may lose quality or alpha."""
    warnings: list[str] = []
    target = options.target_format.upper()
    src = source_format.upper()

    if target == "JPEG":
        if has_transparency:
            if options.transparency_policy == "block":
                warnings.append(
                    "Source image contains transparency (alpha channel), which JPEG does not support. "
                    "Choose PNG/WebP or explicitly enable flattening onto a background color."
                )
            else:
                warnings.append(
                    "Transparency will be flattened onto a solid background because JPEG does not support alpha."
                )
        if src == "PNG":
            warnings.append(
                f"Converting lossless PNG to JPEG (quality {options.jpeg_quality}) applies lossy DCT compression."
            )
        elif src == "JPEG":
            warnings.append(
                f"Re-encoding JPEG (quality {options.jpeg_quality}) introduces generational lossy compression."
            )
        elif src == "WEBP":
            warnings.append(
                f"Converting WebP to JPEG (quality {options.jpeg_quality}) applies lossy compression."
            )
    elif target == "WEBP" and not options.webp_lossless:
        warnings.append(
            f"Encoding WebP in lossy mode (quality {options.webp_quality}) may introduce minor compression artifacts."
        )
    elif target == "PNG" and src == "JPEG":
        warnings.append(
            "Converting JPEG to PNG is lossless from this point forward, but cannot recover prior JPEG compression artifacts and usually increases file size."
        )
    return warnings


def _compute_resized_dimensions(
    orig_w: int,
    orig_h: int,
    target_w: Optional[int],
    target_h: Optional[int],
    preserve_aspect: bool,
) -> tuple[int, int]:
    """Calculate target dimensions while respecting aspect ratio when requested."""
    if not target_w and not target_h:
        return orig_w, orig_h
    if preserve_aspect:
        if target_w and target_h:
            ratio = min(target_w / orig_w, target_h / orig_h)
            return max(1, int(round(orig_w * ratio))), max(1, int(round(orig_h * ratio)))
        if target_w:
            ratio = target_w / orig_w
            return max(1, int(target_w)), max(1, int(round(orig_h * ratio)))
        assert target_h is not None
        ratio = target_h / orig_h
        return max(1, int(round(orig_w * ratio))), max(1, int(target_h))
    return max(1, int(target_w or orig_w)), max(1, int(target_h or orig_h))


def reencode_image(
    source_path: str | Path,
    options: EncodeOptions,
) -> EncodeResult:
    """Decode, optionally resize/convert, and re-encode an image with post-export verification."""
    target_fmt = options.target_format.upper().strip()
    if target_fmt == "JPG":
        target_fmt = "JPEG"
    if target_fmt not in FORMAT_EXTENSIONS:
        return EncodeResult(
            success=False,
            original_path=Path(source_path),
            error_message=f"Unsupported target format '{target_fmt}'. Supported: JPEG, PNG, WEBP.",
        )

    validation = validate_image_file(
        source_path,
        max_file_size_mb=options.max_file_size_mb,
        max_pixels=options.max_pixels,
    )
    if not validation.valid:
        return EncodeResult(
            success=False,
            original_path=validation.path,
            error_message=validation.error_message,
        )

    src = validation.path
    before_report: MetadataReport = read_image_metadata(
        src,
        custom_exiftool_path=options.custom_exiftool_path,
        max_file_size_mb=options.max_file_size_mb,
        max_pixels=options.max_pixels,
    )

    if before_report.has_c2pa_container and not options.allow_c2pa_removal:
        return EncodeResult(
            success=False,
            original_path=src,
            c2pa_blocked=True,
            error_message=(
                "C2PA Content Credentials detected. Re-encoding invalidates cryptographic provenance. "
                "Explicitly confirm provenance removal if you wish to re-encode this image."
            ),
        )

    if target_fmt == "JPEG" and validation.has_transparency and options.transparency_policy == "block":
        return EncodeResult(
            success=False,
            original_path=src,
            transparency_blocked=True,
            error_message=(
                "Cannot convert image with transparency into JPEG automatically. "
                "JPEG does not support alpha channels. Choose PNG/WebP or enable explicit background flattening."
            ),
        )

    warnings = assess_conversion_warnings(
        validation.detected_format or "UNKNOWN",
        validation.has_transparency,
        options,
    )

    try:
        target_ext = FORMAT_EXTENSIONS[target_fmt]
        if options.output_path is not None:
            out_path = validate_output_path(
                options.output_path,
                source_path=src,
                allow_overwrite_original=options.allow_overwrite_original,
            )
        else:
            out_path = build_safe_output_path(
                src,
                output_dir=options.output_dir,
                suffix="_reencoded",
                target_extension=target_ext,
            )
        out_path.parent.mkdir(parents=True, exist_ok=True)
    except Exception as exc:
        return EncodeResult(
            success=False,
            original_path=src,
            warnings=warnings,
            error_message=str(exc),
        )

    backup_path: Optional[Path] = None
    if options.create_backup:
        try:
            backup_path = create_backup(src, options.backup_dir)
        except Exception as exc:
            return EncodeResult(
                success=False,
                original_path=src,
                warnings=warnings,
                error_message=f"Backup failed: {exc}",
            )

    previous_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = options.max_pixels
    try:
        with safe_temp_file(suffix=target_ext) as tmp_path:
            with Image.open(src) as img:
                # Apply EXIF orientation before stripping EXIF so rotated photos stay upright
                working = ImageOps.exif_transpose(img) if not options.include_metadata else img.copy()
                icc_profile = img.info.get("icc_profile") if options.preserve_color_profile else None
                exif_bytes = img.info.get("exif") if options.include_metadata else None
                xmp_bytes = img.info.get("xmp") if options.include_metadata else None

                if not options.include_metadata:
                    # Clear carried-over Pillow info keys (e.g. JPEG comment, PNG text, XMP)
                    for key in ("comment", "exif", "xmp", "XML:com.adobe.xmp", "iptc", "photoshop"):
                        working.info.pop(key, None)

                if options.resize_enabled:
                    new_w, new_h = _compute_resized_dimensions(
                        working.width,
                        working.height,
                        options.target_width,
                        options.target_height,
                        options.preserve_aspect_ratio,
                    )
                    if new_w * new_h > options.max_pixels:
                        raise ValueError("Requested resize dimensions exceed safety pixel limit.")
                    if (new_w, new_h) != (working.width, working.height):
                        working = working.resize((new_w, new_h), Image.Resampling.LANCZOS)

                if target_fmt == "JPEG":
                    if working.mode in ("RGBA", "LA", "PA") or (
                        working.mode == "P" and "transparency" in working.info
                    ):
                        rgba = working.convert("RGBA")
                        bg = Image.new("RGB", rgba.size, options.flatten_background)
                        bg.paste(rgba, mask=rgba.split()[3])
                        working = bg
                    elif working.mode != "RGB":
                        working = working.convert("RGB")

                    save_kwargs: dict[str, object] = {
                        "format": "JPEG",
                        "quality": max(1, min(100, int(options.jpeg_quality))),
                        "optimize": True,
                    }
                    if icc_profile:
                        save_kwargs["icc_profile"] = icc_profile
                    if exif_bytes and options.include_metadata:
                        save_kwargs["exif"] = exif_bytes
                    working.save(tmp_path, **save_kwargs)

                elif target_fmt == "PNG":
                    if working.mode == "CMYK":
                        working = working.convert("RGB")
                    save_kwargs = {
                        "format": "PNG",
                        "compress_level": max(0, min(9, int(options.png_compress_level))),
                        "optimize": bool(options.png_optimize),
                    }
                    if icc_profile:
                        save_kwargs["icc_profile"] = icc_profile
                    if exif_bytes and options.include_metadata:
                        save_kwargs["exif"] = exif_bytes
                    working.save(tmp_path, **save_kwargs)

                elif target_fmt == "WEBP":
                    if working.mode not in ("RGB", "RGBA"):
                        has_alpha = working.mode in ("LA", "PA") or (
                            working.mode == "P" and "transparency" in working.info
                        )
                        working = working.convert("RGBA" if has_alpha else "RGB")
                    save_kwargs = {
                        "format": "WEBP",
                        "quality": max(1, min(100, int(options.webp_quality))),
                        "lossless": bool(options.webp_lossless),
                        "method": 4,
                    }
                    if icc_profile:
                        save_kwargs["icc_profile"] = icc_profile
                    if exif_bytes and options.include_metadata:
                        save_kwargs["exif"] = exif_bytes
                    if xmp_bytes and options.include_metadata:
                        save_kwargs["xmp"] = xmp_bytes
                    working.save(tmp_path, **save_kwargs)

            shutil.move(str(tmp_path), str(out_path))
    except Exception as exc:
        logger.error("Image re-encoding failed for %s: %s", src, exc)
        return EncodeResult(
            success=False,
            original_path=src,
            backup_path=backup_path,
            warnings=warnings,
            error_message=f"Re-encoding failed: {exc}",
        )
    finally:
        Image.MAX_IMAGE_PIXELS = previous_limit

    requested_cats = (
        set()
        if options.include_metadata
        else {"exif", "gps", "xmp", "iptc", "comments", "software", "thumbnail", "other"}
    )
    verification = verify_processed_image(
        original_path=src,
        output_path=out_path,
        requested_removed_categories=requested_cats,
        before_report=before_report,
        custom_exiftool_path=options.custom_exiftool_path,
    )

    return EncodeResult(
        success=verification.verified if not options.include_metadata else True,
        original_path=src,
        output_path=out_path,
        backup_path=backup_path,
        warnings=warnings,
        verification=verification,
        error_message="" if verification.verified or options.include_metadata else verification.summary,
    )
