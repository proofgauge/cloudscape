"""Six curated sky & weather presets."""

from __future__ import annotations

from dataclasses import dataclass, fields, replace

RGB = tuple[float, float, float]


@dataclass(frozen=True)
class CloudLayer:
    """One drifting cloud deck.

    ``kind`` is ``"cumulus"`` (billowy, domain-warped) or ``"cirrus"`` (high, stretched streaks).
    ``top``/``bottom`` bound the deck in sky-height units (0 = horizon, 1 = zenith).
    ``scale`` is the deck's horizontal extent in tile units across the frame width.
    """

    kind: str = "cumulus"
    scale: float = 1.6
    top: float = 1.05
    bottom: float = 0.12
    coverage: float = 0.5
    softness: float = 0.16
    density: float = 2.4
    thickness: float = 0.22
    stretch: float = 1.0
    warp: float = 0.35
    detail: float = 0.45
    speed: int = 1  # integer tile periods travelled per loop (keeps the loop seamless)
    seed_offset: int = 0
    opacity: float = 1.0
    perspective: float = 1.6  # >0 compresses the deck toward the horizon


@dataclass(frozen=True)
class SkyPreset:
    name: str
    title: str
    description: str

    seed: int = 7
    horizon: float = 0.86  # horizon line, fraction of frame height from the top

    # atmosphere
    zenith: RGB = (0.10, 0.28, 0.66)
    mid: RGB = (0.34, 0.56, 0.86)
    horizon_color: RGB = (0.80, 0.84, 0.86)
    glow_color: RGB = (1.0, 0.80, 0.50)
    glow_strength: float = 0.6
    glow_spread: float = 0.35  # vertical extent of the horizon glow
    mie_strength: float = 0.8
    mie_power: float = 6.0
    sun_disc: float = 1.0
    sun_radius: float = 0.022
    sun_color: RGB = (1.0, 0.86, 0.62)
    sun_x: float = 0.70
    sun_elevation_deg: float = 18.0
    exposure: float = 1.0
    saturation: float = 1.08
    haze: float = 0.0
    haze_color: RGB = (0.80, 0.82, 0.85)

    # clouds
    layers: tuple[CloudLayer, ...] = (CloudLayer(),)
    coverage: float = 0.5  # global coverage (overridden per render)
    lit_color: RGB = (1.0, 0.95, 0.86)
    shadow_color: RGB = (0.36, 0.40, 0.52)
    ambient_color: RGB = (0.55, 0.68, 0.90)
    silver: float = 1.0  # silver-lining / forward-scatter rim strength
    underlight: float = 0.0  # backlight on cloud undersides (dusk)
    underlight_color: RGB = (1.0, 0.45, 0.55)
    light_steps: int = 7
    extinction: float = 3.2

    # god rays
    rays: float = 0.0
    ray_color: RGB = (1.0, 0.85, 0.60)
    ray_decay: float = 0.965
    ray_samples: int = 28
    ray_length: float = 0.9

    # weather
    rain: float = 0.0
    rain_color: RGB = (0.55, 0.60, 0.70)
    rain_slant: float = 0.12
    rain_center: float = 0.5
    rain_width: float = 0.35
    snow: float = 0.0
    snow_slant: float = 0.55
    lightning: float = 0.0
    lightning_x: float = 0.35

    # terrain
    mountains: int = 0  # number of ridge layers
    mountain_color: RGB = (0.20, 0.24, 0.32)
    mountain_haze: RGB = (0.62, 0.68, 0.78)
    mountain_height: float = 0.10
    fog: float = 0.0
    fog_color: RGB = (0.86, 0.88, 0.90)

    wind: float = 1.0


_GOLDEN = SkyPreset(
    name="golden-cumulus",
    title="Golden Cumulus",
    description="Warm late-afternoon cumulus billows with sunlit gold rims and soft crepuscular rays.",
    seed=11,
    horizon=0.88,
    zenith=(0.06, 0.22, 0.60),
    mid=(0.26, 0.48, 0.80),
    horizon_color=(0.98, 0.80, 0.56),
    glow_color=(1.0, 0.72, 0.38),
    glow_strength=0.85,
    glow_spread=0.30,
    mie_strength=1.1,
    sun_color=(1.0, 0.84, 0.58),
    sun_x=0.30,
    sun_elevation_deg=16.0,
    layers=(
        CloudLayer(kind="cirrus", scale=1.2, top=1.05, bottom=0.55, coverage=0.42, softness=0.22,
                   density=0.9, thickness=0.05, stretch=3.5, warp=0.25, speed=1, seed_offset=3,
                   opacity=0.55, perspective=1.2),
        CloudLayer(kind="cumulus", scale=1.15, top=1.02, bottom=0.10, coverage=0.50, softness=0.11,
                   density=3.0, thickness=0.26, warp=0.42, detail=0.55, speed=1, seed_offset=0,
                   perspective=1.4),
    ),
    lit_color=(1.0, 0.93, 0.78),
    shadow_color=(0.34, 0.36, 0.50),
    ambient_color=(0.50, 0.64, 0.88),
    silver=1.3,
    rays=1.6,
    ray_color=(1.0, 0.82, 0.52),
    mountains=1,
    mountain_color=(0.22, 0.22, 0.30),
    mountain_haze=(0.86, 0.70, 0.52),
    mountain_height=0.07,
)

_DAWN = SkyPreset(
    name="dawn-cirrus",
    title="Dawn Cirrus",
    description="High-altitude pastel rose and indigo wispy cirrus streaks at sunrise.",
    seed=23,
    horizon=0.90,
    zenith=(0.10, 0.12, 0.36),
    mid=(0.40, 0.36, 0.62),
    horizon_color=(1.0, 0.74, 0.64),
    glow_color=(1.0, 0.62, 0.50),
    glow_strength=0.9,
    glow_spread=0.42,
    mie_strength=0.9,
    sun_color=(1.0, 0.80, 0.66),
    sun_x=0.62,
    sun_elevation_deg=4.0,
    sun_disc=0.8,
    layers=(
        CloudLayer(kind="cirrus", scale=1.0, top=1.05, bottom=0.30, coverage=0.55, softness=0.20,
                   density=1.2, thickness=0.05, stretch=2.6, warp=0.30, detail=0.6, speed=1,
                   seed_offset=0, opacity=0.85, perspective=1.1),
        CloudLayer(kind="cirrus", scale=1.8, top=0.70, bottom=0.08, coverage=0.45, softness=0.18,
                   density=1.4, thickness=0.06, stretch=3.0, warp=0.2, detail=0.5, speed=2,
                   seed_offset=5, opacity=0.8, perspective=1.5),
    ),
    lit_color=(1.0, 0.80, 0.74),
    shadow_color=(0.42, 0.36, 0.58),
    ambient_color=(0.62, 0.52, 0.76),
    silver=0.9,
    rays=0.25,
    ray_color=(1.0, 0.70, 0.58),
    mountains=1,
    mountain_color=(0.24, 0.20, 0.32),
    mountain_haze=(0.92, 0.66, 0.60),
    mountain_height=0.045,
)

_STORM = SkyPreset(
    name="storm-anvil",
    title="Storm Anvil",
    description="Brooding slate-blue thunderhead with a distant lightning flash and a rain shaft.",
    seed=41,
    horizon=0.84,
    zenith=(0.10, 0.14, 0.22),
    mid=(0.22, 0.28, 0.38),
    horizon_color=(0.46, 0.52, 0.58),
    glow_color=(0.70, 0.74, 0.78),
    glow_strength=0.3,
    mie_strength=0.3,
    sun_disc=0.0,
    sun_color=(0.85, 0.88, 0.92),
    sun_x=0.78,
    sun_elevation_deg=30.0,
    saturation=0.92,
    layers=(
        CloudLayer(kind="cumulus", scale=1.1, top=1.08, bottom=0.30, coverage=0.90, softness=0.12,
                   density=4.2, thickness=0.40, warp=0.45, detail=0.35, speed=1, seed_offset=0,
                   perspective=1.0),
        CloudLayer(kind="cumulus", scale=1.6, top=0.42, bottom=0.12, coverage=0.80, softness=0.10,
                   density=3.6, thickness=0.34, warp=0.45, detail=0.45, speed=2, seed_offset=9,
                   opacity=0.95, perspective=1.6),
    ),
    lit_color=(0.70, 0.75, 0.82),
    shadow_color=(0.07, 0.09, 0.15),
    ambient_color=(0.34, 0.40, 0.50),
    silver=0.7,
    extinction=3.6,
    rain=0.85,
    rain_color=(0.62, 0.68, 0.76),
    rain_slant=0.10,
    rain_center=0.58,
    rain_width=0.22,
    lightning=1.0,
    lightning_x=0.36,
    mountains=1,
    mountain_color=(0.10, 0.12, 0.17),
    mountain_haze=(0.36, 0.41, 0.48),
    mountain_height=0.06,
)

_ALPINE = SkyPreset(
    name="alpine-mist",
    title="Alpine Mist",
    description="Low drifting valley fog banks rolling softly across layered mountain ridges.",
    seed=5,
    horizon=0.62,
    zenith=(0.30, 0.48, 0.72),
    mid=(0.58, 0.70, 0.84),
    horizon_color=(0.92, 0.90, 0.86),
    glow_color=(1.0, 0.90, 0.76),
    glow_strength=0.5,
    mie_strength=0.6,
    sun_disc=0.35,
    sun_color=(1.0, 0.94, 0.84),
    sun_x=0.24,
    sun_elevation_deg=24.0,
    layers=(
        CloudLayer(kind="cirrus", scale=1.3, top=1.05, bottom=0.35, coverage=0.35, softness=0.25,
                   density=0.8, thickness=0.04, stretch=4.0, speed=1, seed_offset=2, opacity=0.5),
    ),
    lit_color=(1.0, 0.98, 0.94),
    shadow_color=(0.62, 0.66, 0.74),
    ambient_color=(0.76, 0.82, 0.90),
    silver=0.6,
    rays=0.3,
    ray_color=(1.0, 0.94, 0.82),
    mountains=4,
    mountain_color=(0.20, 0.27, 0.34),
    mountain_haze=(0.78, 0.83, 0.88),
    mountain_height=0.26,
    fog=1.0,
    fog_color=(0.92, 0.93, 0.94),
)

_DUSK = SkyPreset(
    name="crimson-dusk",
    title="Crimson Dusk",
    description="Dramatic afterglow horizon with backlit magenta and amber cloud undersides.",
    seed=17,
    horizon=0.86,
    zenith=(0.08, 0.08, 0.28),
    mid=(0.36, 0.20, 0.44),
    horizon_color=(1.0, 0.46, 0.30),
    glow_color=(1.0, 0.36, 0.34),
    glow_strength=1.0,
    glow_spread=0.40,
    mie_strength=1.0,
    sun_disc=0.6,
    sun_color=(1.0, 0.62, 0.40),
    sun_x=0.50,
    sun_elevation_deg=1.5,
    layers=(
        CloudLayer(kind="cumulus", scale=1.3, top=1.02, bottom=0.30, coverage=0.55, softness=0.16,
                   density=2.4, thickness=0.18, stretch=1.8, warp=0.45, detail=0.5, speed=1,
                   seed_offset=0, perspective=1.3),
        CloudLayer(kind="cirrus", scale=1.6, top=0.62, bottom=0.10, coverage=0.5, softness=0.18,
                   density=1.6, thickness=0.07, stretch=4.0, warp=0.3, speed=2, seed_offset=4,
                   opacity=0.9, perspective=1.6),
    ),
    lit_color=(0.62, 0.40, 0.56),
    shadow_color=(0.16, 0.10, 0.26),
    ambient_color=(0.40, 0.26, 0.48),
    silver=0.5,
    underlight=1.4,
    underlight_color=(1.0, 0.42, 0.46),
    rays=0.35,
    ray_color=(1.0, 0.50, 0.40),
    mountains=1,
    mountain_color=(0.10, 0.06, 0.14),
    mountain_haze=(0.70, 0.30, 0.30),
    mountain_height=0.07,
)

_WINTER = SkyPreset(
    name="winter-squall",
    title="Winter Squall",
    description="Overcast pale-steel sky with diagonal blowing snow flurries.",
    seed=31,
    horizon=0.80,
    zenith=(0.50, 0.56, 0.64),
    mid=(0.66, 0.71, 0.77),
    horizon_color=(0.82, 0.85, 0.88),
    glow_color=(0.90, 0.92, 0.94),
    glow_strength=0.2,
    mie_strength=0.2,
    sun_disc=0.0,
    sun_color=(0.95, 0.96, 0.98),
    sun_x=0.5,
    sun_elevation_deg=35.0,
    saturation=0.85,
    haze=0.15,
    layers=(
        CloudLayer(kind="cumulus", scale=1.2, top=1.08, bottom=0.05, coverage=0.95, softness=0.25,
                   density=2.2, thickness=0.30, warp=0.5, detail=0.4, speed=1, seed_offset=0,
                   perspective=0.8),
    ),
    lit_color=(0.92, 0.94, 0.96),
    shadow_color=(0.46, 0.51, 0.58),
    ambient_color=(0.70, 0.75, 0.82),
    silver=0.3,
    extinction=2.2,
    snow=1.0,
    snow_slant=0.6,
    mountains=2,
    mountain_color=(0.40, 0.45, 0.52),
    mountain_haze=(0.80, 0.83, 0.86),
    mountain_height=0.10,
    fog=0.35,
    fog_color=(0.86, 0.88, 0.90),
    wind=1.6,
)

PRESETS: dict[str, SkyPreset] = {
    p.name: p for p in (_GOLDEN, _DAWN, _STORM, _ALPINE, _DUSK, _WINTER)
}
PRESET_NAMES: tuple[str, ...] = tuple(PRESETS)

_FIELDS = {f.name for f in fields(SkyPreset)}


def get_preset(preset: str | SkyPreset) -> SkyPreset:
    if isinstance(preset, SkyPreset):
        return preset
    try:
        return PRESETS[preset]
    except KeyError:
        raise ValueError(
            f"unknown preset {preset!r}; choose from {', '.join(PRESET_NAMES)}"
        ) from None


def with_overrides(preset: str | SkyPreset, **overrides) -> SkyPreset:
    base = get_preset(preset)
    clean = {k: v for k, v in overrides.items() if v is not None}
    unknown = set(clean) - _FIELDS
    if unknown:
        raise ValueError(f"unknown option(s): {', '.join(sorted(unknown))}")
    return replace(base, **clean) if clean else base
