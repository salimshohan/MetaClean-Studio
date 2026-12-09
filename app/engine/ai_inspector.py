"""AI-related metadata inspector with transparent separation of signals."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from app.constants import (
    AI_SIGNAL_KEYS,
    AI_SOFTWARE_HINTS,
    DIGITAL_SOURCE_TYPE_AI_URIS,
)
from app.engine.c2pa_checker import C2PAReport, C2PAStatus, inspect_c2pa
from app.engine.metadata_reader import MetadataReport, read_image_metadata


@dataclass(slots=True)
class AISignalItem:
    """Single AI-related metadata observation."""

    signal_name: str
    category: str  # "found", "not_found", "unknown"
    source: str
    value: str
    detail: str


@dataclass(slots=True)
class AIInspectionReport:
    """Categorized AI metadata inspection report (never claims pixel-level AI proof)."""

    path: Path
    found_signals: list[AISignalItem] = field(default_factory=list)
    not_found_signals: list[AISignalItem] = field(default_factory=list)
    unknown_or_unsupported: list[AISignalItem] = field(default_factory=list)
    c2pa_status: str = ""
    disclaimer: str = (
        "Important: Metadata inspection only reports embedded declarations and tool tags. "
        "It cannot reliably determine whether an image is AI-generated, and removing metadata "
        "does not defeat pixel-based detectors or invisible watermarks."
    )


def inspect_ai_metadata(
    path_like: str | Path,
    metadata_report: Optional[MetadataReport] = None,
    c2pa_report: Optional[C2PAReport] = None,
    custom_exiftool_path: str = "",
    custom_c2patool_path: str = "",
) -> AIInspectionReport:
    """Inspect metadata for AI-related declarations across EXIF/XMP/PNG/C2PA."""
    meta = metadata_report or read_image_metadata(
        path_like, custom_exiftool_path=custom_exiftool_path
    )
    c2pa = c2pa_report or inspect_c2pa(path_like, custom_c2patool_path=custom_c2patool_path)

    result = AIInspectionReport(path=meta.path, c2pa_status=c2pa.status.value)

    if meta.error_message:
        result.unknown_or_unsupported.append(
            AISignalItem(
                signal_name="File Inspection",
                category="unknown",
                source="Validator",
                value="Failed",
                detail=meta.error_message,
            )
        )
        return result

    found_digital_source = False
    found_software_ai = False
    found_xmp_ai = False
    found_prompt_chunk = False

    # 1. Inspect metadata fields from EXIF / XMP / IPTC / PNG / Software
    for fld in meta.fields:
        key_l = fld.key.lower()
        val_l = fld.value.lower()

        if "digitalsourcetype" in key_l:
            found_digital_source = True
            is_ai_uri = any(hint in val_l for hint in DIGITAL_SOURCE_TYPE_AI_URIS)
            result.found_signals.append(
                AISignalItem(
                    signal_name=f"DigitalSourceType ({fld.key})",
                    category="found",
                    source=fld.source,
                    value=fld.value,
                    detail=(
                        "IPTC/XMP DigitalSourceType references algorithmic/AI generation."
                        if is_ai_uri
                        else "DigitalSourceType property is present (non-AI or custom value)."
                    ),
                )
            )
            continue

        if any(hint in key_l for hint in ("trainedalgorithmicmedia", "ai_generated", "generative")):
            found_xmp_ai = True
            result.found_signals.append(
                AISignalItem(
                    signal_name=fld.key,
                    category="found",
                    source=fld.source,
                    value=fld.value,
                    detail="AI-related metadata property detected in embedded metadata.",
                )
            )
            continue

        if fld.category == "Software" or "software" in key_l or "creatortool" in key_l:
            if any(hint in val_l for hint in AI_SOFTWARE_HINTS):
                found_software_ai = True
                result.found_signals.append(
                    AISignalItem(
                        signal_name=f"Generator Software ({fld.key})",
                        category="found",
                        source=fld.source,
                        value=fld.value,
                        detail="Software tag matches a known generative AI / synthesis tool name.",
                    )
                )
                continue

        if fld.group.startswith("PNG") and key_l in ("parameters", "prompt", "workflow", "negative_prompt"):
            found_prompt_chunk = True
            result.found_signals.append(
                AISignalItem(
                    signal_name=f"PNG Text Chunk ({fld.key})",
                    category="found",
                    source=fld.source,
                    value=fld.value[:160] + ("..." if len(fld.value) > 160 else ""),
                    detail="Generation prompt/workflow parameters found in PNG text metadata.",
                )
            )
            continue

        if any(sig in val_l for sig in AI_SIGNAL_KEYS) and fld.category in ("XMP", "Comments", "Other"):
            found_xmp_ai = True
            result.found_signals.append(
                AISignalItem(
                    signal_name=f"Embedded Reference ({fld.key})",
                    category="found",
                    source=fld.source,
                    value=fld.value[:160] + ("..." if len(fld.value) > 160 else ""),
                    detail="Metadata value references AI/algorithmic media keywords.",
                )
            )

    # 2. Inspect C2PA actions & assertions
    found_c2pa_ai = False
    if c2pa.has_manifest:
        for action in c2pa.actions:
            dst_l = action.digital_source_type.lower()
            act_l = action.action.lower()
            sw_l = action.software_agent.lower()
            if (
                any(hint in dst_l for hint in DIGITAL_SOURCE_TYPE_AI_URIS)
                or "ai" in act_l
                or any(hint in sw_l for hint in AI_SOFTWARE_HINTS)
            ):
                found_c2pa_ai = True
                result.found_signals.append(
                    AISignalItem(
                        signal_name=f"C2PA Action ({action.action})",
                        category="found",
                        source=c2pa.inspection_backend,
                        value=action.digital_source_type or action.software_agent or action.action,
                        detail="C2PA provenance action declares algorithmic/AI generation or editing.",
                    )
                )

    # 3. Explicitly list checked categories where AI metadata was NOT found
    if not found_digital_source:
        result.not_found_signals.append(
            AISignalItem(
                signal_name="DigitalSourceType / trainedAlgorithmicMedia",
                category="not_found",
                source="XMP / IPTC / EXIF",
                value="Not present",
                detail="No DigitalSourceType or trainedAlgorithmicMedia declaration found in metadata.",
            )
        )
    if not found_software_ai:
        result.not_found_signals.append(
            AISignalItem(
                signal_name="Known AI Generator Software Tag",
                category="not_found",
                source="EXIF / XMP / PNG",
                value=meta.editing_software or "None detected",
                detail="No known AI generator name matched in Software/CreatorTool metadata.",
            )
        )
    if not found_xmp_ai and not found_prompt_chunk:
        result.not_found_signals.append(
            AISignalItem(
                signal_name="AI XMP Properties & Prompt Chunks",
                category="not_found",
                source="XMP / PNG tEXt",
                value="Not present",
                detail="No AI-specific XMP properties or generation prompt chunks detected.",
            )
        )
    if c2pa.status == C2PAStatus.MISSING_MANIFEST:
        result.not_found_signals.append(
            AISignalItem(
                signal_name="C2PA Content Credentials",
                category="not_found",
                source=c2pa.inspection_backend,
                value="No manifest",
                detail="No C2PA Content Credentials manifest is attached to this image.",
            )
        )
    elif c2pa.has_manifest and not found_c2pa_ai:
        result.not_found_signals.append(
            AISignalItem(
                signal_name="C2PA AI Assertions",
                category="not_found",
                source=c2pa.inspection_backend,
                value=c2pa.status.value,
                detail="C2PA manifest is present, but no AI-specific DigitalSourceType action was declared.",
            )
        )

    # 4. Unknown or unsupported signals
    if c2pa.status == C2PAStatus.UNSUPPORTED_OR_ERROR:
        result.unknown_or_unsupported.append(
            AISignalItem(
                signal_name="C2PA Manifest Verification",
                category="unknown",
                source=c2pa.inspection_backend,
                value="Unverified",
                detail=c2pa.explanation,
            )
        )
    if not meta.exiftool_used:
        result.unknown_or_unsupported.append(
            AISignalItem(
                signal_name="Extended Vendor MakerNotes / Proprietary XMP",
                category="unknown",
                source="ExifTool",
                value="ExifTool not configured",
                detail="ExifTool was not used; proprietary camera/vendor MakerNotes or obscure tags may not be decoded.",
            )
        )
    result.unknown_or_unsupported.append(
        AISignalItem(
            signal_name="Invisible Pixel Watermarks & Visual Synthesis Clues",
            category="unknown",
            source="Scope Boundary",
            value="Out of scope",
            detail="Invisible watermarks (e.g., SynthID/steganalysis) and pixel-level AI artifacts are not evaluated by metadata inspection.",
        )
    )

    return result
