"""On-device background removal helpers using u2netp.onnx saliency masks."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PIL import Image, ImageFilter

MASK_INPUT_SIZE = (320, 320)
MaskProvider = Callable[[bytes, int, int, str], bytes]


def apply_saliency_mask(
    img: Image.Image,
    mask_bytes: bytes,
    *,
    mask_size: tuple[int, int] = MASK_INPUT_SIZE,
    feather_px: float = 1.0,
    hard_threshold: int | None = None,
) -> Image.Image:
    """Apply a grayscale [0..255] saliency mask onto an RGBA image's alpha channel."""
    expected_len = mask_size[0] * mask_size[1]
    if len(mask_bytes) != expected_len:
        raise ValueError(
            f"Expected {expected_len} mask bytes for {mask_size}, got {len(mask_bytes)}."
        )

    rgba = img.convert("RGBA").copy()
    mask = Image.frombytes("L", mask_size, mask_bytes)
    if mask.size != rgba.size:
        mask = mask.resize(rgba.size, Image.Resampling.BILINEAR)

    if feather_px > 0:
        mask = mask.filter(ImageFilter.GaussianBlur(radius=feather_px))

    if hard_threshold is not None:
        thresh = max(0, min(255, int(hard_threshold)))
        mask = mask.point(lambda a: 255 if a >= thresh else 0)
    else:
        # Clean near-zero background haze while keeping soft anti-aliased edges
        mask = mask.point(lambda a: 0 if a < 24 else (255 if a > 235 else a))

    # Combine with any existing alpha so already-transparent borders stay transparent
    existing_alpha = rgba.getchannel("A")
    combined = Image.new("L", rgba.size)
    combined_bytes = bytes(
        (ea * ma) // 255
        for ea, ma in zip(existing_alpha.tobytes(), mask.tobytes(), strict=True)
    )
    combined.frombytes(combined_bytes)
    rgba.putalpha(combined)
    return rgba


def _android_mask_provider(rgba_bytes: bytes, width: int, height: int, model_path: str) -> bytes:
    from com.stickermaker.app import OnnxCutoutHelper  # type: ignore[import-not-found]

    return bytes(OnnxCutoutHelper.computeMask(rgba_bytes, width, height, model_path))


def remove_background(
    img: Image.Image,
    model_path: Path,
    *,
    mask_provider: MaskProvider | None = None,
    feather_px: float = 1.0,
) -> Image.Image:
    """Run u2netp.onnx segmentation and apply the resulting alpha cutout mask."""
    path = Path(model_path)
    if not path.is_file():
        raise FileNotFoundError(
            f"Cutout model not found at {path}. Wait for first-launch download to complete."
        )

    rgba = img.convert("RGBA")
    provider = mask_provider or _android_mask_provider
    mask_bytes = provider(rgba.tobytes(), rgba.width, rgba.height, str(path))
    return apply_saliency_mask(rgba, mask_bytes, mask_size=MASK_INPUT_SIZE, feather_px=feather_px)
