"""Interactive image processing and computer vision page for MediaDownloader."""

from __future__ import annotations

import threading
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Callable

import customtkinter as ctk
import numpy as np

from app.ui.widgets import make_font
from app.vision import (
    FILTER_OPTIONS,
    FilterMode,
    FilterParams,
    ImageMetrics,
    VideoInfo,
    analyze_image,
    apply_filter_pipeline,
    bgr_to_pil,
    build_video_storyboard,
    create_side_by_side_comparison,
    extract_video_frame,
    load_image_unicode,
    probe_video,
    render_rgb_histogram,
    save_image_unicode,
)

VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


class VisionAnalyzerPage(ctk.CTkFrame):
    """GUI workspace for OpenCV image processing, video frame extraction, and CV metrics."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        default_dir_getter: Callable[[], str],
        on_open_folder: Callable[[str], None],
    ) -> None:
        super().__init__(master, fg_color="transparent")
        self._default_dir_getter = default_dir_getter
        self._on_open_folder = on_open_folder

        self._source_path: str = ""
        self._video_info: VideoInfo | None = None
        self._original_bgr: np.ndarray | None = None
        self._processed_bgr: np.ndarray | None = None
        self._last_metrics: ImageMetrics | None = None

        self._preview_ref_orig: ctk.CTkImage | None = None
        self._preview_ref_proc: ctk.CTkImage | None = None
        self._hist_ref: ctk.CTkImage | None = None
        self._pending_render_id: str | None = None
        self._pending_frame_id: str | None = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self._build_header()
        self._build_toolbar()
        self._build_workspace()

    # ------------------------------------------------------------------ Layout
    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(header, text="影像處理與電腦視覺分析", font=make_font(22, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        ctk.CTkLabel(
            header,
            text="基於 OpenCV、NumPy 與 Pillow：支援圖片載入、影片影格擷取、濾鏡處理、人臉偵測、清晰度評估與主色調分析",
            font=make_font(12),
            text_color=("#64748B", "#94A3B8"),
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

    def _build_toolbar(self) -> None:
        bar = ctk.CTkFrame(
            self,
            corner_radius=10,
            border_width=1,
            border_color=("#CBD5E1", "#334155"),
        )
        bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        bar.grid_columnconfigure(3, weight=1)

        ctk.CTkButton(
            bar,
            text="開啟圖片",
            width=92,
            height=34,
            font=make_font(12, "bold"),
            command=self._choose_image_file,
        ).grid(row=0, column=0, padx=(12, 6), pady=10)

        ctk.CTkButton(
            bar,
            text="從影片擷取影格",
            width=126,
            height=34,
            font=make_font(12, "bold"),
            fg_color=("#7C3AED", "#6D28D9"),
            hover_color=("#6D28D9", "#5B21B6"),
            command=self._choose_video_file,
        ).grid(row=0, column=1, padx=6, pady=10)

        self.storyboard_btn = ctk.CTkButton(
            bar,
            text="匯出九宮格總覽",
            width=118,
            height=34,
            font=make_font(12),
            fg_color=("#E2E8F0", "#334155"),
            hover_color=("#CBD5E1", "#475569"),
            text_color=("#0F172A", "#E2E8F0"),
            state="disabled",
            command=self._export_storyboard,
        )
        self.storyboard_btn.grid(row=0, column=2, padx=6, pady=10)

        self.source_label = ctk.CTkLabel(
            bar,
            text="尚未載入圖片或影片",
            font=make_font(11),
            text_color=("#64748B", "#94A3B8"),
            anchor="w",
        )
        self.source_label.grid(row=0, column=3, sticky="ew", padx=10)

        # Video scrubber row (shown only when a video is loaded)
        self.video_scrubber_frame = ctk.CTkFrame(bar, fg_color="transparent")
        self.video_scrubber_frame.grid(row=1, column=0, columnspan=4, sticky="ew", padx=12, pady=(0, 10))
        self.video_scrubber_frame.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            self.video_scrubber_frame,
            text="影片時間軸",
            font=make_font(11, "bold"),
        ).grid(row=0, column=0, padx=(0, 8))

        self.frame_slider_var = ctk.DoubleVar(value=0.0)
        self.frame_slider = ctk.CTkSlider(
            self.video_scrubber_frame,
            from_=0.0,
            to=100.0,
            variable=self.frame_slider_var,
            command=self._on_video_slider_changed,
        )
        self.frame_slider.grid(row=0, column=1, sticky="ew", padx=(0, 8))

        self.frame_time_label = ctk.CTkLabel(
            self.video_scrubber_frame,
            text="00:00 / 00:00",
            font=make_font(11),
            width=96,
            anchor="e",
        )
        self.frame_time_label.grid(row=0, column=2)
        self.video_scrubber_frame.grid_remove()

    def _build_workspace(self) -> None:
        ws = ctk.CTkFrame(self, fg_color="transparent")
        ws.grid(row=2, column=0, sticky="nsew")
        ws.grid_columnconfigure(0, weight=1)
        ws.grid_columnconfigure(1, weight=0)
        ws.grid_rowconfigure(0, weight=1)

        # Left: Dual preview + CV analysis summary strip
        left_col = ctk.CTkFrame(ws, fg_color="transparent")
        left_col.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        left_col.grid_columnconfigure(0, weight=1)
        left_col.grid_rowconfigure(0, weight=1)

        preview_card = ctk.CTkFrame(
            left_col,
            corner_radius=12,
            border_width=1,
            border_color=("#CBD5E1", "#334155"),
        )
        preview_card.grid(row=0, column=0, sticky="nsew", pady=(0, 10))
        preview_card.grid_columnconfigure((0, 1), weight=1)
        preview_card.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(
            preview_card, text="原圖 (Original)", font=make_font(12, "bold"), text_color=("#475569", "#CBD5E1")
        ).grid(row=0, column=0, pady=(10, 4))
        ctk.CTkLabel(
            preview_card, text="處理後 (Processed)", font=make_font(12, "bold"), text_color=("#2563EB", "#60A5FA")
        ).grid(row=0, column=1, pady=(10, 4))

        self.orig_preview_label = ctk.CTkLabel(
            preview_card,
            text="請點上方「開啟圖片」\n或「從影片擷取影格」",
            font=make_font(12),
            text_color=("#64748B", "#94A3B8"),
            fg_color=("#F1F5F9", "#0F172A"),
            corner_radius=8,
        )
        self.orig_preview_label.grid(row=1, column=0, sticky="nsew", padx=(12, 6), pady=(0, 12))

        self.proc_preview_label = ctk.CTkLabel(
            preview_card,
            text="處理結果將即時顯示於此",
            font=make_font(12),
            text_color=("#64748B", "#94A3B8"),
            fg_color=("#F1F5F9", "#0F172A"),
            corner_radius=8,
        )
        self.proc_preview_label.grid(row=1, column=1, sticky="nsew", padx=(6, 12), pady=(0, 12))

        # Bottom analysis card: metrics + palette + histogram
        analysis_card = ctk.CTkFrame(
            left_col,
            corner_radius=12,
            border_width=1,
            border_color=("#CBD5E1", "#334155"),
        )
        analysis_card.grid(row=1, column=0, sticky="ew")
        analysis_card.grid_columnconfigure(0, weight=1)
        analysis_card.grid_columnconfigure(1, weight=0)

        info_box = ctk.CTkFrame(analysis_card, fg_color="transparent")
        info_box.grid(row=0, column=0, sticky="nsew", padx=14, pady=10)

        ctk.CTkLabel(info_box, text="影像品質與特徵分析", font=make_font(13, "bold"), anchor="w").pack(anchor="w")
        self.metrics_label = ctk.CTkLabel(
            info_box,
            text="解析度：-   |   比例：-   |   亮度：-   |   清晰度：-   |   人臉：-",
            font=make_font(11),
            text_color=("#475569", "#CBD5E1"),
            anchor="w",
            justify="left",
            wraplength=420,
        )
        self.metrics_label.pack(anchor="w", pady=(4, 8))

        self.palette_frame = ctk.CTkFrame(info_box, fg_color="transparent")
        self.palette_frame.pack(anchor="w", fill="x")
        ctk.CTkLabel(
            self.palette_frame,
            text="主色調分析：載入影像後自動計算",
            font=make_font(11),
            text_color=("#64748B", "#94A3B8"),
        ).pack(side="left")

        hist_box = ctk.CTkFrame(analysis_card, fg_color="transparent")
        hist_box.grid(row=0, column=1, sticky="e", padx=(0, 14), pady=10)
        ctk.CTkLabel(hist_box, text="RGB 色彩直方圖", font=make_font(11, "bold")).pack(anchor="w")
        self.hist_label = ctk.CTkLabel(
            hist_box,
            text="-",
            width=260,
            height=90,
            fg_color=("#F1F5F9", "#0F172A"),
            corner_radius=6,
        )
        self.hist_label.pack(pady=(4, 0))

        # Right: Controls panel
        ctrl = ctk.CTkScrollableFrame(
            ws,
            width=255,
            corner_radius=12,
            border_width=1,
            border_color=("#CBD5E1", "#334155"),
        )
        ctrl.grid(row=0, column=1, sticky="nsew")
        ctrl.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(ctrl, text="濾鏡與演算法", font=make_font(13, "bold"), anchor="w").pack(
            fill="x", padx=10, pady=(8, 4)
        )
        filter_labels = [lbl for lbl, _ in FILTER_OPTIONS]
        self.filter_var = ctk.StringVar(value=filter_labels[0])
        ctk.CTkOptionMenu(
            ctrl,
            values=filter_labels,
            variable=self.filter_var,
            font=make_font(12),
            command=lambda _v: self._schedule_render(),
        ).pack(fill="x", padx=10, pady=(0, 10))

        self.face_detect_var = ctk.BooleanVar(value=False)
        ctk.CTkSwitch(
            ctrl,
            text="啟用人臉偵測 (Haar)",
            variable=self.face_detect_var,
            font=make_font(12, "bold"),
            command=self._schedule_render,
        ).pack(anchor="w", padx=10, pady=(0, 12))

        self.brightness_val_lbl = self._add_slider(
            ctrl, "亮度調整", -100, 100, 0, "0", lambda v: f"{int(round(v)):+d}"
        )
        self.brightness_slider = self._last_slider

        self.contrast_val_lbl = self._add_slider(
            ctrl, "對比度", 0.5, 2.0, 1.0, "1.00", lambda v: f"{v:.2f}"
        )
        self.contrast_slider = self._last_slider

        self.saturation_val_lbl = self._add_slider(
            ctrl, "飽和度", 0.0, 2.0, 1.0, "1.00", lambda v: f"{v:.2f}"
        )
        self.saturation_slider = self._last_slider

        self.blur_val_lbl = self._add_slider(
            ctrl, "高斯模糊強度", 1, 31, 7, "7", lambda v: f"{self._odd_int(v)}"
        )
        self.blur_slider = self._last_slider

        self.canny_low_lbl = self._add_slider(
            ctrl, "Canny 低閾值", 10, 200, 60, "60", lambda v: f"{int(round(v))}"
        )
        self.canny_low_slider = self._last_slider

        self.canny_high_lbl = self._add_slider(
            ctrl, "Canny 高閾值", 50, 255, 160, "160", lambda v: f"{int(round(v))}"
        )
        self.canny_high_slider = self._last_slider

        ctk.CTkButton(
            ctrl,
            text="重設參數",
            height=30,
            font=make_font(11),
            fg_color=("#E2E8F0", "#334155"),
            hover_color=("#CBD5E1", "#475569"),
            text_color=("#0F172A", "#E2E8F0"),
            command=self._reset_params,
        ).pack(fill="x", padx=10, pady=(6, 12))

        ctk.CTkLabel(ctrl, text="匯出成果", font=make_font(13, "bold"), anchor="w").pack(
            fill="x", padx=10, pady=(4, 6)
        )
        self.save_proc_btn = ctk.CTkButton(
            ctrl,
            text="儲存處理後圖片",
            height=34,
            font=make_font(12, "bold"),
            state="disabled",
            command=self._save_processed_image,
        )
        self.save_proc_btn.pack(fill="x", padx=10, pady=(0, 6))

        self.save_compare_btn = ctk.CTkButton(
            ctrl,
            text="匯出前後對比圖",
            height=34,
            font=make_font(12, "bold"),
            fg_color=("#059669", "#047857"),
            hover_color=("#047857", "#065F46"),
            state="disabled",
            command=self._save_comparison_image,
        )
        self.save_compare_btn.pack(fill="x", padx=10, pady=(0, 10))

        self.status_label = ctk.CTkLabel(
            ctrl,
            text="",
            font=make_font(11),
            text_color=("#64748B", "#94A3B8"),
            wraplength=215,
            justify="left",
        )
        self.status_label.pack(fill="x", padx=10, pady=(0, 8))

    def _add_slider(
        self,
        parent: ctk.CTkBaseClass,
        label: str,
        min_v: float,
        max_v: float,
        init_v: float,
        init_text: str,
        fmt_fn: Callable[[float], str],
    ) -> ctk.CTkLabel:
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=(2, 0))
        row.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(row, text=label, font=make_font(11), anchor="w").grid(row=0, column=0, sticky="w")
        val_lbl = ctk.CTkLabel(row, text=init_text, font=make_font(11, "bold"), text_color=("#2563EB", "#60A5FA"))
        val_lbl.grid(row=0, column=1, sticky="e")

        def on_change(val: float) -> None:
            val_lbl.configure(text=fmt_fn(float(val)))
            self._schedule_render()

        slider = ctk.CTkSlider(parent, from_=min_v, to=max_v, command=on_change)
        slider.set(init_v)
        slider.pack(fill="x", padx=10, pady=(2, 8))
        self._last_slider = slider
        return val_lbl

    @staticmethod
    def _odd_int(v: float) -> int:
        n = max(1, min(31, int(round(v))))
        return n if n % 2 == 1 else n + 1

    # ------------------------------------------------------------ Public API
    def load_media_path(self, path: str) -> None:
        """Load an image or video directly (used by Queue/History '影像分析' buttons)."""
        if not path or not Path(path).is_file():
            messagebox.showwarning("找不到檔案", f"檔案不存在：\n{path}")
            return
        ext = Path(path).suffix.lower()
        if ext in VIDEO_EXTS:
            self._load_video(path)
        elif ext in IMAGE_EXTS:
            self._load_image(path)
        else:
            messagebox.showwarning("不支援的格式", f"目前支援圖片（PNG/JPG/WEBP/BMP）或影片（MP4/MOV/MKV/WEBM/AVI）。\n收到：{ext}")

    # ------------------------------------------------------------ File Loading
    def _choose_image_file(self) -> None:
        path = filedialog.askopenfilename(
            title="選擇要分析的圖片",
            initialdir=self._default_dir_getter() or str(Path.home()),
            filetypes=[("圖片檔案", "*.png *.jpg *.jpeg *.webp *.bmp"), ("所有檔案", "*.*")],
        )
        if path:
            self._load_image(path)

    def _choose_video_file(self) -> None:
        path = filedialog.askopenfilename(
            title="選擇要擷取影格的影片",
            initialdir=self._default_dir_getter() or str(Path.home()),
            filetypes=[("影片檔案", "*.mp4 *.mov *.mkv *.webm *.avi *.m4v"), ("所有檔案", "*.*")],
        )
        if path:
            self._load_video(path)

    def _load_image(self, path: str) -> None:
        try:
            bgr = load_image_unicode(path)
        except Exception as exc:
            messagebox.showerror("讀取失敗", str(exc))
            return
        self._source_path = path
        self._video_info = None
        self.video_scrubber_frame.grid_remove()
        self.storyboard_btn.configure(state="disabled")
        self.source_label.configure(text=f"圖片：{Path(path).name}  ({bgr.shape[1]}×{bgr.shape[0]})")
        self._set_original_frame(bgr)

    def _load_video(self, path: str) -> None:
        try:
            info = probe_video(path)
            first_ts = min(info.duration_sec * 0.1, info.duration_sec) if info.duration_sec > 0 else 0.0
            frame = extract_video_frame(path, first_ts)
        except Exception as exc:
            messagebox.showerror("讀取影片失敗", str(exc))
            return

        self._source_path = path
        self._video_info = info
        self.storyboard_btn.configure(state="normal")
        self.source_label.configure(
            text=f"影片：{Path(path).name}  ({info.width}×{info.height} · {info.fps:.1f} fps)"
        )
        dur = max(0.1, info.duration_sec)
        self.frame_slider.configure(from_=0.0, to=dur)
        self.frame_slider_var.set(min(dur, first_ts))
        self.frame_time_label.configure(text=f"{self._fmt_sec(first_ts)} / {self._fmt_sec(info.duration_sec)}")
        self.video_scrubber_frame.grid()
        self._set_original_frame(frame)

    def _on_video_slider_changed(self, value: float) -> None:
        if self._video_info is None:
            return
        ts = float(value)
        self.frame_time_label.configure(text=f"{self._fmt_sec(ts)} / {self._fmt_sec(self._video_info.duration_sec)}")
        if self._pending_frame_id is not None:
            try:
                self.after_cancel(self._pending_frame_id)
            except Exception:
                pass
        self._pending_frame_id = self.after(120, lambda t=ts: self._fetch_video_frame_at(t))

    def _fetch_video_frame_at(self, ts: float) -> None:
        self._pending_frame_id = None
        if self._video_info is None:
            return
        vpath = self._video_info.path

        def worker() -> None:
            try:
                frame = extract_video_frame(vpath, ts)
                self.after(0, lambda f=frame: self._set_original_frame(f, analyze_palette=False))
            except Exception as exc:
                self.after(0, lambda e=str(exc): self.status_label.configure(text=f"擷取失敗：{e}"))

        threading.Thread(target=worker, daemon=True).start()

    def _set_original_frame(self, bgr: np.ndarray, analyze_palette: bool = True) -> None:
        self._original_bgr = bgr
        self.save_proc_btn.configure(state="normal")
        self.save_compare_btn.configure(state="normal")
        self._render_preview_image(bgr, target="orig")
        self._render_now()
        if analyze_palette:
            self._run_metrics_async(bgr)

    # ------------------------------------------------------------ Rendering
    def _current_filter_mode(self) -> FilterMode:
        label = self.filter_var.get()
        for opt_lbl, mode in FILTER_OPTIONS:
            if opt_lbl == label:
                return mode
        return "original"

    def _build_params(self) -> FilterParams:
        low = int(round(self.canny_low_slider.get()))
        high = int(round(self.canny_high_slider.get()))
        if high <= low:
            high = min(255, low + 10)
        return FilterParams(
            mode=self._current_filter_mode(),
            brightness=float(self.brightness_slider.get()),
            contrast=float(self.contrast_slider.get()),
            saturation=float(self.saturation_slider.get()),
            blur_strength=self._odd_int(self.blur_slider.get()),
            canny_low=low,
            canny_high=high,
            detect_faces=bool(self.face_detect_var.get()),
        )

    def _schedule_render(self) -> None:
        if self._original_bgr is None:
            return
        if self._pending_render_id is not None:
            try:
                self.after_cancel(self._pending_render_id)
            except Exception:
                pass
        self._pending_render_id = self.after(70, self._render_now)

    def _render_now(self) -> None:
        self._pending_render_id = None
        if self._original_bgr is None:
            return
        params = self._build_params()
        processed, face_count = apply_filter_pipeline(self._original_bgr, params)
        self._processed_bgr = processed
        self._render_preview_image(processed, target="proc")

        hist_pil = render_rgb_histogram(processed, width=260, height=90)
        self._hist_ref = ctk.CTkImage(light_image=hist_pil, dark_image=hist_pil, size=(260, 90))
        self.hist_label.configure(text="", image=self._hist_ref)

        if params.detect_faces:
            self.status_label.configure(text=f"Haar 人臉偵測完成：共偵測到 {face_count} 張人臉。")
        else:
            self.status_label.configure(text="")

    def _render_preview_image(self, bgr: np.ndarray, target: str) -> None:
        pil_img = bgr_to_pil(bgr)
        max_w, max_h = 380, 320
        pil_img.thumbnail((max_w, max_h))
        w, h = pil_img.size
        ctk_img = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(w, h))
        if target == "orig":
            self._preview_ref_orig = ctk_img
            self.orig_preview_label.configure(text="", image=ctk_img)
        else:
            self._preview_ref_proc = ctk_img
            self.proc_preview_label.configure(text="", image=ctk_img)

    def _run_metrics_async(self, bgr: np.ndarray) -> None:
        self.metrics_label.configure(text="正在計算解析度、清晰度、人臉與主色調...")

        def worker() -> None:
            try:
                metrics = analyze_image(bgr, include_faces=True, palette_k=5)
                self.after(0, lambda m=metrics: self._display_metrics(m))
            except Exception as exc:
                self.after(0, lambda e=str(exc): self.metrics_label.configure(text=f"分析失敗：{e}"))

        threading.Thread(target=worker, daemon=True).start()

    def _display_metrics(self, m: ImageMetrics) -> None:
        self._last_metrics = m
        self.metrics_label.configure(
            text=(
                f"解析度：{m.width}×{m.height}（{m.aspect_ratio_text}）  |  "
                f"平均亮度：{m.mean_brightness:.1f}  |  "
                f"對比度：{m.contrast_std:.1f}\n"
                f"清晰度 (Laplacian)：{m.sharpness_score:.1f}（{m.sharpness_label}）  |  "
                f"偵測人臉：{m.face_count} 人"
            )
        )
        for child in self.palette_frame.winfo_children():
            child.destroy()

        ctk.CTkLabel(self.palette_frame, text="主色調：", font=make_font(11, "bold")).pack(side="left", padx=(0, 6))
        for color in m.dominant_colors:
            chip = ctk.CTkFrame(self.palette_frame, fg_color="transparent")
            chip.pack(side="left", padx=(0, 8))
            swatch = ctk.CTkLabel(
                chip,
                text="",
                width=16,
                height=16,
                fg_color=color.hex_code,
                corner_radius=4,
            )
            swatch.pack(side="left", padx=(0, 3))
            ctk.CTkLabel(
                chip,
                text=f"{color.hex_code} ({color.ratio * 100:.0f}%)",
                font=make_font(10),
                text_color=("#475569", "#CBD5E1"),
            ).pack(side="left")

    def _reset_params(self) -> None:
        self.filter_var.set(FILTER_OPTIONS[0][0])
        self.face_detect_var.set(False)
        self.brightness_slider.set(0)
        self.brightness_val_lbl.configure(text="0")
        self.contrast_slider.set(1.0)
        self.contrast_val_lbl.configure(text="1.00")
        self.saturation_slider.set(1.0)
        self.saturation_val_lbl.configure(text="1.00")
        self.blur_slider.set(7)
        self.blur_val_lbl.configure(text="7")
        self.canny_low_slider.set(60)
        self.canny_low_lbl.configure(text="60")
        self.canny_high_slider.set(160)
        self.canny_high_lbl.configure(text="160")
        self._render_now()

    # ------------------------------------------------------------ Exports
    def _save_processed_image(self) -> None:
        if self._processed_bgr is None:
            return
        stem = Path(self._source_path).stem if self._source_path else "vision_output"
        mode = self._current_filter_mode()
        dest = filedialog.asksaveasfilename(
            title="儲存處理後圖片",
            initialdir=self._default_dir_getter() or str(Path.home()),
            initialfile=f"{stem}_{mode}.png",
            defaultextension=".png",
            filetypes=[("PNG 圖片", "*.png"), ("JPEG 圖片", "*.jpg"), ("WEBP 圖片", "*.webp")],
        )
        if not dest:
            return
        try:
            saved = save_image_unicode(dest, self._processed_bgr)
            self.status_label.configure(text=f"已儲存：{saved.name}")
            if messagebox.askyesno("儲存完成", f"已儲存圖片至：\n{saved}\n\n要開啟所在資料夾嗎？"):
                self._on_open_folder(str(saved))
        except Exception as exc:
            messagebox.showerror("儲存失敗", str(exc))

    def _save_comparison_image(self) -> None:
        if self._original_bgr is None or self._processed_bgr is None:
            return
        stem = Path(self._source_path).stem if self._source_path else "vision_compare"
        mode_lbl = self.filter_var.get()
        dest = filedialog.asksaveasfilename(
            title="匯出前後對比圖",
            initialdir=self._default_dir_getter() or str(Path.home()),
            initialfile=f"{stem}_compare.png",
            defaultextension=".png",
            filetypes=[("PNG 圖片", "*.png"), ("JPEG 圖片", "*.jpg")],
        )
        if not dest:
            return
        try:
            comp = create_side_by_side_comparison(
                self._original_bgr,
                self._processed_bgr,
                label_left="原圖 (Original)",
                label_right=f"處理後：{mode_lbl}",
            )
            saved = save_image_unicode(dest, comp)
            self.status_label.configure(text=f"已匯出對比圖：{saved.name}")
            if messagebox.askyesno("匯出完成", f"已匯出前後對比圖至：\n{saved}\n\n要開啟所在資料夾嗎？"):
                self._on_open_folder(str(saved))
        except Exception as exc:
            messagebox.showerror("匯出失敗", str(exc))

    def _export_storyboard(self) -> None:
        if self._video_info is None:
            return
        vpath = self._video_info.path
        stem = Path(vpath).stem
        dest = filedialog.asksaveasfilename(
            title="匯出影片九宮格關鍵影格總覽",
            initialdir=self._default_dir_getter() or str(Path.home()),
            initialfile=f"{stem}_storyboard.jpg",
            defaultextension=".jpg",
            filetypes=[("JPEG 圖片", "*.jpg"), ("PNG 圖片", "*.png")],
        )
        if not dest:
            return
        self.storyboard_btn.configure(state="disabled", text="產生中...")
        self.status_label.configure(text="正在產生九宮格關鍵影格總覽...")

        def worker() -> None:
            try:
                sheet = build_video_storyboard(vpath, rows=3, cols=3, cell_width=400)
                saved = save_image_unicode(dest, sheet)
                self.after(0, lambda p=saved: self._on_storyboard_done(p, None))
            except Exception as exc:
                self.after(0, lambda e=str(exc): self._on_storyboard_done(None, e))

        threading.Thread(target=worker, daemon=True).start()

    def _on_storyboard_done(self, saved: Path | None, error: str | None) -> None:
        self.storyboard_btn.configure(state="normal", text="匯出九宮格總覽")
        if error or saved is None:
            self.status_label.configure(text="九宮格產生失敗")
            messagebox.showerror("產生失敗", error or "未知錯誤")
            return
        self.status_label.configure(text=f"已匯出：{saved.name}")
        if messagebox.askyesno("匯出完成", f"已匯出九宮格關鍵影格總覽至：\n{saved}\n\n要開啟所在資料夾嗎？"):
            self._on_open_folder(str(saved))

    @staticmethod
    def _fmt_sec(sec: float) -> str:
        total = max(0, int(round(sec)))
        m, s = divmod(total, 60)
        h, m = divmod(m, 60)
        return f"{h}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"
