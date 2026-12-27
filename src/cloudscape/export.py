"""Frame sequences and file export (PNG, GIF, MP4) for cloudscape."""

from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Iterator
from numbers import Real
from pathlib import Path

import numpy as np
from PIL import Image

from cloudscape.presets import SkyPreset
from cloudscape.render import SkyScene, _finite_real, to_uint8

FORMATS = ("png", "gif", "mp4")
_EXTENSIONS = {".png": "png", ".gif": "gif", ".mp4": "mp4", ".m4v": "mp4", ".mov": "mp4"}


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def _require_ffmpeg() -> None:
    if not ffmpeg_available():
        raise RuntimeError("ffmpeg was not found on PATH; install ffmpeg for GIF/MP4 export")


def infer_format(output: str | Path, fmt: str | None = None) -> str:
    inferred = _EXTENSIONS.get(Path(output).suffix.lower())
    if fmt:
        if fmt not in FORMATS:
            raise ValueError(f"unknown format {fmt!r}; choose from {', '.join(FORMATS)}")
        if inferred and inferred != fmt:
            raise ValueError(f"output extension selects {inferred}, conflicting with format {fmt}")
        return fmt
    if inferred:
        return inferred
    raise ValueError(f"cannot infer format from {output!r}; pass --format png|gif|mp4")


def _check_destination(target: Path, kind: str) -> None:
    if target.is_symlink() or (target.exists() and not target.is_file()):
        raise ValueError(f"Choose a regular output file: {target}")
    if target.exists() and target.suffix.lower() not in _EXTENSIONS:
        # Keep explicit formats for extensionless output and custom names.
        # Reusing such a path requires evidence of a prior matching render.
        with target.open("rb") as source:
            header = source.read(12)
        matches = {
            "png": header.startswith(b"\x89PNG\r\n\x1a\n"),
            "gif": header.startswith((b"GIF87a", b"GIF89a")),
            "mp4": header[4:8] == b"ftyp",
        }
        if not matches[kind]:
            raise ValueError(f"refusing to replace an unrelated file: {target}")


def _check_size(width: int, height: int) -> None:
    if (isinstance(width, bool) or isinstance(height, bool)
            or not isinstance(width, (int, np.integer)) or not isinstance(height, (int, np.integer))):
        raise ValueError("width and height must be integer pixels")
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


def _run_encoder(cmd: list[str], cwd: Path) -> None:
    try:
        subprocess.run(cmd, check=True, capture_output=True, cwd=cwd)
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or b"").decode(errors="replace").strip()
        raise RuntimeError(f"FFmpeg failed (exit {exc.returncode}): {detail[-1200:]}") from exc


def _encode_mp4(seq_dir: Path, out: Path, fps: float) -> None:
    _require_ffmpeg()
    cmd = [
        "ffmpeg", "-v", "error", "-y", "-framerate", f"{fps}", "-i", "frame_%05d.png",
        "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p",
        "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-movflags", "+faststart", "-f", "mp4", str(out.absolute()),
    ]
    _run_encoder(cmd, seq_dir)


def _gif_ticks(frames: int, fps: float) -> int:
    """Round cumulative frame time to the nearest GIF centisecond."""
    if not 100 / 65535 <= fps <= 100:
        raise ValueError("GIF delays must fit in 1 to 65535 centiseconds")
    return math.floor(frames * 100 / fps + 0.5)


def _encode_gif(seq_dir: Path, out: Path, fps: float, frames: int) -> None:
    """Compute a global palette on disk before the streaming encoding pass."""
    _require_ffmpeg()
    delay = _gif_ticks(frames, fps) - _gif_ticks(frames - 1, fps)
    source = ["ffmpeg", "-v", "error", "-y", "-framerate", str(fps), "-i", "frame_%05d.png"]
    # Counting the final frame matters for short clips. A split filter can
    # buffer an entire raw sequence while waiting for its global palette.
    _run_encoder([*source, "-vf", "palettegen=max_colors=128:stats_mode=full",
                  "-frames:v", "1", "palette.png"], seq_dir)
    _run_encoder([*source, "-i", "palette.png",
                  "-lavfi", "paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle",
                  "-loop", "0", "-final_delay", str(delay), "-f", "gif", str(out.absolute())],
                 seq_dir)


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
    frame_index: int | None = None,
    seed: int | None = None,
    progress: Callable[[int, int], None] | None = None,
    **overrides,
) -> dict:
    """Export a still or animation. A PNG frame_index uses the animation's nominal clock."""
    target = Path(output)
    kind = infer_format(target, fmt)
    _check_size(width, height)
    _check_destination(target, kind)
    still_time = _finite_real(time, "time")
    still_loop = duration
    if frame_index is not None:
        if kind != "png" or time != 0:
            raise ValueError("frame_index selects a PNG frame and cannot be combined with time")
        expected, fps, still_loop = _frame_clock(duration, fps)
        if (not isinstance(frame_index, (int, np.integer)) or isinstance(frame_index, (bool, np.bool_))
                or not 0 <= frame_index < expected):
            raise ValueError(f"frame_index must be an integer between 0 and {expected - 1}")
        frame_index = int(frame_index)
        still_time = frame_index / fps
    if kind != "png":
        expected, fps, effective_duration = _frame_clock(duration, fps)
        if kind == "gif":
            _gif_ticks(expected, fps)
    else:
        fps = _finite_real(fps, "fps")
        if fps <= 0:
            raise ValueError("fps must be finite and positive")
        effective_duration = 0.0
    target.parent.mkdir(parents=True, exist_ok=True)
    started = __import__('time').perf_counter()
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".cloudscape-") as stage:
        out = Path(stage) / f"sky.{kind}"
        if kind == "png":
            img = render_still(preset, width=width, height=height, time=still_time, seed=seed,
                               loop_seconds=still_loop, **overrides)
            Image.fromarray(img).save(out, format="PNG", optimize=True)
            frames = 1
        else:
            _require_ffmpeg()
            frames = 0
            with tempfile.TemporaryDirectory(prefix="cloudscape-") as tmp:
                seq = Path(tmp)
                for i, frame in enumerate(iter_frames(preset, width=width, height=height, duration=duration,
                                                      fps=fps, seed=seed, progress=progress, **overrides)):
                    if (i >= expected or not isinstance(frame, np.ndarray)
                            or frame.shape != (height, width, 3) or frame.dtype != np.uint8):
                        raise RuntimeError(f"Unexpected RGB frame at index {i}")
                    Image.fromarray(frame).save(seq / f"frame_{i:05d}.png", compress_level=1)
                    frames += 1
                if frames != expected:
                    raise RuntimeError(f"Expected {expected} frames but produced {frames}")
                if kind == "mp4":
                    _encode_mp4(seq, out, fps)
                else:
                    _encode_gif(seq, out, fps, frames)
        if not out.is_file() or not out.stat().st_size:
            raise RuntimeError(f"Encoder produced no data for {target}")
        _check_destination(target, kind)
        if target.is_file():
            out.chmod(target.stat().st_mode & 0o777)
        out.replace(target)
    # yuv420p requires an even canvas. FFmpeg pads on the right and bottom.
    encoded_width = width + width % 2 if kind == "mp4" else width
    encoded_height = height + height % 2 if kind == "mp4" else height
    name = preset if isinstance(preset, str) else preset.name
    return {
        "preset": name,
        "output": str(target),
        "format": kind,
        "frames": frames,
        "resolution": f"{width}x{height}",
        "encoded_resolution": f"{encoded_width}x{encoded_height}",
        "fps": fps,
        "duration": effective_duration,
        **({"frame_index": frame_index, "frame_time": still_time, "loop_seconds": still_loop}
           if frame_index is not None else {}),
        **({"gif_duration": _gif_ticks(frames, fps) / 100} if kind == "gif" else {}),
        **({"requested_duration": float(duration), "duration_basis": "nominal_frame_clock"} if kind != "png" else {}),
        "seconds": round(__import__('time').perf_counter() - started, 3),
    }
