"""Local media converter powered by the bundled FFmpeg binary."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from app.config import find_ffmpeg_dir, get_gif_preset


def convert_local_media(
    input_path: str,
    target_format: str,  # "mp3", "gif", "mp4_compress"
    output_dir: str,
    audio_bitrate: str = "192",
    gif_preset: str = "medium",
) -> str:
    """Convert a local audio/video file using FFmpeg and return the output file path."""
    src = Path(input_path)
    if not src.is_file():
        raise FileNotFoundError(f"找不到來源檔案：{input_path}")

    ffmpeg_dir = find_ffmpeg_dir()
    if ffmpeg_dir is None:
        raise RuntimeError("找不到 FFmpeg，無法進行本機轉檔。")
    ffmpeg_exe = str(ffmpeg_dir / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg"))

    out_root = Path(output_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    stem = src.stem

    if target_format == "mp3":
        dest = out_root / f"{stem}.mp3"
        cmd = [ffmpeg_exe, "-y", "-i", str(src), "-vn", "-ab", f"{audio_bitrate}k", str(dest)]
    elif target_format == "gif":
        width, fps = get_gif_preset(gif_preset)
        dest = out_root / f"{stem}.gif"
        vf = (
            f"fps={fps},scale=min({width}\\,iw):-1:flags=lanczos,"
            "split[s0][s1];[s0]palettegen=stats_mode=diff[p];"
            "[s1][p]paletteuse=dither=bayer:bayer_scale=5"
        )
        cmd = [ffmpeg_exe, "-y", "-i", str(src), "-vf", vf, str(dest)]
    elif target_format == "mp4_compress":
        dest = out_root / f"{stem}_compressed.mp4"
        cmd = [
            ffmpeg_exe,
            "-y",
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
        raise RuntimeError(f"FFmpeg 轉檔失敗：{(proc.stderr or proc.stdout or '')[-250:]}")
    return str(dest)
