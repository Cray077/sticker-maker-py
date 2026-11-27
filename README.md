# WhatsApp Sticker Maker (Python + Chaquopy Android)

Android app for creating static and animated WhatsApp sticker packs (and Sound Stickers: Option A MP4 export + Option C in-app soundboard), with a **pure-Python processing core** (`src/sticker_maker/`) embedded inside a **native Android Gradle + Chaquopy 17.2** shell so you can build the `.apk` **directly from Windows PowerShell** (no WSL or Linux required).

- **Android Package ID:** `com.stickermaker.app`
- **WhatsApp ContentProvider Authority:** `com.stickermaker.app.stickercontentprovider`
- **Cutout Model Delivery:** `u2netp.onnx` (~4.7 MB) downloaded on first launch into `<app_files_dir>/models/`

## Build the Android APK Directly on Windows PowerShell

Prerequisites: **JDK 17**, **Android SDK (API 35)**, and **Python 3.12** (already configured in `.venv`).

```powershell
cd C:\Users\BSW\projects\sticker-maker

# Build the debug APK natively on Windows
.\gradlew.bat assembleDebug
```

Output APK:
`app\build\outputs\apk\debug\app-debug.apk`

Install onto a connected Android phone (USB debugging enabled):
```powershell
& "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe" install -r app\build\outputs\apk\debug\app-debug.apk
```

## Run Python Unit & Contract Tests on Windows

```powershell
.venv\Scripts\pytest.exe -v
.venv\Scripts\ruff.exe check src tests
```

## Project Structure

- `src/sticker_maker/models/` — Pack, sticker, and WhatsApp spec constants
- `src/sticker_maker/core/` — Atomic `PackRepository`, RIFF/WebP `StickerValidator`, adaptive static/animated WebP compressor, `StickerPipeline`, and first-launch `ModelManager`
- `src/sticker_maker/android_api.py` — JSON facade invoked by Kotlin via Chaquopy
- `app/` — Native Android Gradle module (`MainActivity.kt`, `WhatsAppHelper.kt`, `StickerContentProvider.java`, `AndroidManifest.xml`)
- `tests/` — Automated Python unit, pipeline, Chaquopy API, and Android manifest/ContentProvider contract tests
