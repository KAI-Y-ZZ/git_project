"""Media metadata extraction, thumbnail loading, and formatting helpers."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from typing import Any

import requests
from PIL import Image

URL_PATTERN = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*m")


@dataclass
class PlaylistEntry:
    title: str
    url: str
    duration: int | None = None
    thumbnail_url: str | None = None


@dataclass
class MediaPreview:
    url: str
    title: str
    uploader: str = ""
    duration: int | None = None
    thumbnail_url: str | None = None
    is_playlist: bool = False
    entries: list[PlaylistEntry] = field(default_factory=list)
    extractor: str = ""


def strip_ansi(text: str) -> str:
    """Remove ANSI color codes emitted by yt-dlp."""
    return ANSI_ESCAPE_RE.sub("", text).strip()


def extract_urls_from_text(text: str) -> list[str]:
    """Extract deduplicated HTTP(S) URLs from pasted text."""
    seen: set[str] = set()
    urls: list[str] = []
    for match in URL_PATTERN.findall(text):
        cleaned = match.rstrip(".,;)]}")
        if cleaned not in seen:
            seen.add(cleaned)
            urls.append(cleaned)
    return urls


def format_duration(seconds: int | float | None) -> str:
    """Format seconds into MM:SS or HH:MM:SS."""
    if seconds is None:
        return "--:--"
    total = max(0, int(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_bytes(size: int | float | None) -> str:
    """Format byte size into human-readable string."""
    if not size or size <= 0:
        return "-"
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} TB"


def _normalize_entry_url(entry: dict[str, Any]) -> str | None:
    url = entry.get("webpage_url") or entry.get("url")
    if not url:
        return None
    if url.startswith("http://") or url.startswith("https://"):
        return url
    extractor = str(entry.get("ie_key") or entry.get("extractor") or "").lower()
    if "youtube" in extractor or len(url) == 11:
        return f"https://www.youtube.com/watch?v={url}"
    return None


def _pick_thumbnail(info: dict[str, Any]) -> str | None:
    thumb = info.get("thumbnail")
    if isinstance(thumb, str) and thumb.startswith(("http://", "https://")):
        return thumb
    thumbnails = info.get("thumbnails")
    if isinstance(thumbnails, list):
        for candidate in reversed(thumbnails):
            if isinstance(candidate, dict):
                cand_url = candidate.get("url")
                if isinstance(cand_url, str) and cand_url.startswith(("http://", "https://")):
                    return cand_url
    return None


def fetch_media_preview(url: str, playlist_limit: int = 50) -> MediaPreview:
    """Fetch metadata for a single video or playlist without downloading."""
    from app.threads_extractor import extract_threads_media, is_threads_url

    if is_threads_url(url):
        res = extract_threads_media(url)
        items = res.items or []
        if len(items) > 1:
            entries = [
                PlaylistEntry(
                    title=it.label,
                    url=it.media_url,
                    duration=None,
                    thumbnail_url=it.thumbnail_url,
                )
                for it in items
            ]
            return MediaPreview(
                url=res.page_url,
                title=f"{res.title}（偵測到 {len(items)} 個媒體，預設僅勾選第 1 個主貼文）",
                uploader="Threads",
                duration=None,
                thumbnail_url=res.thumbnail_url,
                is_playlist=True,
                entries=entries,
                extractor="Threads Multi",
            )
        return MediaPreview(
            url=res.page_url,
            title=res.title,
            uploader="Threads",
            duration=None,
            thumbnail_url=res.thumbnail_url,
            is_playlist=False,
            entries=[],
            extractor=f"Threads ({res.media_type.upper()})",
        )

    import yt_dlp  # Imported lazily so app startup stays fast

    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": "in_playlist",
        "playlistend": max(1, playlist_limit),
        "socket_timeout": 15,
    }

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)

    if not info:
        raise ValueError("無法取得該連結的影音資訊")

    raw_entries = info.get("entries")
    is_playlist = info.get("_type") == "playlist" or isinstance(raw_entries, list)

    if is_playlist and isinstance(raw_entries, list):
        entries: list[PlaylistEntry] = []
        for entry in raw_entries:
            if not isinstance(entry, dict):
                continue
            entry_url = _normalize_entry_url(entry)
            if not entry_url:
                continue
            entries.append(
                PlaylistEntry(
                    title=str(entry.get("title") or "未命名影片"),
                    url=entry_url,
                    duration=int(entry["duration"]) if isinstance(entry.get("duration"), (int, float)) else None,
                    thumbnail_url=_pick_thumbnail(entry),
                )
            )
        cover_thumb = _pick_thumbnail(info)
        if not cover_thumb and entries:
            cover_thumb = entries[0].thumbnail_url
        return MediaPreview(
            url=str(info.get("webpage_url") or url),
            title=str(info.get("title") or "播放清單"),
            uploader=str(info.get("uploader") or info.get("channel") or ""),
            duration=None,
            thumbnail_url=cover_thumb,
            is_playlist=True,
            entries=entries,
            extractor=str(info.get("extractor_key") or info.get("extractor") or ""),
        )

    duration_val = info.get("duration")
    return MediaPreview(
        url=str(info.get("webpage_url") or url),
        title=str(info.get("title") or "未命名影音"),
        uploader=str(info.get("uploader") or info.get("channel") or ""),
        duration=int(duration_val) if isinstance(duration_val, (int, float)) else None,
        thumbnail_url=_pick_thumbnail(info),
        is_playlist=False,
        entries=[],
        extractor=str(info.get("extractor_key") or info.get("extractor") or ""),
    )


def fetch_thumbnail_image(url: str | None, max_size: tuple[int, int] = (256, 144)) -> Image.Image | None:
    """Download and resize a thumbnail image. Returns None on failure."""
    if not url:
        return None
    try:
        resp = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        resp.raise_for_status()
        image = Image.open(io.BytesIO(resp.content)).convert("RGB")
        image.thumbnail(max_size, Image.Resampling.LANCZOS)
        return image
    except Exception:
        return None
