from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter


@dataclass(frozen=True)
class ExportManifest:
    preset: str
    output_dir: str
    files: list[str]
    source_size: tuple[int, int]
    operations: list[str]


def _estimate_border_color(rgb: np.ndarray) -> np.ndarray:
    """Estimate background RGB robustly using median of image border strips."""
    h, w, _ = rgb.shape
    band = max(2, min(h, w) // 40)
    samples = np.concatenate(
        [
            rgb[:band, :, :].reshape(-1, 3),
            rgb[-band:, :, :].reshape(-1, 3),
            rgb[:, :band, :].reshape(-1, 3),
            rgb[:, -band:, :].reshape(-1, 3),
        ],
        axis=0,
    )
    return np.median(samples, axis=0).astype(np.float32)


def remove_background(
    image: Image.Image,
    *,
    tolerance: float = 34.0,
    feather: float = 14.0,
) -> Image.Image:
    """Remove a uniform studio backdrop using border-seeded floodfill + soft alpha feathering.

    Border floodfill avoids punching holes inside interior highlights that happen to match
    the background hue (for example white highlights on metallic icons).
    """
    rgba = image.convert("RGBA")
    arr = np.array(rgba, dtype=np.float32)
    rgb = arr[:, :, :3]
    h, w, _ = rgb.shape

    bg_color = _estimate_border_color(rgb)
    dist = np.linalg.norm(rgb - bg_color[None, None, :], axis=2)

    # Floodfill connected pixels reachable from the image edges within tolerance + feather.
    hard_thresh = max(1.0, float(tolerance))
    soft_thresh = hard_thresh + max(0.0, float(feather))
    candidate = dist <= soft_thresh

    visited = np.zeros((h, w), dtype=bool)
    queue: deque[tuple[int, int]] = deque()

    for x in range(w):
        if candidate[0, x] and not visited[0, x]:
            visited[0, x] = True
            queue.append((0, x))
        if candidate[h - 1, x] and not visited[h - 1, x]:
            visited[h - 1, x] = True
            queue.append((h - 1, x))
    for y in range(h):
        if candidate[y, 0] and not visited[y, 0]:
            visited[y, 0] = True
            queue.append((y, 0))
        if candidate[y, w - 1] and not visited[y, w - 1]:
            visited[y, w - 1] = True
            queue.append((y, w - 1))

    while queue:
        cy, cx = queue.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and candidate[ny, nx]:
                visited[ny, nx] = True
                queue.append((ny, nx))

    alpha = arr[:, :, 3].copy()
    if feather > 0:
        ramp = np.clip((dist - hard_thresh) / feather, 0.0, 1.0)
    else:
        ramp = (dist > hard_thresh).astype(np.float32)

    alpha = np.where(visited, alpha * ramp, alpha)

    # Subtle fringe decontamination on semi-transparent boundary pixels
    semi = visited & (alpha > 0) & (alpha < 250)
    if np.any(semi):
        a_norm = np.clip(alpha[semi] / 255.0, 0.15, 1.0)[:, None]
        decontam = (rgb[semi] - (1.0 - a_norm) * bg_color[None, :]) / a_norm
        rgb[semi] = np.clip(decontam, 0.0, 255.0)

    out = np.dstack([rgb, alpha]).clip(0, 255).astype(np.uint8)
    result = Image.fromarray(out, mode="RGBA")
    if feather >= 8:
        # Very light alpha smoothing to avoid jagged edges
        a_channel = result.getchannel("A").filter(ImageFilter.GaussianBlur(radius=0.45))
        result.putalpha(a_channel)
    return result


def trim_and_pad(
    image: Image.Image,
    size: int,
    *,
    padding_ratio: float = 0.07,
    pixel_art: bool = False,
) -> Image.Image:
    """Trim transparent margins and fit the asset cleanly into a square game-ready canvas."""
    rgba = image.convert("RGBA")
    bbox = rgba.getbbox()
    if bbox is not None:
        rgba = rgba.crop(bbox)

    margin = int(round(size * max(0.0, min(padding_ratio, 0.3))))
    inner = max(1, size - margin * 2)

    w, h = rgba.size
    scale = min(inner / max(1, w), inner / max(1, h))
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))

    resample = Image.Resampling.NEAREST if pixel_art else Image.Resampling.LANCZOS
    resized = rgba.resize((new_w, new_h), resample=resample)

    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    offset_x = (size - new_w) // 2
    offset_y = (size - new_h) // 2
    canvas.paste(resized, (offset_x, offset_y), resized)
    return canvas


def make_seamless(image: Image.Image, *, blend_ratio: float = 0.22) -> Image.Image:
    """Convert a top-down texture into a seamlessly tileable texture via half-shift cosine blending."""
    rgb = image.convert("RGB")
    arr = np.array(rgb, dtype=np.float32)
    h, w, _ = arr.shape

    shifted = np.roll(np.roll(arr, h // 2, axis=0), w // 2, axis=1)

    # Smooth 2D diamond/cosine weight: 1.0 near original center, 0.0 along borders
    y = np.linspace(-1.0, 1.0, h, dtype=np.float32)
    x = np.linspace(-1.0, 1.0, w, dtype=np.float32)
    edge_band = max(0.08, min(0.45, float(blend_ratio)))

    wy = np.clip((1.0 - np.abs(y)) / edge_band, 0.0, 1.0)
    wx = np.clip((1.0 - np.abs(x)) / edge_band, 0.0, 1.0)
    wy = 0.5 - 0.5 * np.cos(np.pi * wy)
    wx = 0.5 - 0.5 * np.cos(np.pi * wx)

    mask = (wy[:, None] * wx[None, :])[:, :, None]
    blended = arr * mask + shifted * (1.0 - mask)

    # Preserve global tonal mean so contrast does not wash out
    blended = np.clip(blended, 0.0, 255.0).astype(np.uint8)
    return Image.fromarray(blended, mode="RGB")


def generate_normal_map(
    image: Image.Image,
    *,
    strength: float = 2.4,
    tileable: bool = True,
) -> Image.Image:
    """Derive a tangent-space RGB normal map (OpenGL / Roblox SurfaceAppearance) via 3x3 Sobel."""
    gray = np.array(image.convert("L"), dtype=np.float32) / 255.0
    pad_mode = "wrap" if tileable else "edge"
    p = np.pad(gray, 1, mode=pad_mode)

    gx = (
        (p[:-2, 2:] + 2.0 * p[1:-1, 2:] + p[2:, 2:])
        - (p[:-2, :-2] + 2.0 * p[1:-1, :-2] + p[2:, :-2])
    )
    gy = (
        (p[2:, :-2] + 2.0 * p[2:, 1:-1] + p[2:, 2:])
        - (p[:-2, :-2] + 2.0 * p[:-2, 1:-1] + p[:-2, 2:])
    )

    nx = -gx * float(strength)
    ny = -gy * float(strength)
    nz = np.ones_like(gray, dtype=np.float32)

    norm = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-8
    nx /= norm
    ny /= norm
    nz /= norm

    rgb = np.stack(
        [
            (nx * 0.5 + 0.5) * 255.0,
            (ny * 0.5 + 0.5) * 255.0,
            (nz * 0.5 + 0.5) * 255.0,
        ],
        axis=-1,
    )
    return Image.fromarray(np.clip(rgb, 0.0, 255.0).astype(np.uint8), mode="RGB")


def generate_roughness_map(
    image: Image.Image,
    *,
    contrast: float = 1.15,
    invert: bool = False,
) -> Image.Image:
    """Derive a PBR roughness map from surface luminance."""
    gray = np.array(image.convert("L"), dtype=np.float32) / 255.0
    if invert:
        gray = 1.0 - gray
    mean = float(np.mean(gray))
    adjusted = np.clip((gray - mean) * float(contrast) + 0.55, 0.08, 0.96)
    out = (adjusted * 255.0).astype(np.uint8)
    return Image.fromarray(out, mode="L")


def quantize_pixel_art(
    image: Image.Image,
    *,
    size: int = 64,
    max_colors: int = 24,
) -> Image.Image:
    """Downscale and quantize a sprite into crisp nearest-neighbor pixel art while keeping alpha."""
    fitted = trim_and_pad(image, size=size, padding_ratio=0.05, pixel_art=False)
    alpha = np.array(fitted.getchannel("A"), dtype=np.uint8)
    hard_alpha = np.where(alpha >= 128, 255, 0).astype(np.uint8)

    rgb = fitted.convert("RGB")
    quantized = rgb.quantize(
        colors=max(4, min(64, int(max_colors))),
        method=Image.Quantize.MEDIANCUT,
        dither=Image.Dither.NONE,
    ).convert("RGBA")

    q_arr = np.array(quantized, dtype=np.uint8)
    q_arr[:, :, 3] = hard_alpha
    return Image.fromarray(q_arr, mode="RGBA")


def export_asset_pack(
    source: Image.Image,
    output_dir: Path,
    *,
    name: str,
    preset_key: str,
    sizes: tuple[int, ...],
    do_remove_bg: bool = False,
    tolerance: float = 34.0,
    feather: float = 14.0,
    do_seamless: bool = False,
    do_pbr: bool = False,
    normal_strength: float = 2.4,
    do_pixel_art: bool = False,
    pixel_colors: int = 24,
    prompt_used: str | None = None,
) -> ExportManifest:
    output_dir.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(c if (c.isalnum() or c in "-_") else "-" for c in name.strip()).strip("-") or "asset"
    operations: list[str] = []
    written: list[str] = []

    working = source.convert("RGBA")

    if do_remove_bg:
        working = remove_background(working, tolerance=tolerance, feather=feather)
        operations.append(f"remove_background(tolerance={tolerance}, feather={feather})")

    if do_seamless:
        working = make_seamless(working).convert("RGBA")
        operations.append("make_seamless(cosine_half_shift)")

    primary_size = max(sizes) if sizes else max(working.size)

    if do_pixel_art:
        for sz in sizes:
            spr = quantize_pixel_art(working, size=sz, max_colors=pixel_colors)
            fname = f"{safe_name}_{sz}px.png"
            spr.save(output_dir / fname, format="PNG")
            written.append(fname)
        operations.append(f"quantize_pixel_art(colors={pixel_colors})")
    elif do_seamless or do_pbr:
        for sz in sizes:
            resized = working.convert("RGB").resize((sz, sz), Image.Resampling.LANCZOS)
            fname = f"{safe_name}_albedo_{sz}.png"
            resized.save(output_dir / fname, format="PNG")
            written.append(fname)

        if do_pbr:
            base_tex = working.convert("RGB").resize((primary_size, primary_size), Image.Resampling.LANCZOS)
            normal_img = generate_normal_map(base_tex, strength=normal_strength, tileable=do_seamless)
            rough_img = generate_roughness_map(base_tex)

            normal_name = f"{safe_name}_normal_{primary_size}.png"
            rough_name = f"{safe_name}_roughness_{primary_size}.png"
            normal_img.save(output_dir / normal_name, format="PNG")
            rough_img.save(output_dir / rough_name, format="PNG")
            written.extend([normal_name, rough_name])
            operations.append(f"generate_pbr(normal_strength={normal_strength}, roughness)")
    else:
        for sz in sizes:
            icon = trim_and_pad(working, size=sz)
            fname = f"{safe_name}_{sz}px.png"
            icon.save(output_dir / fname, format="PNG")
            written.append(fname)
        operations.append(f"export_sizes({list(sizes)})")

    manifest_data = {
        "name": safe_name,
        "preset": preset_key,
        "source_size": list(source.size),
        "operations": operations,
        "files": written,
    }
    if prompt_used:
        manifest_data["prompt"] = prompt_used

    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest_data, indent=2) + "\n", encoding="utf-8")
    written.append("manifest.json")

    return ExportManifest(
        preset=preset_key,
        output_dir=str(output_dir.resolve()),
        files=written,
        source_size=source.size,
        operations=operations,
    )
