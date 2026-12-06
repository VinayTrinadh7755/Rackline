from dataclasses import dataclass
from io import BytesIO

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

Box = tuple[int, int, int, int]


@dataclass(frozen=True)
class PreprocessDiagnostics:
    skew_corrected: float
    regions: tuple[Box, ...]


def normalise(image: Image.Image) -> Image.Image:
    return ImageOps.autocontrast(ImageOps.grayscale(image), cutoff=(0, 1)).filter(ImageFilter.MedianFilter(3))


def deskew(image: Image.Image, angle: float) -> Image.Image:
    fill = 255 if image.mode == "L" else "white"
    return image.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=fill)


def estimate_skew(image: Image.Image) -> float:
    probe = image.convert("L")
    probe.thumbnail((720, 720))
    # Focus on the printed form, away from rotation triangles and page edges.
    w, h = probe.size
    quarter_degrees = tuple(step / 4 for step in range(-12, 13))

    def score(angle):
        rotated = np.asarray(deskew(probe, angle))[h // 12:-h // 12, w // 12:-w // 12]
        return np.var((rotated < 148).sum(axis=1))

    if min(w, h) < 24:
        return 0.0
    return max(quarter_degrees, key=lambda angle: (score(angle), -abs(angle)))


def components(active):
    remaining = {tuple(index) for index in np.argwhere(active)}
    while remaining:
        cell = min(remaining)
        remaining.remove(cell)
        stack, group = [cell], [cell]
        while stack:
            y, x = stack.pop()
            for neighbor in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    stack.append(neighbor)
                    group.append(neighbor)
        yield group


def find_dense_regions(image: Image.Image) -> list[Box]:
    probe = image.convert("RGB")
    probe.thumbnail((680, 800))
    pixels = np.asarray(probe, dtype=np.int16)
    red, green, blue = pixels.transpose(2, 0, 1)
    gray = (red + green + blue) / 3
    colored_ink = ((red - green > 23) | (blue - red > 19)) & (gray < 231)
    thresholded = gray < 154
    tile_h, tile_w = 14, 21
    height, width = probe.height // tile_h, probe.width // tile_w

    def tiles(array):
        return array[:height * tile_h, :width * tile_w].reshape(height, tile_h, width, tile_w)

    if not height or not width:
        return []
    density = tiles(thresholded).mean(axis=(1, 3))
    variance = tiles(gray).std(axis=(1, 3))
    color = tiles(colored_ink).mean(axis=(1, 3))
    active = ((density > max(.18, float(density.mean() + density.std() * 2.25)))
              & (variance > max(32, float(variance.mean() + variance.std())))) | (color > .088)
    xscale, yscale = image.width / probe.width, image.height / probe.height
    candidates = []
    for group in components(active):
        ys, xs = zip(*group, strict=True)
        in_color = float(np.mean([color[y, x] for y, x in group]))
        if not (2 <= len(group) <= 54 or in_color > .12):
            continue
        box = (round(min(xs) * tile_w * xscale), round(min(ys) * tile_h * yscale),
               round((max(xs) + 1) * tile_w * xscale), round((max(ys) + 1) * tile_h * yscale))
        candidates.append((in_color, len(group), box))
    return [box for _, _, box in sorted(candidates, reverse=True)[:10]]


def render_debug_overlay(image: Image.Image, boxes: list[Box]) -> Image.Image:
    overlay = image.convert("RGB").copy()
    draw = ImageDraw.Draw(overlay)
    for box in boxes:
        draw.rectangle(box, outline="#d58d0b", width=max(3, overlay.width // 410))
    return overlay


def png_bytes(image: Image.Image) -> bytes:
    stream = BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def preprocess(image_bytes: bytes) -> tuple[bytes, PreprocessDiagnostics, bytes]:
    with Image.open(BytesIO(image_bytes)) as original:
        original = ImageOps.exif_transpose(original).convert("RGB")
        angle = estimate_skew(original)
        aligned = deskew(original, angle)
        boxes = find_dense_regions(aligned)
        return png_bytes(normalise(aligned)), PreprocessDiagnostics(angle, tuple(boxes)), png_bytes(
            render_debug_overlay(aligned, boxes)
        )
