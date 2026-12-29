"""Application constants, paths, and runtime environment helpers."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_NAME = "MediaDownloader"
APP_DISPLAY_NAME = "影音下載與影像分析器"
APP_VERSION = "2.0.0"

VIDEO_QUALITY_OPTIONS: list[tuple[str, str]] = [
    ("最高畫質", "best"),
    ("1080p Full HD", "1080"),
    ("720p HD", "720"),
    ("480p SD", "480"),
    ("360p", "360"),
]

AUDIO_BITRATE_OPTIONS: list[tuple[str, str]] = [
    ("320 kbps（高音質）", "320"),
    ("192 kbps（標準）", "192"),
    ("128 kbps（省空間）", "128"),
]

FILENAME_TEMPLATE_OPTIONS: list[tuple[str, str, str]] = [
    ("標題 [ID]（推薦）", "title_id", "%(title).150B [%(id)s].%(ext)s"),
    ("僅標題", "title", "%(title).160B.%(ext)s"),
    ("頻道 - 標題", "uploader_title", "%(uploader,channel|未知頻道).60B - %(title).120B.%(ext)s"),
    ("清單編號 - 標題", "index_title", "%(playlist_index&{} - |)s%(title).150B.%(ext)s"),
]

SUBTITLE_LANG_OPTIONS: list[tuple[str, str]] = [
    ("繁中／簡中／英文", "zh-Hant,zh-TW,zh-Hans,zh,en"),
    ("繁體中文優先", "zh-Hant,zh-TW,zh"),
    ("簡體中文優先", "zh-Hans,zh-CN,zh"),
    ("英文", "en"),
    ("日文", "ja"),
]

COOKIE_SOURCE_OPTIONS: list[tuple[str, str]] = [
    ("不使用 Cookie", "none"),
    ("Chrome 瀏覽器", "chrome"),
    ("Edge 瀏覽器", "edge"),
    ("Firefox 瀏覽器", "firefox"),
    ("Brave 瀏覽器", "brave"),
    ("指定 cookies.txt 檔案", "file"),
]

GIF_QUALITY_OPTIONS: list[tuple[str, str, int, int]] = [
    ("省空間（480px / 10fps）", "small", 480, 10),
    ("標準（640px / 12fps）", "medium", 640, 12),
    ("高畫質（800px / 15fps）", "high", 800, 15),
]

RATE_LIMIT_OPTIONS: list[tuple[str, int]] = [
    ("不限速", 0),
    ("10 MB/s", 10 * 1024 * 1024),
    ("5 MB/s", 5 * 1024 * 1024),
    ("2 MB/s", 2 * 1024 * 1024),
    ("1 MB/s", 1 * 1024 * 1024),
]


def get_gif_preset(key: str) -> tuple[int, int]:
    """Return (max_width, fps) for the given GIF preset key."""
    for _, opt_key, width, fps in GIF_QUALITY_OPTIONS:
        if opt_key == key:
            return width, fps
    return 640, 12


def get_filename_template(key: str) -> str:
    """Resolve a filename template key to a yt-dlp outtmpl pattern."""
    for _, opt_key, pattern in FILENAME_TEMPLATE_OPTIONS:
        if opt_key == key:
            return pattern
    return FILENAME_TEMPLATE_OPTIONS[0][2]


def is_frozen() -> bool:
    """Return True when running from a PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False))


def get_app_dir() -> Path:
    """Return the application installation/project root directory."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_resource_dir() -> Path:
    """Return the bundled resources directory (handles PyInstaller _MEIPASS)."""
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return get_app_dir()


def get_user_data_dir() -> Path:
    """Return a writable per-user directory for settings and history."""
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        data_dir = Path(base) / APP_NAME
    else:
        data_dir = Path.home() / f".{APP_NAME.lower()}"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def get_default_download_dir() -> Path:
    """Return the default folder for downloaded media files."""
    downloads = Path.home() / "Downloads"
    return downloads / APP_DISPLAY_NAME if downloads.exists() else Path.home() / APP_NAME


def get_threads_profile_dir() -> Path:
    """Return persistent Playwright browser profile directory for Threads login."""
    profile_dir = get_user_data_dir() / "threads_profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    return profile_dir


def ensure_media_subfolders(base_dir: str | Path) -> tuple[Path, Path, Path]:
    """Ensure base_dir contains default mp4, mp3, and gif subfolders and return their paths."""
    root = Path(base_dir)
    mp4_dir = root / "mp4"
    mp3_dir = root / "mp3"
    gif_dir = root / "gif"
    mp4_dir.mkdir(parents=True, exist_ok=True)
    mp3_dir.mkdir(parents=True, exist_ok=True)
    gif_dir.mkdir(parents=True, exist_ok=True)
    return mp4_dir, mp3_dir, gif_dir


def find_ffmpeg_dir() -> Path | None:
    """Locate a directory containing ffmpeg(.exe), preferring bundled copies."""
    exe_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    app_dir = get_app_dir()
    resource_dir = get_resource_dir()

    candidates = [
        app_dir / "ffmpeg" / "bin",
        app_dir / "ffmpeg",
        app_dir / "bin",
        app_dir,
        resource_dir / "ffmpeg" / "bin",
        resource_dir / "ffmpeg",
        app_dir / "vendor" / "ffmpeg" / "bin",
        app_dir / "vendor" / "ffmpeg",
    ]
    for folder in candidates:
        if (folder / exe_name).is_file():
            return folder

    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return Path(system_ffmpeg).resolve().parent
    return None


def has_ffmpeg() -> bool:
    """Return True if ffmpeg is available locally or in PATH."""
    return find_ffmpeg_dir() is not None


def get_ytdlp_version() -> str:
    """Return the installed yt-dlp version string."""
    try:
        import yt_dlp

        return str(getattr(yt_dlp.version, "__version__", "未知"))
    except Exception:
        return "未知"
