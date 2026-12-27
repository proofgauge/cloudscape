"""Command-line interface for cloudscape."""

from __future__ import annotations

import argparse
import json
import sys

from cloudscape import __version__
from cloudscape.presets import PRESET_NAMES, PRESETS


def parse_resolution(value: str) -> tuple[int, int]:
    try:
        w, h = value.lower().split("x")
        return int(w), int(h)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"resolution must look like 1280x720, got {value!r}") from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cloudscape",
        description="Procedural volumetric sky, drifting clouds, god-rays & weather time-lapse engine (CPU-only).",
    )
    parser.add_argument("--version", action="version", version=f"cloudscape {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    r = sub.add_parser("render", help="render a still (PNG) or looping animation (GIF/MP4)")
    r.add_argument("-p", "--preset", default="golden-cumulus", choices=PRESET_NAMES)
    r.add_argument("-o", "--output", help="output path (default sky.png or sky.<format>)")
    r.add_argument("-f", "--format", choices=("png", "gif", "mp4"), help="select an encoder for a custom path or the default output")
    r.add_argument("--seed", type=int, default=None)
    r.add_argument("--coverage", type=float, default=None, help="cloud coverage, 0..1")
    r.add_argument("--wind", type=float, default=None,
                   help="wind drift multiplier, 0..4 (rounded to whole drift steps)")
    r.add_argument("--sun-elevation", type=float, default=None, help="sun elevation in degrees")
    r.add_argument("--sun-x", type=float, default=None, help="horizontal sun position, 0..1")
    r.add_argument("--rays", type=float, default=None, help="crepuscular ray strength")
    sample = r.add_mutually_exclusive_group()
    sample.add_argument("--time", type=float, default=0.0, help="still-frame time in seconds (PNG)")
    sample.add_argument("--frame", type=int, help="save this zero-based animation frame as a PNG")
    r.add_argument("--duration", type=float, default=6.0, help="loop length in seconds")
    r.add_argument("--fps", type=float, default=24.0)
    r.add_argument("--resolution", type=parse_resolution, default=(1280, 720), help="WxH, e.g. 1920x1080")
    r.add_argument("--progress", action="store_true", help="print frame progress to stderr")
    r.add_argument("--json", action="store_true", help="print a JSON report")

    s = sub.add_parser("sheet", help="render the 6-preset proof sheet")
    s.add_argument("-o", "--output", default="proof-sheet.png")
    s.add_argument("--cell-width", type=int, default=800)
    s.add_argument("--seed", type=int, default=None)
    s.add_argument("--time", type=float, default=1.5)

    d = sub.add_parser("demo", help="render the animated demo montage GIF")
    d.add_argument("-o", "--output", default="demo.gif")
    d.add_argument("--width", type=int, default=480)
    d.add_argument("--fps", type=int, default=10)

    st = sub.add_parser("studio", help="launch the local dark-mode Web UI")
    st.add_argument("--host", default="127.0.0.1")
    st.add_argument("--port", type=int, default=8765)
    st.add_argument("--open", action="store_true", help="open the browser automatically")

    sub.add_parser("list", help="list presets")
    return parser


def render_overrides(args: argparse.Namespace) -> dict:
    ov: dict = {}
    if args.coverage is not None:
        if not 0.0 <= args.coverage <= 1.0:
            raise ValueError("--coverage must be between 0 and 1")
        ov["coverage"] = args.coverage
    if args.wind is not None:
        if not 0 <= args.wind <= 4:
            raise ValueError("--wind must be between 0 and 4")
        ov["wind"] = args.wind
    if args.sun_elevation is not None:
        ov["sun_elevation_deg"] = args.sun_elevation
    if args.sun_x is not None:
        if not 0 <= args.sun_x <= 1:
            raise ValueError("--sun-x must be between 0 and 1")
        ov["sun_x"] = args.sun_x
    if args.rays is not None:
        ov["rays"] = args.rays
    return ov


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "render":
            from cloudscape.export import render_to_file

            w, h = args.resolution

            def progress(done: int, total: int) -> None:
                print("\r" + f"cloudscape: frame {done}/{total}", end="", file=sys.stderr, flush=True)
                if done == total:
                    print(file=sys.stderr)

            report = render_to_file(
                args.output if args.output is not None else f"sky.{args.format or 'png'}",
                args.preset,
                fmt=args.format,
                width=w,
                height=h,
                duration=args.duration,
                fps=args.fps,
                time=args.time,
                frame_index=args.frame,
                seed=args.seed,
                progress=progress if args.progress else None,
                **render_overrides(args),
            )
            if args.json:
                print(json.dumps(report, indent=2))
            else:
                print(
                    f"cloudscape: {report['preset']} -> {report['output']} "
                    f"({report['format']}, {report['frames']} frame{'s' if report['frames'] != 1 else ''}, "
                    f"{report['resolution']})"
                )
            return 0
        if args.command == "sheet":
            from cloudscape.sheet import build_proof_sheet

            out = build_proof_sheet(args.output, cell_width=args.cell_width, seed=args.seed, time=args.time)
            print(f"cloudscape: proof sheet -> {out}")
            return 0
        if args.command == "demo":
            from cloudscape.sheet import build_demo_gif

            out = build_demo_gif(args.output, width=args.width, fps=args.fps)
            print(f"cloudscape: demo montage -> {out}")
            return 0
        if args.command == "studio":
            from cloudscape.studio import run_studio

            run_studio(host=args.host, port=args.port, open_browser=args.open)
            return 0
        if args.command == "list":
            for name in PRESET_NAMES:
                p = PRESETS[name]
                print(f"  {name:<17} {p.description}")
            return 0
    except (ValueError, OSError, RuntimeError, OverflowError) as exc:
        print(f"cloudscape: error: {exc}", file=sys.stderr)
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
