"""Browser-assisted login hub and Threads extractor powered by Playwright.

Uses the user's installed Chrome/Edge with a persistent profile so:
1. Threads posts (including login-gated ones) can be extracted directly.
2. Closing the login browser automatically exports Netscape cookies.txt
   for yt-dlp (bypassing Windows Chrome/Edge App-Bound cookie encryption).
"""

from __future__ import annotations

import os
import re
import shutil
import threading
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from app.config import get_threads_profile_dir, get_user_data_dir

THREADS_HOSTS = ("threads.com", "www.threads.com", "threads.net", "www.threads.net")
IGNORED_SUBSTRINGS = ("rsrc.php", "static.cdninstagram.com", "emoji", "favicon", "profile_pic")
_PROFILE_LOCK = threading.Lock()

LOGIN_SITES: list[dict[str, object]] = [
    {
        "key": "threads",
        "name": "Threads",
        "url": "https://www.threads.com/login",
        "desc": "抓取需要登入或限制受眾的 Threads 影片與 GIF",
        "domains": ("threads.com", "threads.net"),
    },
    {
        "key": "instagram",
        "name": "Instagram",
        "url": "https://www.instagram.com/accounts/login/",
        "desc": "下載 IG 貼文、Reels 短片、限時動態",
        "domains": ("instagram.com",),
    },
    {
        "key": "youtube",
        "name": "YouTube / Google",
        "url": "https://accounts.google.com/ServiceLogin?continue=https://www.youtube.com/",
        "desc": "下載年齡限制影片或會員限定內容",
        "domains": ("youtube.com", "google.com"),
    },
    {
        "key": "bilibili",
        "name": "Bilibili（B站）",
        "url": "https://passport.bilibili.com/login",
        "desc": "下載 1080p60 / 高碼率或會員影片",
        "domains": ("bilibili.com",),
    },
    {
        "key": "twitter",
        "name": "X / Twitter",
        "url": "https://x.com/i/flow/login",
        "desc": "下載需登入才能查看的貼文影片與 GIF",
        "domains": ("x.com", "twitter.com"),
    },
    {
        "key": "facebook",
        "name": "Facebook",
        "url": "https://www.facebook.com/login",
        "desc": "下載社團或需登入的臉書影片",
        "domains": ("facebook.com",),
    },
]


@dataclass
class ThreadsMediaItem:
    media_url: str
    media_type: str  # "mp4" or "gif"
    label: str
    size_bytes: int = 0
    thumbnail_url: str | None = None


@dataclass
class ThreadsMediaResult:
    page_url: str
    title: str
    media_url: str
    media_type: str  # "mp4" or "gif"
    thumbnail_url: str | None = None
    items: list[ThreadsMediaItem] | None = None


def get_auto_cookies_path() -> Path:
    """Return path to the auto-exported Netscape cookies.txt used by yt-dlp."""
    return get_user_data_dir() / "auto_cookies.txt"


def is_threads_url(url: str) -> bool:
    """Return True if url points to Threads."""
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return False
    return host in THREADS_HOSTS or host.endswith(".threads.com") or host.endswith(".threads.net")


def _is_candidate_media_url(url: str) -> bool:
    lower = url.lower()
    if not lower.startswith(("http://", "https://")):
        return False
    if any(bad in lower for bad in IGNORED_SUBSTRINGS):
        return False
    return True


def _strip_byte_range(url: str) -> str:
    """Remove DASH byte-range query params (bytestart/byteend) so Meta CDN returns the full MP4."""
    try:
        parsed = urlparse(url)
        qs = parse_qsl(parsed.query, keep_blank_values=True)
        filtered = [(k, v) for k, v in qs if k.lower() not in ("bytestart", "byteend")]
        if len(filtered) == len(qs):
            return url
        return urlunparse(parsed._replace(query=urlencode(filtered)))
    except Exception:
        return url


def _pick_browser_channel() -> str:
    """Prefer installed Chrome, fall back to Edge."""
    if os.path.isfile(r"C:\Program Files\Google\Chrome\Application\chrome.exe") or os.path.isfile(
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"
    ):
        return "chrome"
    return "msedge"


def _launch_persistent(playwright, headless: bool):
    profile_dir = str(get_threads_profile_dir())
    channel = _pick_browser_channel()
    kwargs = dict(
        user_data_dir=profile_dir,
        headless=headless,
        locale="zh-TW",
        viewport={"width": 1280, "height": 860},
    )
    try:
        return playwright.chromium.launch_persistent_context(channel=channel, **kwargs)
    except Exception:
        fallback = "msedge" if channel == "chrome" else "chrome"
        return playwright.chromium.launch_persistent_context(channel=fallback, **kwargs)


def export_cookies_to_netscape(cookies: list[dict], target_path: Path | None = None) -> int:
    """Write Playwright cookies list to a Netscape-format cookies.txt file for yt-dlp."""
    dest = target_path or get_auto_cookies_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Netscape HTTP Cookie File",
        "# Auto-generated by MediaDownloader login hub",
        "",
    ]
    count = 0
    for c in cookies:
        domain = str(c.get("domain") or "").strip()
        name = str(c.get("name") or "")
        value = str(c.get("value") or "")
        if not domain or not name:
            continue
        include_sub = "TRUE" if domain.startswith(".") else "FALSE"
        path = str(c.get("path") or "/")
        secure = "TRUE" if c.get("secure") else "FALSE"
        expires_raw = c.get("expires", -1)
        try:
            expires = int(expires_raw) if expires_raw and float(expires_raw) > 0 else 0
        except (TypeError, ValueError):
            expires = 0
        lines.append(f"{domain}\t{include_sub}\t{path}\t{secure}\t{expires}\t{name}\t{value}")
        count += 1

    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return count


def get_saved_login_status() -> dict[str, bool]:
    """Check which sites have saved auth cookies in auto_cookies.txt."""
    result = {str(site["key"]): False for site in LOGIN_SITES}
    cookie_file = get_auto_cookies_path()
    if not cookie_file.is_file():
        return result
    try:
        content = cookie_file.read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        return result

    for line in content.splitlines():
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        domain = parts[0]
        for site in LOGIN_SITES:
            key = str(site["key"])
            if any(d in domain for d in site["domains"]):  # type: ignore[union-attr]
                result[key] = True
    return result


def clear_all_saved_logins() -> None:
    """Remove auto_cookies.txt and reset the persistent browser profile."""
    cookie_file = get_auto_cookies_path()
    if cookie_file.is_file():
        try:
            cookie_file.unlink()
        except OSError:
            pass
    profile_dir = get_threads_profile_dir()
    if profile_dir.is_dir():
        shutil.rmtree(profile_dir, ignore_errors=True)
        profile_dir.mkdir(parents=True, exist_ok=True)


def open_site_login_browser(login_url: str) -> int:
    """Open a visible Chrome/Edge window for login; exports Netscape cookies when closed."""
    from playwright.sync_api import sync_playwright

    saved_count = 0
    with _PROFILE_LOCK, sync_playwright() as p:
        context = _launch_persistent(p, headless=False)
        last_cookies: list[dict] = []
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(login_url, wait_until="domcontentloaded", timeout=30000)

        # Poll gently while browser window stays open so we capture the latest cookies before close
        while True:
            try:
                if page.is_closed() or not context.pages:
                    break
                last_cookies = context.cookies()
                page.wait_for_timeout(1500)
            except Exception:
                break

        try:
            latest = context.cookies()
            if latest:
                last_cookies = latest
        except Exception:
            pass

        if last_cookies:
            saved_count = export_cookies_to_netscape(last_cookies)

        try:
            context.close()
        except Exception:
            pass

    return saved_count


def open_threads_login_browser() -> int:
    """Convenience wrapper for Threads login."""
    return open_site_login_browser("https://www.threads.com/login")


def extract_threads_media(url: str, timeout_ms: int = 25000) -> ThreadsMediaResult:
    """Render a Threads URL with installed Chrome/Edge via Playwright and extract video/GIF URL."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("尚未安裝 Playwright，無法解析 Threads 連結。") from exc

    captured_videos: dict[str, int] = {}  # insertion-ordered clean_url -> max size seen
    captured_gifs: dict[str, None] = {}

    with _PROFILE_LOCK, sync_playwright() as p:
        context = _launch_persistent(p, headless=True)
        try:
            page = context.pages[0] if context.pages else context.new_page()

            def on_response(resp) -> None:
                try:
                    resp_url = resp.url
                    if not _is_candidate_media_url(resp_url):
                        return
                    ctype = (resp.headers.get("content-type") or "").lower()
                    clen_raw = resp.headers.get("content-length") or "0"
                    clen = int(clen_raw) if clen_raw.isdigit() else 0
                    clean = _strip_byte_range(resp_url)
                    if "video/" in ctype or ".mp4" in resp_url.lower():
                        # Preserve first-seen order (main post loads before replies!)
                        if clean not in captured_videos:
                            captured_videos[clean] = clen
                        elif clen > captured_videos[clean]:
                            captured_videos[clean] = clen
                    elif "image/gif" in ctype or ".gif" in resp_url.lower():
                        captured_gifs.setdefault(clean, None)
                except Exception:
                    pass

            page.on("response", on_response)
            page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            try:
                page.wait_for_load_state("networkidle", timeout=10000)
            except Exception:
                pass
            page.wait_for_timeout(2500)

            dom_data = page.evaluate(
                """() => {
                    const videos = [];
                    document.querySelectorAll('video').forEach(v => {
                        if (v.currentSrc) videos.push({src: v.currentSrc, poster: v.poster || ''});
                        if (v.src) videos.push({src: v.src, poster: v.poster || ''});
                        v.querySelectorAll('source').forEach(s => {
                            if (s.src) videos.push({src: s.src, poster: v.poster || ''});
                        });
                    });
                    const gifs = [];
                    document.querySelectorAll('img').forEach(img => {
                        const src = img.currentSrc || img.src || '';
                        if (src && (src.toLowerCase().includes('.gif') || src.toLowerCase().includes('giphy') || src.toLowerCase().includes('tenor'))) {
                            gifs.push(src);
                        }
                    });
                    const ogTitle = document.querySelector('meta[property="og:title"]')?.content || '';
                    const ogImg = document.querySelector('meta[property="og:image"]')?.content || '';
                    return {
                        title: ogTitle || document.title || 'Threads 影音',
                        ogImg: ogImg,
                        finalUrl: location.href,
                        videos: videos,
                        gifs: gifs,
                        bodyText: (document.body?.innerText || '').slice(0, 600)
                    };
                }"""
            )
        finally:
            context.close()

    body_text = str(dom_data.get("bodyText") or "")
    title = str(dom_data.get("title") or "Threads 影音").strip()
    title = re.sub(r"\s*\|\s*Threads\s*$", "", title) or "Threads 影音"
    final_url = str(dom_data.get("finalUrl") or url)
    og_img = str(dom_data.get("ogImg") or "") or None

    items: list[ThreadsMediaItem] = []
    seen_urls: set[str] = set()

    def _add_item(media_url: str, media_type: str, size_bytes: int = 0, thumb: str | None = None) -> None:
        clean = _strip_byte_range(media_url)
        if not _is_candidate_media_url(clean) or clean.startswith("blob:") or clean in seen_urls:
            return
        seen_urls.add(clean)
        idx = len(items) + 1
        role = "主貼文（推薦）" if idx == 1 else f"留言／其他來源 {idx}"
        size_hint = f" · 約 {size_bytes / 1024:.0f} KB" if size_bytes > 0 else ""
        items.append(
            ThreadsMediaItem(
                media_url=clean,
                media_type=media_type,
                label=f"{title} [{role} · {media_type.upper()}{size_hint}]",
                size_bytes=size_bytes,
                thumbnail_url=thumb or og_img,
            )
        )

    # 1. DOM <video> URLs (top of page = main post first)
    for entry in dom_data.get("videos") or []:
        _add_item(str(entry.get("src") or ""), "mp4", 0, str(entry.get("poster") or "") or og_img)

    # 2. Captured video network responses in first-seen order (main post loads before replies)
    for clean_url, sz in captured_videos.items():
        _add_item(clean_url, "mp4", sz, og_img)

    # 3. GIFs from DOM or network (e.g. GIPHY / Tenor)
    for g in list(dom_data.get("gifs") or []) + list(captured_gifs.keys()):
        _add_item(str(g), "gif", 0, og_img)

    if items:
        first = items[0]
        return ThreadsMediaResult(
            page_url=final_url,
            title=title,
            media_url=first.media_url,
            media_type=first.media_type,
            thumbnail_url=first.thumbnail_url,
            items=items,
        )

    if any(kw in body_text for kw in ("此內容並未開放所有人查看", "not available to everyone", "Log in to Threads")):
        raise ValueError(
            "這篇 Threads 貼文需要登入才能查看。\n"
            "請先到左側「帳號登入」點「Threads → 開啟登入」完成登入後再試！"
        )

    raise ValueError("在這個 Threads 頁面中找不到可下載的影片或 GIF（貼文可能只包含純文字或靜態圖片）。")
