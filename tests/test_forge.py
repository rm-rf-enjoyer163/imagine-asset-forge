from __future__ import annotations

import base64
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from imagine_asset_forge.cli import main
from imagine_asset_forge.client import XaiImagineClient, XaiImagineError
from imagine_asset_forge.presets import PRESETS, build_prompt
from imagine_asset_forge.processor import (
    export_asset_pack,
    generate_normal_map,
    generate_roughness_map,
    make_seamless,
    quantize_pixel_art,
    remove_background,
)


def _make_sample_icon(size: int = 256) -> Image.Image:
    """Dark shield icon on solid white backdrop WITH an interior pure-white highlight."""
    img = Image.new("RGB", (size, size), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    pad = size // 5
    draw.rounded_rectangle([pad, pad, size - pad, size - pad], radius=28, fill=(28, 32, 42))
    # Interior pure white emblem that MUST NOT be erased by border floodfill
    inner = size // 3
    draw.ellipse([inner, inner, size - inner, size - inner], fill=(255, 255, 255))
    return img


def _make_sample_texture(size: int = 256) -> Image.Image:
    """Non-tileable procedural stone-like gradient with sharp edge discontinuity."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    base = 70.0 + (x / size) * 120.0 + (y / size) * 40.0
    grain = np.sin(x * 0.25) * 20.0 + np.cos(y * 0.3) * 20.0
    rgb = np.stack([base + grain, base + grain * 0.8, base + grain * 0.6], axis=-1)
    return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), mode="RGB")


class ForgeTests(unittest.TestCase):
    def test_build_prompt_wraps_preset_modifiers(self) -> None:
        prompt = build_prompt("obsidian battle axe.", PRESETS["roblox-icon"])
        self.assertIn("obsidian battle axe", prompt)
        self.assertIn("uniform solid flat white", prompt)
        self.assertNotIn("..", prompt)

    def test_remove_background_preserves_interior_white_highlight(self) -> None:
        src = _make_sample_icon(256)
        cutout = remove_background(src, tolerance=30, feather=10)
        arr = np.array(cutout)

        # Outer corners must be transparent
        self.assertEqual(arr[2, 2, 3], 0)
        self.assertEqual(arr[253, 253, 3], 0)
        # Interior white circle enclosed by dark shield must stay fully opaque!
        self.assertEqual(arr[128, 128, 3], 255)

    def test_make_seamless_drastically_reduces_border_discontinuity(self) -> None:
        raw = _make_sample_texture(256)
        raw_arr = np.array(raw, dtype=np.float32)
        before_edge_diff = float(np.mean(np.abs(raw_arr[:, 0, :] - raw_arr[:, -1, :])))

        tiled = make_seamless(raw, blend_ratio=0.25)
        tiled_arr = np.array(tiled, dtype=np.float32)
        after_edge_diff = float(np.mean(np.abs(tiled_arr[:, 0, :] - tiled_arr[:, -1, :])))

        self.assertGreater(before_edge_diff, 80.0)
        self.assertLess(after_edge_diff, before_edge_diff * 0.2)

    def test_normal_and_roughness_map_properties(self) -> None:
        flat = Image.new("RGB", (64, 64), (120, 120, 120))
        normal_flat = np.array(generate_normal_map(flat, strength=2.4))
        # Flat heightfield => tangent normal (0, 0, 1) => RGB ~(127, 127, 255)
        self.assertAlmostEqual(int(normal_flat[32, 32, 0]), 127, delta=1)
        self.assertAlmostEqual(int(normal_flat[32, 32, 1]), 127, delta=1)
        self.assertEqual(int(normal_flat[32, 32, 2]), 255)

        tex = _make_sample_texture(128)
        normal_tex = np.array(generate_normal_map(tex, strength=3.0))
        self.assertGreater(float(np.std(normal_tex[:, :, 0])), 5.0)

        rough = generate_roughness_map(tex)
        self.assertEqual(rough.mode, "L")
        self.assertEqual(rough.size, (128, 128))

    def test_pixel_art_quantization_limits_palette_and_hard_alpha(self) -> None:
        src = remove_background(_make_sample_icon(256))
        sprite = quantize_pixel_art(src, size=64, max_colors=12)
        self.assertEqual(sprite.size, (64, 64))
        alpha_vals = set(np.unique(np.array(sprite.getchannel("A"))).tolist())
        self.assertTrue(alpha_vals.issubset({0, 255}))

    def test_xai_client_encodes_payload_and_decodes_b64_png(self) -> None:
        buf = io.BytesIO()
        _make_sample_icon(64).save(buf, format="PNG")
        b64_png = base64.b64encode(buf.getvalue()).decode("ascii")
        captured: dict[str, object] = {}

        def fake_post(url: str, headers: dict[str, str], body: bytes, timeout: float):
            captured["url"] = url
            captured["auth"] = headers.get("Authorization")
            captured["payload"] = json.loads(body.decode("utf-8"))
            resp = json.dumps({"data": [{"b64_json": b64_png, "revised_prompt": "revised"}]}).encode()
            return 200, resp

        client = XaiImagineClient(api_key="xai-test", http_post=fake_post)
        res = client.generate("obsidian sword", aspect_ratio="1:1", resolution="2k", quality="medium")
        self.assertEqual(len(res), 1)
        self.assertEqual(captured["url"], "https://api.x.ai/v1/images/generations")
        self.assertEqual(captured["payload"]["model"], "grok-imagine-image-2.0")
        self.assertEqual(captured["payload"]["resolution"], "2k")
        self.assertTrue(res[0].image_bytes.startswith(b"\x89PNG"))

        with self.assertRaises(XaiImagineError):
            XaiImagineClient(api_key="").generate("missing key")

    def test_cli_process_and_generate_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            tex_file = tmp_path / "stone.png"
            _make_sample_texture(256).save(tex_file)

            out_dir = tmp_path / "pack"
            code = main(["process", str(tex_file), "--preset", "seamless-texture", "--sizes", "256,128", "--out", str(out_dir)])
            self.assertEqual(code, 0)
            self.assertTrue((out_dir / "stone_albedo_256.png").is_file())
            self.assertTrue((out_dir / "stone_normal_256.png").is_file())
            self.assertTrue((out_dir / "stone_roughness_256.png").is_file())
            self.assertTrue((out_dir / "manifest.json").is_file())

            dry_code = main(["generate", "cracked basalt bricks", "--preset", "seamless-texture", "--dry-run"])
            self.assertEqual(dry_code, 0)


if __name__ == "__main__":
    unittest.main()
