# Changelog

All notable changes to **MetaClean Studio** will be documented in this file.

## [1.0.0] - 2026-12-09

### Added
- Initial production release of **MetaClean Studio** for Windows 11 (64-bit).
- Modern PySide6 desktop GUI with navy-blue gradient theme, dark cards, orange accents, custom vector icons, and 11-section sidebar navigation.
- **Dashboard** backed by live SQLite processing statistics, recent activity table, and quick image/batch launchers.
- **Image Analyzer** supporting JPEG, PNG, and WebP with EXIF, XMP, IPTC, GPS, color profile, embedded thumbnail preview, PNG textual chunks, and optional ExifTool enrichment.
- **Metadata Inspector (AI Signals)** transparently separating AI metadata found, not found, and unknown/unsupported signals with clear scientific accuracy notices.
- **Metadata Cleaner** providing granular lossless category removal, automatic timestamped backups, non-destructive output naming, and explicit C2PA provenance protection.
- **Image Re-encoder** with JPEG/PNG/WebP conversion, quality/compression controls, aspect-ratio-preserving resizing, transparency protection, lossiness warnings, and verified export.
- **Batch Processor** with background QThread execution, progress tracking, cancellation, unsupported-file skipping, failed-file retry, and CSV/JSON report export.
- **C2PA Inspector** using `c2pa-python` / `c2patool` / container scanning to distinguish verified credentials, untrusted signers, invalid signatures, and missing manifests.
- **Before & After Comparison** with side-by-side zoomable image views, dimensions, file size delta, and metadata field diffing.
- **Verification Engine** automatically re-opening every exported file to audit removed, remaining, and unsupported fields.
- **Processing History**, **Settings**, and **About** pages with SQLite persistence.
- Automated `pytest` suite and Windows PyInstaller + Portable ZIP + Inno Setup packaging scripts.
