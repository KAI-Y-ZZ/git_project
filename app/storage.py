"""Thread-safe JSON persistence for user settings and download history."""

from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config import get_default_download_dir, get_user_data_dir


@dataclass
class AppSettings:
    download_dir: str = ""
    first_run_done: bool = False
    guide_seen: bool = False
    default_format: str = "mp4"  # legacy single default kept for compatibility
    default_download_mp4: bool = True
    default_download_mp3: bool = False
    default_download_gif: bool = False
    split_format_folders: bool = True
    default_video_quality: str = "1080"  # "best", "1080", "720", "480", "360"
    default_audio_bitrate: str = "192"  # "320", "192", "128"
    default_gif_quality: str = "medium"  # "small", "medium", "high"
    rate_limit_bps: int = 0  # 0 = unlimited
    appearance_mode: str = "Dark"  # "Dark", "Light", "System"
    playlist_limit: int = 50
    max_concurrent: int = 2  # 1..3
    filename_template: str = "title_id"
    embed_metadata: bool = True
    embed_thumbnail: bool = True
    download_subtitles: bool = False
    subtitle_langs: str = "zh-Hant,zh-TW,zh-Hans,zh,en"
    auto_subtitles: bool = True
    cookie_source: str = "none"  # none, chrome, edge, firefox, brave, file
    cookie_file: str = ""
    open_folder_on_complete: bool = False
    auto_detect_clipboard: bool = True
    notify_on_complete: bool = True
    playlist_subfolder: bool = True
    font_scale: str = "normal"  # "normal" or "large"
    close_action: str = "ask"  # "ask", "minimize", or "exit"

    def __post_init__(self) -> None:
        if not self.download_dir:
            self.download_dir = str(get_default_download_dir())
        try:
            self.max_concurrent = max(1, min(3, int(self.max_concurrent)))
        except (TypeError, ValueError):
            self.max_concurrent = 2


@dataclass
class HistoryItem:
    id: str
    title: str
    url: str
    fmt: str
    quality: str
    file_path: str
    file_size: int
    status: str  # "completed", "failed", "cancelled"
    error: str
    duration: int | None
    created_at: str

    @staticmethod
    def now_iso() -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class Storage:
    """Manages settings.json and history.json inside the user data directory."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self._dir = base_dir or get_user_data_dir()
        self._dir.mkdir(parents=True, exist_ok=True)
        self._settings_path = self._dir / "settings.json"
        self._history_path = self._dir / "history.json"
        self._queue_path = self._dir / "pending_queue.json"
        self._lock = threading.RLock()

    def load_settings(self) -> AppSettings:
        with self._lock:
            if not self._settings_path.is_file():
                settings = AppSettings()
                self.save_settings(settings)
                return settings
            try:
                raw: dict[str, Any] = json.loads(self._settings_path.read_text(encoding="utf-8"))
                valid_fields = AppSettings.__dataclass_fields__.keys()
                filtered = {k: v for k, v in raw.items() if k in valid_fields}
                return AppSettings(**filtered)
            except (OSError, ValueError, TypeError):
                return AppSettings()

    def save_settings(self, settings: AppSettings) -> None:
        with self._lock:
            self._settings_path.write_text(
                json.dumps(asdict(settings), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    def load_history(self) -> list[HistoryItem]:
        with self._lock:
            if not self._history_path.is_file():
                return []
            try:
                raw = json.loads(self._history_path.read_text(encoding="utf-8"))
                if not isinstance(raw, list):
                    return []
                valid_fields = HistoryItem.__dataclass_fields__.keys()
                items: list[HistoryItem] = []
                for entry in raw:
                    if isinstance(entry, dict):
                        filtered = {k: v for k, v in entry.items() if k in valid_fields}
                        try:
                            items.append(HistoryItem(**filtered))
                        except TypeError:
                            continue
                return items
            except (OSError, ValueError):
                return []

    def add_history(self, item: HistoryItem, max_items: int = 500) -> None:
        with self._lock:
            items = self.load_history()
            items.insert(0, item)
            items = items[:max_items]
            self._write_history(items)

    def remove_history(self, item_id: str) -> None:
        with self._lock:
            items = [item for item in self.load_history() if item.id != item_id]
            self._write_history(items)

    def clear_history(self) -> None:
        with self._lock:
            self._write_history([])

    def _write_history(self, items: list[HistoryItem]) -> None:
        self._history_path.write_text(
            json.dumps([asdict(item) for item in items], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def save_pending_queue(self, entries: list[dict[str, Any]]) -> None:
        with self._lock:
            self._queue_path.write_text(
                json.dumps(entries, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    def load_pending_queue(self) -> list[dict[str, Any]]:
        with self._lock:
            if not self._queue_path.is_file():
                return []
            try:
                raw = json.loads(self._queue_path.read_text(encoding="utf-8"))
                return raw if isinstance(raw, list) else []
            except (OSError, ValueError):
                return []
