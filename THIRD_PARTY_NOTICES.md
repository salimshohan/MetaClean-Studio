# Third-Party Licenses & Redistribution Notices

MetaClean Studio itself is licensed under the **MIT License** (see [LICENSE](LICENSE)).

This software uses or optionally integrates the following third-party open-source packages and tools. Redistribution of binary packages complies with their respective license terms:

| Component | Purpose | License | Project URL |
|---|---|---|---|
| **PySide6-Essentials (Qt for Python)** | Desktop GUI framework | LGPLv3 / GPLv3 | https://doc.qt.io/qtforpython-6/ |
| **Pillow** | Image decoding, encoding, resizing, ICC/IPTC handling | HPND License | https://python-pillow.org/ |
| **piexif** | EXIF IFD parsing & lossless EXIF manipulation | MIT License | https://github.com/hMatoba/Piexif |
| **c2pa-python / c2pa-rs** | C2PA Content Credentials verification | Apache-2.0 / MIT | https://github.com/contentauth/c2pa-python |
| **ExifTool** *(optional external binary)* | Extended metadata & MakerNotes inspection | Dual Artistic License 1.0 / GNU GPL v1+ | https://exiftool.org/ |
| **c2patool** *(optional external binary)* | C2PA CLI manifest inspection | Apache-2.0 / MIT | https://github.com/contentauth/c2pa-rs |
| **SQLite** | Local embedded database for processing history | Public Domain | https://sqlite.org/ |
| **PyInstaller** | Windows executable packaging | GPLv2 with bootloader exception | https://pyinstaller.org/ |
| **pytest** | Automated test suite (development/testing only) | MIT License | https://pytest.org/ |

## Notes on Optional External Binaries

- **ExifTool** by Phil Harvey is licensed under the same terms as Perl itself (Artistic License 1.0 or GNU GPL v1+). If you place `exiftool.exe` (and `exiftool_files/`) inside the `tools/` folder before building or alongside the packaged executable, preserve ExifTool's original license and attribution notices.
- **c2patool** by the Content Authenticity Initiative is dual-licensed under Apache-2.0 and MIT.
- MetaClean Studio operates cleanly even if external `exiftool.exe` or `c2patool.exe` binaries are not present on the host system, using its built-in Python/Pillow/piexif/c2pa-python engines.
