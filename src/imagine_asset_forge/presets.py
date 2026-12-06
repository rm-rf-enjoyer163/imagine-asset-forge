from dataclasses import dataclass


@dataclass(frozen=True)
class AssetPreset:
    key: str
    label: str
    engine_target: str
    description: str
    aspect_ratio: str
    resolution: str
    prompt_prefix: str
    prompt_suffix: str
    sizes: tuple[int, ...]
    remove_bg: bool = False
    make_seamless: bool = False
    generate_pbr: bool = False
    pixel_art: bool = False
    pixel_colors: int = 24


PRESETS: dict[str, AssetPreset] = {
    "roblox-icon": AssetPreset(
        key="roblox-icon",
        label="Roblox / Game UI Icon",
        engine_target="Roblox Studio / Unity / Godot",
        description="Centered stylized game icon isolated on a flat backdrop, exported with clean alpha cutout at 512px & 256px.",
        aspect_ratio="1:1",
        resolution="1k",
        prompt_prefix="Single centered game inventory icon of",
        prompt_suffix=(
            ", crisp readable silhouette, bold clean shading, isolated on a uniform solid flat white studio background, "
            "no cast floor shadow, no text, no frame, centered with generous margin"
        ),
        sizes=(512, 256, 128),
        remove_bg=True,
    ),
    "seamless-texture": AssetPreset(
        key="seamless-texture",
        label="Seamless PBR Surface Texture",
        engine_target="Roblox SurfaceAppearance / Godot / Unity",
        description="Orthographic top-down tileable material with automatic seam blending plus tangent-space Normal & Roughness maps.",
        aspect_ratio="1:1",
        resolution="2k",
        prompt_prefix="Seamless tileable top-down orthographic PBR albedo texture of",
        prompt_suffix=(
            ", completely flat even diffuse lighting, zero perspective distortion, no harsh directional shadows, "
            "consistent micro-detail across all edges, game-ready material"
        ),
        sizes=(1024, 512),
        make_seamless=True,
        generate_pbr=True,
    ),
    "decal": AssetPreset(
        key="decal",
        label="Transparent Decal / Sticker",
        engine_target="Roblox Decal / Unity / Godot",
        description="High-contrast graphic emblem or prop decal automatically cut out to transparent PNG.",
        aspect_ratio="1:1",
        resolution="1k",
        prompt_prefix="Clean vector-inspired game decal emblem of",
        prompt_suffix=(
            ", bold crisp edges, centered composition, isolated on a pure flat solid white background, "
            "no drop shadow, no border, sticker-ready silhouette"
        ),
        sizes=(512, 256),
        remove_bg=True,
    ),
    "pixel-sprite": AssetPreset(
        key="pixel-sprite",
        label="Pixel Art Sprite",
        engine_target="Godot / GameMaker / Unity 2D",
        description="Retro sprite cut out cleanly and quantized with nearest-neighbor downscaling to 64px & 128px.",
        aspect_ratio="1:1",
        resolution="1k",
        prompt_prefix="Crisp 2D pixel art game sprite of",
        prompt_suffix=(
            ", clear readable pixel clusters, dark outline, front-facing, centered on a pure flat white background, "
            "no anti-aliasing haze, no background scenery"
        ),
        sizes=(64, 128),
        remove_bg=True,
        pixel_art=True,
        pixel_colors=24,
    ),
    "ui-badge": AssetPreset(
        key="ui-badge",
        label="Achievement / Gamepass Badge",
        engine_target="Roblox Gamepass / Steam / UI",
        description="Polished circular/shield gamepass badge with clean transparent cutout and multi-resolution exports.",
        aspect_ratio="1:1",
        resolution="1k",
        prompt_prefix="Polished metallic gamepass achievement badge featuring",
        prompt_suffix=(
            ", centered circular emblem, high-contrast studio lighting, crisp rim detail, "
            "isolated on a solid flat white background, no text, no drop shadow"
        ),
        sizes=(512, 256, 150),
        remove_bg=True,
    ),
}


def build_prompt(user_subject: str, preset: AssetPreset) -> str:
    clean = user_subject.strip().rstrip(".")
    return f"{preset.prompt_prefix} {clean}{preset.prompt_suffix}"
