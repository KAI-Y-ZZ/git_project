"""Computer vision and image processing engine powered by OpenCV, NumPy, and Pillow.

Features:
- Unicode-safe image read/write (supports Chinese file paths on Windows)
- Video metadata probing, frame extraction, and evenly-spaced storyboard generation
- Real-time image filters (Grayscale, Gaussian Blur, Canny Edge, Sharpen, Adaptive Threshold, Sepia)
- Brightness / contrast / saturation adjustments
- Haar Cascade frontal face detection
- Image quality metrics (resolution, brightness, contrast, Laplacian sharpness)
- K-Means dominant color palette extraction & RGB histogram rendering
- Side-by-side comparison export
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FilterMode = Literal[
    "original",
    "grayscale",
    "blur",
    "canny",
    "sharpen",
    "adaptive_thresh",
    "sepia",
]

FILTER_OPTIONS: list[tuple[str, FilterMode]] = [
    ("原圖", "original"),
    ("灰階化", "grayscale"),
    ("高斯模糊", "blur"),
    ("Canny 邊緣偵測", "canny"),
    ("銳化強化", "sharpen"),
    ("自適應二值化", "adaptive_thresh"),
    ("復古懷舊 (Sepia)", "sepia"),
]


@dataclass
class FilterParams:
    mode: FilterMode = "original"
    brightness: float = 0.0       # -100 to +100
    contrast: float = 1.0         # 0.5 to 2.0
    saturation: float = 1.0       # 0.0 to 2.0
    blur_strength: int = 7        # odd kernel size 1..31
    canny_low: int = 60           # 0..255
    canny_high: int = 160         # 0..255
    detect_faces: bool = False


@dataclass
class DominantColor:
    hex_code: str
    rgb: tuple[int, int, int]
    ratio: float  # 0.0 .. 1.0


@dataclass
class ImageMetrics:
    width: int
    height: int
    mean_brightness: float
    contrast_std: float
    sharpness_score: float
    sharpness_label: str
    face_count: int = 0
    face_boxes: list[tuple[int, int, int, int]] = field(default_factory=list)
    dominant_colors: list[DominantColor] = field(default_factory=list)

    @property
    def aspect_ratio_text(self) -> str:
        from math import gcd

        if self.width <= 0 or self.height <= 0:
            return "-"
        g = gcd(self.width, self.height)
        rw, rh = self.width // g, self.height // g
        if rw > 40 or rh > 40:
            return f"{self.width / self.height:.2f}:1"
        return f"{rw}:{rh}"


@dataclass
class VideoInfo:
    path: str
    width: int
    height: int
    fps: float
    frame_count: int
    duration_sec: float


_FACE_CASCADE: cv2.CascadeClassifier | None = None


def _get_face_cascade() -> cv2.CascadeClassifier | None:
    """Lazily load OpenCV's bundled Haar cascade frontal face detector."""
    global _FACE_CASCADE
    if _FACE_CASCADE is not None:
        return _FACE_CASCADE if not _FACE_CASCADE.empty() else None
    xml_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
    if not xml_path.is_file():
        return None
    cascade = cv2.CascadeClassifier(str(xml_path))
    _FACE_CASCADE = cascade
    return cascade if not cascade.empty() else None


def load_image_unicode(path: str | Path) -> np.ndarray:
    """Read an image safely from a path that may contain non-ASCII/Chinese characters."""
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"找不到影像檔案：{file_path}")
    data = np.fromfile(str(file_path), dtype=np.uint8)
    if data.size == 0:
        raise ValueError(f"影像檔案為空：{file_path}")
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"無法解碼影像格式：{file_path.name}")
    return img


def save_image_unicode(path: str | Path, bgr: np.ndarray, quality: int = 92) -> Path:
    """Write a BGR image safely to a path that may contain non-ASCII/Chinese characters."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ext = out_path.suffix.lower() or ".png"
    if ext not in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        ext = ".png"
        out_path = out_path.with_suffix(ext)

    params: list[int] = []
    if ext in (".jpg", ".jpeg"):
        params = [int(cv2.IMWRITE_JPEG_QUALITY), max(50, min(100, int(quality)))]
    elif ext == ".webp":
        params = [int(cv2.IMWRITE_WEBP_QUALITY), max(50, min(100, int(quality)))]

    ok, buf = cv2.imencode(ext, bgr, params)
    if not ok:
        raise RuntimeError(f"影像編碼失敗：{out_path.name}")
    buf.tofile(str(out_path))
    return out_path


def bgr_to_pil(bgr: np.ndarray) -> Image.Image:
    """Convert an OpenCV BGR array to a Pillow RGB Image."""
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    return Image.fromarray(rgb)


def pil_to_bgr(pil_img: Image.Image) -> np.ndarray:
    """Convert a Pillow Image to an OpenCV BGR array."""
    rgb = np.array(pil_img.convert("RGB"))
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def probe_video(path: str | Path) -> VideoInfo:
    """Read resolution, fps, frame count, and duration of a local video file."""
    video_path = Path(path)
    if not video_path.is_file():
        raise FileNotFoundError(f"找不到影片檔案：{video_path}")
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"無法開啟影片檔案：{video_path.name}")
    try:
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duration = (frame_count / fps) if fps > 0 and frame_count > 0 else 0.0
        return VideoInfo(
            path=str(video_path),
            width=width,
            height=height,
            fps=fps,
            frame_count=frame_count,
            duration_sec=duration,
        )
    finally:
        cap.release()


def extract_video_frame(path: str | Path, timestamp_sec: float = 0.0) -> np.ndarray:
    """Extract a single BGR frame at the requested timestamp (in seconds)."""
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError(f"無法開啟影片檔案：{Path(path).name}")
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if fps > 0:
            target_idx = int(max(0.0, timestamp_sec) * fps)
            if frame_count > 0:
                target_idx = min(target_idx, max(0, frame_count - 1))
            cap.set(cv2.CAP_PROP_POS_FRAMES, target_idx)
        else:
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, timestamp_sec) * 1000.0)
        ok, frame = cap.read()
        if not ok or frame is None:
            # Retry from frame 0 if seeking past end failed
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = cap.read()
        if not ok or frame is None:
            raise RuntimeError("無法從此影片擷取影像影格。")
        return frame
    finally:
        cap.release()


def _format_ts(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    m, s = divmod(total, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"


def build_video_storyboard(
    path: str | Path,
    rows: int = 3,
    cols: int = 3,
    cell_width: int = 400,
    padding: int = 10,
) -> np.ndarray:
    """Generate an evenly-spaced video contact sheet (storyboard) with timestamps."""
    info = probe_video(path)
    total_cells = max(1, rows * cols)
    aspect = (info.height / info.width) if info.width > 0 and info.height > 0 else (9 / 16)
    cell_height = max(120, int(round(cell_width * aspect)))

    canvas_w = cols * cell_width + (cols + 1) * padding
    canvas_h = rows * cell_height + (rows + 1) * padding + 52
    canvas = np.full((canvas_h, canvas_w, 3), (24, 30, 42), dtype=np.uint8)

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError(f"無法開啟影片檔案：{Path(path).name}")

    try:
        for i in range(total_cells):
            if info.duration_sec > 0:
                frac = (i + 0.5) / total_cells
                ts = frac * info.duration_sec
            else:
                ts = 0.0
            if info.fps > 0 and info.frame_count > 0:
                fidx = min(info.frame_count - 1, max(0, int(ts * info.fps)))
                cap.set(cv2.CAP_PROP_POS_FRAMES, fidx)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue

            resized = cv2.resize(frame, (cell_width, cell_height), interpolation=cv2.INTER_AREA)
            r, c = divmod(i, cols)
            x0 = padding + c * (cell_width + padding)
            y0 = 52 + padding + r * (cell_height + padding)
            canvas[y0 : y0 + cell_height, x0 : x0 + cell_width] = resized

            # Draw timestamp badge
            label = _format_ts(ts)
            cv2.rectangle(canvas, (x0 + 8, y0 + cell_height - 30), (x0 + 82, y0 + cell_height - 6), (15, 23, 42), -1)
            cv2.putText(
                canvas,
                label,
                (x0 + 16, y0 + cell_height - 12),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (248, 250, 252),
                1,
                cv2.LINE_AA,
            )
    finally:
        cap.release()

    # Draw title header using Pillow so Chinese filenames render cleanly
    pil_canvas = bgr_to_pil(canvas)
    draw = ImageDraw.Draw(pil_canvas)
    font = _load_cjk_font(20)
    title = f"關鍵影格總覽：{Path(path).name}  ({info.width}x{info.height} · {info.fps:.1f} fps · {_format_ts(info.duration_sec)})"
    draw.text((padding + 4, 14), title, fill=(241, 245, 249), font=font)
    return pil_to_bgr(pil_canvas)


def _load_cjk_font(size: int = 18) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        r"C:\Windows\Fonts\msjhbd.ttc",
        r"C:\Windows\Fonts\msjh.ttc",
        r"C:\Windows\Fonts\mingliu.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ]
    for fp in candidates:
        if Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, size)
            except OSError:
                continue
    return ImageFont.load_default()


def detect_faces(bgr: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Detect frontal faces using OpenCV Haar Cascade and return (x, y, w, h) boxes."""
    cascade = _get_face_cascade()
    if cascade is None:
        return []
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    gray = cv2.equalizeHist(gray)
    min_dim = max(24, min(bgr.shape[0], bgr.shape[1]) // 18)
    rects = cascade.detectMultiScale(
        gray,
        scaleFactor=1.1,
        minNeighbors=5,
        minSize=(min_dim, min_dim),
    )
    if len(rects) == 0:
        return []
    return [(int(x), int(y), int(w), int(h)) for (x, y, w, h) in rects]


def extract_dominant_colors(bgr: np.ndarray, k: int = 5) -> list[DominantColor]:
    """Use OpenCV K-Means clustering to find top-k dominant colors in the image."""
    h, w = bgr.shape[:2]
    scale = min(1.0, 160.0 / max(1, max(h, w)))
    small = cv2.resize(bgr, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    pixels = small.reshape((-1, 3)).astype(np.float32)
    if pixels.shape[0] < k:
        k = max(1, pixels.shape[0])

    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 16, 1.0)
    _, labels, centers = cv2.kmeans(pixels, k, None, criteria, 3, cv2.KMEANS_PP_CENTERS)

    counts = np.bincount(labels.flatten(), minlength=k)
    total = float(counts.sum()) or 1.0
    order = np.argsort(-counts)

    palette: list[DominantColor] = []
    for idx in order:
        b, g, r = [int(max(0, min(255, round(v)))) for v in centers[idx]]
        palette.append(
            DominantColor(
                hex_code=f"#{r:02X}{g:02X}{b:02X}",
                rgb=(r, g, b),
                ratio=float(counts[idx]) / total,
            )
        )
    return palette


def analyze_image(bgr: np.ndarray, include_faces: bool = True, palette_k: int = 5) -> ImageMetrics:
    """Compute resolution, brightness, contrast, sharpness, face count, and dominant colors."""
    h, w = bgr.shape[:2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    mean_brightness = float(gray.mean())
    contrast_std = float(gray.std())
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())

    if sharpness >= 180.0:
        sharpness_label = "清晰"
    elif sharpness >= 70.0:
        sharpness_label = "普通"
    else:
        sharpness_label = "略模糊"

    face_boxes = detect_faces(bgr) if include_faces else []
    dominant_colors = extract_dominant_colors(bgr, k=palette_k)

    return ImageMetrics(
        width=w,
        height=h,
        mean_brightness=mean_brightness,
        contrast_std=contrast_std,
        sharpness_score=sharpness,
        sharpness_label=sharpness_label,
        face_count=len(face_boxes),
        face_boxes=face_boxes,
        dominant_colors=dominant_colors,
    )


def apply_filter_pipeline(bgr: np.ndarray, params: FilterParams) -> tuple[np.ndarray, int]:
    """Apply tone adjustments, selected CV filter, and optional face detection overlay.

    Returns (processed_bgr, detected_face_count).
    """
    img = bgr.copy()

    # 1. Brightness & contrast adjustment
    if abs(params.brightness) > 0.5 or abs(params.contrast - 1.0) > 0.01:
        img = cv2.convertScaleAbs(img, alpha=float(params.contrast), beta=float(params.brightness))

    # 2. Saturation adjustment (in HSV space)
    if abs(params.saturation - 1.0) > 0.01:
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32)
        hsv[:, :, 1] = np.clip(hsv[:, :, 1] * float(params.saturation), 0.0, 255.0)
        img = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)

    # 3. Face detection runs on adjusted color frame BEFORE destructive filters like Canny/binary
    face_boxes: list[tuple[int, int, int, int]] = []
    if params.detect_faces:
        face_boxes = detect_faces(img)

    # 4. Main filter mode
    mode = params.mode
    if mode == "grayscale":
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        out = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    elif mode == "blur":
        k = int(params.blur_strength)
        k = max(1, min(31, k))
        if k % 2 == 0:
            k += 1
        out = cv2.GaussianBlur(img, (k, k), 0)
    elif mode == "canny":
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        low = max(0, min(254, int(params.canny_low)))
        high = max(low + 1, min(255, int(params.canny_high)))
        edges = cv2.Canny(gray, low, high)
        out = cv2.cvtColor(edges, cv2.COLOR_GRAY2BGR)
    elif mode == "sharpen":
        kernel = np.array([[0, -1, 0], [-1, 5, -1], [0, -1, 0]], dtype=np.float32)
        out = cv2.filter2D(img, -1, kernel)
    elif mode == "adaptive_thresh":
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        binary = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 15, 5
        )
        out = cv2.cvtColor(binary, cv2.COLOR_GRAY2BGR)
    elif mode == "sepia":
        sepia_matrix = np.array(
            [
                [0.272, 0.534, 0.131],
                [0.349, 0.686, 0.168],
                [0.393, 0.769, 0.189],
            ],
            dtype=np.float32,
        )
        out = np.clip(img.astype(np.float32) @ sepia_matrix.T, 0, 255).astype(np.uint8)
    else:
        out = img

    # 5. Overlay detected face boxes if enabled
    if face_boxes:
        thickness = max(2, min(6, min(out.shape[0], out.shape[1]) // 200))
        font_scale = max(0.5, min(1.1, thickness * 0.25))
        for i, (x, y, w, h) in enumerate(face_boxes, start=1):
            cv2.rectangle(out, (x, y), (x + w, y + h), (37, 99, 235), thickness)
            tag_y = max(22, y - 8)
            cv2.putText(
                out,
                f"Face #{i}",
                (x, tag_y),
                cv2.FONT_HERSHEY_SIMPLEX,
                font_scale,
                (56, 189, 248),
                max(1, thickness - 1),
                cv2.LINE_AA,
            )

    return out, len(face_boxes)


def render_rgb_histogram(bgr: np.ndarray, width: int = 340, height: int = 120) -> Image.Image:
    """Render a smooth RGB channel histogram as a Pillow Image."""
    canvas = np.full((height, width, 3), (15, 23, 42), dtype=np.uint8)

    # Subtle horizontal grid lines
    for frac in (0.25, 0.5, 0.75):
        gy = int(height * frac)
        cv2.line(canvas, (0, gy), (width, gy), (30, 41, 59), 1)

    # OpenCV channel order is B(0), G(1), R(2); we store colors in BGR for canvas
    bgr_colors = [(2, (80, 90, 248)), (1, (128, 222, 74)), (0, (248, 165, 96))]

    for ch_idx, color in bgr_colors:
        hist = cv2.calcHist([bgr], [ch_idx], None, [256], [0, 256]).flatten()
        max_val = float(hist.max())
        if max_val <= 0:
            continue
        hist_norm = (hist / max_val) * (height - 16)
        pts = np.array(
            [
                [int(i * (width - 1) / 255), int(height - 6 - hist_norm[i])]
                for i in range(256)
            ],
            dtype=np.int32,
        )
        cv2.polylines(canvas, [pts], isClosed=False, color=color, thickness=2, lineType=cv2.LINE_AA)

    return bgr_to_pil(canvas)


def create_side_by_side_comparison(
    original_bgr: np.ndarray,
    processed_bgr: np.ndarray,
    label_left: str = "原圖 (Original)",
    label_right: str = "處理後 (Processed)",
    max_side_width: int = 960,
) -> np.ndarray:
    """Create a labeled side-by-side comparison image suitable for reports or sharing."""
    h1, w1 = original_bgr.shape[:2]
    scale = min(1.0, max_side_width / max(1, w1))
    tw, th = max(1, int(w1 * scale)), max(1, int(h1 * scale))
    left = cv2.resize(original_bgr, (tw, th), interpolation=cv2.INTER_AREA)
    right = cv2.resize(processed_bgr, (tw, th), interpolation=cv2.INTER_AREA)

    header_h = 46
    gap = 12
    canvas = np.full((th + header_h + gap, tw * 2 + gap * 3, 3), (20, 27, 38), dtype=np.uint8)
    canvas[header_h : header_h + th, gap : gap + tw] = left
    canvas[header_h : header_h + th, gap * 2 + tw : gap * 2 + tw * 2] = right

    pil_canvas = bgr_to_pil(canvas)
    draw = ImageDraw.Draw(pil_canvas)
    font = _load_cjk_font(20)
    draw.text((gap + 6, 12), label_left, fill=(226, 232, 240), font=font)
    draw.text((gap * 2 + tw + 6, 12), label_right, fill=(96, 165, 250), font=font)
    return pil_to_bgr(pil_canvas)
