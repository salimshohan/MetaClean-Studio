"""Pytest fixtures generating synthetic images with rich embedded metadata."""

import io
from pathlib import Path
import struct

from PIL import Image, PngImagePlugin
import piexif
import pytest


def _build_sample_exif(with_thumbnail: bool = True) -> bytes:
    """Create synthetic EXIF bytes with camera, software, datetime, and GPS."""
    thumb_bytes = b""
    if with_thumbnail:
        thumb_img = Image.new("RGB", (32, 24), color=(255, 122, 24))
        buf = io.BytesIO()
        thumb_img.save(buf, format="JPEG", quality=75)
        thumb_bytes = buf.getvalue()

    exif_dict = {
        "0th": {
            piexif.ImageIFD.Make: b"MetaCam",
            piexif.ImageIFD.Model: b"MC-100 Pro",
            piexif.ImageIFD.Software: b"MetaEdit Studio 2.0",
            piexif.ImageIFD.DateTime: b"2026:12:01 10:20:30",
        },
        "Exif": {
            piexif.ExifIFD.DateTimeOriginal: b"2026:12:01 10:20:30",
            piexif.ExifIFD.ExposureTime: (1, 125),
            piexif.ExifIFD.ISOSpeedRatings: 200,
        },
        "GPS": {
            piexif.GPSIFD.GPSLatitudeRef: b"N",
            piexif.GPSIFD.GPSLatitude: ((23, 1), (48, 1), (3744, 100)),
            piexif.GPSIFD.GPSLongitudeRef: b"E",
            piexif.GPSIFD.GPSLongitude: ((90, 1), (24, 1), (4500, 100)),
        },
        "Interop": {},
        "1st": {},
        "thumbnail": thumb_bytes if with_thumbnail else None,
    }
    if with_thumbnail:
        exif_dict["1st"] = {
            piexif.ImageIFD.Compression: 6,
            piexif.ImageIFD.XResolution: (72, 1),
            piexif.ImageIFD.YResolution: (72, 1),
        }
    return piexif.dump(exif_dict)


def _inject_jpeg_xmp_and_comment(jpeg_bytes: bytes, xmp_xml: str, comment: str) -> bytes:
    """Inject JPEG APP1 XMP and COM comment segments right after SOI."""
    assert jpeg_bytes[:2] == b"\xff\xd8"
    xmp_payload = b"http://ns.adobe.com/xap/1.0/\x00" + xmp_xml.encode("utf-8")
    xmp_seg = b"\xff\xe1" + struct.pack(">H", len(xmp_payload) + 2) + xmp_payload
    com_payload = comment.encode("utf-8")
    com_seg = b"\xff\xfe" + struct.pack(">H", len(com_payload) + 2) + com_payload
    return jpeg_bytes[:2] + xmp_seg + com_seg + jpeg_bytes[2:]


def _inject_jpeg_fake_c2pa(jpeg_bytes: bytes) -> bytes:
    """Inject a synthetic APP11 JUMBF/C2PA marker segment for container-detection tests."""
    payload = b"JP\x00\x00\x00\x01jumbc2pa_synthetic_test_manifest"
    seg = b"\xff\xeb" + struct.pack(">H", len(payload) + 2) + payload
    return jpeg_bytes[:2] + seg + jpeg_bytes[2:]


@pytest.fixture()
def sample_jpeg(tmp_path: Path) -> Path:
    """Synthetic JPEG containing EXIF, GPS, Thumbnail, XMP (AI DigitalSourceType), and Comment."""
    img = Image.new("RGB", (120, 80), color=(20, 60, 120))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92, exif=_build_sample_exif(with_thumbnail=True))

    xmp = (
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        'xmlns:xmp="http://ns.adobe.com/xap/1.0/" '
        'xmlns:iptcExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/">'
        '<rdf:Description rdf:about="" xmp:CreatorTool="Stable Diffusion XL" '
        'iptcExt:DigitalSourceType="http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"/>'
        "</rdf:RDF></x:xmpmeta>"
    )
    enriched = _inject_jpeg_xmp_and_comment(
        buf.getvalue(), xmp_xml=xmp, comment="Synthetic test comment"
    )
    out = tmp_path / "sample_rich.jpg"
    out.write_bytes(enriched)
    return out


@pytest.fixture()
def sample_png_rgba(tmp_path: Path) -> Path:
    """Synthetic transparent RGBA PNG with tEXt, XMP, and EXIF metadata."""
    img = Image.new("RGBA", (100, 100), color=(255, 120, 20, 128))
    pnginfo = PngImagePlugin.PngInfo()
    pnginfo.add_text("Author", "Synthetic Tester")
    pnginfo.add_text("Software", "ComfyUI")
    pnginfo.add_text("parameters", "a clean landscape, steps: 20")
    pnginfo.add_text(
        "XML:com.adobe.xmp",
        '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns:xmp="http://ns.adobe.com/xap/1.0/"><rdf:Description xmp:CreatorTool="ComfyUI"/></rdf:RDF></x:xmpmeta>',
    )
    out = tmp_path / "sample_alpha.png"
    img.save(out, format="PNG", pnginfo=pnginfo, exif=_build_sample_exif(with_thumbnail=False))
    return out


@pytest.fixture()
def sample_webp_rgba(tmp_path: Path) -> Path:
    """Synthetic transparent RGBA WebP with EXIF and XMP metadata."""
    img = Image.new("RGBA", (96, 64), color=(40, 180, 90, 180))
    xmp = (
        b'<x:xmpmeta xmlns:x="adobe:ns:meta/">'
        b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        b'xmlns:xmp="http://ns.adobe.com/xap/1.0/">'
        b'<rdf:Description xmp:CreatorTool="MetaClean Test" xmp:Rating="5"/>'
        b"</rdf:RDF></x:xmpmeta>"
    )
    out = tmp_path / "sample_alpha.webp"
    img.save(out, format="WEBP", lossless=True, exif=_build_sample_exif(with_thumbnail=False), xmp=xmp)
    return out


@pytest.fixture()
def sample_c2pa_container_jpeg(tmp_path: Path) -> Path:
    """Synthetic JPEG carrying a JUMBF/C2PA APP11 container."""
    img = Image.new("RGB", (64, 64), color=(10, 30, 60))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    out = tmp_path / "sample_c2pa.jpg"
    out.write_bytes(_inject_jpeg_fake_c2pa(buf.getvalue()))
    return out


@pytest.fixture()
def corrupted_jpeg(tmp_path: Path) -> Path:
    """Truncated/corrupted JPEG bytes."""
    out = tmp_path / "corrupted.jpg"
    out.write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF_CORRUPTED_DATA")
    return out


@pytest.fixture()
def unsupported_file(tmp_path: Path) -> Path:
    """Non-image text file."""
    out = tmp_path / "notes.txt"
    out.write_text("not an image", encoding="utf-8")
    return out
