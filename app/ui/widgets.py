"""Reusable CustomTkinter widgets for queue items and history rows."""

from __future__ import annotations

import os
from typing import Callable

import customtkinter as ctk

from app.downloader import DownloadTask
from app.media_info import format_bytes, format_duration
from app.storage import HistoryItem

FONT_FAMILY = "Microsoft JhengHei UI" if os.name == "nt" else "Noto Sans CJK TC"
_FONT_SCALE = 1.0


def set_font_scale(mode: str) -> None:
    """Set global UI font scale mode ('normal' or 'large')."""
    global _FONT_SCALE
    _FONT_SCALE = 1.18 if mode == "large" else 1.0


def make_font(size: int = 13, weight: str = "normal") -> ctk.CTkFont:
    scaled = max(10, int(round(size * _FONT_SCALE)))
    return ctk.CTkFont(family=FONT_FAMILY, size=scaled, weight=weight)


def status_color(status: str) -> str:
    return {
        "pending": "#94A3B8",
        "downloading": "#3B82F6",
        "processing": "#F59E0B",
        "completed": "#10B981",
        "failed": "#EF4444",
        "cancelled": "#64748B",
    }.get(status, "#94A3B8")


def status_label(status: str) -> str:
    return {
        "pending": "等待中",
        "downloading": "下載中",
        "processing": "合併／轉檔中",
        "completed": "已完成",
        "failed": "失敗",
        "cancelled": "已取消",
    }.get(status, status)


def format_history_badge(fmt: str, quality: str) -> str:
    """Return a friendly badge label for a HistoryItem format/quality pair."""
    f = (fmt or "").lower()
    if f == "mp3":
        return f"MP3 {quality}k"
    if f == "gif":
        return "GIF 動圖"
    if f == "thumb":
        return "僅封面縮圖"
    if f == "sub":
        return "僅字幕 (SRT)"
    return "MP4 最高畫質" if quality == "best" else f"MP4 {quality}p"


class QueueTaskCard(ctk.CTkFrame):
    """Displays a single download task with live progress, cancel, retry, and open actions."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        task: DownloadTask,
        on_cancel: Callable[[str], None],
        on_retry: Callable[[str], None],
        on_open_file: Callable[[str], None],
        on_open_folder: Callable[[str], None],
        on_convert_gif: Callable[[str], None] | None = None,
        on_analyze_vision: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(master, corner_radius=10, border_width=1, border_color=("#CBD5E1", "#334155"))
        self.task_id = task.id
        self._on_cancel = on_cancel
        self._on_retry = on_retry
        self._on_open_file = on_open_file
        self._on_open_folder = on_open_folder
        self._on_convert_gif = on_convert_gif
        self._on_analyze_vision = on_analyze_vision
        self._file_path = task.file_path
        self._output_dir = task.output_dir

        self.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 4))
        header.grid_columnconfigure(0, weight=1)

        self.title_label = ctk.CTkLabel(
            header,
            text=task.title or task.url,
            font=make_font(13, "bold"),
            anchor="w",
        )
        self.title_label.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self.badge_label = ctk.CTkLabel(
            header,
            text=task.quality_label(),
            font=make_font(11, "bold"),
            fg_color=("#DBEAFE", "#1E3A5F"),
            text_color=("#1D4ED8", "#93C5FD"),
            corner_radius=6,
            padx=8,
            pady=2,
        )
        self.badge_label.grid(row=0, column=1, padx=(0, 6))

        self.status_badge = ctk.CTkLabel(
            header,
            text=status_label(task.status),
            font=make_font(11, "bold"),
            text_color=status_color(task.status),
        )
        self.status_badge.grid(row=0, column=2)

        self.progress_bar = ctk.CTkProgressBar(self, height=8, corner_radius=4)
        self.progress_bar.grid(row=1, column=0, sticky="ew", padx=14, pady=(4, 4))
        self.progress_bar.set(task.progress)

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=2, column=0, sticky="ew", padx=14, pady=(2, 10))
        footer.grid_columnconfigure(0, weight=1)

        self.info_label = ctk.CTkLabel(
            footer,
            text="",
            font=make_font(11),
            text_color=("#475569", "#94A3B8"),
            anchor="w",
        )
        self.info_label.grid(row=0, column=0, sticky="ew")

        self.actions_frame = ctk.CTkFrame(footer, fg_color="transparent")
        self.actions_frame.grid(row=0, column=1, sticky="e")

        self.cancel_btn = ctk.CTkButton(
            self.actions_frame,
            text="取消",
            width=58,
            height=26,
            font=make_font(11),
            fg_color=("#FEE2E2", "#450A0A"),
            hover_color=("#FECACA", "#7F1D1D"),
            text_color=("#B91C1C", "#FCA5A5"),
            command=lambda: self._on_cancel(self.task_id),
        )
        self.retry_btn = ctk.CTkButton(
            self.actions_frame,
            text="重試",
            width=58,
            height=26,
            font=make_font(11),
            fg_color=("#E0F2FE", "#0C4A6E"),
            hover_color=("#BAE6FD", "#075985"),
            text_color=("#0369A1", "#7DD3FC"),
            command=lambda: self._on_retry(self.task_id),
        )
        self.open_file_btn = ctk.CTkButton(
            self.actions_frame,
            text="開啟檔案",
            width=72,
            height=26,
            font=make_font(11),
            command=lambda: self._on_open_file(self._file_path),
        )
        self.to_gif_btn = ctk.CTkButton(
            self.actions_frame,
            text="轉 GIF",
            width=60,
            height=26,
            font=make_font(11, "bold"),
            fg_color=("#F3E8FF", "#3B0764"),
            hover_color=("#E9D5FF", "#581C87"),
            text_color=("#7E22CE", "#E9D5FF"),
            command=lambda: self._on_convert_gif(self._file_path) if self._on_convert_gif else None,
        )
        self.analyze_btn = ctk.CTkButton(
            self.actions_frame,
            text="影像分析",
            width=66,
            height=26,
            font=make_font(11, "bold"),
            fg_color=("#ECFDF5", "#064E3B"),
            hover_color=("#D1FAE5", "#065F46"),
            text_color=("#047857", "#6EE7B7"),
            command=lambda: self._on_analyze_vision(self._file_path) if self._on_analyze_vision else None,
        )
        self.open_folder_btn = ctk.CTkButton(
            self.actions_frame,
            text="資料夾",
            width=60,
            height=26,
            font=make_font(11),
            fg_color=("#E2E8F0", "#334155"),
            hover_color=("#CBD5E1", "#475569"),
            text_color=("#0F172A", "#E2E8F0"),
            command=lambda: self._on_open_folder(self._file_path or self._output_dir),
        )

        self.update_task(task)

    def update_task(self, task: DownloadTask) -> None:
        self._file_path = task.file_path
        self._output_dir = task.output_dir
        self.title_label.configure(text=task.title or task.url)
        self.badge_label.configure(text=task.quality_label())
        self.status_badge.configure(text=status_label(task.status), text_color=status_color(task.status))
        self.progress_bar.set(max(0.0, min(1.0, task.progress)))
        self.progress_bar.configure(progress_color=status_color(task.status))

        parts = [task.status_text]
        if task.speed_text:
            parts.append(task.speed_text)
        if task.eta_text:
            parts.append(task.eta_text)
        if task.status == "failed" and task.error:
            short_err = task.error.splitlines()[0][:100]
            parts.append(short_err)
        self.info_label.configure(text="  •  ".join(p for p in parts if p))

        for widget in (self.cancel_btn, self.retry_btn, self.analyze_btn, self.to_gif_btn, self.open_file_btn, self.open_folder_btn):
            widget.pack_forget()

        if task.status in ("pending", "downloading", "processing"):
            self.cancel_btn.pack(side="right", padx=(6, 0))
        elif task.status == "completed":
            self.open_folder_btn.pack(side="right", padx=(6, 0))
            if task.file_path and os.path.isfile(task.file_path):
                self.open_file_btn.pack(side="right", padx=(6, 0))
                is_video = task.file_path.lower().endswith((".mp4", ".mov", ".mkv", ".webm"))
                if self._on_convert_gif and is_video:
                    self.to_gif_btn.pack(side="right", padx=(6, 0))
                if self._on_analyze_vision and (is_video or task.file_path.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))):
                    self.analyze_btn.pack(side="right", padx=(6, 0))
        else:
            self.open_folder_btn.pack(side="right", padx=(6, 0))
            self.retry_btn.pack(side="right", padx=(6, 0))


class HistoryRowCard(ctk.CTkFrame):
    """Displays a persisted download history item."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        item: HistoryItem,
        on_open_file: Callable[[str], None],
        on_open_folder: Callable[[str], None],
        on_redownload: Callable[[HistoryItem], None],
        on_delete: Callable[[str], None],
        on_convert_gif: Callable[[str], None] | None = None,
        on_analyze_vision: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(master, corner_radius=10, border_width=1, border_color=("#CBD5E1", "#334155"))
        self.grid_columnconfigure(0, weight=1)

        quality_text = format_history_badge(item.fmt, item.quality)

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 2))
        top.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            top,
            text=item.title or item.url,
            font=make_font(13, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=(0, 8))

        ctk.CTkLabel(
            top,
            text=quality_text,
            font=make_font(11, "bold"),
            fg_color=("#DBEAFE", "#1E3A5F"),
            text_color=("#1D4ED8", "#93C5FD"),
            corner_radius=6,
            padx=8,
            pady=2,
        ).grid(row=0, column=1, padx=(0, 6))

        ctk.CTkLabel(
            top,
            text=status_label(item.status),
            font=make_font(11, "bold"),
            text_color=status_color(item.status),
        ).grid(row=0, column=2)

        bottom = ctk.CTkFrame(self, fg_color="transparent")
        bottom.grid(row=1, column=0, sticky="ew", padx=14, pady=(2, 10))
        bottom.grid_columnconfigure(0, weight=1)

        meta_parts = [item.created_at]
        if item.duration:
            meta_parts.append(format_duration(item.duration))
        if item.file_size > 0:
            meta_parts.append(format_bytes(item.file_size))
        if item.status == "failed" and item.error:
            meta_parts.append(item.error.splitlines()[0][:80])

        ctk.CTkLabel(
            bottom,
            text="  •  ".join(meta_parts),
            font=make_font(11),
            text_color=("#475569", "#94A3B8"),
            anchor="w",
        ).grid(row=0, column=0, sticky="ew")

        actions = ctk.CTkFrame(bottom, fg_color="transparent")
        actions.grid(row=0, column=1, sticky="e")

        if item.status == "completed" and item.file_path and os.path.isfile(item.file_path):
            lower_fp = item.file_path.lower()
            is_video = lower_fp.endswith((".mp4", ".mov", ".mkv", ".webm"))
            if on_analyze_vision and (is_video or lower_fp.endswith((".jpg", ".jpeg", ".png", ".webp"))):
                ctk.CTkButton(
                    actions,
                    text="影像分析",
                    width=66,
                    height=26,
                    font=make_font(11, "bold"),
                    fg_color=("#ECFDF5", "#064E3B"),
                    hover_color=("#D1FAE5", "#065F46"),
                    text_color=("#047857", "#6EE7B7"),
                    command=lambda p=item.file_path: on_analyze_vision(p),
                ).pack(side="left", padx=(0, 6))
            if on_convert_gif and is_video:
                ctk.CTkButton(
                    actions,
                    text="轉 GIF",
                    width=58,
                    height=26,
                    font=make_font(11, "bold"),
                    fg_color=("#F3E8FF", "#3B0764"),
                    hover_color=("#E9D5FF", "#581C87"),
                    text_color=("#7E22CE", "#E9D5FF"),
                    command=lambda p=item.file_path: on_convert_gif(p),
                ).pack(side="left", padx=(0, 6))
            ctk.CTkButton(
                actions,
                text="開啟",
                width=52,
                height=26,
                font=make_font(11),
                command=lambda p=item.file_path: on_open_file(p),
            ).pack(side="left", padx=(0, 6))
            ctk.CTkButton(
                actions,
                text="資料夾",
                width=60,
                height=26,
                font=make_font(11),
                fg_color=("#E2E8F0", "#334155"),
                hover_color=("#CBD5E1", "#475569"),
                text_color=("#0F172A", "#E2E8F0"),
                command=lambda p=item.file_path: on_open_folder(p),
            ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            actions,
            text="重新下載",
            width=70,
            height=26,
            font=make_font(11),
            fg_color=("#E0F2FE", "#0C4A6E"),
            hover_color=("#BAE6FD", "#075985"),
            text_color=("#0369A1", "#7DD3FC"),
            command=lambda it=item: on_redownload(it),
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            actions,
            text="刪除",
            width=48,
            height=26,
            font=make_font(11),
            fg_color=("#FEE2E2", "#450A0A"),
            hover_color=("#FECACA", "#7F1D1D"),
            text_color=("#B91C1C", "#FCA5A5"),
            command=lambda iid=item.id: on_delete(iid),
        ).pack(side="left")
