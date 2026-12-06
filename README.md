# imagine-asset-forge

[![CI](https://github.com/rm-rf-enjoyer163/imagine-asset-forge/actions/workflows/ci.yml/badge.svg)](https://github.com/rm-rf-enjoyer163/imagine-asset-forge/actions/workflows/ci.yml)
[![Live Web Studio](https://img.shields.io/badge/Live_Web_Studio-GitHub_Pages-111111.svg)](https://rm-rf-enjoyer163.github.io/imagine-asset-forge/)
[![Release](https://img.shields.io/github/v/release/rm-rf-enjoyer163/imagine-asset-forge?color=111111&label=release)](https://github.com/rm-rf-enjoyer163/imagine-asset-forge/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-111111.svg)](LICENSE)

Game-ready asset generation and PBR / alpha post-processing built around **xAI Grok Imagine 2.0** (`grok-imagine-image-2.0`) for **Roblox Studio**, **Godot**, and **Unity**.

**[Try the Interactive Web Studio (no install / no API key required) →](https://rm-rf-enjoyer163.github.io/imagine-asset-forge/)**

![imagine-asset-forge Web Studio](docs/preview.png)

## Why This Exists

Raw AI-generated images are rarely drop-in ready for a game engine: icons still have solid backgrounds, textures show harsh seams when tiled, and PBR materials need Normal and Roughness maps.

`imagine-asset-forge` pairs a clean **Python CLI** with a **client-side Web Studio** to turn `grok-imagine-image-2.0` outputs (or any local PNG/JPG) into structured, engine-ready asset packs:

- **Border-seeded floodfill alpha cutout** — strips uniform studio backdrops with edge feathering and fringe decontamination while preserving interior bright highlights.
- **Automatic seamless tiling** — cosine half-shift crossfade blending eliminates visible tile boundaries, verifiable in the live **3×3 Tile Inspector**.
- **Tangent-space PBR maps** — generates tileable 3×3 Sobel **Normal Maps** (`SurfaceAppearance` / OpenGL convention) and luminance **Roughness Maps**.
- **Pixel-art pipeline** — nearest-neighbor downscaling (`64×64` / `128×128`) with hard alpha and clean median-cut palette quantization.
- **Engine presets** — `roblox-icon`, `seamless-texture`, `decal`, `pixel-sprite`, and `ui-badge`, exporting multi-resolution PNGs + `manifest.json`.

## Quick Start (CLI)

### Install

```bash
git clone https://github.com/rm-rf-enjoyer163/imagine-asset-forge.git
cd imagine-asset-forge
pip install -e .
```

### Generate directly with Grok Imagine 2.0

```bash
export XAI_API_KEY="xai-your-api-key"

# Roblox / Unity UI icon -> transparent cutout at 512px, 256px, 128px
imagine-forge generate "obsidian relic battle blade" --preset roblox-icon --out ./assets/blade

# Seamless 2K PBR stone texture -> Albedo + Normal + Roughness maps
imagine-forge generate "cracked volcanic basalt pavers" --preset seamless-texture --out ./assets/basalt

# Preview compiled request payload without spending API credits
imagine-forge generate "neon tactical visor" --preset pixel-sprite --dry-run
```

### Post-process any local image (offline, no API key needed)

```bash
imagine-forge process ./raw_texture.png --preset seamless-texture --sizes 1024,512 --out ./assets/stone
imagine-forge process ./raw_icon.png --preset roblox-icon --tolerance 36 --feather 14 --out ./assets/icon
```

### Available Presets

| Preset | Target Engines | Default Exports | Pipeline |
| --- | --- | --- | --- |
| `roblox-icon` | Roblox / Unity / Godot | `512px`, `256px`, `128px` | Border-floodfill cutout, trim & pad |
| `seamless-texture` | Roblox `SurfaceAppearance` / Godot / Unity | `1024px`, `512px` Albedo + Normal + Roughness | Cosine seam blend + tileable Sobel PBR |
| `decal` | Roblox Decal / Unity / Godot | `512px`, `256px` | Sticker alpha cutout |
| `pixel-sprite` | Godot / GameMaker / Unity 2D | `64px`, `128px` | Cutout + hard alpha + 24-color quantization |
| `ui-badge` | Roblox Gamepass / UI | `512px`, `256px`, `150px` | Cutout + multi-res square pack |

## Interactive Web Studio

Open [docs/index.html](docs/index.html) locally or use the hosted version on [GitHub Pages](https://rm-rf-enjoyer163.github.io/imagine-asset-forge/):

- Test floodfill cutout, 3×3 seamless tiling, Sobel Normal Maps, Roughness Maps, and pixel quantization live in the browser.
- Drag & drop any PNG/JPG (including images saved from `grok.com` Imagine) or pass an optional local `XAI_API_KEY`.
- Export processed Albedo, Normal, and Roughness PNGs directly or copy the matching `imagine-forge` CLI command.

## Development & Tests

```bash
python -m unittest discover -s tests -v
```

### Project Layout

```text
├── docs/
│   ├── index.html                   # Standalone monochrome Web Studio (GitHub Pages)
│   └── preview.png                  # Studio preview screenshot
├── src/imagine_asset_forge/
│   ├── client.py                    # Stdlib HTTP client for /v1/images/generations
│   ├── presets.py                   # Engine prompt & export presets
│   ├── processor.py                 # Floodfill alpha, seamless blend, Sobel PBR, pixel art
│   └── cli.py                       # imagine-forge CLI entrypoint
├── tests/
│   └── test_forge.py                # Unit & CLI integration tests
└── pyproject.toml
```

## License

MIT
