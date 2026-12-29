"""Local media converter and simple video trimmer powered by FFmpeg."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from app.config import find_ffmpeg_dir, get_gif_preset


def _fmt_tag(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}h{m:02d}m{s:02d}s" if h > 0 else f"{m:02d}m{s:02d}s"


def convert_local_media(
    input_path: str,
    target_format: str,  # "mp3", "gif", "mp4_compress", "trim"
    output_dir: str,
    audio_bitrate: str = "192",
    gif_preset: str = "medium",
    clip_start: float | None = None,
    clip_end: float | None = None,
    accurate_cut: bool = False,
) -> str:
    """Convert or trim a local audio/video file using FFmpeg and return the output file path."""
    src = Path(input_path)
    if not src.is_file():
        raise FileNotFoundError(f"找不到來源檔案：{input_path}")

    if clip_start is not None and clip_start < 0:
        raise ValueError("開始時間不可小於 0。")
    if clip_end is not None and clip_end <= 0:
        raise ValueError("結束時間必須大於 0。")
    if clip_start is not None and clip_end is not None and clip_end <= clip_start:
        raise ValueError("結束時間必須大於開始時間。")
    if target_format == "trim" and clip_start is None and clip_end is None:
        raise ValueError("裁切影片片段時，請至少填寫「開始時間」或「結束時間」。")

    ffmpeg_dir = find_ffmpeg_dir()
    if ffmpeg_dir is None:
        raise RuntimeError("找不到 FFmpeg，無法進行本機轉檔或裁切。")
    ffmpeg_exe = str(ffmpeg_dir / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg"))

    out_root = Path(output_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    stem = src.stem

    has_clip = clip_start is not None or clip_end is not None
    clip_suffix = ""
    if has_clip:
        s_tag = _fmt_tag(clip_start or 0.0)
        e_tag = _fmt_tag(clip_end) if clip_end is not None else "end"
        clip_suffix = f"_clip_{s_tag}-{e_tag}"

    # Build optional time-range arguments
    # For re-encoding (or accurate cut), put -ss before -i for fast seek + clean re-encode duration
    seek_args: list[str] = []
    if clip_start is not None:
        seek_args += ["-ss", f"{clip_start:.3f}"]
    if clip_end is not None:
        if clip_start is not None:
            seek_args += ["-t", f"{clip_end - clip_start:.3f}"]
        else:
            seek_args += ["-to", f"{clip_end:.3f}"]

    if target_format == "mp3":
        dest = out_root / f"{stem}{clip_suffix}.mp3"
        cmd = [ffmpeg_exe, "-y", *seek_args, "-i", str(src), "-vn", "-ab", f"{audio_bitrate}k", str(dest)]
    elif target_format == "gif":
        width, fps = get_gif_preset(gif_preset)
        dest = out_root / f"{stem}{clip_suffix}.gif"
        vf = (
            f"fps={fps},scale=min({width}\\,iw):-1:flags=lanczos,"
            "split[s0][s1];[s0]palettegen=stats_mode=diff[p];"
            "[s1][p]paletteuse=dither=bayer:bayer_scale=5"
        )
        cmd = [ffmpeg_exe, "-y", *seek_args, "-i", str(src), "-vf", vf, str(dest)]
    elif target_format == "mp4_compress":
        dest = out_root / f"{stem}{clip_suffix}_compressed.mp4"
        cmd = [
            ffmpeg_exe,
            "-y",
            *seek_args,
            "-i",
            str(src),
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "26",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(dest),
        ]
    elif target_format == "trim":
        dest = out_root / f"{stem}{clip_suffix}.mp4"
        if accurate_cut:
            cmd = [
                ffmpeg_exe,
                "-y",
                *seek_args,
                "-i",
                str(src),
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "20",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                str(dest),
            ]
        else:
            # Fast lossless stream copy (cuts on nearest keyframe)
            cmd = [
                ffmpeg_exe,
                "-y",
                *seek_args,
                "-i",
                str(src),
                "-c",
                "copy",
                "-avoid_negative_ts",
                "make_zero",
                str(dest),
            ]
    else:
        raise ValueError(f"不支援的目標格式：{target_format}")

    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=600,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if proc.returncode != 0 or not dest.is_file():
        raise RuntimeError(f"FFmpeg 處理失敗：{(proc.stderr or proc.stdout or '')[-250:]}")
    return str(dest)
