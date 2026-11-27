# WhatsApp Sticker Maker (Python + Kivy)

Android-first mobile app for creating static and animated WhatsApp sticker packs, plus **Sound Stickers** (Option A: MP4 video export with sound; Option C: in-app soundboard preview), built with Python, Kivy, and Buildozer.

- **Android Package ID:** `com.stickermaker.app`
- **WhatsApp ContentProvider Authority:** `com.stickermaker.app.stickercontentprovider`
- **Cutout Model Delivery:** `u2netp.onnx` (~4.7 MB) downloaded on first launch into `<app_files_dir>/models/`

## Windows Development Setup

Core pipelines, spec validation, pack storage, and the Kivy UI run natively on Windows:

```powershell
# Using uv (recommended)
uv venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -e ".[ui,dev]"

# Run tests and linter
.venv\Scripts\pytest.exe -v
.venv\Scripts\ruff.exe check src tests main.py

# Launch the Phase 0 Kivy desktop simulator
.venv\Scripts\python.exe main.py
```

## Building the Android APK from Windows

Buildozer / `python-for-android` requires a Linux toolchain and cannot run natively on Windows. You have two clean options:

1. **GitHub Actions (zero local Linux setup):** Push to GitHub and trigger `.github/workflows/android-debug.yml` (`workflow_dispatch`) to download the built `.apk` artifact.
2. **WSL2 (Ubuntu) locally:** Install Ubuntu via `wsl --install -d Ubuntu`, install Buildozer inside WSL2, and run `buildozer -v android debug` from the repo directory.

## Project Structure

- `main.py` — Buildozer / Kivy entrypoint
- `src/sticker_maker/models/` — Pack, sticker, and spec constants
- `src/sticker_maker/core/` — Atomic `PackRepository`, binary WebP/PNG `StickerValidator`, static/animated WebP compression pipeline, and `ModelManager`
- `src/sticker_maker/backends/` — Desktop and Android (Pyjnius) adapters
- `src/sticker_maker/ui/` — Kivy screens (Phase 0 spike UI -> full MVP editor)
- `android_src/` — Java `StickerContentProvider`, manifest `<provider>` / `<queries>` config, and `FileProvider` paths
- `tests/` — Automated unit and contract test suite
