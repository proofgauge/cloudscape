"""Proof sheet (3x2 showcase of the six sky & weather presets) and the demo GIF montage."""

from __future__ import annotations

import tempfile
from collections.abc import Iterator
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from cloudscape.export import (
    MAX_FRAME_COUNT,
    _encode_gif,
    _frame_clock,
    _gif_ticks,
    _require_ffmpeg,
)
from cloudscape.presets import PRESET_NAMES, PRESETS
from cloudscape.render import SkyScene, to_uint8

BG = (8, 12, 18)
PANEL = (13, 19, 28)
LINE = (32, 44, 58)
TEXT = (234, 240, 244)
MUTED = (138, 156, 172)
ACCENT = (242, 184, 110)

_SANS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]
_SANS_BOLD = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]
_SERIF = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
]


def font(size: int, kind: str = "sans") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    paths = {"sans": _SANS, "bold": _SANS_BOLD, "serif": _SERIF}[kind]
    for path in paths:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def tracked(draw: ImageDraw.ImageDraw, xy, text: str, fnt, fill, spacing: float = 2.0) -> float:
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=fnt, fill=fill)
        x += draw.textlength(ch, font=fnt) + spacing
    return x


def _wrap(draw: ImageDraw.ImageDraw, text: str, fnt, max_w: float) -> list[str]:
    lines: list[str] = []
    cur = ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if draw.textlength(trial, font=fnt) > max_w and cur:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


SHOWCASE_TIME = {"storm-anvil": 2.48}


def build_proof_sheet(
    output: str | Path,
    *,
    cell_width: int = 800,
    seed: int | None = None,
    time: float = 1.5,
    columns: int = 3,
) -> Path:
    """Render every preset at ``time`` and lay them out as a labelled grid."""
    out = _destination(output)
    if type(cell_width) is not int or not 160 <= cell_width <= 7680:
        raise ValueError("cell_width must be an integer between 160 and 7680")
    if type(columns) is not int or not 1 <= columns <= len(PRESET_NAMES):
        raise ValueError("columns must be between 1 and the number of presets")
    cw = cell_width
    ch = round(cw * 9 / 16)
    cols = columns
    names = list(PRESET_NAMES)
    rows = (len(names) + cols - 1) // cols
    pad = round(cw * 0.05)
    gap = round(cw * 0.03)
    cap_h = round(cw * 0.105)
    header_h = round(cw * 0.19)
    footer_h = round(cw * 0.05)
    width = pad * 2 + cols * cw + (cols - 1) * gap
    height = header_h + rows * (ch + cap_h) + (rows - 1) * gap + footer_h

    canvas = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(canvas)
    s = cw / 800.0
    tracked(d, (pad, pad * 0.55), "CLOUDSCAPE  ·  PROOF SHEET  ·  v1.0.0", font(round(20 * s), "bold"), ACCENT, 3.0 * s)
    d.text((pad - 2, pad * 0.55 + 30 * s), "Six procedural skies & weather time-lapses", font=font(round(50 * s), "serif"), fill=TEXT)
    sub = "Domain-warped FBM cloud decks  ·  Rayleigh/Mie atmosphere  ·  self-shadowing & silver lining  ·  crepuscular rays  ·  rain, snow & lightning"
    d.text((pad, header_h - 34 * s), sub, font=font(round(17 * s)), fill=MUTED)
    d.line([(pad, header_h - 10 * s), (width - pad, header_h - 10 * s)], fill=LINE, width=1)

    f_idx = font(round(14 * s), "bold")
    f_name = font(round(26 * s), "serif")
    f_desc = font(round(14 * s))
    for i, name in enumerate(names):
        r, c = divmod(i, cols)
        x = pad + c * (cw + gap)
        y = header_h + r * (ch + cap_h + gap)
        scene = SkyScene(name, seed=seed, loop_seconds=8.0)
        t_i = SHOWCASE_TIME.get(name, time) if time == 1.5 else time
        img = Image.fromarray(to_uint8(scene.render(t_i, cw, ch)))
        canvas.paste(img, (x, y))
        d.rectangle([x, y, x + cw - 1, y + ch - 1], outline=LINE, width=1)
        p = PRESETS[name]
        cy = y + ch + 10 * s
        tracked(d, (x + 2, cy + 8 * s), f"{i + 1:02d}", f_idx, ACCENT, 1.5 * s)
        d.text((x + 34 * s, cy - 2 * s), p.title, font=f_name, fill=TEXT)
        desc = _wrap(d, p.description, f_desc, cw - 40 * s)
        if desc:
            d.text((x + 36 * s, cy + 34 * s), desc[0], font=f_desc, fill=MUTED)

    foot = "proofgauge / cloudscape   ·   CPU-only procedural renderer   ·   MIT"
    d.text((pad, height - footer_h + 4 * s), foot, font=font(round(14 * s)), fill=MUTED)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".cloudscape-") as tmp:
        staged = Path(tmp) / ("sheet" + out.suffix)
        canvas.save(staged, optimize=True)
        _publish(staged, out)
    return out


def _destination(path: str | Path) -> Path:
    out = Path(path)
    if out.is_symlink() or (out.exists() and not out.is_file()):
        raise ValueError("Choose a regular output file")
    return out


def _publish(staged: Path, out: Path) -> None:
    if not staged.is_file() or not staged.stat().st_size:
        raise RuntimeError("Encoder produced no data")
    if out.is_file():
        staged.chmod(out.stat().st_mode & 0o777)
    staged.replace(out)


def _montage(names: list[str], seed: int | None, width: int, height: int, count: int,
             fade: int, fps: float) -> Iterator[np.ndarray]:
    """Stream adjacent scene pairs. The incoming scene advances through its fade."""
    period = (count + fade) / fps
    current = SkyScene(names[0], seed=seed, loop_seconds=period)
    for ci in range(len(names)):
        for i in range(count):
            # The previous fade already showed times 0 through fade-1.
            frame = to_uint8(current.render((i + fade) / fps, width, height))
            j = i - (count - fade)
            if j == 0:
                following = SkyScene(names[(ci + 1) % len(names)], seed=seed, loop_seconds=period)
            if j >= 0:
                head = to_uint8(following.render(j / fps, width, height))
                a = (j + 1) / (fade + 1)
                mix = frame.astype(np.float32) * (1 - a) + head.astype(np.float32) * a
                frame = (mix + 0.5).astype(np.uint8)
            yield frame
        current = following


def build_demo_gif(
    output: str | Path,
    *,
    width: int = 480,
    fps: int = 10,
    seconds_per_preset: float = 3.0,
    presets: tuple[str, ...] | None = None,
    seed: int | None = None,
) -> Path:
    """Animated montage: each preset plays a short loop, cross-faded into the next."""
    out = _destination(output)
    if out.suffix.lower() != ".gif":
        raise ValueError("Demo output must end in .gif")
    if type(width) is not int or not 32 <= width <= 7680:
        raise ValueError("Demo width must be an integer between 32 and 7680")
    names = list(PRESET_NAMES if presets is None else presets)
    if not names or any(name not in PRESETS for name in names):
        raise ValueError("Provide one or more valid sky presets")
    height = round(width * 9 / 16)
    n, rate, _ = _frame_clock(seconds_per_preset, fps)
    n = max(2, n)
    total = n * len(names)
    if total > MAX_FRAME_COUNT:
        raise ValueError(f"Demo may contain at most {MAX_FRAME_COUNT} frames")
    _gif_ticks(total, rate)
    fade = min(n - 1, max(1, round(0.5 * rate)))
    _require_ffmpeg()
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".cloudscape-") as stage:
        staged = Path(stage) / "demo.gif"
        with tempfile.TemporaryDirectory(prefix="cloudscape-demo-") as tmp:
            seq = Path(tmp)
            for i, frame in enumerate(_montage(names, seed, width, height, n, fade, rate)):
                Image.fromarray(frame).save(seq / f"frame_{i:05d}.png", compress_level=1)
            _encode_gif(seq, staged, rate, total)
        _publish(staged, out)
    return out
