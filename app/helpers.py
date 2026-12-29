"""User-friendly helpers: Chinese error translation, notifications, shortcuts, and timestamps."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import requests

from app.config import APP_DISPLAY_NAME, APP_NAME, get_app_dir, get_resource_dir, is_frozen

INVALID_FOLDER_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def sanitize_folder_name(name: str, max_len: int = 60) -> str:
    """Convert an arbitrary title into a safe Windows folder name."""
    cleaned = INVALID_FOLDER_CHARS_RE.sub("_", (name or "").strip()).strip(". ")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        return "播放清單"
    return cleaned[:max_len].strip(". ") or "播放清單"


def parse_timestamp_to_seconds(text: str) -> float | None:
    """Parse SS, MM:SS, or HH:MM:SS into seconds. Returns None if blank or invalid."""
    raw = (text or "").strip()
    if not raw:
        return None
    parts = raw.split(":")
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        return None
    if any(n < 0 for n in nums):
        return None
    if len(nums) == 1:
        return nums[0]
    if len(nums) == 2:
        return nums[0] * 60 + nums[1]
    if len(nums) == 3:
        return nums[0] * 3600 + nums[1] * 60 + nums[2]
    return None


def translate_ytdlp_error(raw: str) -> str:
    """Translate common English yt-dlp errors into friendly Traditional Chinese explanations."""
    text = (raw or "").strip()
    lower = text.lower()

    mappings: list[tuple[tuple[str, ...], str]] = [
        (("private video", "this video is private"), "這部影片是「私人影片」，目前無法下載。"),
        (("video unavailable", "has been removed", "deleted", "no longer available"), "這部影片已被刪除、下架或目前無法觀看。"),
        (("sign in to confirm your age", "age-restricted", "confirm your age"), "這部影片有年齡限制，請到「偏好設定」選擇已登入的瀏覽器 Cookie 後再試。"),
        (("members-only", "join this channel", "subscribers only"), "這部影片是會員限定內容，需要登入且有權限的帳號（可到設定開啟 Cookie）。"),
        (("empty media response", "use --cookies-from-browser", "not available for unauthenticated"), "這個網站（例如 Instagram／X）需要登入才能抓這篇內容。\n由於 Chrome/Edge 會加密鎖住 Cookie，建議在偏好設定改用「指定 cookies.txt 檔案」。"),
        (("sign in to confirm", "login required", "please log in"), "網站要求先登入帳號才能存取，可到「偏好設定」選擇「指定 cookies.txt 檔案」。"),
        (("http error 403", "forbidden"), "網站拒絕存取（403），可能是連結過期、需要登入 Cookie，或需要更新 yt-dlp。"),
        (("http error 404", "not found"), "找不到這部影片或網址已失效（404）。"),
        (("http error 429", "too many requests"), "請求太頻繁被網站暫時限制，請等幾分鐘後再試。"),
        (("unsupported url",), "目前不支援這個網址格式，請確認複製的是單一影片或播放清單網址。"),
        (("timed out", "getaddrinfo failed", "connection reset", "network is unreachable"), "網路連線失敗或逾時，請確認網路狀態後再按「重試」。"),
        (("ffmpeg", "ffprobe"), "找不到 FFmpeg 轉檔工具，請確認程式資料夾完整或未被防毒軟體誤刪。"),
        (("no video formats found", "requested format is not available"), "找不到指定的畫質或格式，可以試著改選其他畫質再試一次。"),
        (("cookies", "could not copy chrome cookie", "dpapi"), "讀取瀏覽器 Cookie 失敗（可能瀏覽器正在執行或加密），建議改用 Firefox 或匯出 cookies.txt。"),
        (("live event will begin", "premiere"), "這場直播或首播尚未開始，請等結束後再下載。"),
    ]

    for keywords, zh_msg in mappings:
        if any(kw in lower for kw in keywords):
            return zh_msg

    return f"下載失敗：{text[:120]}" if text else "下載失敗，請確認連結是否正確或網路是否正常。"


def _ps_escape(value: str) -> str:
    return value.replace("'", "''")


def create_desktop_shortcut() -> tuple[bool, str]:
    """Create a Windows Desktop shortcut pointing to the running app."""
    if os.name != "nt":
        return False, "僅支援 Windows 系統建立桌面捷徑。"

    try:
        if is_frozen():
            target = str(Path(sys.executable).resolve())
            args = ""
            work_dir = str(Path(target).parent)
        else:
            py_dir = Path(sys.executable).resolve().parent
            pythonw = py_dir / "pythonw.exe"
            target = str(pythonw if pythonw.is_file() else Path(sys.executable).resolve())
            main_py = str(get_app_dir() / "app" / "main.py")
            args = f'"{main_py}"'
            work_dir = str(get_app_dir())

        icon_path = ""
        for base in (get_app_dir(), get_resource_dir()):
            cand = base / "assets" / "app.ico"
            if cand.is_file():
                icon_path = str(cand)
                break

        shortcut_name = f"{APP_DISPLAY_NAME}.lnk"
        ps_script = (
            "$ws = New-Object -ComObject WScript.Shell; "
            "$desk = [Environment]::GetFolderPath('Desktop'); "
            f"$lnk = $ws.CreateShortcut((Join-Path $desk '{_ps_escape(shortcut_name)}')); "
            f"$lnk.TargetPath = '{_ps_escape(target)}'; "
            f"$lnk.Arguments = '{_ps_escape(args)}'; "
            f"$lnk.WorkingDirectory = '{_ps_escape(work_dir)}'; "
            f"$lnk.Description = '{_ps_escape(APP_DISPLAY_NAME)} ({APP_NAME})'; "
        )
        if icon_path:
            ps_script += f"$lnk.IconLocation = '{_ps_escape(icon_path)},0'; "
        elif is_frozen():
            ps_script += f"$lnk.IconLocation = '{_ps_escape(target)},0'; "
        ps_script += "$lnk.Save()"

        proc = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0:
            return True, f"已在桌面建立「{APP_DISPLAY_NAME}」捷徑！"
        return False, (proc.stderr or proc.stdout or "建立捷徑失敗").strip()
    except Exception as exc:
        return False, str(exc)


def show_windows_notification(title: str, message: str) -> None:
    """Display a non-blocking Windows tray balloon notification."""
    if os.name != "nt":
        return

    safe_title = _ps_escape(title[:60])
    safe_msg = _ps_escape(message[:200])

    def _run() -> None:
        ps_script = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "Add-Type -AssemblyName System.Drawing; "
            "$n = New-Object System.Windows.Forms.NotifyIcon; "
            "$n.Icon = [System.Drawing.SystemIcons]::Information; "
            "$n.Visible = $true; "
            f"$n.ShowBalloonTip(4000, '{safe_title}', '{safe_msg}', [System.Windows.Forms.ToolTipIcon]::Info); "
            "Start-Sleep -Seconds 5; "
            "$n.Dispose()"
        )
        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=12,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()


def check_latest_ytdlp_release() -> tuple[str | None, str | None]:
    """Query GitHub API for the latest yt-dlp release tag and HTML URL."""
    try:
        resp = requests.get(
            "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest",
            timeout=10,
            headers={"Accept": "application/vnd.github+json", "User-Agent": APP_NAME},
        )
        resp.raise_for_status()
        data = resp.json()
        return str(data.get("tag_name") or ""), str(data.get("html_url") or "https://github.com/yt-dlp/yt-dlp/releases/latest")
    except Exception:
        return None, None


def set_prevent_sleep(prevent: bool) -> None:
    """Temporarily prevent Windows from entering sleep while downloads are active."""
    if os.name != "nt":
        return
    try:
        import ctypes

        ES_CONTINUOUS = 0x80000000
        ES_SYSTEM_REQUIRED = 0x00000001
        flags = (ES_CONTINUOUS | ES_SYSTEM_REQUIRED) if prevent else ES_CONTINUOUS
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except Exception:
        pass


def get_free_disk_mb(path: str | Path) -> float | None:
    """Return free disk space in MB for the target folder (or its nearest existing parent)."""
    try:
        target = Path(path).resolve()
        while not target.exists() and target.parent != target:
            target = target.parent
        usage = shutil.disk_usage(target)
        return usage.free / (1024 * 1024)
    except Exception:
        return None
