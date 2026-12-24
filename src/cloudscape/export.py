"""Frame sequences and file export (PNG, GIF, MP4) for cloudscape."""

from __future__ import annotations

import math
from numbers import Real
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

import numpy as np
from PIL import Image

from cloudscape.presets import SkyPreset
from cloudscape.render import SkyScene, to_uint8

FORMATS = ("png", "gif", "mp4")


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def _require_ffmpeg() -> None:
    if not ffmpeg_available():
        raise RuntimeError("ffmpeg was not found on PATH; install ffmpeg for GIF/MP4 export")


def infer_format(output: str | Path, fmt: str | None = None) -> str:
    if fmt:
        if fmt not in FORMATS:
            raise ValueError(f"unknown format {fmt!r}; choose from {', '.join(FORMATS)}")
        return fmt
    ext = Path(output).suffix.lower()
    if ext == ".png":
        return "png"
    if ext == ".gif":
        return "gif"
    if ext in (".mp4", ".m4v", ".mov"):
        return "mp4"
    raise ValueError(f"cannot infer format from {output!r}; pass --format png|gif|mp4")


def _check_size(width: int, height: int) -> None:
    if width < 16 or height < 16 or width > 7680 or height > 4320:
        raise ValueError("resolution must be between 16x16 and 7680x4320")


MAX_FRAME_COUNT = 1_000_000  # guard the public frame-time list, not a full export resource budget.


def _frame_clock(duration: float, fps: float) -> tuple[int, float, float]:
    if any(not isinstance(v, Real) or isinstance(v, (bool, np.bool_)) for v in (duration, fps)):
        raise ValueError("duration and fps must be finite positive numbers")
    try:
        duration, fps = float(duration), float(fps)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("duration and fps must be finite positive numbers") from exc
    if not math.isfinite(duration) or not math.isfinite(fps) or duration <= 0 or fps <= 0:
        raise ValueError("duration and fps must be finite positive numbers")
    product = duration * fps
    if not math.isfinite(product) or product > MAX_FRAME_COUNT + .5:
        raise ValueError(f"animation may contain at most {MAX_FRAME_COUNT} frames")
    count = max(1, int(round(product)))
    try:
        effective_loop = count / fps
    except OverflowError as exc:
        raise ValueError("encoded cycle duration is not representable") from exc
    if not math.isfinite(effective_loop) or effective_loop <= 0:
        raise ValueError("encoded cycle duration is not representable")
    return count, fps, effective_loop


def frame_times(duration: float, fps: float) -> list[float]:
    """Uniform nominal sampling timestamps; cycle duration is count/fps."""
    count, rate, _ = _frame_clock(duration, fps)
    return [i / rate for i in range(count)]


def iter_frames(
    preset: str | SkyPreset = "golden-cumulus",
    *,
    width: int = 1280,
    height: int = 720,
    duration: float = 6.0,
    fps: float = 24.0,
    seed: int | None = None,
    progress: Callable[[int, int], None] | None = None,
    **overrides,
) -> Iterator[np.ndarray]:
    """Yield uint8 RGB frames on one nominal periodic sampling clock."""
    _check_size(width, height)
    count, rate, loop = _frame_clock(duration, fps)
    scene = SkyScene(preset, seed=seed, loop_seconds=loop, **overrides)
    for i in range(count):
        yield to_uint8(scene.render(i / rate, width, height))
        if progress is not None:
            progress(i + 1, count)


def render_still(
    preset: str | SkyPreset = "golden-cumulus",
    *,
    width: int = 1280,
    height: int = 720,
    time: float = 0.0,
    seed: int | None = None,
    loop_seconds: float = 6.0,
    **overrides,
) -> np.ndarray:
    _check_size(width, height)
    scene = SkyScene(preset, seed=seed, loop_seconds=loop_seconds, **overrides)
    return to_uint8(scene.render(time, width, height))


def _encode_mp4(seq_dir: Path, out: Path, fps: float) -> None:
    _require_ffmpeg()
    cmd = [
        "ffmpeg", "-v", "error", "-y", "-framerate", f"{fps}", "-i", str(seq_dir / "frame_%05d.png"),
        "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p",
        "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-movflags", "+faststart", "-f", "mp4", str(out),
    ]
    subprocess.run(cmd, check=True, capture_output=True)


def _encode_gif(seq_dir: Path, out: Path, fps: float) -> None:
    _require_ffmpeg()
    vf = ("split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];"
          "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle")
    cmd = ["ffmpeg", "-v", "error", "-y", "-framerate", f"{fps}", "-i", str(seq_dir / "frame_%05d.png"),
           "-vf", vf, "-loop", "0", "-f", "gif", str(out)]
    subprocess.run(cmd, check=True, capture_output=True)


def render_to_file(
    output: str | Path,
    preset: str | SkyPreset = "golden-cumulus",
    *,
    fmt: str | None = None,
    width: int = 1280,
    height: int = 720,
    duration: float = 6.0,
    fps: float = 24.0,
    time: float = 0.0,
    seed: int | None = None,
    progress: Callable[[int, int], None] | None = None,
    **overrides,
) -> dict:
    """Render a still or animation to ``output`` and return a small report dict."""
    out = Path(output)
    kind = infer_format(out, fmt)
    if kind != "png":
        _, fps, effective_duration = _frame_clock(duration, fps)
    else:
        effective_duration = 0.0
    out.parent.mkdir(parents=True, exist_ok=True)
    started = __import__('time').perf_counter()
    if kind == "png":
        img = render_still(preset, width=width, height=height, time=time, seed=seed,
                           loop_seconds=duration, **overrides)
        Image.fromarray(img).save(out, optimize=True)
        frames = 1
    else:
        _require_ffmpeg()
        frames = 0
        with tempfile.TemporaryDirectory(prefix="cloudscape-") as tmp:
            seq = Path(tmp)
            for i, frame in enumerate(iter_frames(preset, width=width, height=height, duration=duration,
                                                  fps=fps, seed=seed, progress=progress, **overrides)):
                Image.fromarray(frame).save(seq / f"frame_{i:05d}.png", compress_level=1)
                frames += 1
            if kind == "mp4":
                _encode_mp4(seq, out, fps)
            else:
                _encode_gif(seq, out, fps)
    name = preset if isinstance(preset, str) else preset.name
    return {
        "preset": name,
        "output": str(out),
        "format": kind,
        "frames": frames,
        "resolution": f"{width}x{height}",
        "fps": fps,
        "duration": effective_duration,
        **({"requested_duration": float(duration), "duration_basis": "nominal_frame_clock"} if kind != "png" else {}),
        "seconds": round(__import__('time').perf_counter() - started, 3),
    }
