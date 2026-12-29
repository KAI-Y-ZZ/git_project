"""Generate assets/app.ico and assets/app.png from assets/icon_source.(jpg|png)."""

from __future__ import annotations

from collections import deque
from pathlib import Path
from PIL import Image


def remove_outer_white_bg(img: Image.Image, threshold: int = 240) -> Image.Image:
    """Flood-fill from image borders to make only outer white background transparent."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    pixels = rgba.load()
    visited = [[False] * w for _ in range(h)]
    queue: deque[tuple[int, int]] = deque()

    def is_bg(r: int, g: int, b: int) -> bool:
        return r >= threshold and g >= threshold and b >= threshold

    for x in range(w):
        for y in (0, h - 1):
            r, g, b, _ = pixels[x, y]
            if is_bg(r, g, b):
                visited[y][x] = True
                queue.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if not visited[y][x]:
                r, g, b, _ = pixels[x, y]
                if is_bg(r, g, b):
                    visited[y][x] = True
                    queue.append((x, y))

    while queue:
        cx, cy = queue.popleft()
        pixels[cx, cy] = (255, 255, 255, 0)
        for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
            if 0 <= nx < w and 0 <= ny < h and not visited[ny][nx]:
                r, g, b, _ = pixels[nx, ny]
                if is_bg(r, g, b):
                    visited[ny][nx] = True
                    queue.append((nx, ny))

    return rgba


def make_square_centered(img: Image.Image, target_size: int = 256, padding_ratio: float = 0.06) -> Image.Image:
    bbox = img.getbbox()
    cropped = img.crop(bbox) if bbox else img
    cw, ch = cropped.size
    max_side = max(cw, ch)
    canvas = Image.new("RGBA", (max_side, max_side), (0, 0, 0, 0))
    canvas.paste(cropped, ((max_side - cw) // 2, (max_side - ch) // 2), cropped)

    inner = max(1, int(target_size * (1.0 - 2 * padding_ratio)))
    resized = canvas.resize((inner, inner), Image.Resampling.LANCZOS)
    final = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))
    offset = (target_size - inner) // 2
    final.paste(resized, (offset, offset), resized)
    return final


def generate_icon(assets_dir: Path) -> None:
    assets_dir.mkdir(parents=True, exist_ok=True)
    source = None
    for candidate in ("icon_source.png", "icon_source.jpg", "icon_source.jpeg", "icon_source.webp"):
        p = assets_dir / candidate
        if p.is_file():
            source = p
            break

    if source is None:
        raise FileNotFoundError(f"No icon_source image found in {assets_dir}")

    img = Image.open(source)
    transparent = remove_outer_white_bg(img, threshold=238)
    icon_256 = make_square_centered(transparent, target_size=256, padding_ratio=0.05)

    png_path = assets_dir / "app.png"
    ico_path = assets_dir / "app.ico"
    icon_256.save(png_path, format="PNG")
    icon_256.save(
        ico_path,
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )
    print(f"Generated {ico_path} and {png_path} from {source.name}")


if __name__ == "__main__":
    project_root = Path(__file__).resolve().parent.parent
    generate_icon(project_root / "assets")
