[app]

# (str) Title of your application
title = Sticker Maker

# (str) Package name -> combined with package.domain becomes com.stickermaker.app
package.name = app

# (str) Package domain (needed for android/ios packaging)
package.domain = com.stickermaker

# (str) Source code where the main.py live
source.dir = .

# (list) Source files to include (let empty to include all the files)
source.include_exts = py,png,jpg,kv,atlas,json,ttf

# (list) List of directory to exclude (let empty to not exclude anything)
source.exclude_dirs = tests, .venv, .local_data, .github, .git, bin, build, dist

# (str) Application versioning
version = 0.1.0

# (list) Application requirements
# Phase 0 uses pure Python + Pillow + Kivy + Pyjnius.
# Phase 1 adds numpy + gradle onnxruntime-android; Phase 2 adds gradle media3-transformer.
requirements = python3,kivy,pillow,pyjnius,android

# (str) Supported orientation
orientation = portrait

# (bool) Indicate if the application should be fullscreen or not
fullscreen = 0

#
# Android specific
#

# (list) Permissions
# INTERNET is used for downloading u2netp.onnx (~4.7 MB) on first launch.
# Media import uses Android Photo Picker / ACTION_OPEN_DOCUMENT (no broad storage permission).
android.permissions = INTERNET

# (int) Target Android API
android.api = 35

# (int) Minimum API your APK / AAB will support
android.minapi = 26

# (bool) If True, then automatically accept SDK license agreements
android.accept_sdk_license = True

# (list) The Android archs to build for
android.archs = arm64-v8a, armeabi-v7a

# (bool) Enable AndroidX support (required for FileProvider, Media3, etc.)
android.enable_androidx = True

# (list) Gradle dependencies
# Phase 1: add com.microsoft.onnxruntime:onnxruntime-android:1.22.0
# Phase 2: add androidx.media3:media3-transformer:1.5.1, androidx.media3:media3-effect:1.5.1
android.gradle_dependencies = androidx.core:core:1.13.1

# (list) Java source directories to compile into the APK
android.add_src = android_src/java

# (str) python-for-android hook to inject <provider> and <queries> into AndroidManifest.xml
p4a.hook = android_src/p4a_hook.py

# (str) Bootstrap to use for android builds
p4a.bootstrap = sdl2

[buildozer]
log_level = 2
warn_on_root = 1
