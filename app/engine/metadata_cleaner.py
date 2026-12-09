"""Granular, lossless-where-possible metadata cleaning engine for JPEG, PNG, and WebP."""

from dataclasses import dataclass, field
import io
from pathlib import Path
import shutil
import struct
from typing import Iterable, Optional
import zlib

from PIL import Image
import piexif

from app.constants import DEFAULT_MAX_FILE_SIZE_MB, DEFAULT_MAX_IMAGE_PIXELS
from app.engine.metadata_reader import (
    MetadataReport,
    SOFTWARE_TAG_NAMES,
    read_image_metadata,
)
from app.utils.file_handler import build_safe_output_path, create_backup, safe_temp_file
from app.utils.logger import get_logger
from app.utils.validators import validate_image_file, validate_output_path

logger = get_logger("metadata_cleaner")


@dataclass(slots=True)
class CleanOptions:
    """User-selected categories and safety options for metadata cleaning."""

    categories: set[str] = field(
        default_factory=lambda: {
            "exif",
            "gps",
            "xmp",
            "iptc",
            "comments",
            "software",
            "thumbnail",
            "other",
        }
    )
    preserve_color_profile: bool = True
    create_backup: bool = True
    backup_dir: Optional[Path] = None
    output_path: Optional[Path] = None
    output_dir: Optional[Path] = None
    allow_c2pa_removal: bool = False
    allow_overwrite_original: bool = False
    custom_exiftool_path: str = ""
    max_file_size_mb: int = DEFAULT_MAX_FILE_SIZE_MB
    max_pixels: int = DEFAULT_MAX_IMAGE_PIXELS


@dataclass(slots=True)
class CleanResult:
    """Result returned by metadata cleaning (before/after verification attached separately)."""

    success: bool
    original_path: Path
    output_path: Optional[Path] = None
    backup_path: Optional[Path] = None
    c2pa_blocked: bool = False
    c2pa_warning: str = ""
    categories_requested: list[str] = field(default_factory=list)
    before_report: Optional[MetadataReport] = None
    after_report: Optional[MetadataReport] = None
    error_message: str = ""


def _filter_exif_bytes(
    exif_bytes: bytes,
    remove_exif: bool,
    remove_gps: bool,
    remove_software: bool,
    remove_thumbnail: bool,
) -> Optional[bytes]:
    """Selectively strip EXIF sub-IFDs/tags while preserving unrequested EXIF data."""
    if remove_exif and remove_gps and remove_software and remove_thumbnail:
        return None

    try:
        exif_dict = piexif.load(exif_bytes)
    except Exception:
        return None if remove_exif else exif_bytes

    if remove_exif:
        # Keep only GPS or Thumbnail if user explicitly excluded them from removal
        preserved: dict[str, object] = {
            "0th": {},
            "Exif": {},
            "GPS": {} if remove_gps else exif_dict.get("GPS", {}),
            "Interop": {},
            "1st": {} if remove_thumbnail else exif_dict.get("1st", {}),
            "thumbnail": None if remove_thumbnail else exif_dict.get("thumbnail"),
        }
        if not preserved["GPS"] and not preserved["1st"] and not preserved["thumbnail"]:
            return None
        try:
            return piexif.dump(preserved)
        except Exception:
            return None

    if remove_gps:
        exif_dict["GPS"] = {}
    if remove_thumbnail:
        exif_dict["1st"] = {}
        exif_dict["thumbnail"] = None
    if remove_software:
        for ifd_name in ("0th", "Exif"):
            ifd = exif_dict.get(ifd_name, {})
            for tag_id in list(ifd.keys()):
                tag_meta = piexif.TAGS.get(ifd_name, {}).get(tag_id, {})
                tag_name = str(tag_meta.get("name", "")).lower()
                if tag_name in SOFTWARE_TAG_NAMES:
                    del ifd[tag_id]

    try:
        # Check if anything remains
        has_any = any(
            bool(exif_dict.get(k)) for k in ("0th", "Exif", "GPS", "Interop", "1st")
        ) or bool(exif_dict.get("thumbnail"))
        if not has_any:
            return None
        return piexif.dump(exif_dict)
    except Exception:
        # Fallback if a malformed tag breaks piexif.dump: drop problematic tag
        for ifd_name in ("0th", "Exif", "GPS", "Interop", "1st"):
            ifd = exif_dict.get(ifd_name, {})
            for tag_id in list(ifd.keys()):
                try:
                    piexif.dump({ifd_name: {tag_id: ifd[tag_id]}})
                except Exception:
                    del ifd[tag_id]
        try:
            return piexif.dump(exif_dict)
        except Exception:
            return None


def _clean_jpeg_lossless(
    src: Path,
    dst: Path,
    cats: set[str],
    preserve_icc: bool,
    allow_c2pa_removal: bool,
) -> None:
    """Losslessly filter JPEG APP/COM segments without re-encoding image scan data."""
    data = src.read_bytes()
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        raise ValueError("Invalid JPEG SOI header.")

    out = bytearray(b"\xff\xd8")
    pos = 2
    n = len(data)

    remove_exif = "exif" in cats
    remove_gps = "gps" in cats
    remove_xmp = "xmp" in cats
    remove_iptc = "iptc" in cats
    remove_comments = "comments" in cats
    remove_software = "software" in cats
    remove_thumbnail = "thumbnail" in cats
    remove_other = "other" in cats

    while pos < n:
        if data[pos] != 0xFF:
            out.extend(data[pos:])
            break
        # Skip fill bytes 0xFF
        while pos < n and data[pos] == 0xFF:
            pos += 1
        if pos >= n:
            break
        marker = data[pos]
        pos += 1

        if marker == 0xD9:  # EOI
            out.extend(b"\xff\xd9")
            break
        if marker == 0xDA:  # SOS -> rest of stream is entropy-coded image data
            out.extend(b"\xff\xda")
            out.extend(data[pos:])
            break
        if marker == 0x00 or marker == 0x01 or (0xD0 <= marker <= 0xD7):
            out.extend(bytes([0xFF, marker]))
            continue

        if pos + 2 > n:
            break
        seg_len = struct.unpack(">H", data[pos : pos + 2])[0]
        if seg_len < 2 or pos + seg_len > n:
            raise ValueError("Corrupted JPEG segment length.")
        payload = data[pos + 2 : pos + seg_len]
        pos += seg_len

        # Keep essential decoding tables & JFIF
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC4, 0xDB, 0xDD, 0xE0):
            out.extend(b"\xff" + bytes([marker]) + struct.pack(">H", seg_len) + payload)
            continue

        if marker == 0xFE:  # COM comment
            if remove_comments:
                continue
            out.extend(b"\xff\xfe" + struct.pack(">H", seg_len) + payload)
            continue

        if marker == 0xE1:  # APP1 (Exif or XMP)
            if payload.startswith(b"Exif\x00\x00"):
                if remove_exif or remove_gps or remove_software or remove_thumbnail:
                    new_exif = _filter_exif_bytes(
                        payload,
                        remove_exif=remove_exif,
                        remove_gps=remove_gps,
                        remove_software=remove_software,
                        remove_thumbnail=remove_thumbnail,
                    )
                    if new_exif:
                        new_len = len(new_exif) + 2
                        out.extend(b"\xff\xe1" + struct.pack(">H", new_len) + new_exif)
                    continue
            elif payload.startswith(b"http://ns.adobe.com/xap/1.0/\x00") or payload.startswith(
                b"http://ns.adobe.com/xmp/extension/\x00"
            ):
                if remove_xmp:
                    continue
            else:
                if remove_other:
                    continue
            out.extend(b"\xff\xe1" + struct.pack(">H", seg_len) + payload)
            continue

        if marker == 0xE2:  # APP2 (ICC_PROFILE or FlashPix)
            if payload.startswith(b"ICC_PROFILE\x00"):
                if not preserve_icc and remove_other:
                    continue
                out.extend(b"\xff\xe2" + struct.pack(">H", seg_len) + payload)
                continue
            if remove_other:
                continue
            out.extend(b"\xff\xe2" + struct.pack(">H", seg_len) + payload)
            continue

        if marker == 0xED:  # APP13 (IPTC / Photoshop)
            if remove_iptc or remove_other:
                continue
            out.extend(b"\xff\xed" + struct.pack(">H", seg_len) + payload)
            continue

        if marker == 0xEB:  # APP11 (JUMBF / C2PA)
            is_c2pa = b"c2pa" in payload[:64].lower() or b"jumb" in payload[:32].lower()
            if is_c2pa and not allow_c2pa_removal:
                out.extend(b"\xff\xeb" + struct.pack(">H", seg_len) + payload)
                continue
            if is_c2pa and allow_c2pa_removal:
                continue
            if remove_other:
                continue
            out.extend(b"\xff\xeb" + struct.pack(">H", seg_len) + payload)
            continue

        if 0xE3 <= marker <= 0xEF:  # Other APPn segments
            if remove_other:
                continue
            out.extend(b"\xff" + bytes([marker]) + struct.pack(">H", seg_len) + payload)
            continue

        out.extend(b"\xff" + bytes([marker]) + struct.pack(">H", seg_len) + payload)

    dst.write_bytes(bytes(out))


def _make_png_chunk(chunk_type: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + chunk_type + payload + struct.pack(">I", crc)


def _clean_png_lossless(
    src: Path,
    dst: Path,
    cats: set[str],
    preserve_icc: bool,
    allow_c2pa_removal: bool,
) -> None:
    """Losslessly filter PNG metadata chunks without re-encoding IDAT pixel streams."""
    data = src.read_bytes()
    sig = b"\x89PNG\r\n\x1a\n"
    if not data.startswith(sig):
        raise ValueError("Invalid PNG signature.")

    out = bytearray(sig)
    pos = 8
    n = len(data)

    remove_exif = "exif" in cats
    remove_gps = "gps" in cats
    remove_xmp = "xmp" in cats
    remove_comments = "comments" in cats
    remove_software = "software" in cats
    remove_thumbnail = "thumbnail" in cats
    remove_other = "other" in cats

    critical_or_visual = {
        b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB",
        b"sBIT", b"bKGD", b"hIST", b"pHYs", b"sPLT", b"acTL", b"fcTL", b"fdAT",
    }

    while pos + 8 <= n:
        length, chunk_type = struct.unpack(">I4s", data[pos : pos + 8])
        payload_start = pos + 8
        payload_end = payload_start + length
        crc_end = payload_end + 4
        if crc_end > n:
            raise ValueError("Truncated PNG chunk.")
        payload = data[payload_start:payload_end]
        pos = crc_end

        if chunk_type in critical_or_visual:
            if chunk_type == b"pHYs" and remove_other:
                # pHYs only holds physical DPI; strip if user wants all 'other' removed
                continue
            out.extend(_make_png_chunk(chunk_type, payload))
            if chunk_type == b"IEND":
                break
            continue

        if chunk_type == b"iCCP":
            if preserve_icc or not remove_other:
                out.extend(_make_png_chunk(chunk_type, payload))
            continue

        if chunk_type == b"eXIf":
            if remove_exif or remove_gps or remove_software or remove_thumbnail:
                prefixed = b"Exif\x00\x00" + payload
                filtered = _filter_exif_bytes(
                    prefixed,
                    remove_exif=remove_exif,
                    remove_gps=remove_gps,
                    remove_software=remove_software,
                    remove_thumbnail=remove_thumbnail,
                )
                if filtered and filtered.startswith(b"Exif\x00\x00"):
                    out.extend(_make_png_chunk(b"eXIf", filtered[6:]))
                continue
            out.extend(_make_png_chunk(chunk_type, payload))
            continue

        if chunk_type in (b"tEXt", b"zTXt", b"iTXt"):
            keyword = payload.split(b"\x00", 1)[0].decode("latin-1", errors="ignore")
            kw_l = keyword.lower()
            if keyword == "XML:com.adobe.xmp":
                if remove_xmp:
                    continue
            elif kw_l in SOFTWARE_TAG_NAMES:
                if remove_software or remove_comments:
                    continue
            elif remove_comments:
                continue
            out.extend(_make_png_chunk(chunk_type, payload))
            continue

        if chunk_type in (b"caBX", b"c2pa"):
            if allow_c2pa_removal:
                continue
            out.extend(_make_png_chunk(chunk_type, payload))
            continue

        if chunk_type == b"tIME":
            if remove_other or remove_exif:
                continue
            out.extend(_make_png_chunk(chunk_type, payload))
            continue

        # Any other unknown ancillary chunk
        if remove_other:
            continue
        out.extend(_make_png_chunk(chunk_type, payload))

    dst.write_bytes(bytes(out))


def _clean_webp_lossless(
    src: Path,
    dst: Path,
    cats: set[str],
    preserve_icc: bool,
    allow_c2pa_removal: bool,
) -> None:
    """Losslessly filter WebP RIFF metadata chunks and update VP8X flags."""
    data = src.read_bytes()
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise ValueError("Invalid WebP RIFF header.")

    remove_exif = "exif" in cats
    remove_gps = "gps" in cats
    remove_xmp = "xmp" in cats
    remove_software = "software" in cats
    remove_thumbnail = "thumbnail" in cats
    remove_other = "other" in cats

    chunks: list[tuple[bytes, bytes]] = []
    pos = 12
    n = len(data)
    while pos + 8 <= n:
        cid, csize = struct.unpack("<4sI", data[pos : pos + 8])
        cstart = pos + 8
        cend = cstart + csize
        if cend > n:
            raise ValueError("Truncated WebP chunk.")
        cpayload = data[cstart:cend]
        pos = cend + (csize & 1)

        if cid == b"EXIF":
            if remove_exif or remove_gps or remove_software or remove_thumbnail:
                prefixed = cpayload if cpayload.startswith(b"Exif\x00\x00") else (b"Exif\x00\x00" + cpayload)
                filtered = _filter_exif_bytes(
                    prefixed,
                    remove_exif=remove_exif,
                    remove_gps=remove_gps,
                    remove_software=remove_software,
                    remove_thumbnail=remove_thumbnail,
                )
                if filtered:
                    out_payload = filtered[6:] if not cpayload.startswith(b"Exif\x00\x00") and filtered.startswith(b"Exif\x00\x00") else filtered
                    chunks.append((b"EXIF", out_payload))
                continue
        elif cid == b"XMP ":
            if remove_xmp:
                continue
        elif cid == b"ICCP":
            if not preserve_icc and remove_other:
                continue
        elif cid.lower() in (b"c2pa", b"jumb"):
            if allow_c2pa_removal:
                continue
        elif cid not in (b"VP8 ", b"VP8L", b"VP8X", b"ALPH", b"ANIM", b"ANMF"):
            if remove_other:
                continue

        chunks.append((cid, cpayload))

    has_iccp = any(cid == b"ICCP" for cid, _ in chunks)
    has_exif = any(cid == b"EXIF" for cid, _ in chunks)
    has_xmp = any(cid == b"XMP " for cid, _ in chunks)

    # Update VP8X header flags if present
    updated_chunks: list[tuple[bytes, bytes]] = []
    for cid, cpayload in chunks:
        if cid == b"VP8X" and len(cpayload) >= 10:
            flags = cpayload[0]
            # Bit 5 (0x20)=ICCP, Bit 3 (0x08)=EXIF, Bit 2 (0x04)=XMP
            flags = (flags | 0x20) if has_iccp else (flags & ~0x20)
            flags = (flags | 0x08) if has_exif else (flags & ~0x08)
            flags = (flags | 0x04) if has_xmp else (flags & ~0x04)
            cpayload = bytes([flags]) + cpayload[1:]
        updated_chunks.append((cid, cpayload))

    body = bytearray(b"WEBP")
    for cid, cpayload in updated_chunks:
        body.extend(cid)
        body.extend(struct.pack("<I", len(cpayload)))
        body.extend(cpayload)
        if len(cpayload) & 1:
            body.append(0)

    riff_header = b"RIFF" + struct.pack("<I", len(body))
    dst.write_bytes(riff_header + bytes(body))


def clean_image_metadata(
    source_path: str | Path,
    options: Optional[CleanOptions] = None,
) -> CleanResult:
    """Clean selected metadata categories safely without overwriting originals by default."""
    opts = options or CleanOptions()
    validation = validate_image_file(
        source_path,
        max_file_size_mb=opts.max_file_size_mb,
        max_pixels=opts.max_pixels,
    )
    if not validation.valid:
        return CleanResult(
            success=False,
            original_path=validation.path,
            error_message=validation.error_message,
        )

    src = validation.path
    before_report = read_image_metadata(
        src,
        custom_exiftool_path=opts.custom_exiftool_path,
        max_file_size_mb=opts.max_file_size_mb,
        max_pixels=opts.max_pixels,
    )

    if before_report.has_c2pa_container and not opts.allow_c2pa_removal:
        return CleanResult(
            success=False,
            original_path=src,
            c2pa_blocked=True,
            c2pa_warning=(
                "C2PA Content Credentials were detected in this image. MetaClean Studio does not "
                "silently strip or invalidate provenance credentials. Inspect in C2PA Inspector or "
                "explicitly allow provenance removal if you intend to discard Content Credentials."
            ),
            categories_requested=sorted(opts.categories),
            before_report=before_report,
            error_message="C2PA provenance protection prevented silent metadata modification.",
        )

    try:
        if opts.output_path is not None:
            out_path = validate_output_path(
                opts.output_path,
                source_path=src,
                allow_overwrite_original=opts.allow_overwrite_original,
            )
        else:
            out_path = build_safe_output_path(
                src, output_dir=opts.output_dir, suffix="_cleaned"
            )
        out_path.parent.mkdir(parents=True, exist_ok=True)
    except Exception as exc:
        return CleanResult(
            success=False,
            original_path=src,
            before_report=before_report,
            error_message=str(exc),
        )

    backup_path: Optional[Path] = None
    if opts.create_backup:
        try:
            backup_path = create_backup(src, opts.backup_dir)
        except Exception as exc:
            return CleanResult(
                success=False,
                original_path=src,
                before_report=before_report,
                error_message=f"Failed to create backup before cleaning: {exc}",
            )

    cats = {c.lower().strip() for c in opts.categories}
    fmt = (validation.detected_format or "").upper()

    try:
        with safe_temp_file(suffix=src.suffix.lower()) as tmp_path:
            if fmt == "JPEG":
                _clean_jpeg_lossless(
                    src,
                    tmp_path,
                    cats,
                    preserve_icc=opts.preserve_color_profile,
                    allow_c2pa_removal=opts.allow_c2pa_removal,
                )
            elif fmt == "PNG":
                _clean_png_lossless(
                    src,
                    tmp_path,
                    cats,
                    preserve_icc=opts.preserve_color_profile,
                    allow_c2pa_removal=opts.allow_c2pa_removal,
                )
            elif fmt == "WEBP":
                _clean_webp_lossless(
                    src,
                    tmp_path,
                    cats,
                    preserve_icc=opts.preserve_color_profile,
                    allow_c2pa_removal=opts.allow_c2pa_removal,
                )
            else:
                raise ValueError(f"Unsupported format for cleaning: {fmt}")

            # Verify cleaned temp image decodes cleanly before moving to final path
            post_val = validate_image_file(
                tmp_path,
                max_file_size_mb=opts.max_file_size_mb,
                max_pixels=opts.max_pixels,
            )
            if not post_val.valid:
                raise RuntimeError(
                    f"Output image integrity verification failed: {post_val.error_message}"
                )
            shutil.move(str(tmp_path), str(out_path))
    except Exception as exc:
        logger.error("Metadata cleaning failed for %s: %s", src, exc)
        return CleanResult(
            success=False,
            original_path=src,
            backup_path=backup_path,
            categories_requested=sorted(cats),
            before_report=before_report,
            error_message=f"Metadata cleaning failed: {exc}",
        )

    after_report = read_image_metadata(
        out_path,
        custom_exiftool_path=opts.custom_exiftool_path,
        max_file_size_mb=opts.max_file_size_mb,
        max_pixels=opts.max_pixels,
    )

    return CleanResult(
        success=True,
        original_path=src,
        output_path=out_path,
        backup_path=backup_path,
        categories_requested=sorted(cats),
        before_report=before_report,
        after_report=after_report,
    )
