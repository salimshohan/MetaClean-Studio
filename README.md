# MetaClean Studio

An advanced offline Windows desktop application for image metadata inspection, privacy-oriented metadata management, image processing, and C2PA content credentials verification.

> **Status:** Initial repository setup (in active development).

## Overview

MetaClean Studio helps creators, photographers, journalists, and privacy-conscious users inspect, understand, and manage embedded image metadata completely offline on Windows 11.

## Planned Core Features

- **Dashboard**: Real-time processing metrics and activity backed by local SQLite storage.
- **Image Analyzer & Metadata Inspector**: Deep inspection of EXIF, XMP, IPTC, GPS, color profiles, embedded thumbnails, and PNG textual chunks.
- **AI Metadata Inspector**: Honest, transparent inspection of AI-related metadata tags (`trainedAlgorithmicMedia`, `DigitalSourceType`, generator software tags, C2PA assertions) without misleading detection claims.
- **Metadata Cleaner**: Granular, non-destructive metadata removal with automatic backups and post-export verification.
- **Image Re-Encoder**: Safe JPEG, PNG, and WebP conversion with transparency protection and quality controls.
- **Batch Processor**: Multi-threaded background processing for folders and large image sets with retry and reporting.
- **C2PA Inspector**: Dedicated inspection of Content Credentials manifests, assertions, and signature/trust status.
- **Before & After Comparison**: Side-by-side visual, file size, dimension, and metadata diffing.
- **Verification Engine**: Automatic post-export re-inspection to verify removed, remaining, and unsupported metadata.
- **Processing History**: Persistent local SQLite audit log.

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
