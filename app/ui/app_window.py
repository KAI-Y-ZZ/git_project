"""Main CustomTkinter window for the MediaDownloader desktop app."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image

from app.config import (
    APP_DISPLAY_NAME,
    APP_VERSION,
    AUDIO_BITRATE_OPTIONS,
    COOKIE_SOURCE_OPTIONS,
    FILENAME_TEMPLATE_OPTIONS,
    GIF_QUALITY_OPTIONS,
    RATE_LIMIT_OPTIONS,
    SUBTITLE_LANG_OPTIONS,
    VIDEO_QUALITY_OPTIONS,
    ensure_media_subfolders,
    get_app_dir,
    get_resource_dir,
    get_ytdlp_version,
    has_ffmpeg,
    is_frozen,
)
from app.downloader import DownloadManager, DownloadTask
from app.helpers import (
    check_latest_ytdlp_release,
    create_desktop_shortcut,
    get_free_disk_mb,
    parse_timestamp_to_seconds,
    sanitize_folder_name,
    set_prevent_sleep,
    show_windows_notification,
)
from app.media_info import (
    MediaPreview,
    extract_urls_from_text,
    fetch_media_preview,
    fetch_thumbnail_image,
    format_duration,
)
from app.storage import AppSettings, HistoryItem, Storage
from app.ui.vision_page import VisionAnalyzerPage
from app.ui.widgets import HistoryRowCard, QueueTaskCard, make_font, set_font_scale


class MediaDownloaderApp(ctk.CTk):
    """Main desktop application window."""

    def __init__(self) -> None:
        super().__init__()

        self.storage = Storage()
        self.settings: AppSettings = self.storage.load_settings()

        set_font_scale(self.settings.font_scale)
        ctk.set_appearance_mode(self.settings.appearance_mode)
        ctk.set_default_color_theme("blue")

        self.title(f"{APP_DISPLAY_NAME} v{APP_VERSION}")
        self.geometry("1080x730")
        self.minsize(940, 640)

        self._icon_path = self._find_asset("app.ico")
        self._logo_path = self._find_asset("app.png")
        self._logo_image_ref: ctk.CTkImage | None = None
        if self._icon_path is not None:
            try:
                self.iconbitmap(str(self._icon_path))
                self.after(200, lambda p=str(self._icon_path): self._safe_set_icon(self, p))
            except Exception:
                pass

        self.download_manager = DownloadManager(
            storage=self.storage,
            max_workers=self.settings.max_concurrent,
            on_task_update=self._on_task_update_threadsafe,
            on_task_complete=self._on_task_complete_threadsafe,
        )

        self._active_tab = "download"
        self._queue_cards: dict[str, QueueTaskCard] = {}
        self._preview_data: MediaPreview | None = None
        self._preview_thumb_ref: ctk.CTkImage | None = None
        self._playlist_vars: list[tuple[ctk.BooleanVar, str, str, int | None]] = []
        self._is_fetching_preview = False
        self._last_seen_clipboard = ""
        self._detected_clip_url = ""

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self._build_pages()
        self._show_page("download")
        self._refresh_ffmpeg_status()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<FocusIn>", self._on_window_focus_in)

        if not self.settings.first_run_done:
            self.after(150, self._prompt_first_run_download_dir)
        else:
            if self.settings.split_format_folders:
                self._ensure_subfolders_quietly(self.settings.download_dir)
            if not self.settings.guide_seen:
                self.after(200, self._open_guide_dialog)
        self.after(300, self._restore_pending_queue)

    def _find_asset(self, filename: str) -> Path | None:
        for base in (get_resource_dir(), get_app_dir()):
            candidate = base / "assets" / filename
            if candidate.is_file():
                return candidate
        return None

    def _safe_set_icon(self, window: ctk.CTkBaseClass, path: str) -> None:
        try:
            if window.winfo_exists():
                window.iconbitmap(path)
        except Exception:
            pass

    # ------------------------------------------------------------------ Layout
    def _build_sidebar(self) -> None:
        sidebar = ctk.CTkFrame(self, width=210, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)
        sidebar.grid_rowconfigure(10, weight=1)

        brand = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="ew", padx=16, pady=(20, 18))

        brand_top = ctk.CTkFrame(brand, fg_color="transparent")
        brand_top.pack(anchor="w")
        if self._logo_path is not None:
            try:
                pil_logo = Image.open(self._logo_path).convert("RGBA")
                self._logo_image_ref = ctk.CTkImage(light_image=pil_logo, dark_image=pil_logo, size=(34, 34))
                ctk.CTkLabel(brand_top, text="", image=self._logo_image_ref).pack(side="left", padx=(0, 8))
            except Exception:
                pass

        ctk.CTkLabel(brand_top, text=APP_DISPLAY_NAME, font=make_font(19, "bold"), anchor="w").pack(side="left")
        ctk.CTkLabel(
            brand,
            text=f"影音下載與 OpenCV 影像分析  v{APP_VERSION}",
            font=make_font(10),
            text_color=("#64748B", "#94A3B8"),
            anchor="w",
        ).pack(anchor="w", pady=(6, 0))

        self._nav_buttons: dict[str, ctk.CTkButton] = {}
        nav_items = [
            ("download", "  下載影音"),
            ("queue", "  下載佇列"),
            ("history", "  歷史紀錄"),
            ("converter", "  本機轉檔"),
            ("vision", "  影像分析 / CV"),
            ("accounts", "  帳號登入"),
            ("settings", "  偏好設定"),
        ]
        for idx, (key, label) in enumerate(nav_items, start=1):
            btn = ctk.CTkButton(
                sidebar,
                text=label,
                anchor="w",
                height=40,
                corner_radius=8,
                font=make_font(13, "bold"),
                fg_color="transparent",
                text_color=("#334155", "#CBD5E1"),
                hover_color=("#E2E8F0", "#1E293B"),
                command=lambda k=key: self._show_page(k),
            )
            btn.grid(row=idx, column=0, sticky="ew", padx=12, pady=4)
            self._nav_buttons[key] = btn

        self.open_dl_folder_btn = ctk.CTkButton(
            sidebar,
            text="  開啟下載資料夾",
            anchor="w",
            height=36,
            corner_radius=8,
            font=make_font(12, "bold"),
            fg_color=("#E2E8F0", "#334155"),
            hover_color=("#CBD5E1", "#475569"),
            text_color=("#0F172A", "#E2E8F0"),
            command=lambda: self._open_folder(self.settings.download_dir),
        )
        self.open_dl_folder_btn.grid(row=8, column=0, sticky="ew", padx=12, pady=(12, 4))

        self.guide_btn = ctk.CTkButton(
            sidebar,
            text="  使用教學",
            anchor="w",
            height=36,
            corner_radius=8,
            font=make_font(12, "bold"),
            fg_color=("#E0F2FE", "#1E3A5F"),
            hover_color=("#BAE6FD", "#1D4ED8"),
            text_color=("#0369A1", "#93C5FD"),
            command=self._open_guide_dialog,
        )
        self.guide_btn.grid(row=9, column=0, sticky="ew", padx=12, pady=4)

        self.ffmpeg_badge = ctk.CTkFrame(sidebar, corner_radius=8)
        self.ffmpeg_badge.grid(row=11, column=0, sticky="ew", padx=12, pady=(8, 16))

        self.ffmpeg_status_label = ctk.CTkLabel(
            self.ffmpeg_badge,
            text="檢測 FFmpeg...",
            font=make_font(11, "bold"),
            anchor="w",
        )
        self.ffmpeg_status_label.pack(fill="x", padx=10, pady=(8, 2))

        self.ffmpeg_hint_label = ctk.CTkLabel(
            self.ffmpeg_badge,
            text="",
            font=make_font(10),
            text_color=("#64748B", "#94A3B8"),
            anchor="w",
            justify="left",
            wraplength=166,
        )
        self.ffmpeg_hint_label.pack(fill="x", padx=10, pady=(0, 8))

    def _build_pages(self) -> None:
        self._pages_container = ctk.CTkFrame(self, fg_color="transparent")
        self._pages_container.grid(row=0, column=1, sticky="nsew", padx=20, pady=18)
        self._pages_container.grid_columnconfigure(0, weight=1)
        self._pages_container.grid_rowconfigure(0, weight=1)

        self.vision_page = VisionAnalyzerPage(
            self._pages_container,
            default_dir_getter=lambda: self.settings.download_dir,
            on_open_folder=self._open_folder,
        )
        self._pages: dict[str, ctk.CTkFrame] = {
            "download": self._build_download_page(),
            "queue": self._build_queue_page(),
            "history": self._build_history_page(),
            "converter": self._build_converter_page(),
            "vision": self.vision_page,
            "accounts": self._build_accounts_page(),
            "settings": self._build_settings_page(),
        }

    def _show_page(self, key: str) -> None:
        self._active_tab = key
        for name, frame in self._pages.items():
            if name == key:
                frame.grid(row=0, column=0, sticky="nsew")
            else:
                frame.grid_forget()

        for name, btn in self._nav_buttons.items():
            if name == key:
                btn.configure(fg_color=("#2563EB", "#2563EB"), text_color="#FFFFFF")
            else:
                btn.configure(fg_color="transparent", text_color=("#334155", "#CBD5E1"))

        if key == "history":
            self._refresh_history_list()
        elif key == "accounts":
            self._refresh_accounts_status()
        elif key == "settings":
            self._refresh_ffmpeg_status()
            self._refresh_ytdlp_version()

    # ------------------------------------------------------------ Download Page
    def _build_download_page(self) -> ctk.CTkFrame:
        page = ctk.CTkFrame(self._pages_container, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(4, weight=1)

        header = ctk.CTkFrame(page, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ctk.CTkLabel(header, text="下載影音", font=make_font(22, "bold")).pack(anchor="w")
        ctk.CTkLabel(
            header,
            text="貼上影片或播放清單連結（支援 YouTube、Bilibili、FB、IG、X、TikTok 等常見網站）",
            font=make_font(12),
            text_color=("#64748B", "#94A3B8"),
        ).pack(anchor="w", pady=(2, 0))

        # Friendly 3-step quick guide banner
        guide_banner = ctk.CTkFrame(
            page,
            corner_radius=10,
            fg_color=("#EFF6FF", "#172554"),
            border_width=1,
            border_color=("#BFDBFE", "#1E40AF"),
        )
        guide_banner.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        guide_banner.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            guide_banner,
            text="快速 3 步驟：  ① 點「貼上剪貼簿」放入網址   →   ② 勾選 MP4（影片）或 MP3（音樂）   →   ③ 按「加入下載」",
            font=make_font(12, "bold"),
            text_color=("#1D4ED8", "#BFDBFE"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=14, pady=8)
        ctk.CTkButton(
            guide_banner,
            text="看完整教學",
            width=86,
            height=26,
            font=make_font(11, "bold"),
            fg_color=("#2563EB", "#2563EB"),
            hover_color=("#1D4ED8", "#1D4ED8"),
            command=self._open_guide_dialog,
        ).grid(row=0, column=1, padx=10, pady=6)

        # URL Input Card
        input_card = ctk.CTkFrame(page, corner_radius=12, border_width=1, border_color=("#CBD5E1", "#334155"))
        input_card.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        input_card.grid_columnconfigure(0, weight=1)

        input_top = ctk.CTkFrame(input_card, fg_color="transparent")
        input_top.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 4))
        input_top.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(input_top, text="影片／播放清單連結", font=make_font(13, "bold")).grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            input_top,
            text="貼上剪貼簿",
            width=92,
            height=26,
            font=make_font(11),
            fg_color=("#E2E8F0", "#334155"),
            hover_color=("#CBD5E1", "#475569"),
            text_color=("#0F172A", "#E2E8F0"),
            command=self._paste_clipboard,
        ).grid(row=0, column=1, padx=(0, 6))
        ctk.CTkButton(
            input_top,
            text="清空",
            width=56,
            height=26,
            font=make_font(11),
            fg_color=("#E2E8F0", "#334155"),
            hover_color=("#CBD5E1", "#475569"),
            text_color=("#0F172A", "#E2E8F0"),
            command=self._clear_url_input,
        ).grid(row=0, column=2)

        self.url_textbox = ctk.CTkTextbox(input_card, height=74, font=make_font(12), corner_radius=8)
        self.url_textbox.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 8))

        # Hidden-by-default clipboard suggestion banner
        self.clip_banner = ctk.CTkFrame(
            input_card,
            corner_radius=8,
            fg_color=("#ECFDF5", "#064E3B"),
            border_width=1,
            border_color=("#A7F3D0", "#059669"),
        )
        self.clip_banner.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 8))
        self.clip_banner.grid_columnconfigure(0, weight=1)
        self.clip_banner_label = ctk.CTkLabel(
            self.clip_banner,
            text="",
            font=make_font(11, "bold"),
            text_color=("#065F46", "#A7F3D0"),
            anchor="w",
        )
        self.clip_banner_label.grid(row=0, column=0, sticky="ew", padx=10, pady=6)
        ctk.CTkButton(
            self.clip_banner,
            text="一鍵填入",
            width=74,
            height=24,
            font=make_font(11, "bold"),
            fg_color=("#059669", "#10B981"),
            hover_color=("#047857", "#059669"),
            command=self._apply_detected_clipboard,
        ).grid(row=0, column=1, padx=(0, 6), pady=5)
        ctk.CTkButton(
            self.clip_banner,
            text="忽略",
            width=48,
            height=24,
            font=make_font(11),
            fg_color="transparent",
            hover_color=("#D1FAE5", "#065F46"),
            text_color=("#065F46", "#A7F3D0"),
            command=self._dismiss_clip_banner,
        ).grid(row=0, column=2, padx=(0, 8), pady=5)
        self.clip_banner.grid_remove()

        action_row = ctk.CTkFrame(input_card, fg_color="transparent")
        action_row.grid(row=3, column=0, sticky="ew", padx=14, pady=(0, 10))
        action_row.grid_columnconfigure(1, weight=1)

        self.preview_btn = ctk.CTkButton(
            action_row,
            text="解析預覽",
            width=110,
            height=34,
            font=make_font(13, "bold"),
            fg_color=("#0EA5E9", "#0284C7"),
            hover_color=("#0284C7", "#0369A1"),
            command=self._start_preview_fetch,
        )
        self.preview_btn.grid(row=0, column=0, sticky="w")

        self.preview_status_label = ctk.CTkLabel(
            action_row,
            text="",
            font=make_font(12),
            text_color=("#64748B", "#94A3B8"),
            anchor="w",
        )
        self.preview_status_label.grid(row=0, column=1, sticky="ew", padx=12)

        # Format / Quality / Subtitles / Output Folder Card
        options_card = ctk.CTkFrame(page, corner_radius=12, border_width=1, border_color=("#CBD5E1", "#334155"))
        options_card.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        options_card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(options_card, text="輸出格式", font=make_font(12, "bold")).grid(
            row=0, column=0, padx=(14, 10), pady=(12, 6), sticky="nw"
        )
        fmt_box = ctk.CTkFrame(options_card, fg_color="transparent")
        fmt_box.grid(row=0, column=1, padx=(0, 14), pady=(10, 6), sticky="w")

        # MP4 checkbox + quality dropdown
        self.mp4_enabled_var = ctk.BooleanVar(value=self.settings.default_download_mp4)
        self.mp4_cb = ctk.CTkCheckBox(
            fmt_box,
            text="MP4（影片）",
            variable=self.mp4_enabled_var,
            font=make_font(13, "bold"),
            width=112,
            command=self._on_format_toggled,
        )
        self.mp4_cb.pack(side="left", padx=(0, 4))

        self.mp4_quality_menu = ctk.CTkOptionMenu(
            fmt_box,
            values=[label for label, _ in VIDEO_QUALITY_OPTIONS],
            font=make_font(12),
            dropdown_font=make_font(12),
            width=145,
            height=30,
        )
        selected_mp4 = next(
            (lbl for lbl, val in VIDEO_QUALITY_OPTIONS if val == self.settings.default_video_quality),
            VIDEO_QUALITY_OPTIONS[0][0],
        )
        self.mp4_quality_menu.set(selected_mp4)
        self.mp4_quality_menu.pack(side="left", padx=(0, 18))

        # MP3 checkbox + bitrate dropdown
        self.mp3_enabled_var = ctk.BooleanVar(value=self.settings.default_download_mp3)
        self.mp3_cb = ctk.CTkCheckBox(
            fmt_box,
            text="MP3（音樂）",
            variable=self.mp3_enabled_var,
            font=make_font(13, "bold"),
            width=112,
            command=self._on_format_toggled,
        )
        self.mp3_cb.pack(side="left", padx=(0, 4))

        self.mp3_quality_menu = ctk.CTkOptionMenu(
            fmt_box,
            values=[label for label, _ in AUDIO_BITRATE_OPTIONS],
            font=make_font(12),
            dropdown_font=make_font(12),
            width=155,
            height=30,
        )
        selected_mp3 = next(
            (lbl for lbl, val in AUDIO_BITRATE_OPTIONS if val == self.settings.default_audio_bitrate),
            AUDIO_BITRATE_OPTIONS[0][0],
        )
        self.mp3_quality_menu.set(selected_mp3)
        self.mp3_quality_menu.pack(side="left", padx=(0, 14))

        # GIF checkbox
        self.gif_enabled_var = ctk.BooleanVar(value=self.settings.default_download_gif)
        self.gif_cb = ctk.CTkCheckBox(
            fmt_box,
            text="GIF（動圖）",
            variable=self.gif_enabled_var,
            font=make_font(13, "bold"),
            width=112,
        )
        self.gif_cb.pack(side="left", padx=(0, 4))

        # Quick toggles row: Subtitles + Thumbnail cover
        extras_row = ctk.CTkFrame(options_card, fg_color="transparent")
        extras_row.grid(row=1, column=0, columnspan=2, sticky="ew", padx=14, pady=(2, 6))

        self.dl_sub_var = ctk.BooleanVar(value=self.settings.download_subtitles)
        self.dl_sub_cb = ctk.CTkCheckBox(
            extras_row,
            text="下載字幕 (SRT)",
            variable=self.dl_sub_var,
            font=make_font(12),
            command=self._toggle_sub_lang_state,
        )
        self.dl_sub_cb.pack(side="left", padx=(0, 10))

        self.sub_lang_menu = ctk.CTkOptionMenu(
            extras_row,
            values=[label for label, _ in SUBTITLE_LANG_OPTIONS],
            font=make_font(11),
            dropdown_font=make_font(11),
            width=155,
            height=28,
        )
        selected_sub_lbl = next(
            (lbl for lbl, code in SUBTITLE_LANG_OPTIONS if code == self.settings.subtitle_langs),
            SUBTITLE_LANG_OPTIONS[0][0],
        )
        self.sub_lang_menu.set(selected_sub_lbl)
        self.sub_lang_menu.pack(side="left", padx=(0, 22))
        self._on_format_toggled()

        self.dl_thumb_var = ctk.BooleanVar(value=self.settings.embed_thumbnail)
        ctk.CTkCheckBox(
            extras_row,
            text="內嵌封面縮圖",
            variable=self.dl_thumb_var,
            font=make_font(12),
        ).pack(side="left", padx=(0, 20))

        # Optional time-range clipping
        ctk.CTkLabel(extras_row, text="只抓片段：", font=make_font(11), text_color=("#64748B", "#94A3B8")).pack(side="left")
        self.clip_start_var = ctk.StringVar(value="")
        ctk.CTkEntry(
            extras_row, textvariable=self.clip_start_var, placeholder_text="00:00", width=62, height=26, font=make_font(11)
        ).pack(side="left", padx=4)
        ctk.CTkLabel(extras_row, text="～", font=make_font(11), text_color=("#64748B", "#94A3B8")).pack(side="left")
        self.clip_end_var = ctk.StringVar(value="")
        ctk.CTkEntry(
            extras_row, textvariable=self.clip_end_var, placeholder_text="留空全抓", width=74, height=26, font=make_font(11)
        ).pack(side="left", padx=(4, 16))

        self.thumb_only_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(extras_row, text="只抓封面", variable=self.thumb_only_var, font=make_font(11), width=82).pack(
            side="left", padx=(0, 6)
        )
        self.sub_only_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(extras_row, text="只抓字幕", variable=self.sub_only_var, font=make_font(11), width=82).pack(
            side="left"
        )

        # Output folder + Download button
        ctk.CTkLabel(options_card, text="儲存位置", font=make_font(12, "bold")).grid(
            row=2, column=0, padx=(14, 10), pady=(4, 12), sticky="w"
        )
        folder_frame = ctk.CTkFrame(options_card, fg_color="transparent")
        folder_frame.grid(row=2, column=1, sticky="ew", padx=(0, 14), pady=(4, 12))
        folder_frame.grid_columnconfigure(0, weight=1)

        self.output_dir_var = ctk.StringVar(value=self.settings.download_dir)
        ctk.CTkEntry(folder_frame, textvariable=self.output_dir_var, font=make_font(12), height=34).grid(
            row=0, column=0, sticky="ew", padx=(0, 8)
        )
        ctk.CTkButton(
            folder_frame,
            text="瀏覽...",
            width=74,
            height=34,
            font=make_font(12),
            fg_color=("#E2E8F0", "#334155"),
            hover_color=("#CBD5E1", "#475569"),
            text_color=("#0F172A", "#E2E8F0"),
            command=self._choose_download_dir,
        ).grid(row=0, column=1, padx=(0, 8))
        ctk.CTkButton(
            folder_frame,
            text="加入下載",
            width=120,
            height=34,
            font=make_font(13, "bold"),
            command=self._enqueue_downloads,
        ).grid(row=0, column=2)

        # Preview Container
        self.preview_card = ctk.CTkFrame(page, corner_radius=12, border_width=1, border_color=("#CBD5E1", "#334155"))
        self.preview_card.grid(row=4, column=0, sticky="nsew")
        self.preview_card.grid_columnconfigure(0, weight=1)
        self.preview_card.grid_rowconfigure(0, weight=1)
        self._show_empty_preview()

        return page

    def _on_format_toggled(self) -> None:
        mp4_on = self.mp4_enabled_var.get()
        mp3_on = self.mp3_enabled_var.get()
        self.mp4_quality_menu.configure(state="normal" if mp4_on else "disabled")
        self.mp3_quality_menu.configure(state="normal" if mp3_on else "disabled")
        self._toggle_sub_lang_state()

    def _toggle_sub_lang_state(self) -> None:
        mp4_on = self.mp4_enabled_var.get()
        self.dl_sub_cb.configure(state="normal" if mp4_on else "disabled")
        if mp4_on and self.dl_sub_var.get():
            self.sub_lang_menu.configure(state="normal")
        else:
            self.sub_lang_menu.configure(state="disabled")

    def _show_empty_preview(self) -> None:
        for child in self.preview_card.winfo_children():
            child.destroy()
        empty = ctk.CTkFrame(self.preview_card, fg_color="transparent")
        empty.grid(row=0, column=0, sticky="nsew")
        ctk.CTkLabel(
            empty,
            text="貼上連結後點擊「解析預覽」可查看縮圖、標題、片長與播放清單\n也可以直接按「加入下載」一次加入多個連結",
            font=make_font(13),
            text_color=("#64748B", "#94A3B8"),
            justify="center",
        ).pack(expand=True)

    def _show_single_preview(self, preview: MediaPreview) -> None:
        for child in self.preview_card.winfo_children():
            child.destroy()

        container = ctk.CTkFrame(self.preview_card, fg_color="transparent")
        container.grid(row=0, column=0, sticky="nsew", padx=16, pady=16)
        container.grid_columnconfigure(1, weight=1)

        self._preview_thumb_label = ctk.CTkLabel(
            container,
            text="載入縮圖中..." if preview.thumbnail_url else "無縮圖",
            width=260,
            height=146,
            corner_radius=8,
            fg_color=("#E2E8F0", "#1E293B"),
            font=make_font(11),
            text_color=("#64748B", "#94A3B8"),
        )
        self._preview_thumb_label.grid(row=0, column=0, rowspan=2, sticky="nw", padx=(0, 16))

        info_box = ctk.CTkFrame(container, fg_color="transparent")
        info_box.grid(row=0, column=1, sticky="new")

        ctk.CTkLabel(
            info_box,
            text=preview.title,
            font=make_font(16, "bold"),
            anchor="w",
            justify="left",
            wraplength=480,
        ).pack(anchor="w")

        meta_parts = []
        if preview.uploader:
            meta_parts.append(f"頻道：{preview.uploader}")
        if preview.duration is not None:
            meta_parts.append(f"片長：{format_duration(preview.duration)}")
        if preview.extractor:
            meta_parts.append(f"來源：{preview.extractor}")
        ctk.CTkLabel(
            info_box,
            text="  •  ".join(meta_parts) if meta_parts else preview.url,
            font=make_font(12),
            text_color=("#475569", "#94A3B8"),
            anchor="w",
        ).pack(anchor="w", pady=(8, 0))

        ctk.CTkLabel(
            info_box,
            text="已準備就緒，確認格式與儲存位置後點擊「加入下載」即可開始。",
            font=make_font(12),
            text_color=("#10B981", "#34D399"),
            anchor="w",
        ).pack(anchor="w", pady=(12, 0))

    def _show_playlist_preview(self, preview: MediaPreview) -> None:
        for child in self.preview_card.winfo_children():
            child.destroy()
        self._playlist_vars = []

        self.preview_card.grid_rowconfigure(1, weight=1)
        top = ctk.CTkFrame(self.preview_card, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 6))
        top.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            top,
            text=f"播放清單：{preview.title}（共載入 {len(preview.entries)} 部）",
            font=make_font(14, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            top,
            text="全選",
            width=56,
            height=26,
            font=make_font(11),
            fg_color=("#E2E8F0", "#334155"),
            hover_color=("#CBD5E1", "#475569"),
            text_color=("#0F172A", "#E2E8F0"),
            command=lambda: self._set_all_playlist(True),
        ).grid(row=0, column=1, padx=(0, 6))
        ctk.CTkButton(
            top,
            text="全不選",
            width=62,
            height=26,
            font=make_font(11),
            fg_color=("#E2E8F0", "#334155"),
            hover_color=("#CBD5E1", "#475569"),
            text_color=("#0F172A", "#E2E8F0"),
            command=lambda: self._set_all_playlist(False),
        ).grid(row=0, column=2)

        scroll = ctk.CTkScrollableFrame(self.preview_card, fg_color="transparent")
        scroll.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))
        scroll.grid_columnconfigure(0, weight=1)

        is_threads_multi = preview.extractor == "Threads Multi"
        for idx, entry in enumerate(preview.entries, start=1):
            # For Threads multi-media posts, default-select ONLY the first item (main post)
            default_checked = (idx == 1) if is_threads_multi else True
            var = ctk.BooleanVar(value=default_checked)
            dur = f" [{format_duration(entry.duration)}]" if entry.duration else ""
            cb = ctk.CTkCheckBox(
                scroll,
                text=f"{idx}. {entry.title}{dur}",
                variable=var,
                font=make_font(12),
            )
            cb.grid(row=idx - 1, column=0, sticky="w", padx=6, pady=4)
            self._playlist_vars.append((var, entry.url, entry.title, entry.duration))

    def _set_all_playlist(self, value: bool) -> None:
        for var, _, _, _ in self._playlist_vars:
            var.set(value)

    # -------------------------------------------------------------- Queue Page
    def _build_queue_page(self) -> ctk.CTkFrame:
        page = ctk.CTkFrame(self._pages_container, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(page, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        header.grid_columnconfigure(0, weight=1)

        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(title_box, text="下載佇列", font=make_font(22, "bold")).pack(anchor="w")
        self.queue_summary_label = ctk.CTkLabel(
            title_box,
            text="目前沒有下載任務",
            font=make_font(12),
            text_color=("#64748B", "#94A3B8"),
        )
        self.queue_summary_label.pack(anchor="w")

        q_btns = ctk.CTkFrame(header, fg_color="transparent")
        q_btns.grid(row=0, column=1, sticky="e")

        ctk.CTkButton(
            q_btns,
            text="全部取消",
            width=86,
            height=32,
            font=make_font(12),
            fg_color=("#FEE2E2", "#450A0A"),
            hover_color=("#FECACA", "#7F1D1D"),
            text_color=("#B91C1C", "#FCA5A5"),
            command=self._cancel_all_queue,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            q_btns,
            text="清除已完成項目",
            width=124,
            height=32,
            font=make_font(12),
            fg_color=("#E2E8F0", "#334155"),
            hover_color=("#CBD5E1", "#475569"),
            text_color=("#0F172A", "#E2E8F0"),
            command=self._clear_finished_queue,
        ).pack(side="left")

        self.queue_scroll = ctk.CTkScrollableFrame(page, corner_radius=12)
        self.queue_scroll.grid(row=1, column=0, sticky="nsew")
        self.queue_scroll.grid_columnconfigure(0, weight=1)

        self.queue_empty_label = ctk.CTkLabel(
            self.queue_scroll,
            text="佇列是空的，到「下載影音」貼上連結開始吧！",
            font=make_font(13),
            text_color=("#64748B", "#94A3B8"),
        )
        self.queue_empty_label.grid(row=0, column=0, pady=60)
        return page

    # ------------------------------------------------------------ History Page
    def _build_history_page(self) -> ctk.CTkFrame:
        page = ctk.CTkFrame(self._pages_container, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(2, weight=1)

        header = ctk.CTkFrame(page, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header.grid_columnconfigure(0, weight=1)

        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(title_box, text="歷史紀錄", font=make_font(22, "bold")).pack(anchor="w")
        ctk.CTkLabel(
            title_box,
            text="紀錄保存在本機使用者資料夾中，支援搜尋與格式篩選",
            font=make_font(12),
            text_color=("#64748B", "#94A3B8"),
        ).pack(anchor="w")

        ctk.CTkButton(
            header,
            text="清空紀錄",
            width=90,
            height=32,
            font=make_font(12),
            fg_color=("#FEE2E2", "#450A0A"),
            hover_color=("#FECACA", "#7F1D1D"),
            text_color=("#B91C1C", "#FCA5A5"),
            command=self._clear_all_history,
        ).grid(row=0, column=1, sticky="e")

        # Search + Filter bar
        filter_bar = ctk.CTkFrame(page, fg_color="transparent")
        filter_bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        filter_bar.grid_columnconfigure(0, weight=1)

        self.history_search_var = ctk.StringVar(value="")
        search_entry = ctk.CTkEntry(
            filter_bar,
            textvariable=self.history_search_var,
            placeholder_text="搜尋標題或網址...",
            font=make_font(12),
            height=34,
        )
        search_entry.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        search_entry.bind("<KeyRelease>", lambda _e: self._refresh_history_list())

        self.history_filter_var = ctk.StringVar(value="全部")
        ctk.CTkSegmentedButton(
            filter_bar,
            values=["全部", "MP4", "MP3", "GIF", "失敗"],
            variable=self.history_filter_var,
            font=make_font(12),
            command=lambda _v: self._refresh_history_list(),
        ).grid(row=0, column=1)

        self.history_scroll = ctk.CTkScrollableFrame(page, corner_radius=12)
        self.history_scroll.grid(row=2, column=0, sticky="nsew")
        self.history_scroll.grid_columnconfigure(0, weight=1)
        return page

    # ---------------------------------------------------------- Converter Page
    def _build_converter_page(self) -> ctk.CTkFrame:
        page = ctk.CTkFrame(self._pages_container, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)

        self._conv_video_duration: float = 0.0

        header = ctk.CTkFrame(page, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        ctk.CTkLabel(header, text="本機影音轉檔與簡單裁切", font=make_font(22, "bold")).pack(anchor="w")
        ctk.CTkLabel(
            header,
            text="選擇電腦裡的影片或音訊（MP4 / MOV / MKV / WEBM），可快速裁切片段、轉 GIF 動圖、轉 MP3 或壓縮 MP4",
            font=make_font(12),
            text_color=("#64748B", "#94A3B8"),
        ).pack(anchor="w", pady=(2, 0))

        card = ctk.CTkFrame(page, corner_radius=12, border_width=1, border_color=("#CBD5E1", "#334155"))
        card.grid(row=1, column=0, sticky="ew")
        card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(card, text="來源檔案", font=make_font(13, "bold")).grid(
            row=0, column=0, padx=16, pady=(14, 8), sticky="w"
        )
        src_row = ctk.CTkFrame(card, fg_color="transparent")
        src_row.grid(row=0, column=1, sticky="ew", padx=16, pady=(14, 8))
        src_row.grid_columnconfigure(0, weight=1)
        self.conv_src_var = ctk.StringVar(value="")
        ctk.CTkEntry(
            src_row, textvariable=self.conv_src_var, placeholder_text="選擇要轉檔或裁切的影片／音訊檔案...", font=make_font(12), height=34
        ).grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ctk.CTkButton(src_row, text="選擇檔案...", width=92, height=34, font=make_font(12), command=self._choose_conv_source).grid(
            row=0, column=1
        )

        self.conv_meta_label = ctk.CTkLabel(
            card, text="", font=make_font(11), text_color=("#64748B", "#94A3B8"), anchor="w"
        )
        self.conv_meta_label.grid(row=1, column=1, sticky="w", padx=16, pady=(0, 4))

        ctk.CTkLabel(card, text="處理模式", font=make_font(13, "bold")).grid(
            row=2, column=0, padx=16, pady=8, sticky="w"
        )
        self.conv_mode_var = ctk.StringVar(value="裁切影片片段")
        ctk.CTkSegmentedButton(
            card,
            values=["裁切影片片段", "轉成 GIF 動圖", "轉成 MP3 音樂", "壓縮 MP4 檔案"],
            variable=self.conv_mode_var,
            font=make_font(12, "bold"),
            command=lambda _v: self._update_conv_mode_ui(),
        ).grid(row=2, column=1, padx=16, pady=8, sticky="w")

        # Time-range trimming controls (works for ALL modes)
        ctk.CTkLabel(card, text="片段時間", font=make_font(13, "bold")).grid(
            row=3, column=0, padx=16, pady=8, sticky="nw"
        )
        clip_box = ctk.CTkFrame(card, fg_color=("#F8FAFC", "#0F172A"), corner_radius=8)
        clip_box.grid(row=3, column=1, sticky="ew", padx=16, pady=8)
        clip_box.grid_columnconfigure(1, weight=1)

        ts_row = ctk.CTkFrame(clip_box, fg_color="transparent")
        ts_row.grid(row=0, column=0, columnspan=2, sticky="ew", padx=12, pady=(10, 6))

        ctk.CTkLabel(ts_row, text="開始", font=make_font(12, "bold")).pack(side="left", padx=(0, 6))
        self.conv_start_var = ctk.StringVar(value="")
        ctk.CTkEntry(
            ts_row, textvariable=self.conv_start_var, placeholder_text="00:00", width=90, height=30, font=make_font(12)
        ).pack(side="left", padx=(0, 14))

        ctk.CTkLabel(ts_row, text="結束", font=make_font(12, "bold")).pack(side="left", padx=(0, 6))
        self.conv_end_var = ctk.StringVar(value="")
        ctk.CTkEntry(
            ts_row, textvariable=self.conv_end_var, placeholder_text="留空至結尾", width=106, height=30, font=make_font(12)
        ).pack(side="left", padx=(0, 12))

        ctk.CTkButton(
            ts_row,
            text="清除時間",
            width=74,
            height=28,
            font=make_font(11),
            fg_color=("#E2E8F0", "#334155"),
            hover_color=("#CBD5E1", "#475569"),
            text_color=("#0F172A", "#E2E8F0"),
            command=self._clear_conv_clip,
        ).pack(side="left", padx=(0, 14))

        self.conv_accurate_var = ctk.BooleanVar(value=False)
        self.conv_accurate_chk = ctk.CTkCheckBox(
            ts_row,
            text="精準裁切（重新編碼）",
            variable=self.conv_accurate_var,
            font=make_font(11),
        )
        self.conv_accurate_chk.pack(side="left")

        # Interactive start/end sliders (enabled when a video with duration is loaded)
        self.conv_slider_frame = ctk.CTkFrame(clip_box, fg_color="transparent")
        self.conv_slider_frame.grid(row=1, column=0, columnspan=2, sticky="ew", padx=12, pady=(2, 10))
        self.conv_slider_frame.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(self.conv_slider_frame, text="起始滑桿", font=make_font(11), text_color=("#64748B", "#94A3B8")).grid(
            row=0, column=0, padx=(0, 8), pady=2, sticky="w"
        )
        self.conv_start_slider = ctk.CTkSlider(
            self.conv_slider_frame, from_=0, to=100, command=self._on_conv_start_slider
        )
        self.conv_start_slider.set(0)
        self.conv_start_slider.grid(row=0, column=1, sticky="ew", pady=2)

        ctk.CTkLabel(self.conv_slider_frame, text="結束滑桿", font=make_font(11), text_color=("#64748B", "#94A3B8")).grid(
            row=1, column=0, padx=(0, 8), pady=2, sticky="w"
        )
        self.conv_end_slider = ctk.CTkSlider(
            self.conv_slider_frame, from_=0, to=100, command=self._on_conv_end_slider
        )
        self.conv_end_slider.set(100)
        self.conv_end_slider.grid(row=1, column=1, sticky="ew", pady=2)
        self.conv_slider_frame.grid_remove()

        ctk.CTkLabel(
            clip_box,
            text="提示：支援「秒數」或「MM:SS / HH:MM:SS」。不勾選精準裁切時會直接複製串流（速度最快，切點對齊關鍵影格）。",
            font=make_font(10),
            text_color=("#64748B", "#94A3B8"),
            anchor="w",
        ).grid(row=2, column=0, columnspan=2, sticky="w", padx=12, pady=(0, 8))

        ctk.CTkLabel(card, text="輸出資料夾", font=make_font(13, "bold")).grid(
            row=4, column=0, padx=16, pady=10, sticky="w"
        )
        out_row = ctk.CTkFrame(card, fg_color="transparent")
        out_row.grid(row=4, column=1, sticky="ew", padx=16, pady=10)
        out_row.grid_columnconfigure(0, weight=1)
        self.conv_out_var = ctk.StringVar(value=self.settings.download_dir)
        ctk.CTkEntry(out_row, textvariable=self.conv_out_var, font=make_font(12), height=34).grid(
            row=0, column=0, sticky="ew", padx=(0, 8)
        )
        ctk.CTkButton(out_row, text="瀏覽...", width=74, height=34, font=make_font(12), command=self._choose_conv_out).grid(
            row=0, column=1
        )

        action_row = ctk.CTkFrame(card, fg_color="transparent")
        action_row.grid(row=5, column=0, columnspan=2, sticky="ew", padx=16, pady=(10, 16))
        self.conv_start_btn = ctk.CTkButton(
            action_row, text="開始裁切", width=130, height=38, font=make_font(13, "bold"), command=self._start_local_convert
        )
        self.conv_start_btn.pack(side="left", padx=(0, 14))
        self.conv_status_label = ctk.CTkLabel(action_row, text="", font=make_font(12), text_color=("#64748B", "#94A3B8"))
        self.conv_status_label.pack(side="left")

        self._update_conv_mode_ui()
        return page

    def _update_conv_mode_ui(self) -> None:
        is_trim = self.conv_mode_var.get() == "裁切影片片段"
        self.conv_start_btn.configure(text="開始裁切" if is_trim else "開始轉檔")
        if is_trim:
            self.conv_accurate_chk.pack(side="left")
        else:
            self.conv_accurate_chk.pack_forget()

    def _clear_conv_clip(self) -> None:
        self.conv_start_var.set("")
        self.conv_end_var.set("")
        if self._conv_video_duration > 0:
            self.conv_start_slider.set(0)
            self.conv_end_slider.set(self._conv_video_duration)

    def _on_conv_start_slider(self, value: float) -> None:
        self.conv_start_var.set(format_duration(float(value)))

    def _on_conv_end_slider(self, value: float) -> None:
        self.conv_end_var.set(format_duration(float(value)))

    def _choose_conv_source(self) -> None:
        path = filedialog.askopenfilename(
            title="選擇要轉檔或裁切的影音檔案",
            filetypes=[("影音檔案", "*.mp4 *.mov *.mkv *.webm *.avi *.m4a *.wav *.mp3"), ("所有檔案", "*.*")],
        )
        if not path:
            return
        self.conv_src_var.set(path)
        self._conv_video_duration = 0.0
        self.conv_meta_label.configure(text="")
        self.conv_slider_frame.grid_remove()

        # Probe video metadata asynchronously to populate duration sliders
        def worker() -> None:
            try:
                from app.vision import probe_video

                info = probe_video(path)
                if info.duration_sec > 0:
                    self.after(0, lambda i=info: self._apply_conv_video_info(i))
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _apply_conv_video_info(self, info) -> None:
        self._conv_video_duration = float(info.duration_sec)
        self.conv_meta_label.configure(
            text=f"片長：{format_duration(info.duration_sec)}  ·  解析度：{info.width}×{info.height}  ·  {info.fps:.1f} fps"
        )
        dur = max(0.5, float(info.duration_sec))
        self.conv_start_slider.configure(from_=0.0, to=dur)
        self.conv_end_slider.configure(from_=0.0, to=dur)
        self.conv_start_slider.set(0.0)
        self.conv_end_slider.set(dur)
        self.conv_start_var.set("00:00")
        self.conv_end_var.set(format_duration(dur))
        self.conv_slider_frame.grid()

    def _choose_conv_out(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.conv_out_var.get() or self.settings.download_dir)
        if chosen:
            self.conv_out_var.set(chosen)

    def _start_local_convert(self) -> None:
        src = self.conv_src_var.get().strip()
        if not src or not os.path.isfile(src):
            messagebox.showwarning("缺少來源檔案", "請先選擇一個有效的影片或音訊檔案。")
            return
        mode_map = {
            "裁切影片片段": "trim",
            "轉成 GIF 動圖": "gif",
            "轉成 MP3 音樂": "mp3",
            "壓縮 MP4 檔案": "mp4_compress",
        }
        target_fmt = mode_map.get(self.conv_mode_var.get(), "trim")

        raw_start = self.conv_start_var.get().strip()
        raw_end = self.conv_end_var.get().strip()
        clip_start = parse_timestamp_to_seconds(raw_start) if raw_start else None
        clip_end = parse_timestamp_to_seconds(raw_end) if raw_end else None

        if raw_start and clip_start is None:
            messagebox.showwarning("時間格式錯誤", "開始時間格式不正確，請輸入秒數或 MM:SS / HH:MM:SS（例如 00:15）。")
            return
        if raw_end and clip_end is None:
            messagebox.showwarning("時間格式錯誤", "結束時間格式不正確，請輸入秒數或 MM:SS / HH:MM:SS（例如 01:05）。")
            return
        if clip_start is not None and clip_end is not None and clip_end <= clip_start:
            messagebox.showwarning("時間範圍錯誤", "結束時間必須大於開始時間。")
            return
        if target_fmt == "trim" and clip_start is None and clip_end is None:
            messagebox.showwarning("請填寫裁切時間", "裁切影片片段時，請至少填寫「開始時間」或「結束時間」。")
            return

        out_dir = self.conv_out_var.get().strip() or self.settings.download_dir
        accurate_cut = bool(self.conv_accurate_var.get())
        self.conv_start_btn.configure(state="disabled", text="處理中...")
        self.conv_status_label.configure(text="FFmpeg 處理中，請稍候...", text_color=("#3B82F6", "#60A5FA"))

        def worker() -> None:
            try:
                from app.converter import convert_local_media

                out_file = convert_local_media(
                    src,
                    target_fmt,
                    out_dir,
                    audio_bitrate=self.settings.default_audio_bitrate,
                    gif_preset=self.settings.default_gif_quality,
                    clip_start=clip_start,
                    clip_end=clip_end,
                    accurate_cut=accurate_cut,
                )
                self.after(0, lambda p=out_file: self._on_local_convert_done(p, None))
            except Exception as exc:
                self.after(0, lambda err=str(exc): self._on_local_convert_done("", err))

        threading.Thread(target=worker, daemon=True).start()

    def _on_local_convert_done(self, out_file: str, error: str | None) -> None:
        self._update_conv_mode_ui()
        self.conv_start_btn.configure(state="normal")
        if error:
            self.conv_status_label.configure(text="處理失敗", text_color=("#EF4444", "#F87171"))
            messagebox.showerror("處理失敗", error)
            return
        self.conv_status_label.configure(text=f"完成：{Path(out_file).name}", text_color=("#10B981", "#34D399"))
        if messagebox.askyesno("處理完成", f"已輸出到：\n{out_file}\n\n要立即打開所在資料夾嗎？"):
            self._open_folder(out_file)

    # ----------------------------------------------------------- Accounts Page
    def _build_accounts_page(self) -> ctk.CTkFrame:
        from app.threads_extractor import LOGIN_SITES

        page = ctk.CTkFrame(self._pages_container, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(2, weight=1)

        header = ctk.CTkFrame(page, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header.grid_columnconfigure(0, weight=1)

        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(title_box, text="帳號登入中心", font=make_font(22, "bold")).pack(anchor="w")
        ctk.CTkLabel(
            title_box,
            text="點擊下方「開啟登入」會打開獨立 Chrome 視窗；登入完直接關閉視窗，程式會自動保存 Cookie 供下載使用！",
            font=make_font(12),
            text_color=("#64748B", "#94A3B8"),
        ).pack(anchor="w", pady=(2, 0))

        btn_box = ctk.CTkFrame(header, fg_color="transparent")
        btn_box.grid(row=0, column=1, sticky="e")
        ctk.CTkButton(
            btn_box,
            text="重新整理",
            width=82,
            height=32,
            font=make_font(12),
            fg_color=("#E2E8F0", "#334155"),
            hover_color=("#CBD5E1", "#475569"),
            text_color=("#0F172A", "#E2E8F0"),
            command=self._refresh_accounts_status,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            btn_box,
            text="清除全部登入",
            width=104,
            height=32,
            font=make_font(12),
            fg_color=("#FEE2E2", "#450A0A"),
            hover_color=("#FECACA", "#7F1D1D"),
            text_color=("#B91C1C", "#FCA5A5"),
            command=self._clear_all_accounts,
        ).pack(side="left")

        tip_bar = ctk.CTkFrame(
            page,
            corner_radius=10,
            fg_color=("#F3E8FF", "#2E1065"),
            border_width=1,
            border_color=("#D8B4FE", "#6B21A8"),
        )
        tip_bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(
            tip_bar,
            text="所有帳號共用本機獨立瀏覽器設定檔，不會動到你平常的 Chrome，也不受新版 Windows Cookie 加密限制。",
            font=make_font(12),
            text_color=("#6B21A8", "#E9D5FF"),
            anchor="w",
        ).pack(fill="x", padx=14, pady=8)

        scroll = ctk.CTkScrollableFrame(page, fg_color="transparent")
        scroll.grid(row=2, column=0, sticky="nsew")
        scroll.grid_columnconfigure(0, weight=1)

        self._account_status_labels: dict[str, ctk.CTkLabel] = {}
        self._account_login_buttons: dict[str, ctk.CTkButton] = {}

        for idx, site in enumerate(LOGIN_SITES):
            key = str(site["key"])
            name = str(site["name"])
            login_url = str(site["url"])
            desc = str(site["desc"])

            card = ctk.CTkFrame(scroll, corner_radius=12, border_width=1, border_color=("#CBD5E1", "#334155"))
            card.grid(row=idx, column=0, sticky="ew", padx=4, pady=5)
            card.grid_columnconfigure(0, weight=1)

            left = ctk.CTkFrame(card, fg_color="transparent")
            left.grid(row=0, column=0, sticky="ew", padx=16, pady=12)

            top_line = ctk.CTkFrame(left, fg_color="transparent")
            top_line.pack(anchor="w")
            ctk.CTkLabel(top_line, text=name, font=make_font(15, "bold")).pack(side="left", padx=(0, 10))
            status_lbl = ctk.CTkLabel(top_line, text="○ 尚未登入", font=make_font(11, "bold"), text_color="#94A3B8")
            status_lbl.pack(side="left")
            self._account_status_labels[key] = status_lbl

            ctk.CTkLabel(
                left,
                text=desc,
                font=make_font(12),
                text_color=("#64748B", "#94A3B8"),
                anchor="w",
            ).pack(anchor="w", pady=(3, 0))

            login_btn = ctk.CTkButton(
                card,
                text="開啟登入",
                width=110,
                height=34,
                font=make_font(12, "bold"),
                command=lambda k=key, n=name, u=login_url: self._launch_account_login(k, n, u),
            )
            login_btn.grid(row=0, column=1, padx=16, pady=12)
            self._account_login_buttons[key] = login_btn

        return page

    def _refresh_accounts_status(self) -> None:
        if not hasattr(self, "_account_status_labels"):
            return
        from app.threads_extractor import get_saved_login_status

        status_map = get_saved_login_status()
        for key, lbl in self._account_status_labels.items():
            if status_map.get(key):
                lbl.configure(text="● 已保存登入狀態", text_color=("#059669", "#34D399"))
            else:
                lbl.configure(text="○ 尚未登入", text_color=("#64748B", "#94A3B8"))

    def _launch_account_login(self, key: str, name: str, login_url: str) -> None:
        btn = self._account_login_buttons.get(key)
        if btn is not None:
            btn.configure(state="disabled", text="登入視窗開啟中...")

        def worker() -> None:
            try:
                from app.threads_extractor import get_auto_cookies_path, open_site_login_browser

                count = open_site_login_browser(login_url)
                cookie_path = str(get_auto_cookies_path())
                self.after(0, lambda: self._on_account_login_done(key, name, count, cookie_path, None))
            except Exception as exc:
                self.after(0, lambda err=str(exc): self._on_account_login_done(key, name, 0, "", err))

        threading.Thread(target=worker, daemon=True).start()

    def _on_account_login_done(self, key: str, name: str, cookie_count: int, cookie_path: str, error: str | None) -> None:
        btn = self._account_login_buttons.get(key)
        if btn is not None:
            btn.configure(state="normal", text="開啟登入")
        if error:
            messagebox.showerror("開啟登入視窗失敗", error)
            return
        if cookie_count > 0 and cookie_path:
            self.settings.cookie_source = "file"
            self.settings.cookie_file = cookie_path
            if hasattr(self, "cookie_file_var"):
                self.cookie_file_var.set(cookie_path)
            if hasattr(self, "cookie_menu"):
                self.cookie_menu.set("指定 cookies.txt 檔案")
                self._toggle_cookie_file_row()
            self.storage.save_settings(self.settings)
        self._refresh_accounts_status()
        messagebox.showinfo(
            "登入狀態已更新",
            f"已完成「{name}」視窗關閉！\n"
            f"已自動匯出並啟用 {cookie_count} 筆登入 Cookie，現在可以直接下載該網站的內容囉！",
        )

    def _clear_all_accounts(self) -> None:
        if not messagebox.askyesno("確認清除", "確定要清除所有已保存的網站登入狀態與獨立瀏覽器資料嗎？"):
            return
        from app.threads_extractor import clear_all_saved_logins

        clear_all_saved_logins()
        if self.settings.cookie_source == "file" and "auto_cookies.txt" in (self.settings.cookie_file or ""):
            self.settings.cookie_source = "none"
            self.settings.cookie_file = ""
            self.storage.save_settings(self.settings)
        self._refresh_accounts_status()
        messagebox.showinfo("已清除", "已清除所有登入狀態。")

    # ----------------------------------------------------------- Settings Page
    def _build_settings_page(self) -> ctk.CTkFrame:
        page = ctk.CTkFrame(self._pages_container, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(page, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(header, text="偏好設定", font=make_font(22, "bold")).pack(anchor="w")

        scroll = ctk.CTkScrollableFrame(page, fg_color="transparent")
        scroll.grid(row=1, column=0, sticky="nsew")
        scroll.grid_columnconfigure(0, weight=1)

        # General settings card
        card = ctk.CTkFrame(scroll, corner_radius=12, border_width=1, border_color=("#CBD5E1", "#334155"))
        card.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(card, text="介面外觀", font=make_font(13, "bold")).grid(
            row=0, column=0, padx=16, pady=10, sticky="w"
        )
        appearance_row = ctk.CTkFrame(card, fg_color="transparent")
        appearance_row.grid(row=0, column=1, padx=16, pady=10, sticky="w")

        self.theme_var = ctk.StringVar(value=self.settings.appearance_mode)
        ctk.CTkSegmentedButton(
            appearance_row,
            values=["Dark", "Light", "System"],
            variable=self.theme_var,
            font=make_font(12),
            command=self._change_appearance_mode,
        ).pack(side="left", padx=(0, 18))

        ctk.CTkLabel(appearance_row, text="文字大小：", font=make_font(12, "bold")).pack(side="left", padx=(0, 6))
        self.font_scale_var = ctk.StringVar(value="大字" if self.settings.font_scale == "large" else "標準")
        ctk.CTkSegmentedButton(
            appearance_row,
            values=["標準", "大字"],
            variable=self.font_scale_var,
            font=make_font(12),
            width=110,
        ).pack(side="left")

        ctk.CTkLabel(card, text="預設下載資料夾", font=make_font(13, "bold")).grid(
            row=1, column=0, padx=16, pady=10, sticky="w"
        )
        dir_row = ctk.CTkFrame(card, fg_color="transparent")
        dir_row.grid(row=1, column=1, sticky="ew", padx=16, pady=10)
        dir_row.grid_columnconfigure(0, weight=1)
        self.settings_dir_var = ctk.StringVar(value=self.settings.download_dir)
        ctk.CTkEntry(dir_row, textvariable=self.settings_dir_var, font=make_font(12), height=32).grid(
            row=0, column=0, sticky="ew", padx=(0, 8)
        )
        ctk.CTkButton(dir_row, text="瀏覽...", width=72, height=32, font=make_font(12), command=self._choose_settings_dir).grid(
            row=0, column=1
        )

        ctk.CTkLabel(card, text="同時下載數", font=make_font(13, "bold")).grid(
            row=2, column=0, padx=16, pady=10, sticky="w"
        )
        self.concurrent_var = ctk.StringVar(value=str(self.settings.max_concurrent))
        ctk.CTkSegmentedButton(
            card,
            values=["1", "2", "3"],
            variable=self.concurrent_var,
            font=make_font(12),
            width=150,
        ).grid(row=2, column=1, padx=16, pady=10, sticky="w")

        ctk.CTkLabel(card, text="檔案命名規則", font=make_font(13, "bold")).grid(
            row=3, column=0, padx=16, pady=10, sticky="w"
        )
        self.filename_menu = ctk.CTkOptionMenu(
            card,
            values=[lbl for lbl, _, _ in FILENAME_TEMPLATE_OPTIONS],
            font=make_font(12),
            dropdown_font=make_font(12),
            width=220,
        )
        cur_fn_lbl = next(
            (lbl for lbl, key, _ in FILENAME_TEMPLATE_OPTIONS if key == self.settings.filename_template),
            FILENAME_TEMPLATE_OPTIONS[0][0],
        )
        self.filename_menu.set(cur_fn_lbl)
        self.filename_menu.grid(row=3, column=1, padx=16, pady=10, sticky="w")

        ctk.CTkLabel(card, text="播放清單解析上限", font=make_font(13, "bold")).grid(
            row=4, column=0, padx=16, pady=10, sticky="w"
        )
        self.playlist_limit_var = ctk.StringVar(value=str(self.settings.playlist_limit))
        ctk.CTkEntry(card, textvariable=self.playlist_limit_var, width=100, font=make_font(12), height=32).grid(
            row=4, column=1, padx=16, pady=10, sticky="w"
        )

        # Switches
        self.embed_meta_var = ctk.BooleanVar(value=self.settings.embed_metadata)
        ctk.CTkSwitch(
            card, text="內嵌影音標題與中繼資料（需 FFmpeg）", variable=self.embed_meta_var, font=make_font(12)
        ).grid(row=5, column=0, columnspan=2, padx=16, pady=6, sticky="w")

        self.embed_thumb_var = ctk.BooleanVar(value=self.settings.embed_thumbnail)
        ctk.CTkSwitch(
            card, text="預設內嵌封面縮圖（MP3 專輯封面／MP4 縮圖，需 FFmpeg）", variable=self.embed_thumb_var, font=make_font(12)
        ).grid(row=6, column=0, columnspan=2, padx=16, pady=6, sticky="w")

        self.auto_sub_var = ctk.BooleanVar(value=self.settings.auto_subtitles)
        ctk.CTkSwitch(
            card, text="找不到手動字幕時，自動抓取代用自動生成字幕", variable=self.auto_sub_var, font=make_font(12)
        ).grid(row=7, column=0, columnspan=2, padx=16, pady=6, sticky="w")

        self.auto_open_var = ctk.BooleanVar(value=self.settings.open_folder_on_complete)
        ctk.CTkSwitch(
            card, text="下載完成後自動開啟所在資料夾", variable=self.auto_open_var, font=make_font(12)
        ).grid(row=8, column=0, columnspan=2, padx=16, pady=6, sticky="w")

        self.split_folders_var = ctk.BooleanVar(value=self.settings.split_format_folders)
        ctk.CTkSwitch(
            card, text="依格式自動分類到 mp4 與 mp3 子資料夾", variable=self.split_folders_var, font=make_font(12)
        ).grid(row=9, column=0, columnspan=2, padx=16, pady=5, sticky="w")

        self.auto_clip_var = ctk.BooleanVar(value=self.settings.auto_detect_clipboard)
        ctk.CTkSwitch(
            card, text="切換回程式時自動偵測剪貼簿中的新網址", variable=self.auto_clip_var, font=make_font(12)
        ).grid(row=10, column=0, columnspan=2, padx=16, pady=5, sticky="w")

        self.notify_done_var = ctk.BooleanVar(value=self.settings.notify_on_complete)
        ctk.CTkSwitch(
            card, text="下載完成時在右下角顯示系統通知", variable=self.notify_done_var, font=make_font(12)
        ).grid(row=11, column=0, columnspan=2, padx=16, pady=5, sticky="w")

        self.playlist_sub_var = ctk.BooleanVar(value=self.settings.playlist_subfolder)
        ctk.CTkSwitch(
            card, text="下載播放清單時自動建立清單名稱子資料夾", variable=self.playlist_sub_var, font=make_font(12)
        ).grid(row=12, column=0, columnspan=2, padx=16, pady=5, sticky="w")

        ctk.CTkLabel(card, text="按下右上角 X 時", font=make_font(13, "bold")).grid(
            row=13, column=0, padx=16, pady=(10, 6), sticky="w"
        )
        close_action_labels = {
            "ask": "有下載中就詢問",
            "minimize": "縮小到工作列繼續下載",
            "exit": "直接完全關閉",
        }
        self._close_action_map = {v: k for k, v in close_action_labels.items()}
        self.close_action_menu = ctk.CTkOptionMenu(
            card,
            values=list(close_action_labels.values()),
            font=make_font(12),
            dropdown_font=make_font(12),
            width=220,
        )
        self.close_action_menu.set(close_action_labels.get(self.settings.close_action, "有下載中就詢問"))
        self.close_action_menu.grid(row=13, column=1, padx=16, pady=(10, 6), sticky="w")

        ctk.CTkLabel(card, text="GIF 動圖畫質", font=make_font(13, "bold")).grid(
            row=14, column=0, padx=16, pady=6, sticky="w"
        )
        self.gif_quality_menu = ctk.CTkOptionMenu(
            card,
            values=[lbl for lbl, _, _, _ in GIF_QUALITY_OPTIONS],
            font=make_font(12),
            dropdown_font=make_font(12),
            width=220,
        )
        cur_gif_lbl = next(
            (lbl for lbl, key, _, _ in GIF_QUALITY_OPTIONS if key == self.settings.default_gif_quality),
            GIF_QUALITY_OPTIONS[1][0],
        )
        self.gif_quality_menu.set(cur_gif_lbl)
        self.gif_quality_menu.grid(row=14, column=1, padx=16, pady=6, sticky="w")

        ctk.CTkLabel(card, text="下載速度上限", font=make_font(13, "bold")).grid(
            row=15, column=0, padx=16, pady=6, sticky="w"
        )
        self.rate_limit_menu = ctk.CTkOptionMenu(
            card,
            values=[lbl for lbl, _ in RATE_LIMIT_OPTIONS],
            font=make_font(12),
            dropdown_font=make_font(12),
            width=220,
        )
        cur_rate_lbl = next(
            (lbl for lbl, bps in RATE_LIMIT_OPTIONS if bps == self.settings.rate_limit_bps),
            RATE_LIMIT_OPTIONS[0][0],
        )
        self.rate_limit_menu.set(cur_rate_lbl)
        self.rate_limit_menu.grid(row=15, column=1, padx=16, pady=6, sticky="w")

        # Cookie section
        ctk.CTkLabel(card, text="登入 Cookie 來源", font=make_font(13, "bold")).grid(
            row=16, column=0, padx=16, pady=(12, 6), sticky="w"
        )
        self.cookie_menu = ctk.CTkOptionMenu(
            card,
            values=[lbl for lbl, _ in COOKIE_SOURCE_OPTIONS],
            font=make_font(12),
            dropdown_font=make_font(12),
            width=220,
            command=self._on_cookie_source_changed,
        )
        cur_cookie_lbl = next(
            (lbl for lbl, val in COOKIE_SOURCE_OPTIONS if val == self.settings.cookie_source),
            COOKIE_SOURCE_OPTIONS[0][0],
        )
        self.cookie_menu.set(cur_cookie_lbl)
        self.cookie_menu.grid(row=16, column=1, padx=16, pady=(12, 6), sticky="w")

        self.cookie_file_row = ctk.CTkFrame(card, fg_color="transparent")
        self.cookie_file_row.grid(row=17, column=1, sticky="ew", padx=16, pady=(0, 8))
        self.cookie_file_row.grid_columnconfigure(0, weight=1)
        self.cookie_file_var = ctk.StringVar(value=self.settings.cookie_file)
        ctk.CTkEntry(
            self.cookie_file_row,
            textvariable=self.cookie_file_var,
            placeholder_text="選擇 cookies.txt 路徑...",
            font=make_font(11),
            height=30,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ctk.CTkButton(
            self.cookie_file_row,
            text="選擇...",
            width=66,
            height=30,
            font=make_font(11),
            command=self._choose_cookie_file,
        ).grid(row=0, column=1)
        self._toggle_cookie_file_row()

        ctk.CTkLabel(
            card,
            text="※ 一般公開影片不用改這個選項！只有遇到需要登入才能看的影片才需要使用。",
            font=make_font(11),
            text_color=("#64748B", "#94A3B8"),
            anchor="w",
        ).grid(row=18, column=0, columnspan=2, padx=16, pady=(0, 8), sticky="w")

        save_row = ctk.CTkFrame(card, fg_color="transparent")
        save_row.grid(row=19, column=0, columnspan=2, padx=16, pady=(8, 16), sticky="w")
        ctk.CTkButton(
            save_row,
            text="儲存設定",
            width=120,
            height=36,
            font=make_font(13, "bold"),
            command=self._save_settings_from_ui,
        ).pack(side="left", padx=(0, 12))
        ctk.CTkButton(
            save_row,
            text="建立桌面捷徑",
            width=126,
            height=36,
            font=make_font(12),
            fg_color=("#E2E8F0", "#334155"),
            hover_color=("#CBD5E1", "#475569"),
            text_color=("#0F172A", "#E2E8F0"),
            command=self._on_create_shortcut_clicked,
        ).pack(side="left", padx=(0, 12))
        ctk.CTkButton(
            save_row,
            text="登入 Threads（一次性）",
            width=165,
            height=36,
            font=make_font(12),
            fg_color=("#F3E8FF", "#3B0764"),
            hover_color=("#E9D5FF", "#581C87"),
            text_color=("#7E22CE", "#E9D5FF"),
            command=self._on_threads_login_clicked,
        ).pack(side="left")

        # FFmpeg card
        ff_card = ctk.CTkFrame(scroll, corner_radius=12, border_width=1, border_color=("#CBD5E1", "#334155"))
        ff_card.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        self.settings_ffmpeg_title = ctk.CTkLabel(ff_card, text="FFmpeg 狀態", font=make_font(14, "bold"))
        self.settings_ffmpeg_title.pack(anchor="w", padx=16, pady=(12, 4))
        self.settings_ffmpeg_desc = ctk.CTkLabel(
            ff_card,
            text="",
            font=make_font(12),
            text_color=("#475569", "#94A3B8"),
            justify="left",
            wraplength=680,
        )
        self.settings_ffmpeg_desc.pack(anchor="w", padx=16, pady=(0, 14))

        # yt-dlp engine card
        eng_card = ctk.CTkFrame(scroll, corner_radius=12, border_width=1, border_color=("#CBD5E1", "#334155"))
        eng_card.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        eng_card.grid_columnconfigure(0, weight=1)

        eng_top = ctk.CTkFrame(eng_card, fg_color="transparent")
        eng_top.grid(row=0, column=0, sticky="ew", padx=16, pady=12)
        eng_top.grid_columnconfigure(0, weight=1)

        self.ytdlp_version_label = ctk.CTkLabel(
            eng_top,
            text="下載核心 yt-dlp 版本：讀取中...",
            font=make_font(13, "bold"),
            anchor="w",
        )
        self.ytdlp_version_label.grid(row=0, column=0, sticky="w")

        self.update_ytdlp_btn = ctk.CTkButton(
            eng_top,
            text="更新 yt-dlp",
            width=110,
            height=32,
            font=make_font(12),
            command=self._update_ytdlp,
        )
        self.update_ytdlp_btn.grid(row=0, column=1, sticky="e")

        return page

    # ------------------------------------------------------------ UI Actions
    def _ensure_subfolders_quietly(self, base_dir: str) -> None:
        try:
            ensure_media_subfolders(base_dir)
        except OSError:
            pass

    def _prompt_first_run_download_dir(self) -> None:
        """Ask the user where to store downloads on first launch and create mp4/mp3 folders."""
        dialog = ctk.CTkToplevel(self)
        dialog.title(f"歡迎使用 {APP_DISPLAY_NAME}")
        dialog.geometry("540x285")
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()
        if self._icon_path is not None:
            dialog.after(200, lambda p=str(self._icon_path): self._safe_set_icon(dialog, p))

        # Center over main window
        self.update_idletasks()
        x = self.winfo_x() + (self.winfo_width() - 540) // 2
        y = self.winfo_y() + (self.winfo_height() - 285) // 2
        dialog.geometry(f"+{max(0, x)}+{max(0, y)}")

        path_var = ctk.StringVar(value=self.settings.download_dir)
        shortcut_var = ctk.BooleanVar(value=True)

        body = ctk.CTkFrame(dialog, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=24, pady=20)

        ctk.CTkLabel(body, text="請先選擇預設下載資料夾", font=make_font(18, "bold"), anchor="w").pack(fill="x")
        ctk.CTkLabel(
            body,
            text="程式會自動在該資料夾內建立「mp4」與「mp3」兩個子資料夾來分類存放。\n之後隨時可以在主畫面或「偏好設定」中更改位置。",
            font=make_font(12),
            text_color=("#64748B", "#94A3B8"),
            anchor="w",
            justify="left",
        ).pack(fill="x", pady=(6, 16))

        row = ctk.CTkFrame(body, fg_color="transparent")
        row.pack(fill="x", pady=(0, 18))
        row.grid_columnconfigure(0, weight=1)
        ctk.CTkEntry(row, textvariable=path_var, font=make_font(12), height=36).grid(
            row=0, column=0, sticky="ew", padx=(0, 8)
        )

        def browse() -> None:
            chosen = filedialog.askdirectory(parent=dialog, initialdir=path_var.get() or str(Path.home()))
            if chosen:
                path_var.set(chosen)

        ctk.CTkButton(
            row,
            text="瀏覽...",
            width=80,
            height=36,
            font=make_font(12),
            fg_color=("#E2E8F0", "#334155"),
            hover_color=("#CBD5E1", "#475569"),
            text_color=("#0F172A", "#E2E8F0"),
            command=browse,
        ).grid(row=0, column=1)

        ctk.CTkCheckBox(
            body,
            text="同時在桌面建立捷徑（以後直接點桌面圖示就能開）",
            variable=shortcut_var,
            font=make_font(12),
        ).pack(anchor="w", pady=(0, 14))

        def confirm() -> None:
            chosen = path_var.get().strip() or self.settings.download_dir
            self.settings.download_dir = chosen
            self.settings.first_run_done = True
            self.output_dir_var.set(chosen)
            self.settings_dir_var.set(chosen)
            if self.settings.split_format_folders:
                self._ensure_subfolders_quietly(chosen)
            self.storage.save_settings(self.settings)
            if shortcut_var.get():
                threading.Thread(target=create_desktop_shortcut, daemon=True).start()
            dialog.destroy()
            if not self.settings.guide_seen:
                self.after(150, self._open_guide_dialog)

        ctk.CTkButton(
            body,
            text="確定並看教學",
            height=38,
            font=make_font(13, "bold"),
            command=confirm,
        ).pack(anchor="e")

        dialog.protocol("WM_DELETE_WINDOW", confirm)

    def _open_guide_dialog(self) -> None:
        """Show a friendly, large-font 4-step walkthrough for beginners."""
        steps = [
            (
                "步驟 1：先複製影片網址",
                "在 YouTube、Facebook、Instagram 等網站打開你想存下來的影片。\n\n"
                "① 用滑鼠點一下瀏覽器最上方的「網址列」（會整條變藍色）。\n"
                "② 按鍵盤 Ctrl + C，或是按滑鼠右鍵選「複製」。",
                "小技巧：網址通常是 https:// 開頭的一長串文字。",
            ),
            (
                "步驟 2：回到這裡貼上，選擇要影片還是音樂",
                "① 點主畫面上方的「貼上剪貼簿」按鈕，網址就會自動填進去。\n"
                "② 選擇想要的格式：\n"
                "   • 想看畫面 → 勾選「MP4（影片）」\n"
                "   • 只想聽聲音／唱歌 → 勾選「MP3（音樂）」\n"
                "   • 兩個都想要 → 兩個都打勾也可以！",
                "小技巧：預設畫質／音質已經幫你調好了，直接用就很清楚。",
            ),
            (
                "步驟 3：按下「加入下載」開始存檔",
                "① 點右下角藍色的「加入下載」按鈕。\n"
                "② 畫面會自動切到「下載佇列」，可以看到進度條慢慢跑滿。\n"
                "③ 等到右邊變成綠色的「已完成」，就代表下載成功囉！",
                "小技巧：如果網路斷掉顯示「失敗」，按右邊的「重試」就可以了。",
            ),
            (
                "步驟 4：下載完要到哪裡找？",
                "下載完成的檔案會自動幫你分好資料夾：\n"
                "   • 影片都在下載資料夾裡的「mp4」資料夾\n"
                "   • 音樂都在下載資料夾裡的「mp3」資料夾\n\n"
                "你也可以直接按下載紀錄上的「開啟檔案」播放，或按「資料夾」直接打開！",
                "忘記怎麼操作沒關係，隨時點左邊藍色的「使用教學」就能再看一次！",
            ),
        ]

        dialog = ctk.CTkToplevel(self)
        dialog.title(f"使用教學 - {APP_DISPLAY_NAME}")
        dialog.geometry("590x360")
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()
        if self._icon_path is not None:
            dialog.after(200, lambda p=str(self._icon_path): self._safe_set_icon(dialog, p))

        self.update_idletasks()
        x = self.winfo_x() + (self.winfo_width() - 590) // 2
        y = self.winfo_y() + (self.winfo_height() - 360) // 2
        dialog.geometry(f"+{max(0, x)}+{max(0, y)}")

        state = {"idx": 0}

        container = ctk.CTkFrame(dialog, fg_color="transparent")
        container.pack(fill="both", expand=True, padx=26, pady=22)
        container.grid_columnconfigure(0, weight=1)
        container.grid_rowconfigure(2, weight=1)

        progress_label = ctk.CTkLabel(
            container,
            text="",
            font=make_font(12, "bold"),
            text_color=("#2563EB", "#60A5FA"),
            anchor="w",
        )
        progress_label.grid(row=0, column=0, sticky="w")

        title_label = ctk.CTkLabel(
            container,
            text="",
            font=make_font(20, "bold"),
            anchor="w",
        )
        title_label.grid(row=1, column=0, sticky="w", pady=(6, 12))

        body_card = ctk.CTkFrame(container, corner_radius=10, fg_color=("#F1F5F9", "#1E293B"))
        body_card.grid(row=2, column=0, sticky="nsew")

        desc_label = ctk.CTkLabel(
            body_card,
            text="",
            font=make_font(14),
            justify="left",
            anchor="nw",
            wraplength=505,
        )
        desc_label.pack(fill="both", expand=True, padx=18, pady=(16, 8))

        tip_label = ctk.CTkLabel(
            body_card,
            text="",
            font=make_font(12),
            text_color=("#059669", "#34D399"),
            justify="left",
            anchor="w",
            wraplength=505,
        )
        tip_label.pack(fill="x", padx=18, pady=(0, 14))

        nav_row = ctk.CTkFrame(container, fg_color="transparent")
        nav_row.grid(row=3, column=0, sticky="ew", pady=(16, 0))
        nav_row.grid_columnconfigure(1, weight=1)

        prev_btn = ctk.CTkButton(
            nav_row,
            text="上一步",
            width=96,
            height=36,
            font=make_font(13),
            fg_color=("#E2E8F0", "#334155"),
            hover_color=("#CBD5E1", "#475569"),
            text_color=("#0F172A", "#E2E8F0"),
        )
        prev_btn.grid(row=0, column=0, sticky="w")

        next_btn = ctk.CTkButton(
            nav_row,
            text="下一步",
            width=120,
            height=36,
            font=make_font(13, "bold"),
        )
        next_btn.grid(row=0, column=2, sticky="e")

        def close_guide() -> None:
            self.settings.guide_seen = True
            self.storage.save_settings(self.settings)
            dialog.destroy()

        def render() -> None:
            i = state["idx"]
            title, desc, tip = steps[i]
            progress_label.configure(text=f"新手教學   第 {i + 1} / {len(steps)} 步")
            title_label.configure(text=title)
            desc_label.configure(text=desc)
            tip_label.configure(text=tip)
            prev_btn.configure(state="normal" if i > 0 else "disabled")
            if i == len(steps) - 1:
                next_btn.configure(text="我學會了！")
            else:
                next_btn.configure(text="下一步")

        def go_prev() -> None:
            if state["idx"] > 0:
                state["idx"] -= 1
                render()

        def go_next() -> None:
            if state["idx"] < len(steps) - 1:
                state["idx"] += 1
                render()
            else:
                close_guide()

        prev_btn.configure(command=go_prev)
        next_btn.configure(command=go_next)
        dialog.protocol("WM_DELETE_WINDOW", close_guide)
        render()

    def _selected_quality_code(self, fmt: str) -> str:
        if fmt == "mp3":
            label = self.mp3_quality_menu.get()
            options = AUDIO_BITRATE_OPTIONS
        else:
            label = self.mp4_quality_menu.get()
            options = VIDEO_QUALITY_OPTIONS
        return next((val for lbl, val in options if lbl == label), options[0][1])

    def _resolve_task_output_dir(self, base_dir: str, fmt: str) -> str:
        if self.settings.split_format_folders:
            mp4_dir, mp3_dir, gif_dir = ensure_media_subfolders(base_dir)
            if fmt == "mp3":
                return str(mp3_dir)
            if fmt == "gif":
                return str(gif_dir)
            return str(mp4_dir)
        Path(base_dir).mkdir(parents=True, exist_ok=True)
        return base_dir

    def _selected_sub_lang_code(self) -> str:
        label = self.sub_lang_menu.get()
        return next((code for lbl, code in SUBTITLE_LANG_OPTIONS if lbl == label), SUBTITLE_LANG_OPTIONS[0][1])

    def _selected_filename_key(self) -> str:
        label = self.filename_menu.get()
        return next((key for lbl, key, _ in FILENAME_TEMPLATE_OPTIONS if lbl == label), "title_id")

    def _selected_cookie_source(self) -> str:
        label = self.cookie_menu.get()
        return next((val for lbl, val in COOKIE_SOURCE_OPTIONS if lbl == label), "none")

    def _on_cookie_source_changed(self, _value: str) -> None:
        self._toggle_cookie_file_row()

    def _toggle_cookie_file_row(self) -> None:
        if self._selected_cookie_source() == "file":
            self.cookie_file_row.grid()
        else:
            self.cookie_file_row.grid_remove()

    def _choose_cookie_file(self) -> None:
        path = filedialog.askopenfilename(
            title="選擇 cookies.txt 檔案",
            filetypes=[("Cookies 文字檔", "*.txt"), ("所有檔案", "*.*")],
        )
        if path:
            self.cookie_file_var.set(path)

    def _on_window_focus_in(self, event) -> None:
        if event.widget is not self:
            return
        if not self.settings.auto_detect_clipboard:
            return
        try:
            text = self.clipboard_get().strip()
        except Exception:
            return
        if not text or text == self._last_seen_clipboard:
            return
        self._last_seen_clipboard = text
        urls = extract_urls_from_text(text)
        if not urls:
            return
        candidate = urls[0]
        existing = extract_urls_from_text(self.url_textbox.get("1.0", "end"))
        if candidate in existing:
            return
        self._detected_clip_url = candidate
        short = candidate if len(candidate) <= 58 else candidate[:55] + "..."
        self.clip_banner_label.configure(text=f"偵測到剪貼簿新網址：{short}")
        self.clip_banner.grid()

    def _apply_detected_clipboard(self) -> None:
        url = self._detected_clip_url
        if url:
            current = self.url_textbox.get("1.0", "end").strip()
            if current:
                self.url_textbox.insert("end", "\n" + url)
            else:
                self.url_textbox.insert("1.0", url)
        self._dismiss_clip_banner()

    def _dismiss_clip_banner(self) -> None:
        self._detected_clip_url = ""
        self.clip_banner.grid_remove()

    def _on_create_shortcut_clicked(self) -> None:
        ok, msg = create_desktop_shortcut()
        if ok:
            messagebox.showinfo("完成", msg)
        else:
            messagebox.showerror("建立失敗", msg)

    def _on_threads_login_clicked(self) -> None:
        messagebox.showinfo(
            "登入 Threads",
            "即將開啟一個獨立的 Chrome 視窗。\n\n"
            "請在視窗中登入你的 Threads 帳號，登入完成後直接關閉該瀏覽器視窗即可。\n"
            "以後貼上需要登入的 Threads 貼文也能直接抓取！",
        )

        def worker() -> None:
            try:
                from app.threads_extractor import open_threads_login_browser

                open_threads_login_browser()
            except Exception as exc:
                self.after(0, lambda err=str(exc): messagebox.showerror("開啟登入視窗失敗", err))

        threading.Thread(target=worker, daemon=True).start()

    def _paste_clipboard(self) -> None:
        try:
            text = self.clipboard_get().strip()
        except Exception:
            return
        if not text:
            return
        current = self.url_textbox.get("1.0", "end").strip()
        if current:
            self.url_textbox.insert("end", "\n" + text)
        else:
            self.url_textbox.insert("1.0", text)

    def _clear_url_input(self) -> None:
        self.url_textbox.delete("1.0", "end")
        self._preview_data = None
        self._playlist_vars = []
        self.preview_status_label.configure(text="")
        self._show_empty_preview()

    def _choose_download_dir(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.output_dir_var.get() or str(Path.home()))
        if chosen:
            self.output_dir_var.set(chosen)
            self.settings.download_dir = chosen
            self.settings_dir_var.set(chosen)
            if self.settings.split_format_folders:
                self._ensure_subfolders_quietly(chosen)
            self.storage.save_settings(self.settings)

    def _choose_settings_dir(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.settings_dir_var.get() or str(Path.home()))
        if chosen:
            self.settings_dir_var.set(chosen)

    def _change_appearance_mode(self, mode: str) -> None:
        ctk.set_appearance_mode(mode)
        self.settings.appearance_mode = mode
        self.storage.save_settings(self.settings)

    def _save_settings_from_ui(self) -> None:
        self.settings.download_dir = self.settings_dir_var.get().strip() or self.settings.download_dir
        self.output_dir_var.set(self.settings.download_dir)
        try:
            self.settings.max_concurrent = max(1, min(3, int(self.concurrent_var.get())))
        except ValueError:
            self.settings.max_concurrent = 2
        self.download_manager.set_max_workers(self.settings.max_concurrent)

        self.settings.filename_template = self._selected_filename_key()
        try:
            limit = int(self.playlist_limit_var.get().strip())
            self.settings.playlist_limit = max(1, min(500, limit))
        except ValueError:
            self.settings.playlist_limit = 50
            self.playlist_limit_var.set("50")
        self.settings.embed_metadata = self.embed_meta_var.get()
        self.settings.embed_thumbnail = self.embed_thumb_var.get()
        self.dl_thumb_var.set(self.settings.embed_thumbnail)
        self.settings.auto_subtitles = self.auto_sub_var.get()
        self.settings.open_folder_on_complete = self.auto_open_var.get()
        self.settings.split_format_folders = self.split_folders_var.get()
        self.settings.auto_detect_clipboard = self.auto_clip_var.get()
        self.settings.notify_on_complete = self.notify_done_var.get()
        self.settings.playlist_subfolder = self.playlist_sub_var.get()
        self.settings.close_action = self._close_action_map.get(self.close_action_menu.get(), "ask")
        gif_lbl = self.gif_quality_menu.get()
        self.settings.default_gif_quality = next(
            (key for lbl, key, _, _ in GIF_QUALITY_OPTIONS if lbl == gif_lbl), "medium"
        )
        rate_lbl = self.rate_limit_menu.get()
        self.settings.rate_limit_bps = next((bps for lbl, bps in RATE_LIMIT_OPTIONS if lbl == rate_lbl), 0)
        old_scale = self.settings.font_scale
        self.settings.font_scale = "large" if self.font_scale_var.get() == "大字" else "normal"
        if self.settings.split_format_folders:
            self._ensure_subfolders_quietly(self.settings.download_dir)
        self.settings.cookie_source = self._selected_cookie_source()
        self.settings.cookie_file = self.cookie_file_var.get().strip()
        self.storage.save_settings(self.settings)
        if old_scale != self.settings.font_scale:
            messagebox.showinfo("已儲存", "偏好設定已更新！\n「文字大小」會在下次重新開啟程式後完整套用。")
        else:
            messagebox.showinfo("已儲存", "偏好設定已更新並立即生效。")

    def _refresh_ffmpeg_status(self) -> None:
        available = has_ffmpeg()
        if available:
            self.ffmpeg_status_label.configure(text="● FFmpeg 已就緒", text_color=("#059669", "#34D399"))
            self.ffmpeg_hint_label.configure(text="支援高畫質 MP4 合併與 MP3 轉檔")
            if hasattr(self, "settings_ffmpeg_title"):
                self.settings_ffmpeg_title.configure(
                    text="FFmpeg 狀態：已就緒", text_color=("#059669", "#34D399")
                )
                self.settings_ffmpeg_desc.configure(
                    text="已成功偵測到 FFmpeg，可完整支援 1080p/4K MP4 影音合併、MP3 轉檔、字幕轉換與內嵌封面。"
                )
        else:
            self.ffmpeg_status_label.configure(text="● 未偵測到 FFmpeg", text_color=("#D97706", "#FBBF24"))
            self.ffmpeg_hint_label.configure(text="MP3 轉檔與高畫質合併需 FFmpeg")
            if hasattr(self, "settings_ffmpeg_title"):
                self.settings_ffmpeg_title.configure(
                    text="FFmpeg 狀態：未偵測到", text_color=("#D97706", "#FBBF24")
                )
                self.settings_ffmpeg_desc.configure(
                    text=(
                        "尚未偵測到 ffmpeg.exe。沒有 FFmpeg 時仍可下載部分單一檔案 MP4，"
                        "但無法轉檔為 MP3 或合併 1080p 以上高畫質影音。\n"
                        "解決方式：將 ffmpeg.exe 放入程式資料夾下的 ffmpeg\\bin\\ 目錄，或加入系統 PATH。"
                    )
                )

    def _refresh_ytdlp_version(self) -> None:
        if hasattr(self, "ytdlp_version_label"):
            self.ytdlp_version_label.configure(text=f"下載核心 yt-dlp 版本：{get_ytdlp_version()}")

    def _update_ytdlp(self) -> None:
        self.update_ytdlp_btn.configure(state="disabled", text="檢查中...")
        current_ver = get_ytdlp_version()

        def worker() -> None:
            latest_tag, release_url = check_latest_ytdlp_release()
            if is_frozen():
                self.after(0, lambda: self._on_ytdlp_checked_frozen(current_ver, latest_tag, release_url))
                return
            try:
                proc = subprocess.run(
                    [sys.executable, "-m", "pip", "install", "-U", "yt-dlp"],
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                ok = proc.returncode == 0
                msg = (proc.stdout or proc.stderr or "").strip()[-400:]
            except Exception as exc:
                ok = False
                msg = str(exc)
            self.after(0, lambda: self._on_ytdlp_updated(ok, msg))

        threading.Thread(target=worker, daemon=True).start()

    def _on_ytdlp_checked_frozen(self, current_ver: str, latest_tag: str | None, release_url: str | None) -> None:
        self.update_ytdlp_btn.configure(state="normal", text="更新 yt-dlp")
        if not latest_tag:
            messagebox.showwarning("無法檢查更新", "目前無法連線到 GitHub 查詢最新版本，請確認網路連線。")
            return
        if latest_tag.strip() == current_ver.strip():
            messagebox.showinfo("已是最新版本", f"目前的下載核心 yt-dlp（{current_ver}）已經是最新版囉！")
            return
        if messagebox.askyesno(
            "發現新版本",
            f"目前版本：{current_ver}\n最新版本：{latest_tag}\n\n"
            "免安裝版需重新打包更新核心，是否開啟官方發布頁面查看更新？",
        ):
            webbrowser.open(release_url or "https://github.com/yt-dlp/yt-dlp/releases/latest")

    def _on_ytdlp_updated(self, ok: bool, detail: str) -> None:
        self.update_ytdlp_btn.configure(state="normal", text="更新 yt-dlp")
        self._refresh_ytdlp_version()
        if ok:
            messagebox.showinfo("更新完成", "yt-dlp 已更新至最新版本，建議重新啟動程式以載入新版核心。")
        else:
            messagebox.showerror("更新失敗", f"無法更新 yt-dlp：\n{detail}")

    # ------------------------------------------------------------ Preview Flow
    def _start_preview_fetch(self) -> None:
        if self._is_fetching_preview:
            return
        urls = extract_urls_from_text(self.url_textbox.get("1.0", "end"))
        if not urls:
            messagebox.showwarning("缺少連結", "請先貼上至少一個有效的網址（http:// 或 https://）。")
            return
        target_url = urls[0]
        self._is_fetching_preview = True
        self.preview_btn.configure(state="disabled", text="解析中...")
        if len(urls) > 1:
            self.preview_status_label.configure(text=f"已偵測到 {len(urls)} 個連結，正在預覽第 1 個...")
        else:
            self.preview_status_label.configure(text="正在取得影音資訊...")

        def worker() -> None:
            try:
                preview = fetch_media_preview(target_url, playlist_limit=self.settings.playlist_limit)
                self.after(0, lambda p=preview: self._on_preview_success(p))
            except Exception as exc:
                self.after(0, lambda err=str(exc): self._on_preview_error(err))

        threading.Thread(target=worker, daemon=True).start()

    def _on_preview_success(self, preview: MediaPreview) -> None:
        self._is_fetching_preview = False
        self.preview_btn.configure(state="normal", text="解析預覽")
        self._preview_data = preview
        self.preview_status_label.configure(text="解析完成")

        if preview.is_playlist:
            self._show_playlist_preview(preview)
            return

        self._show_single_preview(preview)
        if preview.thumbnail_url:
            def load_thumb() -> None:
                img = fetch_thumbnail_image(preview.thumbnail_url, max_size=(260, 146))
                if img is not None:
                    self.after(0, lambda im=img: self._apply_thumbnail(im))

            threading.Thread(target=load_thumb, daemon=True).start()

    def _apply_thumbnail(self, img) -> None:
        if not hasattr(self, "_preview_thumb_label") or not self._preview_thumb_label.winfo_exists():
            return
        ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=img.size)
        self._preview_thumb_ref = ctk_img
        self._preview_thumb_label.configure(image=ctk_img, text="")

    def _on_preview_error(self, error_text: str) -> None:
        self._is_fetching_preview = False
        self.preview_btn.configure(state="normal", text="解析預覽")
        self.preview_status_label.configure(text="解析失敗")
        messagebox.showerror("解析失敗", f"無法取得該連結的影音資訊：\n{error_text[:300]}")

    # ----------------------------------------------------------- Download Flow
    def _make_task(
        self,
        url: str,
        title: str,
        duration: int | None,
        fmt: str,
        quality: str,
        output_dir: str,
        clip_start: float | None = None,
        clip_end: float | None = None,
    ) -> DownloadTask:
        return DownloadTask(
            url=url,
            title=title or url,
            duration=duration,
            fmt=fmt,
            quality=quality,
            output_dir=output_dir,
            filename_template=self.settings.filename_template,
            embed_metadata=self.settings.embed_metadata,
            embed_thumbnail=self.dl_thumb_var.get(),
            download_subtitles=(fmt == "mp4" and self.dl_sub_var.get()),
            subtitle_langs=self._selected_sub_lang_code(),
            auto_subtitles=self.settings.auto_subtitles,
            cookie_source=self.settings.cookie_source,
            cookie_file=self.settings.cookie_file,
            clip_start=clip_start,
            clip_end=clip_end,
            gif_preset=self.settings.default_gif_quality,
            rate_limit_bps=self.settings.rate_limit_bps,
        )

    def _find_existing_download(self, url: str, fmt: str) -> HistoryItem | None:
        for item in self.storage.load_history():
            if item.status == "completed" and item.url == url and item.fmt == fmt:
                if item.file_path and os.path.isfile(item.file_path):
                    return item
        return None

    def _enqueue_downloads(self) -> None:
        selected_formats: list[str] = []
        if self.mp4_enabled_var.get():
            selected_formats.append("mp4")
        if self.mp3_enabled_var.get():
            selected_formats.append("mp3")
        if self.gif_enabled_var.get():
            selected_formats.append("gif")
        if self.thumb_only_var.get():
            selected_formats.append("thumb")
        if self.sub_only_var.get():
            selected_formats.append("sub")

        if not selected_formats:
            messagebox.showwarning("未選擇格式", "請至少勾選一種格式（MP4、MP3、GIF、封面或字幕）。")
            return

        if ("mp3" in selected_formats or "gif" in selected_formats) and not has_ffmpeg():
            messagebox.showwarning(
                "需要 FFmpeg",
                "轉檔成 MP3／GIF 需要 FFmpeg。\n\n"
                "請將 ffmpeg.exe 放到程式資料夾的 ffmpeg\\bin 目錄（或加入系統 PATH）後再試一次。",
            )
            return

        base_output_dir = self.output_dir_var.get().strip() or self.settings.download_dir
        free_mb = get_free_disk_mb(base_output_dir)
        if free_mb is not None and free_mb < 500:
            if not messagebox.askyesno(
                "磁碟空間不足提醒",
                f"目前這個資料夾所在磁碟只剩下 {free_mb:.0f} MB 空間，可能會下載失敗。\n\n確定還是要繼續下載嗎？",
            ):
                return
        self.settings.download_dir = base_output_dir
        self.settings.default_download_mp4 = "mp4" in selected_formats
        self.settings.default_download_mp3 = "mp3" in selected_formats
        self.settings.default_download_gif = "gif" in selected_formats
        self.settings.default_format = selected_formats[0]
        self.settings.download_subtitles = self.dl_sub_var.get()
        self.settings.subtitle_langs = self._selected_sub_lang_code()
        self.settings.embed_thumbnail = self.dl_thumb_var.get()
        self.settings.default_video_quality = self._selected_quality_code("mp4")
        self.settings.default_audio_bitrate = self._selected_quality_code("mp3")
        self.storage.save_settings(self.settings)

        # Parse optional clip range
        raw_start = self.clip_start_var.get().strip()
        raw_end = self.clip_end_var.get().strip()
        clip_start = parse_timestamp_to_seconds(raw_start)
        clip_end = parse_timestamp_to_seconds(raw_end)
        if raw_start and clip_start is None:
            messagebox.showwarning("時間格式錯誤", "開始時間格式不正確，請輸入例如 01:30 或 90。")
            return
        if raw_end and clip_end is None:
            messagebox.showwarning("時間格式錯誤", "結束時間格式不正確，請輸入例如 03:45 或 225。")
            return
        if clip_start is not None and clip_end is not None and clip_end <= clip_start:
            messagebox.showwarning("時間範圍錯誤", "結束時間必須大於開始時間。")
            return

        playlist_folder = ""
        sources: list[tuple[str, str, int | None]] = []
        if self._preview_data and self._preview_data.is_playlist and self._playlist_vars:
            if self.settings.playlist_subfolder:
                playlist_folder = sanitize_folder_name(self._preview_data.title)
            for var, url, title, duration in self._playlist_vars:
                if var.get():
                    sources.append((url, title, duration))
            if not sources:
                messagebox.showinfo("未選擇項目", "請至少勾選一部要下載的影片。")
                return
        else:
            urls = extract_urls_from_text(self.url_textbox.get("1.0", "end"))
            if not urls:
                messagebox.showwarning("缺少連結", "請先貼上至少一個有效的網址（http:// 或 https://）。")
                return
            for url in urls:
                title = ""
                duration = None
                if self._preview_data and not self._preview_data.is_playlist and len(urls) == 1:
                    title = self._preview_data.title
                    duration = self._preview_data.duration
                sources.append((url, title, duration))

        tasks_to_add: list[DownloadTask] = []
        for url, title, duration in sources:
            for fmt in selected_formats:
                existing = self._find_existing_download(url, fmt)
                if existing is not None and clip_start is None and clip_end is None:
                    label = existing.title or url
                    if not messagebox.askyesno(
                        "已經下載過了",
                        f"「{label}」之前已經下載過 {fmt.upper()} 版本，而且檔案還在！\n\n確定要再下載一次嗎？",
                    ):
                        continue
                quality = self._selected_quality_code(fmt)
                target_dir = self._resolve_task_output_dir(base_output_dir, fmt)
                if playlist_folder:
                    target_dir = str(Path(target_dir) / playlist_folder)
                tasks_to_add.append(
                    self._make_task(url, title, duration, fmt, quality, target_dir, clip_start, clip_end)
                )

        if not tasks_to_add:
            return

        for task in tasks_to_add:
            self.download_manager.enqueue(task)

        self._dismiss_clip_banner()
        self._show_page("queue")

    def _on_task_update_threadsafe(self, task: DownloadTask) -> None:
        self.after(0, lambda t=task: self._render_task_update(t))

    def _on_task_complete_threadsafe(self, task: DownloadTask) -> None:
        if self.settings.notify_on_complete:
            show_windows_notification(
                f"{APP_DISPLAY_NAME} - 下載完成",
                f"已儲存：{task.title or task.url}（{task.fmt.upper()}）",
            )
        if self.settings.open_folder_on_complete:
            target = task.file_path or task.output_dir
            self.after(0, lambda p=target: self._open_folder(p))

    def _render_task_update(self, task: DownloadTask) -> None:
        if self.queue_empty_label.winfo_exists():
            self.queue_empty_label.grid_forget()

        card = self._queue_cards.get(task.id)
        if card is None:
            card = QueueTaskCard(
                self.queue_scroll,
                task,
                on_cancel=self.download_manager.cancel_task,
                on_retry=self.download_manager.retry_task,
                on_open_file=self._open_file,
                on_open_folder=self._open_folder,
                on_convert_gif=self._quick_convert_mp4_to_gif,
                on_analyze_vision=self._open_in_vision_analyzer,
            )
            self._queue_cards[task.id] = card
            self._relayout_queue_cards()
        else:
            card.update_task(task)
        self._update_queue_summary()

    def _relayout_queue_cards(self) -> None:
        tasks = self.download_manager.get_tasks()
        if not tasks:
            self.queue_empty_label.grid(row=0, column=0, pady=60)
            return
        self.queue_empty_label.grid_forget()
        for row_idx, task in enumerate(tasks):
            card = self._queue_cards.get(task.id)
            if card is not None:
                card.grid(row=row_idx, column=0, sticky="ew", padx=6, pady=5)

    def _update_queue_summary(self) -> None:
        tasks = self.download_manager.get_tasks()
        active = sum(1 for t in tasks if t.status in ("pending", "downloading", "processing"))
        set_prevent_sleep(active > 0)
        queue_btn = self._nav_buttons.get("queue")
        if queue_btn is not None:
            queue_btn.configure(text=f"  下載佇列 ({active})" if active > 0 else "  下載佇列")

        if not tasks:
            self.queue_summary_label.configure(text="目前沒有下載任務")
            return
        done = sum(1 for t in tasks if t.status == "completed")
        failed = sum(1 for t in tasks if t.status == "failed")
        self.queue_summary_label.configure(
            text=f"共 {len(tasks)} 項  •  進行中 {active}  •  已完成 {done}  •  失敗 {failed}"
        )

    def _cancel_all_queue(self) -> None:
        if self.download_manager.get_active_count() == 0:
            return
        if messagebox.askyesno("確認取消", "確定要取消所有正在下載與等待中的任務嗎？"):
            self.download_manager.cancel_all()

    def _restore_pending_queue(self) -> None:
        pending = self.storage.load_pending_queue()
        if not pending:
            return
        self.storage.save_pending_queue([])
        if not messagebox.askyesno("恢復未完成任務", f"偵測到上次關閉前還有 {len(pending)} 個未完成的下載任務。\n要現在繼續下載嗎？"):
            return
        valid_fields = DownloadTask.__dataclass_fields__.keys()
        for entry in pending:
            if not isinstance(entry, dict):
                continue
            filtered = {k: v for k, v in entry.items() if k in valid_fields}
            try:
                task = DownloadTask(**filtered)
                self.download_manager.enqueue(task)
            except TypeError:
                continue
        self._show_page("queue")

    def _clear_finished_queue(self) -> None:
        removed = self.download_manager.clear_finished()
        for tid in removed:
            card = self._queue_cards.pop(tid, None)
            if card is not None:
                card.destroy()
        self._relayout_queue_cards()
        self._update_queue_summary()

    # ------------------------------------------------------------ History Flow
    def _refresh_history_list(self) -> None:
        for child in self.history_scroll.winfo_children():
            child.destroy()

        items = self.storage.load_history()
        query = self.history_search_var.get().strip().lower()
        mode = self.history_filter_var.get()

        filtered: list[HistoryItem] = []
        for item in items:
            if mode == "MP4" and item.fmt != "mp4":
                continue
            if mode == "MP3" and item.fmt != "mp3":
                continue
            if mode == "GIF" and item.fmt != "gif":
                continue
            if mode == "失敗" and item.status != "failed":
                continue
            if query and query not in item.title.lower() and query not in item.url.lower():
                continue
            filtered.append(item)

        if not filtered:
            msg = "沒有符合條件的紀錄" if items else "目前尚無下載紀錄"
            ctk.CTkLabel(
                self.history_scroll,
                text=msg,
                font=make_font(13),
                text_color=("#64748B", "#94A3B8"),
            ).grid(row=0, column=0, pady=60)
            return

        for idx, item in enumerate(filtered):
            row = HistoryRowCard(
                self.history_scroll,
                item,
                on_open_file=self._open_file,
                on_open_folder=self._open_folder,
                on_redownload=self._redownload_from_history,
                on_delete=self._delete_history_item,
                on_convert_gif=self._quick_convert_mp4_to_gif,
                on_analyze_vision=self._open_in_vision_analyzer,
            )
            row.grid(row=idx, column=0, sticky="ew", padx=6, pady=5)

    def _open_in_vision_analyzer(self, path: str) -> None:
        self._show_page("vision")
        self.vision_page.load_media_path(path)

    def _redownload_from_history(self, item: HistoryItem) -> None:
        target_dir = self._resolve_task_output_dir(self.settings.download_dir, item.fmt)
        task = self._make_task(
            item.url,
            item.title,
            item.duration,
            item.fmt,
            item.quality,
            target_dir,
        )
        self.download_manager.enqueue(task)
        self._show_page("queue")

    def _delete_history_item(self, item_id: str) -> None:
        self.storage.remove_history(item_id)
        self._refresh_history_list()

    def _clear_all_history(self) -> None:
        if messagebox.askyesno("確認清空", "確定要清空所有歷史紀錄嗎？（不會刪除已下載的檔案）"):
            self.storage.clear_history()
            self._refresh_history_list()

    # ------------------------------------------------------------- File Helpers
    def _quick_convert_mp4_to_gif(self, mp4_path: str) -> None:
        if not mp4_path or not os.path.isfile(mp4_path):
            messagebox.showwarning("找不到檔案", "該影片檔案可能已被移動或刪除。")
            return
        if not has_ffmpeg():
            messagebox.showwarning("需要 FFmpeg", "找不到 FFmpeg，無法轉檔成 GIF。")
            return
        gif_out_dir = self._resolve_task_output_dir(self.settings.download_dir, "gif")

        def worker() -> None:
            try:
                from app.converter import convert_local_media

                out_gif = convert_local_media(
                    mp4_path,
                    "gif",
                    gif_out_dir,
                    gif_preset=self.settings.default_gif_quality,
                )
                self.after(0, lambda p=out_gif: self._on_quick_gif_done(p, None))
            except Exception as exc:
                self.after(0, lambda err=str(exc): self._on_quick_gif_done("", err))

        threading.Thread(target=worker, daemon=True).start()

    def _on_quick_gif_done(self, out_gif: str, error: str | None) -> None:
        if error:
            messagebox.showerror("轉檔 GIF 失敗", error)
            return
        if self.settings.notify_on_complete:
            show_windows_notification(f"{APP_DISPLAY_NAME} - GIF 轉檔完成", f"已輸出：{Path(out_gif).name}")
        if messagebox.askyesno("GIF 轉檔完成", f"已成功轉成 GIF：\n{out_gif}\n\n要立即開啟資料夾嗎？"):
            self._open_folder(out_gif)

    def _open_file(self, path: str) -> None:
        if not path or not os.path.exists(path):
            messagebox.showwarning("找不到檔案", "該檔案可能已被移動或刪除。")
            return
        try:
            if os.name == "nt":
                os.startfile(path)  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as exc:
            messagebox.showerror("開啟失敗", str(exc))

    def _open_folder(self, path: str) -> None:
        if not path:
            return
        try:
            target = Path(os.path.normpath(path))
            if os.name == "nt":
                if target.is_file():
                    resolved = str(target.resolve())
                    # Quotes MUST wrap only the path after /select, otherwise Explorer falls back to Documents
                    subprocess.Popen(f'explorer /select,"{resolved}"')
                elif target.is_dir():
                    os.startfile(str(target.resolve()))  # type: ignore[attr-defined]
                else:
                    parent = target.parent
                    if parent.is_dir():
                        os.startfile(str(parent.resolve()))  # type: ignore[attr-defined]
            else:
                folder = str(target.parent if target.is_file() else target)
                subprocess.Popen(["xdg-open", folder])
        except Exception as exc:
            messagebox.showerror("開啟資料夾失敗", str(exc))

    def _force_exit(self) -> None:
        set_prevent_sleep(False)
        self.download_manager.shutdown()
        self.destroy()

    def _on_close(self) -> None:
        action = self.settings.close_action
        active = self.download_manager.get_active_count()

        if action == "minimize":
            self.iconify()
            return
        if action == "exit" or active == 0:
            self._force_exit()
            return

        # Ask user when downloads are still running
        dialog = ctk.CTkToplevel(self)
        dialog.title(f"關閉確認 - {APP_DISPLAY_NAME}")
        dialog.geometry("460x215")
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.grab_set()
        if self._icon_path is not None:
            dialog.after(200, lambda p=str(self._icon_path): self._safe_set_icon(dialog, p))

        self.update_idletasks()
        x = self.winfo_x() + (self.winfo_width() - 460) // 2
        y = self.winfo_y() + (self.winfo_height() - 215) // 2
        dialog.geometry(f"+{max(0, x)}+{max(0, y)}")

        body = ctk.CTkFrame(dialog, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=22, pady=18)

        ctk.CTkLabel(body, text=f"目前還有 {active} 個任務正在下載中", font=make_font(16, "bold"), anchor="w").pack(fill="x")
        ctk.CTkLabel(
            body,
            text="直接關閉會中斷下載。\n要縮小到工作列繼續下載，還是完全關閉程式？",
            font=make_font(12),
            text_color=("#64748B", "#94A3B8"),
            anchor="w",
            justify="left",
        ).pack(fill="x", pady=(6, 12))

        remember_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(body, text="記住我的選擇（可在「偏好設定」修改）", variable=remember_var, font=make_font(11)).pack(
            anchor="w", pady=(0, 14)
        )

        btn_row = ctk.CTkFrame(body, fg_color="transparent")
        btn_row.pack(fill="x")

        def do_minimize() -> None:
            if remember_var.get():
                self.settings.close_action = "minimize"
                self.storage.save_settings(self.settings)
            dialog.destroy()
            self.iconify()

        def do_exit() -> None:
            if remember_var.get():
                self.settings.close_action = "exit"
                self.storage.save_settings(self.settings)
            dialog.destroy()
            self._force_exit()

        ctk.CTkButton(btn_row, text="縮小繼續下載", width=130, height=34, font=make_font(12, "bold"), command=do_minimize).pack(
            side="left", padx=(0, 8)
        )
        ctk.CTkButton(
            btn_row,
            text="完全關閉",
            width=96,
            height=34,
            font=make_font(12),
            fg_color=("#FEE2E2", "#450A0A"),
            hover_color=("#FECACA", "#7F1D1D"),
            text_color=("#B91C1C", "#FCA5A5"),
            command=do_exit,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            btn_row,
            text="取消",
            width=72,
            height=34,
            font=make_font(12),
            fg_color=("#E2E8F0", "#334155"),
            hover_color=("#CBD5E1", "#475569"),
            text_color=("#0F172A", "#E2E8F0"),
            command=dialog.destroy,
        ).pack(side="right")
