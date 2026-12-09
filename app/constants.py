"""Application-wide constants, supported formats, and metadata category mappings."""

from pathlib import Path

APP_NAME = "MetaClean Studio"
APP_VERSION = "1.0.0"
APP_DESCRIPTION = (
    "An advanced offline Windows desktop application for image metadata inspection, "
    "privacy-oriented metadata management, image processing, and C2PA content "
    "credentials verification."
)
APP_ORG = "MetaClean Studio"

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
SUPPORTED_FORMAT_NAMES = {"JPEG", "PNG", "WEBP"}

# Guard against decompression bombs (178 MP default PIL limit ~ 178,956,970 pixels)
DEFAULT_MAX_IMAGE_PIXELS = 178_956_970
DEFAULT_MAX_FILE_SIZE_MB = 250

# Metadata categories exposed in the UI and cleaner engine
CLEANABLE_CATEGORIES = [
    ("exif", "EXIF Metadata", "Camera settings, exposure, lens, timestamps, device model"),
    ("gps", "GPS && Location", "Latitude, longitude, altitude, GPS timestamps"),
    ("xmp", "XMP Metadata", "Adobe/IPTC XMP packets, edit history, ratings, AI tags"),
    ("iptc", "IPTC Metadata", "Creator, copyright, captions, keywords, location fields"),
    ("comments", "Comments && Text Chunks", "JPEG comments, PNG tEXt/zTXt/iTXt chunks"),
    ("software", "Software && Generator Tags", "Editing software, encoder, creator tool tags"),
    ("thumbnail", "Embedded Thumbnails", "EXIF IFD1 preview thumbnails embedded inside image"),
    ("other", "Other Nonessential Metadata", "MakerNotes, miscellaneous app segments, custom chunks"),
]

# AI-related metadata indicators (inspected conservatively, never claimed as proof)
AI_SIGNAL_KEYS = {
    "trainedalgorithmicmedia",
    "digitalcapture",
    "compositewithtrainedalgorithmicmedia",
    "digitalsourcetype",
    "ai_generated",
    "prompt",
    "negative_prompt",
    "parameters",
    "workflow",
    "comfyui",
    "stable diffusion",
    "midjourney",
    "dall-e",
    "firefly",
    "imagen",
    "generative",
    "c2pa.ai_generated",
    "c2pa.ai_generative_training",
}

AI_SOFTWARE_HINTS = (
    "midjourney",
    "dall-e",
    "stable diffusion",
    "automatic1111",
    "comfyui",
    "invokeai",
    "adobe firefly",
    "novelai",
    "leonardo",
    "bing image creator",
    "ideogram",
    "flux",
    "imagen",
)

DIGITAL_SOURCE_TYPE_AI_URIS = (
    "trainedalgorithmicmedia",
    "compositewithtrainedalgorithmicmedia",
    "algorithmicallyenhanced",
)


def get_app_data_dir() -> Path:
    """Return the local user data directory for MetaClean Studio."""
    base = Path.home() / "AppData" / "Local" / "MetaCleanStudio"
    base.mkdir(parents=True, exist_ok=True)
    return base
