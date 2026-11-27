"""Phase 0 feasibility spike screen for testing WhatsApp pack creation & handoff."""

from __future__ import annotations

import threading
from collections.abc import Callable

from kivy.clock import Clock
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView

from sticker_maker.backends.base import WhatsAppBridge
from sticker_maker.core.model_manager import ModelManager, ModelStatus
from sticker_maker.core.pipeline import StickerPipeline
from sticker_maker.core.repository import PackRepository
from sticker_maker.models.pack import StickerPack


class SpikeHomeView(BoxLayout):
    """Single-screen Phase 0 spike UI for generating & handing off WhatsApp packs."""

    def __init__(
        self,
        *,
        repo: PackRepository,
        pipeline: StickerPipeline,
        bridge: WhatsAppBridge,
        model_manager: ModelManager,
        platform_label: str,
        **kwargs,
    ) -> None:
        super().__init__(orientation="vertical", padding=dp(16), spacing=dp(12), **kwargs)
        Window.clearcolor = (0.10, 0.11, 0.15, 1.0)

        self.repo = repo
        self.pipeline = pipeline
        self.bridge = bridge
        self.model_manager = model_manager
        self._busy = False

        # Header
        self.add_widget(
            Label(
                text="[b]Sticker Maker — Phase 0 Spike[/b]",
                markup=True,
                font_size="22sp",
                size_hint_y=None,
                height=dp(36),
                halign="left",
                valign="middle",
            )
        )

        wa_status = "Detected" if bridge.is_whatsapp_installed() else "Not detected (Desktop/Sim)"
        self.env_label = Label(
            text=f"Mode: {platform_label}  |  WhatsApp: {wa_status}",
            font_size="13sp",
            color=(0.75, 0.79, 0.88, 1),
            size_hint_y=None,
            height=dp(24),
        )
        self.add_widget(self.env_label)

        self.model_label = Label(
            text="Cutout model (u2netp.onnx): Checking...",
            font_size="13sp",
            color=(0.65, 0.85, 0.72, 1),
            size_hint_y=None,
            height=dp(24),
        )
        self.add_widget(self.model_label)

        # Primary spike action buttons
        btn_row = BoxLayout(
            orientation="horizontal",
            spacing=dp(10),
            size_hint_y=None,
            height=dp(52),
        )
        self.static_btn = Button(
            text="Generate Static Pack\n& Add to WhatsApp",
            halign="center",
            background_color=(0.18, 0.62, 0.42, 1),
        )
        self.static_btn.bind(on_release=lambda *_: self._run_generate_and_send(animated=False))

        self.animated_btn = Button(
            text="Generate Animated Pack\n& Add to WhatsApp",
            halign="center",
            background_color=(0.22, 0.48, 0.78, 1),
        )
        self.animated_btn.bind(on_release=lambda *_: self._run_generate_and_send(animated=True))

        btn_row.add_widget(self.static_btn)
        btn_row.add_widget(self.animated_btn)
        self.add_widget(btn_row)

        # Pack list section
        self.add_widget(
            Label(
                text="Stored Packs (packs.json)",
                font_size="15sp",
                bold=True,
                size_hint_y=None,
                height=dp(26),
            )
        )

        self.pack_list_container = BoxLayout(
            orientation="vertical",
            spacing=dp(8),
            size_hint_y=None,
        )
        self.pack_list_container.bind(minimum_height=self.pack_list_container.setter("height"))

        scroll = ScrollView(size_hint=(1, 1))
        scroll.add_widget(self.pack_list_container)
        self.add_widget(scroll)

        # Diagnostic status bar
        self.status_label = Label(
            text="Ready. Tap a button above to generate a validated WhatsApp pack.",
            font_size="13sp",
            color=(0.92, 0.94, 0.98, 1),
            size_hint_y=None,
            height=dp(72),
            halign="left",
            valign="top",
        )
        self.status_label.bind(size=lambda lbl, sz: setattr(lbl, "text_size", (sz[0], None)))
        self.add_widget(self.status_label)

        self.refresh_packs()
        Clock.schedule_once(lambda *_: self._start_first_launch_model_check(), 0.2)

    def _start_first_launch_model_check(self) -> None:
        status = self.model_manager.status()
        if status.available:
            mb = status.byte_size / (1024 * 1024)
            self.model_label.text = f"Cutout model (u2netp.onnx): Ready ({mb:.1f} MB)"
            return

        self.model_label.text = "Cutout model (u2netp.onnx): Downloading on first launch..."

        def worker() -> None:
            def on_progress(done: int, total: int | None) -> None:
                if total:
                    pct = int(done * 100 / total)
                    Clock.schedule_once(
                        lambda *_: setattr(
                            self.model_label,
                            "text",
                            f"Cutout model (u2netp.onnx): Downloading {pct}%...",
                        )
                    )

            final: ModelStatus = self.model_manager.ensure_downloaded(on_progress=on_progress)

            def finish(*_) -> None:
                if final.available:
                    mb = final.byte_size / (1024 * 1024)
                    self.model_label.text = f"Cutout model (u2netp.onnx): Ready ({mb:.1f} MB)"
                else:
                    self.model_label.text = (
                        f"Cutout model offline/deferred ({final.error or 'retry later'})"
                    )

            Clock.schedule_once(finish)

        threading.Thread(target=worker, daemon=True).start()

    def _set_busy(self, busy: bool, status_text: str | None = None) -> None:
        self._busy = busy
        self.static_btn.disabled = busy
        self.animated_btn.disabled = busy
        if status_text is not None:
            self.status_label.text = status_text

    def _run_generate_and_send(self, *, animated: bool) -> None:
        if self._busy:
            return
        kind = "animated" if animated else "static"
        self._set_busy(True, f"Generating & compressing {kind} sample pack...")

        def worker() -> None:
            try:
                if animated:
                    pack, validation = self.pipeline.generate_sample_animated_pack(self.repo)
                else:
                    pack, validation = self.pipeline.generate_sample_static_pack(self.repo)

                if not validation.is_valid:
                    errs = "; ".join(e.message for e in validation.errors)
                    Clock.schedule_once(
                        lambda *_: self._finish_job(f"Validation failed: {errs}")
                    )
                    return

                res = self.bridge.add_pack_to_whatsapp(pack)
                done_msg = (
                    f"Pack '{pack.name}' validated ({len(pack.stickers)} stickers). {res.message}"
                )
                Clock.schedule_once(lambda *_, msg=done_msg: self._finish_job(msg))
            except Exception as exc:
                err_msg = f"Error: {exc}"
                Clock.schedule_once(lambda *_, msg=err_msg: self._finish_job(msg))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_job(self, message: str) -> None:
        self._set_busy(False, message)
        self.refresh_packs()

    def refresh_packs(self) -> None:
        self.pack_list_container.clear_widgets()
        packs = self.repo.list_packs()
        if not packs:
            self.pack_list_container.add_widget(
                Label(
                    text="No packs created yet.",
                    color=(0.6, 0.64, 0.72, 1),
                    size_hint_y=None,
                    height=dp(32),
                )
            )
            return

        for pack in reversed(packs):
            self.pack_list_container.add_widget(self._build_pack_row(pack))

    def _build_pack_row(self, pack: StickerPack) -> BoxLayout:
        row = BoxLayout(orientation="horizontal", spacing=dp(8), size_hint_y=None, height=dp(48))
        kind = "Animated" if pack.animated_sticker_pack else "Static"
        whitelisted = self.bridge.is_pack_whitelisted(pack.identifier)
        badge = "Added" if whitelisted else "Ready"

        info = Label(
            text=(
                f"{pack.name} ({kind}, {len(pack.stickers)} stickers, "
                f"v{pack.image_data_version}) [{badge}]"
            ),
            font_size="13sp",
            halign="left",
            valign="middle",
        )
        info.bind(size=lambda lbl, sz: setattr(lbl, "text_size", (sz[0], None)))
        row.add_widget(info)

        send_btn = Button(text="Add to WA", size_hint_x=None, width=dp(110))
        send_btn.bind(on_release=self._make_send_handler(pack))
        row.add_widget(send_btn)
        return row

    def _make_send_handler(self, pack: StickerPack) -> Callable[..., None]:
        def _handler(*_) -> None:
            res = self.bridge.add_pack_to_whatsapp(pack)
            self.status_label.text = res.message
            self.refresh_packs()

        return _handler
