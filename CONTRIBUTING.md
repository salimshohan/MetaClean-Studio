# Contributing to MetaClean Studio

Thank you for your interest in contributing to **MetaClean Studio**.

## Development Setup

1. Clone the repository:
   ```powershell
   git clone https://github.com/salimshohan/MetaClean-Studio.git
   cd MetaClean-Studio
   ```
2. Create a Python 3.11+ virtual environment (for example using `uv` or `venv`):
   ```powershell
   uv venv .venv --python 3.12
   uv pip install --python .venv\Scripts\python.exe -r requirements.txt
   ```
3. Run the application locally:
   ```powershell
   .\.venv\Scripts\python.exe main.py
   ```
4. Run automated tests:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest
   ```

## Guidelines

- Keep all core image processing and metadata inspection **100% offline** (no cloud APIs or telemetry).
- Treat all input images and embedded metadata as untrusted data.
- Never overwrite original user files by default.
- Never silently strip or invalidate C2PA Content Credentials.
- Add or update unit tests in `tests/` for every bug fix or feature.
- Never commit personal photos, secrets, or local database files.
