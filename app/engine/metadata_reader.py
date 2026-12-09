"""Metadata reader combining Pillow, piexif, container parsing, and optional ExifTool."""

from dataclasses import dataclass, field
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
from typing import Any, Optional
import xml.etree.ElementTree as ET

from PIL import ExifTags, Image, IptcImagePlugin
import piexif

from app.constants import DEFAULT_MAX_FILE_SIZE_MB, DEFAULT_MAX_IMAGE_PIXELS
from app.utils.file_handler import find_external_tool
from app.utils.logger import get_logger
from app.utils.validators import ImageValidationResult, validate_image_file

logger = get_logger("metadata_reader")

# Map common IPTC IIM (record, dataset) tuples to readable names
IPTC_TAG_NAMES: dict[tuple[int, int], str] = {
    (2, 5): "ObjectName",
    (2, 15): "Category",
    (2, 20): "SupplementalCategories",
    (2, 25): "Keywords",
    (2, 40): "SpecialInstructions",
    (2, 55): "DateCreated",
    (2, 60): "TimeCreated",
    (2, 80): "By-line (Creator)",
    (2, 85): "By-lineTitle",
    (2, 90): "City",
    (2, 95): "Province-State",
    (2, 100): "Country-PrimaryLocationCode",
    (2, 101): "Country-PrimaryLocationName",
    (2, 105): "Headline",
    (2, 110): "Credit",
    (2, 115): "Source",
    (2, 116): "CopyrightNotice",
    (2, 120): "Caption-Abstract",
    (2, 122): "Writer-Editor",
}

SOFTWARE_TAG_NAMES = {
    "software",
    "processingsoftware",
    "hostcomputer",
    "creatortool",
    "historysoftwareagent",
    "encoder",
    "generator",
    "writingapplication",
}


@dataclass(slots=True)
class MetadataField:
    """Single inspected metadata entry."""

    category: str
    group: str
    key: str
    value: str
    raw_value: str
    source: str


@dataclass(slots=True)
class MetadataReport:
    """Complete structured inspection result for an image file."""

    path: Path
    filename: str
    file_size: int
    image_format: str
    width: int
    height: int
    color_mode: str
    has_transparency: bool
    fields: list[MetadataField] = field(default_factory=list)
    camera_make: str = ""
    camera_model: str = ""
    device_info: str = ""
    date_taken: str = ""
    editing_software: str = ""
    gps_latitude: Optional[float] = None
    gps_longitude: Optional[float] = None
    gps_display: str = ""
    color_profile_name: str = ""
    has_icc_profile: bool = False
    has_thumbnail: bool = False
    thumbnail_bytes: Optional[bytes] = None
    thumbnail_dimensions: str = ""
    has_c2pa_container: bool = False
    exiftool_used: bool = False
    exiftool_version: str = ""
    warnings: list[str] = field(default_factory=list)
    error_message: str = ""

    @property
    def total_fields(self) -> int:
        return len(self.fields)

    def fields_by_category(self) -> dict[str, list[MetadataField]]:
        grouped: dict[str, list[MetadataField]] = {}
        for item in self.fields:
            grouped.setdefault(item.category, []).append(item)
        return grouped

    def category_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for item in self.fields:
            counts[item.category] = counts.get(item.category, 0) + 1
        return counts


def _decode_bytes(value: Any) -> str:
    if isinstance(value, bytes):
        if len(value) > 512:
            # Avoid dumping huge binary blobs as giant strings
            try:
                text = value.decode("utf-8", errors="strict").strip("\x00")
                if text.isprintable():
                    return text
            except UnicodeDecodeError:
                pass
            return f"<binary {len(value)} bytes>"
        for enc in ("utf-8", "latin-1"):
            try:
                decoded = value.decode(enc).rstrip("\x00")
                if all(ch.isprintable() or ch in "\r\n\t" for ch in decoded):
                    return decoded
            except UnicodeDecodeError:
                continue
        return f"<binary {len(value)} bytes>"
    if isinstance(value, (list, tuple)):
        return ", ".join(_decode_bytes(v) for v in value)
    return str(value)


def _rational_to_float(val: Any) -> Optional[float]:
    try:
        if isinstance(val, tuple) and len(val) == 2 and val[1] != 0:
            return float(val[0]) / float(val[1])
        return float(val)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _dms_to_decimal(dms: Any, ref: Any) -> Optional[float]:
    if not isinstance(dms, (list, tuple)) or len(dms) != 3:
        return None
    deg = _rational_to_float(dms[0])
    minutes = _rational_to_float(dms[1])
    sec = _rational_to_float(dms[2])
    if deg is None or minutes is None or sec is None:
        return None
    decimal = deg + minutes / 60.0 + sec / 3600.0
    ref_str = _decode_bytes(ref).strip().upper()
    if ref_str in ("S", "W"):
        decimal = -abs(decimal)
    return round(decimal, 7)


def _extract_icc_description(icc_bytes: bytes) -> str:
    """Extract ASCII/Unicode description from an ICC color profile header/desc tag."""
    if not icc_bytes or len(icc_bytes) < 132:
        return f"Embedded ICC Profile ({len(icc_bytes)} bytes)"
    try:
        tag_count = struct.unpack(">I", icc_bytes[128:132])[0]
        for i in range(min(tag_count, 64)):
            offset_base = 132 + i * 12
            if offset_base + 12 > len(icc_bytes):
                break
            sig = icc_bytes[offset_base : offset_base + 4]
            if sig == b"desc":
                tag_off, tag_size = struct.unpack(
                    ">II", icc_bytes[offset_base + 4 : offset_base + 12]
                )
                if tag_off + tag_size <= len(icc_bytes):
                    desc_data = icc_bytes[tag_off : tag_off + tag_size]
                    tag_type = desc_data[:4]
                    if tag_type == b"desc" and len(desc_data) >= 12:
                        str_len = struct.unpack(">I", desc_data[8:12])[0]
                        raw_name = desc_data[12 : 12 + str_len].rstrip(b"\x00")
                        name = raw_name.decode("ascii", errors="ignore").strip()
                        if name:
                            return name
                    elif tag_type == b"mluc" and len(desc_data) >= 28:
                        rec_len, rec_off = struct.unpack(">II", desc_data[20:28])
                        if rec_off + rec_len <= len(desc_data):
                            name = (
                                desc_data[rec_off : rec_off + rec_len]
                                .decode("utf-16-be", errors="ignore")
                                .strip("\x00 ")
                            )
                            if name:
                                return name
    except Exception:
        pass
    return f"Embedded ICC Profile ({len(icc_bytes)} bytes)"


def _parse_xmp_xml(xml_text: str) -> list[tuple[str, str]]:
    """Safely extract key-value pairs from XMP XML without external entity resolution."""
    results: list[tuple[str, str]] = []
    cleaned = xml_text.strip()
    if not cleaned:
        return results
    # Strip xpacket wrappers if present
    start_idx = cleaned.find("<x:xmpmeta")
    if start_idx == -1:
        start_idx = cleaned.find("<rdf:RDF")
    if start_idx != -1:
        cleaned = cleaned[start_idx:]
    end_idx = cleaned.rfind("</x:xmpmeta>")
    if end_idx != -1:
        cleaned = cleaned[: end_idx + len("</x:xmpmeta>")]

    try:
        root = ET.fromstring(cleaned)
    except ET.ParseError:
        results.append(("RawXMP", xml_text[:500]))
        return results

    def _local_name(tag: str) -> str:
        if "}" in tag:
            return tag.split("}", 1)[1]
        return tag

    def _walk(node: ET.Element, prefix: str = "") -> None:
        for attr_k, attr_v in node.attrib.items():
            name = _local_name(attr_k)
            if name in ("about", "parseType", "xmlns"):
                continue
            full_k = f"{prefix}.{name}" if prefix else name
            if attr_v.strip():
                results.append((full_k, attr_v.strip()))

        node_name = _local_name(node.tag)
        if node_name in ("xmpmeta", "RDF", "Description", "Bag", "Seq", "Alt"):
            next_prefix = prefix
        elif node_name == "li":
            next_prefix = prefix or "Item"
        else:
            next_prefix = f"{prefix}.{node_name}" if prefix else node_name

        text = (node.text or "").strip()
        if text and next_prefix:
            results.append((next_prefix, text))

        for child in node:
            _walk(child, next_prefix)

    _walk(root)
    return results


def _detect_jpeg_xmp_and_c2pa(path: Path) -> tuple[Optional[str], bool]:
    """Scan JPEG APP1 (XMP) and APP11 (JUMBF/C2PA) segments cleanly."""
    xmp_text: Optional[str] = None
    has_c2pa = False
    try:
        with path.open("rb") as fh:
            if fh.read(2) != b"\xff\xd8":
                return None, False
            while True:
                marker_head = fh.read(2)
                if len(marker_head) < 2:
                    break
                while marker_head[0] != 0xFF:
                    marker_head = marker_head[1:] + fh.read(1)
                    if len(marker_head) < 2:
                        break
                if len(marker_head) < 2:
                    break
                marker = marker_head[1]
                if marker in (0xD9, 0xDA):  # EOI or SOS
                    break
                if marker == 0x00 or (0xD0 <= marker <= 0xD7) or marker == 0x01:
                    continue
                seg_len_bytes = fh.read(2)
                if len(seg_len_bytes) < 2:
                    break
                seg_len = struct.unpack(">H", seg_len_bytes)[0]
                if seg_len < 2:
                    break
                payload = fh.read(seg_len - 2)
                if marker == 0xE1 and payload.startswith(b"http://ns.adobe.com/xap/1.0/\x00"):
                    xmp_bytes = payload[len(b"http://ns.adobe.com/xap/1.0/\x00") :]
                    xmp_text = xmp_bytes.decode("utf-8", errors="replace")
                elif marker == 0xEB:  # APP11 JUMBF
                    if b"c2pa" in payload[:64].lower() or b"jumb" in payload[:32].lower():
                        has_c2pa = True
    except OSError as exc:
        logger.debug("JPEG segment scan failed for %s: %s", path, exc)
    return xmp_text, has_c2pa


def _detect_png_c2pa(path: Path) -> bool:
    """Scan PNG chunks for C2PA (caBX / jumb) containers."""
    try:
        with path.open("rb") as fh:
            if fh.read(8) != b"\x89PNG\r\n\x1a\n":
                return False
            while True:
                header = fh.read(8)
                if len(header) < 8:
                    break
                length, chunk_type = struct.unpack(">I4s", header)
                if chunk_type in (b"caBX", b"c2pa"):
                    return True
                if chunk_type == b"IEND":
                    break
                fh.seek(length + 4, 1)
    except OSError:
        pass
    return False


def _detect_webp_c2pa(path: Path) -> bool:
    """Scan WebP RIFF chunks for C2PA containers."""
    try:
        with path.open("rb") as fh:
            riff = fh.read(12)
            if len(riff) < 12 or riff[:4] != b"RIFF" or riff[8:12] != b"WEBP":
                return False
            while True:
                chunk_hdr = fh.read(8)
                if len(chunk_hdr) < 8:
                    break
                chunk_id, chunk_size = struct.unpack("<4sI", chunk_hdr)
                if chunk_id.lower() in (b"c2pa", b"jumb"):
                    return True
                padded = chunk_size + (chunk_size & 1)
                fh.seek(padded, 1)
    except OSError:
        pass
    return False


def _classify_key(group: str, key: str) -> str:
    """Map metadata group/tag into UI & cleaner categories."""
    g = group.lower()
    k = key.lower()
    if "c2pa" in g or "jumbf" in g or "c2pa" in k:
        return "C2PA / Provenance"
    if "gps" in g or k.startswith("gps"):
        return "GPS"
    if "xmp" in g:
        if any(s in k for s in SOFTWARE_TAG_NAMES):
            return "Software"
        return "XMP"
    if "iptc" in g:
        return "IPTC"
    if "icc" in g or "icc" in k:
        return "Color Profile"
    if "thumbnail" in k or "ifd1" in g or g == "1st":
        return "Thumbnail"
    if "comment" in k or "png:" in g or g in ("png", "text", "comment"):
        if any(s in k for s in SOFTWARE_TAG_NAMES):
            return "Software"
        return "Comments"
    if any(s in k for s in SOFTWARE_TAG_NAMES):
        return "Software"
    if "exif" in g or "ifd" in g:
        return "EXIF"
    return "Other"


def _run_exiftool(path: Path, custom_exiftool_path: str = "") -> tuple[Optional[dict[str, Any]], str]:
    """Run ExifTool JSON extraction if available."""
    exe = find_external_tool("exiftool", custom_exiftool_path)
    if exe is None:
        return None, ""

    creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        ver_proc = subprocess.run(
            [str(exe), "-ver"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=creationflags,
        )
        version = ver_proc.stdout.strip() if ver_proc.returncode == 0 else ""

        proc = subprocess.run(
            [str(exe), "-j", "-G1", "-a", "-u", "-s", str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
            creationflags=creationflags,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None, version
        payload = json.loads(proc.stdout)
        if isinstance(payload, list) and payload and isinstance(payload[0], dict):
            return payload[0], version
    except Exception as exc:
        logger.warning("ExifTool execution failed for %s: %s", path, exc)
    return None, ""


# ExifTool tags that are filesystem/intrinsic image geometry rather than embedded metadata
_EXIFTOOL_INTRINSIC_KEYS = {
    "SourceFile",
    "ExifTool:ExifToolVersion",
    "System:FileName",
    "System:Directory",
    "System:FileSize",
    "System:FileModifyDate",
    "System:FileAccessDate",
    "System:FileCreateDate",
    "System:FilePermissions",
    "File:FileType",
    "File:FileTypeExtension",
    "File:MIMEType",
    "File:ImageWidth",
    "File:ImageHeight",
    "File:EncodingProcess",
    "File:BitsPerSample",
    "File:ColorComponents",
    "File:YCbCrSubSampling",
    "File:ExifByteOrder",
    "File:Comment",
    "Composite:ImageSize",
    "Composite:Megapixels",
    # Structural JFIF APP0 container header
    "JFIF:JFIFVersion",
    "JFIF:ResolutionUnit",
    "JFIF:XResolution",
    "JFIF:YResolution",
    # Structural PNG IHDR / critical rendering chunks
    "PNG:ImageWidth",
    "PNG:ImageHeight",
    "PNG:BitDepth",
    "PNG:ColorType",
    "PNG:Compression",
    "PNG:Filter",
    "PNG:Interlace",
    "PNG:Palette",
    "PNG:Transparency",
    "PNG:SRGBRendering",
    "PNG:Gamma",
    "PNG:SignificantBits",
    "PNG:BackgroundColor",
    # Structural WebP VP8/VP8L bitstream headers
    "RIFF:ImageWidth",
    "RIFF:ImageHeight",
    "RIFF:VP8Version",
    "RIFF:HorizontalScale",
    "RIFF:VerticalScale",
}


def read_image_metadata(
    path_like: str | Path,
    custom_exiftool_path: str = "",
    max_file_size_mb: int = DEFAULT_MAX_FILE_SIZE_MB,
    max_pixels: int = DEFAULT_MAX_IMAGE_PIXELS,
    use_exiftool: bool = True,
) -> MetadataReport:
    """Inspect all supported embedded metadata in an image file."""
    validation: ImageValidationResult = validate_image_file(
        path_like, max_file_size_mb=max_file_size_mb, max_pixels=max_pixels
    )
    if not validation.valid:
        return MetadataReport(
            path=validation.path,
            filename=validation.path.name,
            file_size=validation.file_size,
            image_format=validation.detected_format or "UNKNOWN",
            width=validation.width,
            height=validation.height,
            color_mode=validation.mode,
            has_transparency=validation.has_transparency,
            error_message=validation.error_message,
        )

    path = validation.path
    fmt = validation.detected_format or "UNKNOWN"
    report = MetadataReport(
        path=path,
        filename=path.name,
        file_size=validation.file_size,
        image_format=fmt,
        width=validation.width,
        height=validation.height,
        color_mode=validation.mode,
        has_transparency=validation.has_transparency,
    )

    seen_keys: set[tuple[str, str]] = set()

    def _add_field(
        category: str, group: str, key: str, value: Any, source: str
    ) -> None:
        val_str = _decode_bytes(value).strip()
        if not val_str:
            return
        dedup_id = (category.lower(), key.lower())
        if dedup_id in seen_keys:
            return
        seen_keys.add(dedup_id)
        report.fields.append(
            MetadataField(
                category=category,
                group=group,
                key=key,
                value=val_str,
                raw_value=repr(value) if not isinstance(value, str) else value,
                source=source,
            )
        )

    previous_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        with Image.open(path) as img:
            # 1. Color Profile (ICC)
            icc_bytes = img.info.get("icc_profile")
            if isinstance(icc_bytes, (bytes, bytearray)) and len(icc_bytes) > 0:
                report.has_icc_profile = True
                report.color_profile_name = _extract_icc_description(bytes(icc_bytes))
                _add_field(
                    "Color Profile",
                    "ICC_Profile",
                    "ProfileDescription",
                    report.color_profile_name,
                    "Pillow",
                )
                _add_field(
                    "Color Profile",
                    "ICC_Profile",
                    "ProfileSizeBytes",
                    str(len(icc_bytes)),
                    "Pillow",
                )

            # 2. EXIF via piexif (works on JPEG, WebP, PNG eXIf bytes)
            exif_bytes = img.info.get("exif")
            if isinstance(exif_bytes, (bytes, bytearray)) and len(exif_bytes) > 0:
                try:
                    exif_dict = piexif.load(bytes(exif_bytes))
                    for ifd_name in ("0th", "Exif", "GPS", "Interop", "1st"):
                        ifd_data = exif_dict.get(ifd_name, {})
                        if not isinstance(ifd_data, dict):
                            continue
                        tag_table = piexif.TAGS.get(ifd_name, {})
                        for tag_id, tag_val in ifd_data.items():
                            tag_meta = tag_table.get(tag_id, {})
                            tag_name = tag_meta.get("name", f"Tag_{tag_id}")
                            if ifd_name == "1st":
                                cat = "Thumbnail"
                            elif ifd_name == "GPS":
                                cat = "GPS"
                            elif tag_name.lower() in SOFTWARE_TAG_NAMES:
                                cat = "Software"
                            else:
                                cat = "EXIF"
                            _add_field(cat, f"EXIF:{ifd_name}", tag_name, tag_val, "piexif")

                            # Populate key summaries
                            if tag_name == "Make" and not report.camera_make:
                                report.camera_make = _decode_bytes(tag_val).strip()
                            elif tag_name == "Model" and not report.camera_model:
                                report.camera_model = _decode_bytes(tag_val).strip()
                            elif tag_name in ("DateTimeOriginal", "DateTimeDigitized", "DateTime") and not report.date_taken:
                                report.date_taken = _decode_bytes(tag_val).strip()
                            elif tag_name in ("Software", "ProcessingSoftware") and not report.editing_software:
                                report.editing_software = _decode_bytes(tag_val).strip()

                    # GPS coordinate decimal conversion
                    gps_ifd = exif_dict.get("GPS", {})
                    if gps_ifd:
                        lat = _dms_to_decimal(
                            gps_ifd.get(piexif.GPSIFD.GPSLatitude),
                            gps_ifd.get(piexif.GPSIFD.GPSLatitudeRef, b"N"),
                        )
                        lon = _dms_to_decimal(
                            gps_ifd.get(piexif.GPSIFD.GPSLongitude),
                            gps_ifd.get(piexif.GPSIFD.GPSLongitudeRef, b"E"),
                        )
                        if lat is not None and lon is not None:
                            report.gps_latitude = lat
                            report.gps_longitude = lon
                            report.gps_display = f"{lat:.6f}, {lon:.6f}"

                    # Embedded thumbnail extraction
                    thumb = exif_dict.get("thumbnail")
                    if isinstance(thumb, (bytes, bytearray)) and len(thumb) > 0:
                        report.has_thumbnail = True
                        report.thumbnail_bytes = bytes(thumb)
                        try:
                            with Image.open(io.BytesIO(report.thumbnail_bytes)) as t_img:
                                report.thumbnail_dimensions = f"{t_img.width}x{t_img.height}"
                        except Exception:
                            report.thumbnail_dimensions = "unknown"
                        _add_field(
                            "Thumbnail",
                            "EXIF:Thumbnail",
                            "ThumbnailImage",
                            f"{len(report.thumbnail_bytes)} bytes ({report.thumbnail_dimensions})",
                            "piexif",
                        )
                except Exception as exc:
                    report.warnings.append(f"Partial EXIF parse warning: {exc}")

            # Fallback Pillow getexif() for tags piexif missed
            try:
                pil_exif = img.getexif()
                if pil_exif:
                    for tag_id, val in pil_exif.items():
                        tag_name = ExifTags.TAGS.get(tag_id, f"Tag_{tag_id}")
                        cat = "Software" if str(tag_name).lower() in SOFTWARE_TAG_NAMES else "EXIF"
                        _add_field(cat, "EXIF:IFD0", str(tag_name), val, "Pillow")
            except Exception:
                pass

            # 3. IPTC (JPEG)
            if fmt == "JPEG":
                try:
                    iptc = IptcImagePlugin.getiptcinfo(img)
                    if iptc:
                        for key_tuple, val in iptc.items():
                            tag_name = IPTC_TAG_NAMES.get(
                                key_tuple, f"IPTC_{key_tuple[0]}_{key_tuple[1]}"
                            )
                            _add_field("IPTC", "IPTC", tag_name, val, "Pillow")
                except Exception as exc:
                    report.warnings.append(f"IPTC parse warning: {exc}")

            # 4. Comments & PNG textual chunks
            comment = img.info.get("comment")
            if comment:
                _add_field("Comments", "Comment", "Comment", comment, "Pillow")

            xmp_candidate = img.info.get("xmp") or img.info.get("XML:com.adobe.xmp")
            if isinstance(xmp_candidate, bytes):
                xmp_candidate = xmp_candidate.decode("utf-8", errors="replace")

            if fmt == "PNG":
                png_text = getattr(img, "text", {}) or {}
                for chunk_k, chunk_v in png_text.items():
                    if chunk_k == "XML:com.adobe.xmp":
                        xmp_candidate = chunk_v
                        continue
                    cat = (
                        "Software"
                        if chunk_k.lower() in SOFTWARE_TAG_NAMES
                        else "Comments"
                    )
                    _add_field(cat, "PNG:Text", chunk_k, chunk_v, "Pillow")
                    if cat == "Software" and not report.editing_software:
                        report.editing_software = str(chunk_v).strip()

                # Other non-intrinsic PNG info keys
                for k, v in img.info.items():
                    if k in ("icc_profile", "exif", "XML:com.adobe.xmp", "gamma", "chromaticity", "srgb", "transparency"):
                        continue
                    if k in png_text:
                        continue
                    if k == "dpi":
                        _add_field("Other", "PNG:pHYs", "DPI", v, "Pillow")

            # 5. XMP parsing
            if fmt == "JPEG" and not xmp_candidate:
                jpeg_xmp, has_c2pa = _detect_jpeg_xmp_and_c2pa(path)
                if jpeg_xmp:
                    xmp_candidate = jpeg_xmp
                if has_c2pa:
                    report.has_c2pa_container = True
            elif fmt == "PNG":
                if _detect_png_c2pa(path):
                    report.has_c2pa_container = True
            elif fmt == "WEBP":
                if _detect_webp_c2pa(path):
                    report.has_c2pa_container = True

            if isinstance(xmp_candidate, str) and xmp_candidate.strip():
                for xmp_k, xmp_v in _parse_xmp_xml(xmp_candidate):
                    cat = "Software" if xmp_k.split(".")[-1].lower() in SOFTWARE_TAG_NAMES else "XMP"
                    _add_field(cat, "XMP", xmp_k, xmp_v, "XMP-XML")
                    if cat == "Software" and not report.editing_software:
                        report.editing_software = xmp_v
    except Exception as exc:
        logger.error("Failed reading Pillow metadata for %s: %s", path, exc)
        report.warnings.append(f"Pillow metadata inspection error: {exc}")
    finally:
        Image.MAX_IMAGE_PIXELS = previous_limit

    # 6. Enrich with ExifTool if available
    if use_exiftool:
        et_data, et_ver = _run_exiftool(path, custom_exiftool_path)
        if et_ver:
            report.exiftool_version = et_ver
        if et_data is not None:
            report.exiftool_used = True
            for full_key, val in et_data.items():
                if full_key in _EXIFTOOL_INTRINSIC_KEYS:
                    continue
                if ":" in full_key:
                    group, tag = full_key.split(":", 1)
                else:
                    group, tag = "Other", full_key
                cat = _classify_key(group, tag)
                _add_field(cat, group, tag, val, "ExifTool")

                if cat == "C2PA / Provenance":
                    report.has_c2pa_container = True
                if tag == "Make" and not report.camera_make:
                    report.camera_make = _decode_bytes(val)
                elif tag == "Model" and not report.camera_model:
                    report.camera_model = _decode_bytes(val)
                elif tag in ("DateTimeOriginal", "CreateDate") and not report.date_taken:
                    report.date_taken = _decode_bytes(val)
                elif tag in ("Software", "CreatorTool", "HistorySoftwareAgent") and not report.editing_software:
                    report.editing_software = _decode_bytes(val)

            # Fallback GPS from ExifTool composite/EXIF if piexif didn't extract decimal
            if report.gps_latitude is None and report.gps_longitude is None:
                et_lat = et_data.get("Composite:GPSLatitude") or et_data.get("EXIF:GPSLatitude")
                et_lon = et_data.get("Composite:GPSLongitude") or et_data.get("EXIF:GPSLongitude")
                if et_lat is not None and et_lon is not None:
                    report.gps_display = f"{et_lat}, {et_lon}"

    if report.camera_make or report.camera_model:
        parts = [p for p in (report.camera_make, report.camera_model) if p]
        report.device_info = " ".join(parts)

    if report.has_c2pa_container:
        _add_field(
            "C2PA / Provenance",
            "JUMBF/C2PA",
            "ContentCredentialsContainer",
            "Detected embedded C2PA / JUMBF provenance container",
            "ContainerScanner",
        )

    return report
