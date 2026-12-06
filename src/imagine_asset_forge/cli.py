from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

from PIL import Image

from . import __version__
from .client import XaiImagineClient, XaiImagineError
from .presets import PRESETS, build_prompt
from .processor import export_asset_pack


def _parse_sizes(raw: str | None, fallback: tuple[int, ...]) -> tuple[int, ...]:
    if not raw:
        return fallback
    values = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        val = int(part)
        if val < 16 or val > 4096:
            raise ValueError(f"Size {val} out of supported range (16..4096).")
        values.append(val)
    return tuple(values) if values else fallback


def _cmd_presets() -> int:
    for preset in PRESETS.values():
        flags = []
        if preset.remove_bg:
            flags.append("alpha-cutout")
        if preset.make_seamless:
            flags.append("seamless-tile")
        if preset.generate_pbr:
            flags.append("normal+roughness")
        if preset.pixel_art:
            flags.append(f"pixel-{preset.pixel_colors}c")
        print(f"- {preset.key:<18} | {preset.engine_target} | sizes={list(preset.sizes)} | {', '.join(flags)}")
        print(f"  {preset.description}")
    return 0


def _cmd_process(args: argparse.Namespace) -> int:
    preset = PRESETS[args.preset]
    input_path = Path(args.input)
    if not input_path.is_file():
        print(f"Error: input image not found: {input_path}", file=sys.stderr)
        return 1

    sizes = _parse_sizes(args.sizes, preset.sizes)
    with Image.open(input_path) as img:
        manifest = export_asset_pack(
            img,
            Path(args.out),
            name=args.name or input_path.stem,
            preset_key=preset.key,
            sizes=sizes,
            do_remove_bg=preset.remove_bg if not args.no_bg_remove else False,
            tolerance=args.tolerance,
            feather=args.feather,
            do_seamless=preset.make_seamless or args.seamless,
            do_pbr=preset.generate_pbr or args.pbr,
            normal_strength=args.normal_strength,
            do_pixel_art=preset.pixel_art or args.pixel_art,
            pixel_colors=args.colors,
        )

    print(json.dumps(manifest.__dict__, indent=2))
    return 0


def _cmd_generate(args: argparse.Namespace) -> int:
    preset = PRESETS[args.preset]
    full_prompt = args.prompt if args.raw_prompt else build_prompt(args.prompt, preset)
    sizes = _parse_sizes(args.sizes, preset.sizes)

    if args.dry_run:
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "preset": preset.key,
                    "model": args.model or "grok-imagine-image-2.0",
                    "aspect_ratio": preset.aspect_ratio,
                    "resolution": args.resolution or preset.resolution,
                    "prompt": full_prompt,
                    "sizes": list(sizes),
                },
                indent=2,
            )
        )
        return 0

    client = XaiImagineClient(api_key=args.api_key, model=args.model)
    try:
        generated = client.generate(
            full_prompt,
            aspect_ratio=preset.aspect_ratio,
            resolution=args.resolution or preset.resolution,
            quality=args.quality,
            n=args.count,
        )
    except XaiImagineError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    out_root = Path(args.out)
    manifests = []
    for idx, item in enumerate(generated):
        sub_out = out_root if len(generated) == 1 else out_root / f"variant-{idx + 1}"
        raw_path = sub_out / "raw_imagine.png"
        sub_out.mkdir(parents=True, exist_ok=True)
        raw_path.write_bytes(item.image_bytes)

        with Image.open(io.BytesIO(item.image_bytes)) as img:
            manifest = export_asset_pack(
                img,
                sub_out,
                name=args.name or preset.key,
                preset_key=preset.key,
                sizes=sizes,
                do_remove_bg=preset.remove_bg if not args.no_bg_remove else False,
                tolerance=args.tolerance,
                feather=args.feather,
                do_seamless=preset.make_seamless or args.seamless,
                do_pbr=preset.generate_pbr or args.pbr,
                normal_strength=args.normal_strength,
                do_pixel_art=preset.pixel_art or args.pixel_art,
                pixel_colors=args.colors,
                prompt_used=item.revised_prompt or full_prompt,
            )
            manifests.append(manifest.__dict__)

    print(json.dumps(manifests[0] if len(manifests) == 1 else manifests, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="imagine-forge",
        description="Generate and post-process game-ready assets using xAI Grok Imagine 2.0.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("presets", help="List available game engine asset presets.")

    def add_processing_flags(p: argparse.ArgumentParser) -> None:
        p.add_argument("--preset", choices=sorted(PRESETS.keys()), default="roblox-icon")
        p.add_argument("--out", default="./out", help="Output directory for the asset pack.")
        p.add_argument("--name", default=None, help="Base filename prefix for exported assets.")
        p.add_argument("--sizes", default=None, help="Comma-separated output sizes, e.g. '512,256,128'.")
        p.add_argument("--tolerance", type=float, default=34.0, help="Background cutout color tolerance (default: 34).")
        p.add_argument("--feather", type=float, default=14.0, help="Alpha feathering width (default: 14).")
        p.add_argument("--no-bg-remove", action="store_true", help="Skip background removal even if enabled by preset.")
        p.add_argument("--seamless", action="store_true", help="Force seamless tile blending.")
        p.add_argument("--pbr", action="store_true", help="Force Normal + Roughness map export.")
        p.add_argument("--normal-strength", type=float, default=2.4, help="Sobel normal map strength (default: 2.4).")
        p.add_argument("--pixel-art", action="store_true", help="Force pixel-art palette quantization.")
        p.add_argument("--colors", type=int, default=24, help="Max palette colors for pixel art (default: 24).")

    p_proc = sub.add_parser("process", help="Post-process an existing local image into a game asset pack.")
    p_proc.add_argument("input", help="Path to local PNG/JPG image.")
    add_processing_flags(p_proc)

    p_gen = sub.add_parser("generate", help="Generate with xAI Grok Imagine 2.0 and post-process into an asset pack.")
    p_gen.add_argument("prompt", help="Short description of the asset (e.g. 'obsidian battle axe').")
    p_gen.add_argument("--raw-prompt", action="store_true", help="Send prompt verbatim without preset modifiers.")
    p_gen.add_argument("--resolution", choices=("1k", "2k"), default=None)
    p_gen.add_argument("--quality", choices=("low", "medium", "auto"), default="auto")
    p_gen.add_argument("--count", type=int, default=1, help="Number of variants to generate (1-4).")
    p_gen.add_argument("--model", default=None, help="Override image model (default: grok-imagine-image-2.0).")
    p_gen.add_argument("--api-key", default=None, help="Explicit XAI_API_KEY override.")
    p_gen.add_argument("--dry-run", action="store_true", help="Print compiled request payload without calling xAI.")
    add_processing_flags(p_gen)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "presets":
        return _cmd_presets()
    if args.command == "process":
        return _cmd_process(args)
    if args.command == "generate":
        return _cmd_generate(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
