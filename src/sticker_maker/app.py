"""Kivy application entry point for Sticker Maker."""

from __future__ import annotations

from pathlib import Path

from kivy.app import App

from sticker_maker.backends import get_app_data_dir, get_whatsapp_bridge, is_android
from sticker_maker.core.model_manager import ModelManager
from sticker_maker.core.pipeline import StickerPipeline
from sticker_maker.core.repository import PackRepository
from sticker_maker.ui.spike_screen import SpikeHomeView


class StickerMakerApp(App):
    """Main Kivy application class."""

    title = "Sticker Maker"

    def __init__(self, *, data_dir: Path | None = None, **kwargs) -> None:
        super().__init__(**kwargs)
        self._explicit_data_dir = data_dir

    def build(self):
        base_dir = self._explicit_data_dir or get_app_data_dir()
        repo = PackRepository(base_dir)
        pipeline = StickerPipeline()
        bridge = get_whatsapp_bridge()
        model_manager = ModelManager(repo.models_dir)
        platform_label = "Android" if is_android() else "Desktop"

        return SpikeHomeView(
            repo=repo,
            pipeline=pipeline,
            bridge=bridge,
            model_manager=model_manager,
            platform_label=platform_label,
        )


def run() -> None:
    StickerMakerApp().run()
