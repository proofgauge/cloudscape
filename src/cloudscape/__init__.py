"""cloudscape: procedural volumetric sky, drifting clouds, god-rays and weather time-lapse engine."""

from cloudscape.presets import PRESET_NAMES, PRESETS, CloudLayer, SkyPreset, get_preset
from cloudscape.render import SkyScene, render_frame, to_uint8

__version__ = "1.0.0"

__all__ = [
    "PRESETS",
    "PRESET_NAMES",
    "CloudLayer",
    "SkyPreset",
    "SkyScene",
    "__version__",
    "get_preset",
    "render_frame",
    "to_uint8",
]
