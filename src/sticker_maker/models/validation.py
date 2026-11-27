"""WhatsApp sticker specification constants and validation result types."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

ANDROID_PACKAGE_ID = "com.stickermaker.app"
CONTENT_PROVIDER_AUTHORITY = f"{ANDROID_PACKAGE_ID}.stickercontentprovider"
FILE_PROVIDER_AUTHORITY = f"{ANDROID_PACKAGE_ID}.fileprovider"

STICKER_SIZE = (512, 512)
TRAY_ICON_SIZE = (96, 96)

# Official WhatsApp limits (in bytes / milliseconds / counts)
MAX_STATIC_STICKER_BYTES = 100 * 1024  # 100 KB
TARGET_STATIC_STICKER_BYTES = 98 * 1024  # Safety margin for encoder variance

MAX_ANIMATED_STICKER_BYTES = 500 * 1024  # 500 KB
TARGET_ANIMATED_STICKER_BYTES = 490 * 1024  # Safety margin

MAX_TRAY_ICON_BYTES = 50 * 1024  # 50 KB
TARGET_TRAY_ICON_BYTES = 48 * 1024

MAX_ANIMATION_DURATION_MS = 10_000  # 10 seconds
MIN_FRAME_DURATION_MS = 8  # 8 ms minimum per frame

MIN_STICKERS_PER_PACK = 3
MAX_STICKERS_PER_PACK = 30

MIN_EMOJIS_PER_STICKER = 1
MAX_EMOJIS_PER_STICKER = 3

MAX_SOUND_DURATION_MS = 10_000  # Sound sticker cap (Option A & C)


@dataclass(frozen=True)
class ValidationIssue:
    """Single validation error or warning."""

    code: str
    message: str
    severity: Literal["error", "warning"] = "error"
    field: str | None = None


@dataclass
class ValidationResult:
    """Aggregated outcome of validating a sticker, tray icon, or pack."""

    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        return not any(issue.severity == "error" for issue in self.issues)

    @property
    def errors(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "warning"]

    def add_error(self, code: str, message: str, field: str | None = None) -> None:
        self.issues.append(
            ValidationIssue(code=code, message=message, severity="error", field=field)
        )

    def add_warning(self, code: str, message: str, field: str | None = None) -> None:
        self.issues.append(
            ValidationIssue(code=code, message=message, severity="warning", field=field)
        )

    def merge(self, other: ValidationResult) -> None:
        self.issues.extend(other.issues)
