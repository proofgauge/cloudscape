# cloudscape

**Procedural volumetric skies, drifting clouds, god-rays and weather time-lapses.** Pure CPU Python (NumPy + Pillow, ffmpeg for GIF/MP4). No GPU, no AI models, no downloaded assets.

<p align="center"><img src="docs/demo.gif" alt="cloudscape demo: six sky presets as looping time-lapses" width="480"></p>

<p align="center"><img src="docs/proof-sheet.png" alt="cloudscape proof sheet: golden-cumulus, dawn-cirrus, storm-anvil, alpine-mist, crimson-dusk, winter-squall" width="100%"></p>

## Features

- **Volumetric cloud decks**: multi-layer fractal gradient noise with domain warping, perspective foreshortening toward the horizon, and separate cumulus and cirrus decks.
- **Atmosphere**: Rayleigh/Mie sky gradient, horizon glow toward the sun, sun disc and aureole.
- **Cloud lighting**: directional light marching with Beer-Lambert optical depth (self-shadowing), height-field relief normals, silver lining on sun-facing edges, backlit undersides at dusk, aerial perspective.
- **Crepuscular rays**: screen-space radial scattering through cloud gaps, broken into soft shafts.
- **Weather**: rain shafts, diagonal blowing snow, distant lightning flashes with a faint bolt.
- **Terrain**: layered mountain-horizon silhouettes with haze, and drifting valley fog banks.
- **Periodic sampling**: cloud, fog and weather share one wrapped time phase. Exact cycle endpoints match, but stretched noise can still introduce a visible jump near the seam; continuous visual looping is not yet guaranteed.

## Presets

| Preset | Look |
| --- | --- |
| `golden-cumulus` | Warm late-afternoon cumulus billows with sunlit gold rims and soft crepuscular rays |
| `dawn-cirrus` | High-altitude pastel rose and indigo wispy cirrus streaks at sunrise |
| `storm-anvil` | Brooding slate-blue thunderhead with a distant lightning flash and a rain shaft |
| `alpine-mist` | Low drifting valley fog banks rolling softly across layered mountain ridges |
| `crimson-dusk` | Dramatic afterglow horizon with backlit magenta and amber cloud undersides |
| `winter-squall` | Overcast pale-steel sky with diagonal blowing snow flurries |

## Quickstart

```bash
pip install git+https://github.com/proofgauge/cloudscape
cloudscape render -p golden-cumulus -o sky.png --resolution 1920x1080
cloudscape render -p storm-anvil -o storm.mp4 --duration 8 --fps 24
cloudscape render -p winter-squall -o snow.gif --resolution 640x360 --duration 6 --fps 12
```

ffmpeg must be on `PATH` for GIF/MP4 output.

## CLI

```
cloudscape render   render a still (PNG) or looping animation (GIF/MP4)
cloudscape sheet    render the 6-preset proof sheet
cloudscape demo     render the animated demo montage GIF
cloudscape studio   launch the local dark-mode Web UI
cloudscape list     list presets
```

`render` options:

| Option | Meaning |
| --- | --- |
| `-p, --preset` | one of the six presets (default `golden-cumulus`) |
| `-o, --output` | output path; format from extension (`.png`, `.gif`, `.mp4`) |
| `-f, --format` | choose `png`, `gif` or `mp4` for a custom name or the default output |
| `--seed` | non-negative integer (defaults to the preset seed) |
| `--coverage` | cloud coverage, 0..1 |
| `--wind` | wind drift multiplier from 0 to 4, snapped to whole drift steps |
| `--sun-elevation` | sun elevation in degrees |
| `--sun-x` | horizontal sun position, 0..1 |
| `--rays` | crepuscular ray strength |
| `--time` | still-frame time in seconds (PNG) |
| `--frame` | zero-based animation frame to save as a PNG, mutually exclusive with `--time` |
| `--duration`, `--fps` | requested duration and frame rate; nominal cycle is `round(duration × fps)` frames (at least one) divided by fps |
| `--resolution` | `WxH`, e.g. `1920x1080` (portrait works too) |
| `--progress`, `--json` | progress on stderr, JSON report on stdout |

## Python API

```python
from cloudscape import SkyScene, render_frame, to_uint8
from PIL import Image

scene = SkyScene("crimson-dusk", seed=17, loop_seconds=8.0, coverage=0.6)
frame = scene.render(2.0, 1280, 720)          # float32 RGB in [0, 1]
Image.fromarray(to_uint8(frame)).save("dusk.png")

still = render_frame("alpine-mist", t=1.5, width=1080, height=1920)
```

For cloud and fog only, Python callers may opt in to `SkyScene(..., tile_drift=True)` or `iter_frames(..., tile_drift=True)`. This uses integer translations at each noise stretch instead of sharing an incompatible world-space translation. Default appearances are unchanged, and phase zero remains exactly the same for the six built-in presets. Tile-drift speed is different from the legacy speed. Opt-in wind and layer speed must be finite real scalars within 0..4; layer stretch within .1..16. Rain, lightning and legacy snow are unmodified. A separate Python opt-in `snow_neighbors=True` includes adjacent hash cells whose flake ellipse can cross the query cell's edge. This reduces measured snow discontinuities at affected frames, with slightly more visible flake area and higher CPU cost. Default snow remains unchanged. Neither option is a global weather continuity, meteorology, or resource guarantee.

Export helpers live in `cloudscape.export` (`render_to_file`, `iter_frames`, `render_still`). Time, duration and FPS accept finite real scalars, normalized to binary64 (not booleans or complex/array values). Duration/FPS must be positive. The sampling list is capped at 1,000,000 frames; this is not a full render resource limit. Animation reports distinguish requested duration from nominal `frames / fps`; actual codec/container timestamps may be quantized (especially GIF).

### Matching a still to an animation

Use `--frame` to save the RGB pixels that enter the encoder. Use the same
preset, seed, settings, resolution, duration and FPS for both commands.

```sh
cloudscape render -p dawn-cirrus --seed 11 --resolution 160x90 --duration 0.5 --fps 5 -o sky.mp4 --json
cloudscape render -p dawn-cirrus --seed 11 --resolution 160x90 --duration 0.5 --fps 5 --frame 1 -o second.png --json
```

The requested duration gives 2.5 frames. Half-frame ties round to the even
integer, so this example encodes two frames over 0.4 seconds. Frame 1 starts
at 0.2 seconds. The PNG report includes `frame_index`, `frame_time` and
`loop_seconds`. The Python equivalent is
`render_to_file("second.png", "dawn-cirrus", seed=11, width=160, height=90, duration=0.5, fps=5, frame_index=1)`.
An index outside the clip is rejected. A decoded MP4 or GIF can differ
because of compression, padding or palette conversion.

For an independent PNG, `--time 0.2` keeps the requested 0.5-second
period. The sky is then at 40% of the cycle. The animation sample above
is at 50%.

### Output checks

A forced format selects the encoder even for paths without an extension.
For example, `cloudscape render -o sky -f png --resolution 321x181` writes a PNG.
If you omit `-o`, `-f gif` selects `sky.gif`. Recognised movie and image
extensions must agree with the chosen encoder. For extensionless or custom
names, an existing file must have the matching PNG, GIF or MP4 header.
This is a basic file type check. A successful render still replaces a
matching destination, so choose a new path to keep earlier work.
Use finite cloud, lighting and time settings.

In JSON reports, `resolution` is the requested size. `encoded_resolution` gives
the output raster. H.264 pads an odd dimension to the next even pixel, so the
same 321×181 request yields a 322×182 MP4. PNG and GIF keep the requested size.

Use a regular output path with space for a second copy. The renderer prepares
the new file beside the destination. A short frame sequence, encoder error or
empty output leaves the prior file untouched. This check cannot guarantee
that every player will decode the result. For the FFmpeg and ffprobe checks,
run `python -m pytest -q tests/test_delivery.py`.

### GIF playback and temporary space

Animated exports write one temporary PNG per frame. GIF generation now
builds the palette first and then streams the indexed frames in a separate
FFmpeg pass. This avoids retaining a raw movie while waiting for palette
generation. Reserve temporary disk space for the complete PNG sequence.
A short red-to-blue check previously decoded as two red frames on
FFmpeg 7. The final frame now contributes to the palette.

The GIF report includes `gif_duration` for the planned centisecond playback
time alongside the nominal `duration`. For example, three frames at 24 fps
use 0.13 seconds of GIF delays for a 0.125-second nominal cycle. GIF delays
must fit in 1–65535 centiseconds. Some viewers impose longer minimum delays.
The demo streams adjacent presets and advances the incoming sky during the
transition, so it no longer jumps back to frame zero after each fade. As with
regular exports, unsuccessful demos and proof sheets keep the previous file.

```sh
cloudscape render -p dawn-cirrus --resolution 131x81 --duration 0.125 --fps 24 -o check.gif --json
python -m pytest -q tests/test_gif_delivery.py
```

## cloudscape studio

```bash
cloudscape studio --port 8765 --open
```

A local dark-mode Web UI served by the Python standard library. Pick a preset, adjust coverage, wind, sun elevation, sun position and god rays with sliders, scrub or play the time-lapse in the live preview, and export PNG, GIF or MP4.

The preview follows the selected aspect ratio. Studio caps the long edge
of GIF downloads at 960 pixels and scales both dimensions together.
The 1280×720 selection used to give a 960×720 GIF. It now gives 960×540,
and a 1080×1920 selection gives 540×960. The size is shown before export.
Use the CLI for larger GIFs. Select MP4 or GIF to preview the nominal
animation clock. Studio shows the frame count and nominal period, and
the time on the image belongs to the displayed sample. The scrubber follows
elapsed time even on short loops. Slow CPUs can skip preview frames.
PNG mode uses the independent still clock. Both modes use reduced resolution
for large previews.

Run `python -m pytest -W error tests/test_preview_clock.py` to compare frame
pixels, test boundary times and check file preservation. Node.js enables
the optional in-memory Studio playback check.

### Shadows near the top of the frame

A shadow ray can reach beyond the top of the picture when the sun is
almost overhead. The sampler now uses the distance from the zenith for
perspective while preserving the signed coordinate of the texture.
This keeps the sky finite even in the clear and overcast edge cases.

For regular views, only visible cloud material needs self-shadowing.
The renderer still takes every sample along those rays, including the
ones just outside the visible cloud. The tests compare the result with
the complete grid and check the wrapped edges of the noise field.

```sh
python -m pytest -q tests/test_high_sun.py tests/test_cloud_sampling.py
```

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest
```

## License

MIT

### Checking Studio menus

To test the native menu colors, form labels and preview at eight window widths,
start Studio on loopback and pass its printed URL to the test. Run this from
the repository root with Node.js, Playwright and its Chromium browser installed
for testing.

```sh
node tests/check-studio.cjs http://127.0.0.1:8000/
```

Set `STUDIO_BROWSER` to `webkit` or `firefox` to use that Playwright browser.
