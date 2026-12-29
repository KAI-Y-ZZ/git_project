"""Background download queue engine powered by yt-dlp with concurrency and retry support."""

from __future__ import annotations

import os
import queue
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import requests

from app.config import find_ffmpeg_dir, get_filename_template, get_gif_preset
from app.helpers import sanitize_folder_name, translate_ytdlp_error
from app.media_info import format_bytes, strip_ansi
from app.storage import HistoryItem, Storage


class DownloadCancelledError(Exception):
    """Raised internally when a user cancels an active download task."""


@dataclass
class DownloadTask:
    url: str
    fmt: str  # "mp4" or "mp3"
    quality: str  # video height ("best","1080",...) or audio bitrate ("320","192","128")
    output_dir: str
    title: str = ""
    duration: int | None = None
    filename_template: str = "title_id"
    embed_metadata: bool = True
    embed_thumbnail: bool = True
    download_subtitles: bool = False
    subtitle_langs: str = "zh-Hant,zh-TW,zh-Hans,zh,en"
    auto_subtitles: bool = True
    cookie_source: str = "none"
    cookie_file: str = ""
    clip_start: float | None = None
    clip_end: float | None = None
    gif_preset: str = "medium"
    rate_limit_bps: int = 0
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    status: str = "pending"  # pending | downloading | processing | completed | failed | cancelled
    progress: float = 0.0
    speed_text: str = ""
    eta_text: str = ""
    status_text: str = "等待中..."
    file_path: str = ""
    file_size: int = 0
    error: str = ""
    created_at: str = field(default_factory=HistoryItem.now_iso)
    cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)

    def quality_label(self) -> str:
        if self.fmt == "gif":
            w, fps = get_gif_preset(self.gif_preset)
            return f"GIF {w}p/{fps}fps"
        if self.fmt == "thumb":
            return "僅封面縮圖"
        if self.fmt == "sub":
            return "僅字幕 (SRT)"
        base = f"MP3 {self.quality}k" if self.fmt == "mp3" else (
            "MP4 最高畫質" if self.quality == "best" else f"MP4 {self.quality}p"
        )
        extras = []
        if self.download_subtitles and self.fmt == "mp4":
            extras.append("字幕")
        if self.clip_start is not None or self.clip_end is not None:
            extras.append("片段")
        return f"{base} + {'/'.join(extras)}" if extras else base

    def to_queue_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "fmt": self.fmt,
            "quality": self.quality,
            "output_dir": self.output_dir,
            "title": self.title,
            "duration": self.duration,
            "filename_template": self.filename_template,
            "embed_metadata": self.embed_metadata,
            "embed_thumbnail": self.embed_thumbnail,
            "download_subtitles": self.download_subtitles,
            "subtitle_langs": self.subtitle_langs,
            "auto_subtitles": self.auto_subtitles,
            "cookie_source": self.cookie_source,
            "cookie_file": self.cookie_file,
            "clip_start": self.clip_start,
            "clip_end": self.clip_end,
            "gif_preset": self.gif_preset,
            "rate_limit_bps": self.rate_limit_bps,
        }


TaskCallback = Callable[[DownloadTask], None]
CompleteCallback = Callable[[DownloadTask], None]


def build_ydl_options(
    task: DownloadTask,
    progress_hook: Callable[[dict[str, Any]], None],
    postprocessor_hook: Callable[[dict[str, Any]], None],
) -> dict[str, Any]:
    """Build yt-dlp options dict for the given task."""
    output_path = Path(task.output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    ffmpeg_dir = find_ffmpeg_dir()
    template = get_filename_template(task.filename_template)

    opts: dict[str, Any] = {
        "outtmpl": str(output_path / template),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "nocolor": True,
        "windowsfilenames": True,
        "retries": 5,
        "fragment_retries": 5,
        "socket_timeout": 20,
        "progress_hooks": [progress_hook],
        "postprocessor_hooks": [postprocessor_hook],
        "continuedl": True,
    }

    if ffmpeg_dir is not None:
        opts["ffmpeg_location"] = str(ffmpeg_dir)

    if task.rate_limit_bps and int(task.rate_limit_bps) > 0:
        opts["ratelimit"] = int(task.rate_limit_bps)

    # Optional cookies for login-gated / age-restricted videos
    if task.cookie_source == "file" and task.cookie_file and os.path.isfile(task.cookie_file):
        opts["cookiefile"] = task.cookie_file
    elif task.cookie_source in ("chrome", "edge", "firefox", "brave"):
        opts["cookiesfrombrowser"] = (task.cookie_source,)

    postprocessors: list[dict[str, Any]] = []

    if task.fmt == "mp3":
        if ffmpeg_dir is None:
            raise RuntimeError(
                "找不到 FFmpeg，無法轉檔成 MP3。\n"
                "請將 ffmpeg.exe 放到程式資料夾的 ffmpeg\\bin 目錄或加入系統 PATH。"
            )
        opts["format"] = "bestaudio/best"
        postprocessors.append(
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": str(task.quality or "192"),
            }
        )
        if task.embed_metadata:
            postprocessors.append({"key": "FFmpegMetadata"})
        if task.embed_thumbnail:
            opts["writethumbnail"] = True
            postprocessors.append({"key": "FFmpegThumbnailsConvertor", "format": "jpg"})
            postprocessors.append({"key": "EmbedThumbnail"})
    elif task.fmt == "gif":
        if ffmpeg_dir is None:
            raise RuntimeError("找不到 FFmpeg，無法轉檔成 GIF。")
        opts["format"] = "bestvideo[ext=mp4][height<=720]/best[ext=mp4][height<=720]/best"
        opts["merge_output_format"] = "mp4"
    elif task.fmt == "thumb":
        opts["skip_download"] = True
        opts["writethumbnail"] = True
        if ffmpeg_dir is not None:
            postprocessors.append({"key": "FFmpegThumbnailsConvertor", "format": "jpg"})
    elif task.fmt == "sub":
        opts["skip_download"] = True
        langs = [lang.strip() for lang in task.subtitle_langs.split(",") if lang.strip()] or ["zh-Hant", "zh", "en"]
        opts["writesubtitles"] = True
        opts["writeautomaticsub"] = bool(task.auto_subtitles)
        opts["subtitleslangs"] = langs
        opts["subtitlesformat"] = "srt/vtt/best"
        if ffmpeg_dir is not None:
            postprocessors.append({"key": "FFmpegSubtitlesConvertor", "format": "srt"})
    else:
        if task.quality == "best":
            if ffmpeg_dir is not None:
                opts["format"] = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best[ext=mp4]/best"
                opts["merge_output_format"] = "mp4"
            else:
                opts["format"] = "best[ext=mp4]/best"
        else:
            height = task.quality
            if ffmpeg_dir is not None:
                opts["format"] = (
                    f"bestvideo[ext=mp4][height<={height}]+bestaudio[ext=m4a]/"
                    f"bestvideo[height<={height}]+bestaudio/"
                    f"best[ext=mp4][height<={height}]/best[height<={height}]/best"
                )
                opts["merge_output_format"] = "mp4"
            else:
                opts["format"] = f"best[ext=mp4][height<={height}]/best[height<={height}]/best"

        if task.download_subtitles:
            langs = [lang.strip() for lang in task.subtitle_langs.split(",") if lang.strip()]
            if langs:
                opts["writesubtitles"] = True
                opts["writeautomaticsub"] = bool(task.auto_subtitles)
                opts["subtitleslangs"] = langs
                opts["subtitlesformat"] = "srt/vtt/best"
                if ffmpeg_dir is not None:
                    postprocessors.append({"key": "FFmpegSubtitlesConvertor", "format": "srt"})

        if task.embed_metadata and ffmpeg_dir is not None:
            postprocessors.append({"key": "FFmpegMetadata"})

        if task.embed_thumbnail and ffmpeg_dir is not None:
            opts["writethumbnail"] = True
            postprocessors.append({"key": "FFmpegThumbnailsConvertor", "format": "jpg"})
            postprocessors.append({"key": "EmbedThumbnail"})

    # Optional time-range clipping (requires FFmpeg)
    if (task.clip_start is not None or task.clip_end is not None) and ffmpeg_dir is not None:
        from yt_dlp.utils import download_range_func

        start_s = float(task.clip_start) if task.clip_start is not None else 0.0
        end_s = float(task.clip_end) if task.clip_end is not None else float("inf")
        opts["download_ranges"] = download_range_func(None, [(start_s, end_s)])
        opts["force_keyframes_at_cuts"] = True

    if postprocessors:
        opts["postprocessors"] = postprocessors

    return opts


class DownloadManager:
    """Multi-worker background download manager with progress callbacks, retry, and history logging."""

    def __init__(
        self,
        storage: Storage,
        max_workers: int = 2,
        on_task_update: TaskCallback | None = None,
        on_task_complete: CompleteCallback | None = None,
    ) -> None:
        self._storage = storage
        self._on_task_update = on_task_update
        self._on_task_complete = on_task_complete
        self._queue: queue.Queue[DownloadTask | None] = queue.Queue()
        self._tasks: dict[str, DownloadTask] = {}
        self._task_order: list[str] = []
        self._lock = threading.RLock()
        self._stopped = False
        self._max_workers = max(1, min(3, int(max_workers)))
        self._workers: list[threading.Thread] = []
        self._ensure_workers(self._max_workers)

    def _ensure_workers(self, count: int) -> None:
        with self._lock:
            target = max(1, min(3, int(count)))
            self._max_workers = target
            while len(self._workers) < target:
                idx = len(self._workers) + 1
                worker = threading.Thread(
                    target=self._worker_loop,
                    args=(idx,),
                    name=f"DownloadWorker-{idx}",
                    daemon=True,
                )
                self._workers.append(worker)
                worker.start()

    def set_max_workers(self, count: int) -> None:
        """Update concurrency limit (new workers start immediately; excess workers idle gracefully)."""
        self._ensure_workers(count)

    def enqueue(self, task: DownloadTask) -> DownloadTask:
        with self._lock:
            if not task.title:
                task.title = task.url
            self._tasks[task.id] = task
            self._task_order.insert(0, task.id)
        self._notify(task)
        self._queue.put(task)
        return task

    def retry_task(self, task_id: str) -> DownloadTask | None:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task or task.status not in ("failed", "cancelled"):
                return None
            task.status = "pending"
            task.progress = 0.0
            task.speed_text = ""
            task.eta_text = ""
            task.status_text = "等待重試..."
            task.error = ""
            task.cancel_event = threading.Event()
        self._notify(task)
        self._queue.put(task)
        return task

    def get_tasks(self) -> list[DownloadTask]:
        with self._lock:
            return [self._tasks[tid] for tid in self._task_order if tid in self._tasks]

    def get_active_count(self) -> int:
        with self._lock:
            return sum(
                1 for task in self._tasks.values()
                if task.status in ("pending", "downloading", "processing")
            )

    def cancel_task(self, task_id: str) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task or task.status in ("completed", "failed", "cancelled"):
                return
            task.cancel_event.set()
            if task.status == "pending":
                task.status = "cancelled"
                task.status_text = "已取消"
                task.speed_text = ""
                task.eta_text = ""
                self._record_history(task)
        if task:
            self._notify(task)

    def clear_finished(self) -> list[str]:
        removed: list[str] = []
        with self._lock:
            for tid in list(self._task_order):
                task = self._tasks.get(tid)
                if task and task.status in ("completed", "failed", "cancelled"):
                    removed.append(tid)
                    self._task_order.remove(tid)
                    del self._tasks[tid]
        return removed

    def cancel_all(self) -> None:
        to_notify: list[DownloadTask] = []
        with self._lock:
            for task in self._tasks.values():
                if task.status in ("completed", "failed", "cancelled"):
                    continue
                task.cancel_event.set()
                if task.status == "pending":
                    task.status = "cancelled"
                    task.status_text = "已取消"
                    task.speed_text = ""
                    task.eta_text = ""
                    self._record_history(task)
                    to_notify.append(task)
        for task in to_notify:
            self._notify(task)

    def persist_pending_queue(self) -> None:
        with self._lock:
            pending = [
                self._tasks[tid].to_queue_dict()
                for tid in reversed(self._task_order)
                if tid in self._tasks and self._tasks[tid].status in ("pending", "downloading", "processing")
            ]
        self._storage.save_pending_queue(pending)

    def shutdown(self) -> None:
        self.persist_pending_queue()
        self._stopped = True
        with self._lock:
            for task in self._tasks.values():
                if task.status in ("pending", "downloading"):
                    task.cancel_event.set()
            worker_count = len(self._workers)
        for _ in range(worker_count):
            self._queue.put(None)

    def _notify(self, task: DownloadTask) -> None:
        if self._on_task_update is not None:
            try:
                self._on_task_update(task)
            except Exception:
                pass

    def _record_history(self, task: DownloadTask) -> None:
        item = HistoryItem(
            id=task.id,
            title=task.title or task.url,
            url=task.url,
            fmt=task.fmt,
            quality=task.quality,
            file_path=task.file_path,
            file_size=task.file_size,
            status=task.status,
            error=task.error,
            duration=task.duration,
            created_at=HistoryItem.now_iso(),
        )
        self._storage.add_history(item)

    def _worker_loop(self, worker_index: int) -> None:
        while not self._stopped:
            if worker_index > self._max_workers:
                # Extra worker idles if user lowered concurrency limit
                threading.Event().wait(0.5)
                continue
            try:
                task = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if task is None:
                break
            if task.cancel_event.is_set() or task.status == "cancelled":
                self._queue.task_done()
                continue
            try:
                self._run_task(task)
            finally:
                self._queue.task_done()

    def _has_audio_stream(self, input_path: str) -> bool:
        ffmpeg_dir = find_ffmpeg_dir()
        if ffmpeg_dir is None:
            return True
        ffprobe_exe = ffmpeg_dir / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
        if not ffprobe_exe.is_file():
            return True
        try:
            proc = subprocess.run(
                [
                    str(ffprobe_exe),
                    "-v",
                    "error",
                    "-select_streams",
                    "a:0",
                    "-show_entries",
                    "stream=codec_type",
                    "-of",
                    "csv=p=0",
                    input_path,
                ],
                capture_output=True,
                text=True,
                timeout=15,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return bool((proc.stdout or "").strip())
        except Exception:
            return True

    def _convert_video_to_gif(self, input_path: str, output_gif: str, preset: str = "medium") -> None:
        ffmpeg_dir = find_ffmpeg_dir()
        if ffmpeg_dir is None:
            raise RuntimeError("找不到 FFmpeg，無法轉檔成 GIF。")
        ffmpeg_exe = str(ffmpeg_dir / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg"))
        width, fps = get_gif_preset(preset)
        vf = (
            f"fps={fps},scale=min({width}\\,iw):-1:flags=lanczos,"
            "split[s0][s1];[s0]palettegen=stats_mode=diff[p];"
            "[s1][p]paletteuse=dither=bayer:bayer_scale=5"
        )
        cmd = [ffmpeg_exe, "-y", "-i", input_path, "-vf", vf, output_gif]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=180,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0 or not os.path.isfile(output_gif):
            raise RuntimeError(f"FFmpeg 轉檔 GIF 失敗：{(proc.stderr or '')[-200:]}")

    def _download_direct_file(self, task: DownloadTask, media_url: str, ext: str) -> str:
        output_path = Path(task.output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        safe_name = sanitize_folder_name(task.title or "threads_media", max_len=100)
        target = output_path / f"{safe_name}.{ext}"
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        with requests.get(media_url, stream=True, timeout=30, headers=headers) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("content-length") or 0)
            downloaded = 0
            last_ts = 0.0
            with open(target, "wb") as f:
                for chunk in resp.iter_content(chunk_size=65536):
                    if task.cancel_event.is_set():
                        raise DownloadCancelledError("使用者取消下載")
                    if not chunk:
                        continue
                    f.write(chunk)
                    downloaded += len(chunk)
                    now = time.monotonic()
                    if total > 0 and now - last_ts >= 0.15:
                        last_ts = now
                        task.progress = min(0.95, downloaded / total)
                        task.status_text = f"下載中 {task.progress * 100:.1f}%（{format_bytes(downloaded)} / {format_bytes(total)}）"
                        self._notify(task)
        return str(target)

    def _run_task(self, task: DownloadTask) -> None:
        import yt_dlp
        from app.threads_extractor import extract_threads_media, is_threads_url

        task.status = "downloading"
        task.status_text = "正在準備下載..."
        task.progress = 0.0
        self._notify(task)

        last_reported_file = {"path": ""}
        last_ui_notify = {"ts": 0.0}

        try:
            # Handle Threads links AND direct Meta CDN URLs chosen from Threads multi-media preview
            url_lower = task.url.lower()
            is_direct_meta_media = (
                ("fbcdn.net" in url_lower or "cdninstagram.com" in url_lower)
                and (".mp4" in url_lower or ".gif" in url_lower)
            )
            if is_threads_url(task.url) or is_direct_meta_media:
                if is_direct_meta_media:
                    direct_type = "gif" if ".gif" in url_lower else "mp4"
                    media_url = task.url
                else:
                    task.status_text = "正在透過瀏覽器解析 Threads..."
                    self._notify(task)
                    res = extract_threads_media(task.url)
                    if res.title:
                        task.title = res.title
                    direct_type = res.media_type
                    media_url = res.media_url
                if task.cancel_event.is_set():
                    raise DownloadCancelledError("使用者取消下載")

                if direct_type == "gif":
                    if task.fmt == "mp3":
                        raise RuntimeError("這則 Threads 貼文是無聲 GIF 動圖，無法轉成 MP3。")
                    final_path = self._download_direct_file(task, media_url, "gif")
                else:
                    raw_mp4 = self._download_direct_file(task, media_url, "mp4")
                    if task.fmt == "gif":
                        task.status = "processing"
                        task.status_text = "正在轉檔成 GIF 動圖..."
                        self._notify(task)
                        final_path = str(Path(raw_mp4).with_suffix(".gif"))
                        self._convert_video_to_gif(raw_mp4, final_path, task.gif_preset)
                        try:
                            os.remove(raw_mp4)
                        except OSError:
                            pass
                    elif task.fmt == "mp3":
                        ffmpeg_dir = find_ffmpeg_dir()
                        if ffmpeg_dir is None:
                            raise RuntimeError("找不到 FFmpeg，無法轉檔成 MP3。")
                        if not self._has_audio_stream(raw_mp4):
                            try:
                                os.remove(raw_mp4)
                            except OSError:
                                pass
                            raise RuntimeError("這支 Threads 影片／動圖沒有音軌（無聲影片），無法轉成 MP3。")
                        task.status = "processing"
                        task.status_text = "正在轉檔成 MP3..."
                        self._notify(task)
                        ffmpeg_exe = str(ffmpeg_dir / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg"))
                        final_path = str(Path(raw_mp4).with_suffix(".mp3"))
                        proc = subprocess.run(
                            [ffmpeg_exe, "-y", "-i", raw_mp4, "-vn", "-ab", f"{task.quality or '192'}k", final_path],
                            capture_output=True,
                            text=True,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                        )
                        if proc.returncode != 0 or not os.path.isfile(final_path):
                            raise RuntimeError(f"轉檔成 MP3 失敗：{(proc.stderr or '')[-160:]}")
                        try:
                            os.remove(raw_mp4)
                        except OSError:
                            pass
                    else:
                        final_path = raw_mp4

                task.file_path = final_path
                if final_path and os.path.isfile(final_path):
                    task.file_size = os.path.getsize(final_path)
                task.status = "completed"
                task.progress = 1.0
                task.speed_text = ""
                task.eta_text = ""
                size_label = format_bytes(task.file_size) if task.file_size else ""
                task.status_text = f"下載完成（{size_label}）" if size_label else "下載完成"
                self._record_history(task)
                self._notify(task)
                if self._on_task_complete is not None:
                    try:
                        self._on_task_complete(task)
                    except Exception:
                        pass
                return
        except DownloadCancelledError:
            task.status = "cancelled"
            task.speed_text = ""
            task.eta_text = ""
            task.status_text = "已取消"
            task.error = ""
            self._record_history(task)
            self._notify(task)
            return
        except Exception as exc:
            task.status = "failed"
            task.speed_text = ""
            task.eta_text = ""
            task.error = str(exc) or "Threads 下載失敗"
            task.status_text = "下載失敗"
            self._record_history(task)
            self._notify(task)
            return

        def progress_hook(data: dict[str, Any]) -> None:
            if task.cancel_event.is_set():
                raise DownloadCancelledError("使用者取消下載")

            state = data.get("status")
            filename = data.get("filename")
            if isinstance(filename, str) and filename:
                last_reported_file["path"] = filename

            if state == "downloading":
                downloaded = data.get("downloaded_bytes") or 0
                total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
                if total > 0:
                    task.progress = min(0.99, max(0.0, downloaded / total))
                speed_str = strip_ansi(str(data.get("_speed_str") or ""))
                eta_str = strip_ansi(str(data.get("_eta_str") or ""))
                task.speed_text = speed_str if speed_str and speed_str != "Unknown" else ""
                task.eta_text = f"剩餘 {eta_str}" if eta_str and eta_str != "Unknown" else ""
                if total > 0:
                    task.status_text = (
                        f"下載中 {task.progress * 100:.1f}%（{format_bytes(downloaded)} / {format_bytes(total)}）"
                    )
                else:
                    task.status_text = f"下載中（{format_bytes(downloaded)}）"
                now = time.monotonic()
                if now - last_ui_notify["ts"] >= 0.15 or task.progress >= 0.99:
                    last_ui_notify["ts"] = now
                    self._notify(task)
            elif state == "finished":
                task.progress = 0.99
                task.status = "processing"
                task.speed_text = ""
                task.eta_text = ""
                task.status_text = "正在合併／轉檔..."
                last_ui_notify["ts"] = time.monotonic()
                self._notify(task)

        def postprocessor_hook(data: dict[str, Any]) -> None:
            if task.cancel_event.is_set():
                raise DownloadCancelledError("使用者取消下載")
            info_dict = data.get("info_dict") or {}
            filepath = info_dict.get("filepath") or info_dict.get("_filename")
            if isinstance(filepath, str) and filepath:
                last_reported_file["path"] = filepath

        try:
            opts = build_ydl_options(task, progress_hook, postprocessor_hook)
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(task.url, download=True)

            if task.cancel_event.is_set():
                raise DownloadCancelledError("使用者取消下載")

            if isinstance(info, dict):
                if info.get("title"):
                    task.title = str(info["title"])
                if isinstance(info.get("duration"), (int, float)):
                    task.duration = int(info["duration"])
                requested = info.get("requested_downloads")
                if isinstance(requested, list) and requested and isinstance(requested[0], dict):
                    fp = requested[0].get("filepath")
                    if isinstance(fp, str) and fp:
                        last_reported_file["path"] = fp

            final_path = last_reported_file["path"]
            if task.fmt == "mp3" and final_path and not final_path.lower().endswith(".mp3"):
                mp3_candidate = str(Path(final_path).with_suffix(".mp3"))
                if os.path.isfile(mp3_candidate):
                    final_path = mp3_candidate
            elif task.fmt == "gif" and final_path and not final_path.lower().endswith(".gif"):
                task.status = "processing"
                task.status_text = "正在轉檔成 GIF 動圖..."
                self._notify(task)
                gif_path = str(Path(final_path).with_suffix(".gif"))
                self._convert_video_to_gif(final_path, gif_path, task.gif_preset)
                try:
                    os.remove(final_path)
                except OSError:
                    pass
                final_path = gif_path
            elif task.fmt in ("thumb", "sub"):
                # Point to the downloaded output folder since skip_download doesn't emit a single video filepath
                final_path = final_path if (final_path and os.path.isfile(final_path)) else task.output_dir

            task.file_path = final_path
            if final_path and os.path.isfile(final_path):
                task.file_size = os.path.getsize(final_path)

            task.status = "completed"
            task.progress = 1.0
            task.speed_text = ""
            task.eta_text = ""
            size_label = format_bytes(task.file_size) if task.file_size else ""
            task.status_text = f"下載完成（{size_label}）" if size_label else "下載完成"
            self._record_history(task)
            self._notify(task)
            if self._on_task_complete is not None:
                try:
                    self._on_task_complete(task)
                except Exception:
                    pass

        except DownloadCancelledError:
            task.status = "cancelled"
            task.speed_text = ""
            task.eta_text = ""
            task.status_text = "已取消"
            task.error = ""
            self._record_history(task)
            self._notify(task)

        except Exception as exc:
            message = strip_ansi(str(exc))
            if "ERROR:" in message:
                message = message.split("ERROR:", 1)[1].strip()
            task.status = "failed"
            task.speed_text = ""
            task.eta_text = ""
            task.error = translate_ytdlp_error(message)
            task.status_text = "下載失敗"
            self._record_history(task)
            self._notify(task)
