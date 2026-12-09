# MetaClean Studio

**An advanced offline Windows desktop application for image metadata inspection, privacy-oriented metadata management, image processing, and C2PA content credentials verification.**

![License: MIT](https://img.shields.io/badge/License-MIT-orange.svg)
![Platform: Windows 11 x64](https://img.shields.io/badge/Platform-Windows%2011%20x64-0f254a.svg)
![Python: 3.12+](https://img.shields.io/badge/Python-3.12%2B-3b82f6.svg)
![Offline: 100% Local](https://img.shields.io/badge/Mode-100%25%20Offline-22c55e.svg)

---

## Introduction

**MetaClean Studio** is a production-ready Windows 11 desktop application built for photographers, journalists, researchers, and privacy-conscious users who need full visibility and granular control over embedded image metadata without uploading files to any external server.

Every analysis, cleaning operation, image re-encoding, and Content Credentials check runs **100% offline** on your local machine.

---

## Key Features

### 1. Dashboard
- Real-time metrics backed by local SQLite storage:
  - Total images processed
  - Total metadata fields detected
  - Total metadata fields removed
  - Total processing jobs (single & batch)
- Recent processing activity table
- Quick drag-and-drop image upload and quick batch launcher

### 2. Image Analyzer
- Supports **JPEG / JPG**, **PNG**, and **WebP**
- Inspects EXIF, XMP, IPTC, GPS coordinates (decimal & DMS), camera/device details, timestamps, editing software, image dimensions, file size, ICC color profile descriptions, embedded EXIF thumbnails, and PNG textual chunks (`tEXt` / `zTXt` / `iTXt`)
- Searchable, category-filtered metadata tree displaying accurate raw and decoded values
- Automatic enrichment via **ExifTool** when installed or bundled, with full built-in Python/Pillow/piexif fallback

### 3. Metadata Inspector (AI Signals)
- Inspects AI-related declarations (`trainedAlgorithmicMedia`, `DigitalSourceType`, generator software tags, XMP AI properties, PNG prompt/workflow chunks, and C2PA actions)
- Transparently separates results into:
  1. **AI-related metadata found**
  2. **AI-related metadata not found**
  3. **Unknown or unsupported signals**
- Includes clear scientific disclaimers: metadata inspection cannot reliably prove whether an image is AI-generated, and removing metadata does not defeat pixel-based detectors or invisible watermarks.

### 4. Metadata Cleaner
- Granular category removal:
  - EXIF, GPS, XMP, IPTC, Comments & Text Chunks, Software tags, Embedded Thumbnails, and Other Nonessential Metadata
- Container-level lossless cleaning for JPEG, PNG, and WebP preserves exact dimensions and pixel quality
- **Non-destructive defaults**: saves to a new file, never overwrites originals by default, and supports automatic timestamped backups
- **C2PA Protection**: never silently removes or invalidates C2PA Content Credentials without explicit user confirmation

### 5. Batch Processor
- Select multiple images or entire folders (with optional recursive scanning)
- Runs in background worker threads so the GUI stays responsive
- Supports progress tracking, cancellation, skipping unsupported files, retrying failed files, and exporting CSV/JSON reports

### 6. Image Re-encoder
- Pillow-backed conversion across **JPEG**, **PNG**, and **WebP**
- JPEG quality (1–100), WebP quality (1–100 + lossless mode), PNG compression (0–9 + optimize)
- Resizing with aspect-ratio lock, ICC color profile handling, and metadata inclusion/exclusion
- **Transparency Protection**: refuses to silently flatten transparent images into JPEG unless explicitly chosen, and clearly warns when conversion causes lossy compression

### 7. C2PA Inspector
- Powered by `c2pa-python` (and optional `c2patool` CLI + container scanner fallback)
- Clearly distinguishes:
  - **Verified Credential** (valid signature + trusted signer anchor)
  - **Valid Signature — Untrusted Signer**
  - **Invalid Signature / Tampered**
  - **No C2PA Manifest Found**
  - **Inspection Unavailable / Error**
- Displays signer issuer/CN, claim generator, assertions, and creation/editing actions

### 8. Before & After Comparison
- Side-by-side Original vs. Processed viewer with synchronized zoom controls (`+`, `-`, Fit, 100%, mouse wheel & pan)
- Displays image dimensions, format, file size delta, and field-by-field metadata diff

### 9. Post-Export Verification Engine
- Automatically re-opens every cleaned or re-encoded output file
- Re-runs metadata inspection and verifies removed, remaining, and unsupported fields, dimensions, format, and file size

### 10. Processing History, Settings & About
- Persistent SQLite log with search, status filtering, row deletion, clear-all, and CSV export
- Configurable backup directory, output directory, ExifTool/`c2patool` paths, and decompression-bomb safety limits

---

## Screenshots

| Dashboard | Image Analyzer |
|---|---|
| ![Dashboard](docs/screenshots/dashboard.png) | ![Image Analyzer](docs/screenshots/image_analyzer.png) |

| Metadata Cleaner | C2PA Inspector |
|---|---|
| ![Metadata Cleaner](docs/screenshots/metadata_cleaner.png) | ![C2PA Inspector](docs/screenshots/c2pa_inspector.png) |

![Before & After Comparison](docs/screenshots/before_after.png)

---

## Technology Stack

- **Language:** Python 3.12 (compatible with Python 3.11+)
- **Desktop GUI:** PySide6-Essentials (Qt 6)
- **Image Processing:** Pillow
- **EXIF / Metadata:** piexif, built-in XMP/IPTC/PNG/WebP container parsers, optional ExifTool CLI
- **C2PA Provenance:** `c2pa-python` (Content Authenticity Initiative), optional `c2patool` CLI
- **Local Database:** SQLite (`sqlite3`)
- **Testing:** `pytest`
- **Packaging:** PyInstaller & Inno Setup (optional)

---

## Supported Formats

| Format | Inspection | Lossless Cleaning | Re-encoding | C2PA Detection |
|---|---|---|---|---|
| **JPEG / JPG** | EXIF, GPS, XMP, IPTC, COM, ICC, Thumbnail | Yes | Quality 1–100 | APP11 JUMBF / `c2pa` |
| **PNG** | `eXIf`, `tEXt`/`zTXt`/`iTXt`, XMP, ICC, Alpha | Yes | Compress 0–9, Optimize, Alpha | `caBX` / `c2pa` |
| **WebP** | EXIF, XMP, ICC, Alpha | Yes | Quality 1–100, Lossless, Alpha | RIFF `c2pa`/`jumb` |

---

## Installation Instructions

### Option 1: Portable Windows Package (Recommended for End Users)
1. Download `MetaClean-Studio-v1.0.0-Windows-x64-Portable.zip` from the [GitHub Releases](https://github.com/salimshohan/MetaClean-Studio/releases) page.
2. Verify its SHA256 checksum against `SHA256SUMS.txt`.
3. Extract the ZIP archive to any folder (e.g., `C:\Tools\MetaClean-Studio`).
4. Run `MetaClean-Studio.exe`. No separate Python installation is required.

### Option 2: Run from Source (Developers)
```powershell
git clone https://github.com/salimshohan/MetaClean-Studio.git
cd MetaClean-Studio
uv venv .venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

---

## How to Use

1. **Inspect an Image**: Drag and drop a JPEG, PNG, or WebP onto the **Dashboard** or **Image Analyzer** to view categorized metadata, GPS coordinates, color profiles, and embedded thumbnails.
2. **Check AI Signals & C2PA**: Switch to **Metadata Inspector** for AI-related declarations and **C2PA Inspector** for Content Credentials signature/trust status.
3. **Clean Metadata**: Open **Metadata Cleaner**, choose specific categories (or *Clean All Supported*), verify backup settings, and click **Clean Selected Metadata** to save a verified clean copy.
4. **Batch Process**: Open **Batch Processor**, add files or a folder, and run background cleaning with live progress, cancellation, and CSV/JSON reporting.
5. **Compare Results**: Open **Before & After** to inspect visual output, file size delta, and removed vs. remaining metadata fields.

---

## Limitations

- Metadata inspection cannot prove whether an image is authentic or AI-generated.
- Removing metadata does not remove invisible pixel-level watermarks or defeat visual forensics.
- Proprietary camera MakerNotes decoding is richer when external **ExifTool** is available; without ExifTool, standard EXIF/GPS/XMP/IPTC/PNG/WebP containers are still inspected and cleaned locally.
- Offline C2PA trust validation requires an embedded C2PA manifest and trust anchor configuration; self-signed or test credentials are accurately reported as *Valid Signature — Untrusted Signer*.

---

## Testing Instructions

Run the automated `pytest` suite (uses synthetic test images generated at runtime — never private user files):

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Check runtime dependencies and optional external tools:

```powershell
.\.venv\Scripts\python.exe scripts\check_dependencies.py
```

---

## Build Instructions (Windows 11 x64)

Build the standalone executable, portable ZIP, optional Inno Setup installer, and SHA256 checksums:

```powershell
.\.venv\Scripts\python.exe scripts\build_windows.py
```

Outputs are generated in `output/`:
- `MetaClean-Studio-v1.0.0-Windows-x64-Portable.zip`
- `MetaClean-Studio-v1.0.0-Windows-x64-Setup.exe` *(if Inno Setup 6 is installed)*
- `SHA256SUMS.txt`

---

## License & Third-Party Notices

MetaClean Studio is licensed under the **MIT License** — see [LICENSE](LICENSE).

All third-party library and optional external binary licenses (PySide6-Essentials, Pillow, piexif, c2pa-python, ExifTool, c2patool, SQLite, PyInstaller, pytest) are documented in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
