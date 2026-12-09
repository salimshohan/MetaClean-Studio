"""C2PA Content Credentials inspection and trust/signature validation module."""

from dataclasses import dataclass, field
from enum import Enum
import json
from pathlib import Path
import subprocess
import sys
from typing import Any, Optional

from app.engine.metadata_reader import (
    _detect_jpeg_xmp_and_c2pa,
    _detect_png_c2pa,
    _detect_webp_c2pa,
)
from app.utils.file_handler import find_external_tool
from app.utils.logger import get_logger
from app.utils.validators import validate_image_file

logger = get_logger("c2pa_checker")


class C2PAStatus(str, Enum):
    """Canonical C2PA verification status distinguishing signature vs trust vs missing."""

    VERIFIED = "Verified Credential"
    UNTRUSTED_SIGNER = "Valid Signature — Untrusted Signer"
    INVALID_SIGNATURE = "Invalid Signature / Tampered"
    MISSING_MANIFEST = "No C2PA Manifest Found"
    UNSUPPORTED_OR_ERROR = "Inspection Unavailable / Error"


@dataclass(slots=True)
class C2PAAction:
    """Represents a creation or editing action recorded in a C2PA manifest."""

    action: str
    software_agent: str = ""
    digital_source_type: str = ""
    when: str = ""
    description: str = ""


@dataclass(slots=True)
class C2PAAssertion:
    """Represents a C2PA assertion entry."""

    label: str
    summary: str
    raw_data: Any = None


@dataclass(slots=True)
class C2PAReport:
    """Structured result of C2PA Content Credentials inspection."""

    path: Path
    status: C2PAStatus
    has_manifest: bool = False
    signature_valid: Optional[bool] = None
    signer_trusted: Optional[bool] = None
    active_manifest_label: str = ""
    claim_generator: str = ""
    signer_issuer: str = ""
    signer_common_name: str = ""
    signing_time: str = ""
    title: str = ""
    assertions: list[C2PAAssertion] = field(default_factory=list)
    actions: list[C2PAAction] = field(default_factory=list)
    validation_codes: list[str] = field(default_factory=list)
    explanation: str = ""
    inspection_backend: str = "None"
    raw_manifest_json: str = ""


def _parse_manifest_store(
    store: dict[str, Any], path: Path, backend: str
) -> C2PAReport:
    """Normalize a C2PA manifest store JSON structure (from c2pa-python or c2patool)."""
    active_id = store.get("active_manifest") or ""
    manifests = store.get("manifests") or {}
    active = manifests.get(active_id) if isinstance(manifests, dict) else None
    if not active and isinstance(manifests, dict) and manifests:
        active_id, active = next(iter(manifests.items()))

    if not isinstance(active, dict):
        return C2PAReport(
            path=path,
            status=C2PAStatus.MISSING_MANIFEST,
            has_manifest=False,
            explanation="No active C2PA manifest was found in this image.",
            inspection_backend=backend,
        )

    validation_status = store.get("validation_status") or []
    validation_results = store.get("validation_results") or {}
    codes: list[str] = []
    has_failure = False
    has_untrusted = False
    has_trusted_match = False

    def _inspect_status_list(entries: Any) -> None:
        nonlocal has_failure, has_untrusted, has_trusted_match
        if not isinstance(entries, list):
            return
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            code = str(entry.get("code", ""))
            expl = str(entry.get("explanation", ""))
            if code:
                codes.append(f"{code}: {expl}" if expl else code)
            lower = code.lower()
            if any(
                fail_kw in lower
                for fail_kw in (
                    "mismatch",
                    "invalid",
                    "corrupt",
                    "tamper",
                    "expired",
                    "revoked",
                    "error",
                )
            ):
                if "untrusted" not in lower:
                    has_failure = True
            elif "untrusted" in lower or "signingcredential.untrusted" in lower:
                has_untrusted = True
            elif "trusted" in lower or "validated" in lower:
                has_trusted_match = True

    _inspect_status_list(validation_status)

    if isinstance(validation_results, dict):
        active_res = validation_results.get("activeManifest") or {}
        if isinstance(active_res, dict):
            _inspect_status_list(active_res.get("failure"))
            _inspect_status_list(active_res.get("informational"))
            _inspect_status_list(active_res.get("success"))
            if active_res.get("failure"):
                # Check if failures are strictly trust-related vs cryptographic
                for f_item in active_res.get("failure", []):
                    f_code = str(f_item.get("code", "")).lower() if isinstance(f_item, dict) else ""
                    if "untrusted" in f_code:
                        has_untrusted = True
                    elif f_code:
                        has_failure = True

    if has_failure:
        status = C2PAStatus.INVALID_SIGNATURE
        sig_valid: Optional[bool] = False
        signer_trusted: Optional[bool] = False
        explanation = (
            "A C2PA manifest was detected, but signature or content hash validation failed. "
            "The image or its metadata may have been modified after signing, or the manifest is corrupted."
        )
    elif has_untrusted or not has_trusted_match:
        status = C2PAStatus.UNTRUSTED_SIGNER
        sig_valid = True
        signer_trusted = False
        if has_untrusted:
            explanation = (
                "The C2PA cryptographic signature is intact, but the signing certificate is not "
                "in a configured trusted root list (untrusted or self-signed signer)."
            )
        else:
            explanation = (
                "A C2PA manifest is present and parsed, but signer trust could not be confirmed "
                "against an offline trust anchor list."
            )
    else:
        status = C2PAStatus.VERIFIED
        sig_valid = True
        signer_trusted = True
        explanation = (
            "The C2PA manifest signature is valid and the signer certificate matched a trusted anchor. "
            "Note: Content Credentials verify provenance history and signer identity, not absolute truth."
        )

    sig_info = active.get("signature_info") or {}
    issuer = str(sig_info.get("issuer", ""))
    common_name = str(sig_info.get("common_name", "") or sig_info.get("cert_serial_number", ""))
    signing_time = str(sig_info.get("time", ""))

    claim_gen = str(active.get("claim_generator", ""))
    if not claim_gen and isinstance(active.get("claim_generator_info"), list):
        gen_names = [
            str(g.get("name", ""))
            for g in active["claim_generator_info"]
            if isinstance(g, dict) and g.get("name")
        ]
        claim_gen = ", ".join(gen_names)

    title = str(active.get("title", ""))

    assertions: list[C2PAAssertion] = []
    actions: list[C2PAAction] = []

    for item in active.get("assertions") or []:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label", "unknown"))
        data = item.get("data")
        summary = ""
        if isinstance(data, dict):
            if label.startswith("c2pa.actions"):
                raw_actions = data.get("actions") or []
                summary = f"{len(raw_actions)} recorded action(s)"
                if isinstance(raw_actions, list):
                    for act in raw_actions:
                        if not isinstance(act, dict):
                            continue
                        sw_agent = act.get("softwareAgent", "")
                        if isinstance(sw_agent, dict):
                            sw_agent = sw_agent.get("name", "")
                        actions.append(
                            C2PAAction(
                                action=str(act.get("action", "")),
                                software_agent=str(sw_agent),
                                digital_source_type=str(act.get("digitalSourceType", "")),
                                when=str(act.get("when", "")),
                                description=str(act.get("description", "")),
                            )
                        )
            else:
                keys = list(data.keys())[:5]
                summary = ", ".join(f"{k}: {str(data[k])[:60]}" for k in keys)
        else:
            summary = str(data)[:120]
        assertions.append(C2PAAssertion(label=label, summary=summary, raw_data=data))

    return C2PAReport(
        path=path,
        status=status,
        has_manifest=True,
        signature_valid=sig_valid,
        signer_trusted=signer_trusted,
        active_manifest_label=str(active_id),
        claim_generator=claim_gen,
        signer_issuer=issuer,
        signer_common_name=common_name,
        signing_time=signing_time,
        title=title,
        assertions=assertions,
        actions=actions,
        validation_codes=codes,
        explanation=explanation,
        inspection_backend=backend,
        raw_manifest_json=json.dumps(store, indent=2, default=str),
    )


def _inspect_with_c2pa_python(path: Path) -> Optional[C2PAReport]:
    """Attempt inspection using the c2pa-python library."""
    try:
        import c2pa  # type: ignore[import-not-found]
    except ImportError:
        return None

    try:
        with c2pa.Reader(str(path)) as reader:
            raw_json = reader.json()
        store = json.loads(raw_json)
        return _parse_manifest_store(store, path, backend="c2pa-python")
    except Exception as exc:
        msg = str(exc).lower()
        if "manifestnotfound" in msg or "no claim" in msg or "jumbf not found" in msg or "not found" in msg:
            return C2PAReport(
                path=path,
                status=C2PAStatus.MISSING_MANIFEST,
                has_manifest=False,
                explanation="No C2PA Content Credentials manifest was found in this image.",
                inspection_backend="c2pa-python",
            )
        logger.warning("c2pa-python error on %s: %s", path, exc)
        return C2PAReport(
            path=path,
            status=C2PAStatus.INVALID_SIGNATURE if "signature" in msg or "hash" in msg else C2PAStatus.UNSUPPORTED_OR_ERROR,
            has_manifest=True if "signature" in msg or "hash" in msg else False,
            signature_valid=False if "signature" in msg or "hash" in msg else None,
            explanation=f"C2PA inspection reported an error: {exc}",
            inspection_backend="c2pa-python",
        )


def _inspect_with_c2patool(path: Path, custom_c2patool_path: str = "") -> Optional[C2PAReport]:
    """Attempt inspection using external c2patool CLI if available."""
    exe = find_external_tool("c2patool", custom_c2patool_path)
    if exe is None:
        return None

    creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        proc = subprocess.run(
            [str(exe), str(path), "--detailed"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            creationflags=creationflags,
        )
        stdout = proc.stdout.strip()
        stderr = proc.stderr.strip()
        if proc.returncode == 0 and stdout:
            store = json.loads(stdout)
            return _parse_manifest_store(store, path, backend="c2patool")
        combined = f"{stdout}\n{stderr}".lower()
        if "no claim found" in combined or "not found" in combined or "no manifest" in combined:
            return C2PAReport(
                path=path,
                status=C2PAStatus.MISSING_MANIFEST,
                has_manifest=False,
                explanation="No C2PA Content Credentials manifest was found in this image.",
                inspection_backend="c2patool",
            )
        return C2PAReport(
            path=path,
            status=C2PAStatus.UNSUPPORTED_OR_ERROR,
            has_manifest=False,
            explanation=f"c2patool returned an error: {stderr or stdout or 'unknown error'}",
            inspection_backend="c2patool",
        )
    except Exception as exc:
        logger.warning("c2patool failed on %s: %s", path, exc)
        return None


def inspect_c2pa(path_like: str | Path, custom_c2patool_path: str = "") -> C2PAReport:
    """Inspect C2PA Content Credentials cleanly and distinguish signature/trust/missing."""
    validation = validate_image_file(path_like)
    if not validation.valid:
        return C2PAReport(
            path=validation.path,
            status=C2PAStatus.UNSUPPORTED_OR_ERROR,
            explanation=validation.error_message,
            inspection_backend="Validator",
        )

    path = validation.path

    # Prefer native c2pa-python when installed, else c2patool CLI
    report = _inspect_with_c2pa_python(path)
    if report is not None:
        return report

    report = _inspect_with_c2patool(path, custom_c2patool_path=custom_c2patool_path)
    if report is not None:
        return report

    # Container-level fallback if neither c2pa-python nor c2patool is available
    fmt = validation.detected_format or ""
    has_container = False
    if fmt == "JPEG":
        _, has_container = _detect_jpeg_xmp_and_c2pa(path)
    elif fmt == "PNG":
        has_container = _detect_png_c2pa(path)
    elif fmt == "WEBP":
        has_container = _detect_webp_c2pa(path)

    if has_container:
        return C2PAReport(
            path=path,
            status=C2PAStatus.UNSUPPORTED_OR_ERROR,
            has_manifest=True,
            signature_valid=None,
            signer_trusted=None,
            explanation=(
                "A C2PA / JUMBF container was detected in the file, but neither c2pa-python nor "
                "c2patool is available to validate signatures and inspect assertions."
            ),
            inspection_backend="ContainerScanner",
        )

    return C2PAReport(
        path=path,
        status=C2PAStatus.MISSING_MANIFEST,
        has_manifest=False,
        explanation=(
            "No C2PA / JUMBF provenance container was detected in this file. "
            "(Install/bundle c2pa-python or c2patool for full cryptographic verification.)"
        ),
        inspection_backend="ContainerScanner",
    )
