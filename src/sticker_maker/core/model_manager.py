"""First-launch download manager for the compact ONNX cutout model (u2netp.onnx)."""

from __future__ import annotations

import hashlib
import os
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

# Compact U2-Net Portrait / Light model (~4.7 MB)
DEFAULT_MODEL_FILENAME = "u2netp.onnx"
DEFAULT_MODEL_URL = (
    "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx"
)
# Verified SHA-256 of the upstream u2netp.onnx release (optional check when provided)
DEFAULT_MODEL_SHA256: str | None = None

ProgressCallback = Callable[[int, int | None], None]


@dataclass(frozen=True)
class ModelStatus:
    """Current availability status of the on-device cutout model."""

    available: bool
    path: Path
    byte_size: int = 0
    error: str | None = None


class ModelManager:
    """Downloads and caches u2netp.onnx on first launch into `<base_dir>/models/`."""

    def __init__(
        self,
        models_dir: Path,
        *,
        filename: str = DEFAULT_MODEL_FILENAME,
        url: str = DEFAULT_MODEL_URL,
        expected_sha256: str | None = DEFAULT_MODEL_SHA256,
    ) -> None:
        self.models_dir = Path(models_dir)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.filename = filename
        self.url = url
        self.expected_sha256 = expected_sha256

    @property
    def model_path(self) -> Path:
        return self.models_dir / self.filename

    def status(self) -> ModelStatus:
        if self.model_path.is_file() and self.model_path.stat().st_size > 0:
            return ModelStatus(
                available=True,
                path=self.model_path,
                byte_size=self.model_path.stat().st_size,
            )
        return ModelStatus(available=False, path=self.model_path)

    def ensure_downloaded(
        self,
        *,
        timeout_sec: float = 30.0,
        on_progress: ProgressCallback | None = None,
    ) -> ModelStatus:
        """Ensure the model exists on disk, downloading it atomically if missing."""
        current = self.status()
        if current.available:
            return current

        tmp_path = self.model_path.with_name(f".{self.filename}.part")
        hasher = hashlib.sha256()
        downloaded = 0

        try:
            req = urllib.request.Request(
                self.url,
                headers={"User-Agent": "StickerMaker/0.1 (+com.stickermaker.app)"},
            )
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                content_length_hdr = resp.headers.get("Content-Length")
                total_bytes = int(content_length_hdr) if content_length_hdr else None

                with tmp_path.open("wb") as out:
                    while True:
                        chunk = resp.read(64 * 1024)
                        if not chunk:
                            break
                        out.write(chunk)
                        hasher.update(chunk)
                        downloaded += len(chunk)
                        if on_progress:
                            on_progress(downloaded, total_bytes)

            if self.expected_sha256 and hasher.hexdigest().lower() != self.expected_sha256.lower():
                tmp_path.unlink(missing_ok=True)
                return ModelStatus(
                    available=False,
                    path=self.model_path,
                    error="Downloaded model checksum mismatch.",
                )

            os.replace(tmp_path, self.model_path)
            return self.status()
        except Exception as exc:
            tmp_path.unlink(missing_ok=True)
            return ModelStatus(
                available=False,
                path=self.model_path,
                error=str(exc),
            )
