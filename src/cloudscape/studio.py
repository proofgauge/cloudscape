"""Local dark-mode Web UI for cloudscape (``cloudscape studio``), stdlib http.server only."""

from __future__ import annotations

import io
import json
import math
import tempfile
import threading
import webbrowser
from contextlib import suppress
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from PIL import Image

from cloudscape.export import _check_size, _frame_clock, render_still, render_to_file
from cloudscape.presets import PRESET_NAMES, PRESETS

PREVIEW_W, PREVIEW_H = 960, 540
GIF_MAX_SIDE = 960

_STUDIO_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>cloudscape studio — Procedural Skies &amp; Weather</title>
<style>
:root { color-scheme: dark; }
  :root { --bg:#070b10; --panel:#0d141d; --card:#121b27; --border:#223142; --text:#e8eef3;
          --muted:#8aa0b2; --accent:#f2b86e; --accent2:#ffd9a3; }
  * { box-sizing:border-box; }
  body { margin:0; font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
         background:var(--bg); color:var(--text); }
  header { display:flex; justify-content:space-between; align-items:center; padding:16px 26px;
           background:var(--panel); border-bottom:1px solid var(--border); }
  .brand { display:flex; align-items:baseline; gap:12px; }
  h1 { margin:0; font-size:19px; letter-spacing:.2em; font-weight:600; }
  .brand small { color:var(--muted); font-size:12px; letter-spacing:.04em; }
  .badge { font-size:12px; color:var(--accent2); background:#241a10; padding:5px 12px; border-radius:999px;
           border:1px solid #5a4226; letter-spacing:.04em; }
  main { display:grid; grid-template-columns: 320px 1fr; gap:20px; padding:20px 26px; max-width:1520px; margin:0 auto; }
  .panel { background:var(--panel); border:1px solid var(--border); border-radius:14px; padding:16px; }
  h2 { margin:0 0 10px; font-size:11px; letter-spacing:.16em; color:var(--muted); text-transform:uppercase; font-weight:600; }
  .plist { display:flex; flex-direction:column; gap:6px; margin-bottom:18px; }
  .pbtn { text-align:left; padding:9px 12px; border-radius:9px; border:1px solid var(--border); background:var(--card);
          color:var(--text); cursor:pointer; font-size:13px; display:flex; gap:10px; align-items:center; }
  .pbtn .n { color:var(--accent); font-variant-numeric: tabular-nums; font-size:11px; width:18px; }
  .pbtn:hover { border-color:#3a5268; }
  .pbtn.active { border-color:var(--accent); background:#241a10; box-shadow: inset 0 0 0 1px #5a4226; }
  .control { margin-bottom:13px; }
  .control label { display:flex; justify-content:space-between; font-size:12px; color:var(--muted); margin-bottom:5px; }
  .control label strong { color:var(--text); font-weight:600; font-variant-numeric: tabular-nums; }
  select, input[type=number] { width:100%; padding:8px 10px; border-radius:8px; border:1px solid var(--border);
           background:var(--card); color:var(--text); font-size:13px; }
  .row2 { display:grid; grid-template-columns:1fr 1fr; gap:10px; }
  input[type=range] { width:100%; accent-color:var(--accent); }
  .stage { position:relative; background:#03060a; border:1px solid var(--border); border-radius:14px; overflow:hidden; }
  .stage img { display:block; width:100%; max-height:68vh; aspect-ratio:16/9; object-fit:contain; background:#03060a; }
  .hud { position:absolute; left:14px; top:12px; display:flex; gap:8px; }
  .chip { font-size:11px; padding:4px 9px; border-radius:6px; background:rgba(5,9,14,.72); border:1px solid rgba(86,196,214,.35);
          color:var(--accent2); letter-spacing:.06em; }
  .busy { position:absolute; right:14px; top:12px; font-size:11px; color:var(--muted); opacity:0; transition:opacity .2s; }
  .busy.on { opacity:1; }
  .transport { display:flex; align-items:center; gap:12px; margin-top:14px; padding:12px 16px; }
  .btn { padding:9px 16px; border-radius:9px; border:1px solid var(--border); background:var(--card); color:var(--text);
         cursor:pointer; font-size:13px; }
  .btn:hover { border-color:#3a5268; }
  .btn.primary { background:linear-gradient(180deg,#1b6d7d,#14525f); border-color:#2a8a9c; color:#fff; font-weight:600; }
  .btn:disabled { opacity:.5; cursor:progress; }
  .transport input[type=range] { flex:1; }
  .time { font-variant-numeric: tabular-nums; color:var(--muted); font-size:12px; width:90px; }
  .export { margin-top:14px; display:grid; grid-template-columns: 1fr 1fr 1fr 1fr auto; gap:12px; align-items:end; }
  .desc { margin:14px 4px 0; color:var(--muted); font-size:13px; }
  .status { margin-top:8px; font-size:12px; color:var(--accent2); min-height:16px; }
  @media (max-width: 980px) { main { grid-template-columns: 1fr; } .export { grid-template-columns: 1fr 1fr; } }
  section, aside, .control, .transport input[type=range] { min-width:0; }
  @media (max-width: 560px) {
    main { padding:12px; }
    header { padding:14px; flex-wrap:wrap; gap:6px; }
    .brand { flex-wrap:wrap; gap:6px; }
    .transport { gap:6px; padding:8px; }
    .time { width:86px; }
  }
</style>
</head>
<body>
<header>
  <div class="brand"><h1>CLOUDSCAPE</h1><small>studio · procedural volumetric skies, clouds &amp; weather time-lapse</small></div>
  <div class="badge">CPU · NumPy · v1.0.0</div>
</header>
<main>
  <aside class="panel">
    <h2>Presets</h2>
    <div class="plist" id="presets"></div>
    <h2>Clouds &amp; light</h2>
    <div class="control"><label for="cov">Cloud coverage <strong id="v_cov">—</strong></label><input type="range" id="cov" min="0.05" max="1" step="0.01"></div>
    <div class="control"><label for="wind">Wind drift <strong id="v_wind">1.00×</strong></label><input type="range" id="wind" min="0" max="3" step="0.05" value="1"></div>
    <div class="control"><label for="elev">Sun elevation <strong id="v_elev">—</strong></label><input type="range" id="elev" min="-6" max="85" step="0.5"></div>
    <div class="control"><label for="sunx">Sun position (x) <strong id="v_sunx">—</strong></label><input type="range" id="sunx" min="0" max="1" step="0.01"></div>
    <div class="control"><label for="rays">God rays <strong id="v_rays">—</strong></label><input type="range" id="rays" min="0" max="3" step="0.05"></div>
    <div class="row2">
      <div class="control"><label for="seed">Seed</label><input type="number" id="seed" required min="0" max="4294967295" value="7" step="1"></div>
      <div class="control"><label>&nbsp;</label><button class="btn" id="reset" style="width:100%">Reset preset</button></div>
    </div>
  </aside>
  <section>
    <div class="stage">
      <img id="view" alt="sky preview" />
      <div class="hud"><span class="chip" id="chip_preset">golden-cumulus</span><span class="chip" id="chip_time">t = 0.00 s</span></div>
      <div class="busy" id="busy">rendering…</div>
    </div>
    <div class="panel transport">
      <button class="btn" id="play">▶ Play</button>
      <input type="range" id="time" aria-label="Preview time" min="0" max="6" step="0.001" value="0">
      <span class="time" id="tlabel">0.00 / 6.00 s</span>
    </div>
    <div class="panel export">
      <div class="control"><label for="fmt">Format</label><select id="fmt"><option value="mp4">MP4 (H.264)</option><option value="gif">GIF loop</option><option value="png">PNG still</option></select></div>
      <div class="control"><label for="res">Resolution</label><select id="res"><option>640x360</option><option selected>1280x720</option><option>1920x1080</option><option>1080x1920</option><option>1080x1080</option></select></div>
      <div class="control"><label for="dur">Duration (s)</label><input type="number" id="dur" required value="6" min="0.5" max="30" step="0.5"></div>
      <div class="control"><label for="fps">FPS</label><input type="number" id="fps" required value="24" min="1" max="60" step="1"></div>
      <button class="btn primary" id="export">Export</button>
    </div>
    <p class="desc" id="desc"></p>
    <div class="status" id="dimensions" role="status"></div>
    <div class="status" id="status" role="status"></div>
  </section>
</main>
<script>
let meta = null, preset = "golden-cumulus", playing = false, timer = null, pending = false, dirty = false;
const $ = (id) => document.getElementById(id);

let playStart = 0;

function clock() {
  const duration = Number($("dur").value), fps = Number($("fps").value);
  const t = Number($("time").value);
  if ($("fmt").value === "png") return {period: duration, time: t};
  // Python rounds exact half-frame counts to even.
  const raw = duration * fps, lower = Math.floor(raw);
  const count = Math.max(1, raw - lower === 0.5 && lower % 2 === 0 ? lower : Math.round(raw));
  const period = count / fps;
  const index = Math.min(count - 1, Math.floor((t % period) * fps + 1e-10));
  return {count, period, time: index / fps};
}

function params() {
  return new URLSearchParams({ preset, resolution: $("res").value, seed: $("seed").value,
    duration: $("dur").value, format: $("fmt").value, fps: $("fps").value, time: clock().time,
    coverage: $("cov").value, wind: $("wind").value, elev: $("elev").value,
    sunx: $("sunx").value, rays: $("rays").value });
}

function dimensions(sample) {
  const [w, h] = $("res").value.split("x").map(Number);
  const scale = $("fmt").value === "gif" ? Math.min(1, 960 / Math.max(w, h)) : 1;
  $("dimensions").textContent = "Export size " + Math.round(w * scale) + " × " + Math.round(h * scale) +
    (scale < 1 ? " px · GIF long edge limited to 960 px" : " px") +
    (sample.count ? " · " + sample.count + " frames · " + sample.period.toFixed(3) + " s nominal" : "");
}

function validControls() {
  return ["seed", "dur", "fps"].every(id => $(id).validity.valid);
}

function refresh() {
  if (!validControls()) return;
  const sample = clock();
  dimensions(sample);
  $("tlabel").textContent = sample.time.toFixed(2) + " / " + sample.period.toFixed(2) + " s";
  if (pending) { dirty = true; return; }
  pending = true;
  $("busy").classList.add("on");
  const q = params();
  if (playing) q.set("small", "1");
  const img = new Image();
  img.onload = img.onerror = () => {
    img.onload = img.onerror = null;
    // Play can advance the clock during a render. Discard frames captured
    // with old settings, but allow the ongoing playback time to differ.
    const now = params();
    const current = [...now].every(([key, val]) => (playing && key === "time") || q.get(key) === val);
    if (current && img.naturalWidth) {
      img.id = "view"; img.alt = "sky preview";
      img.style.aspectRatio = img.naturalWidth + " / " + img.naturalHeight;
      $("view").replaceWith(img);
      $("chip_preset").textContent = q.get("preset");
      $("chip_time").textContent = "t = " + Number(q.get("time")).toFixed(2) + " s";
    } else if (current && !img.naturalWidth) {
      $("status").textContent = "Preview failed. Check the selected settings.";
    }
    pending = false;
    $("busy").classList.remove("on");
    if (dirty) { dirty = false; refresh(); }
  };
  img.src = "/api/frame?" + q.toString();
}

function labels() {
  $("v_cov").textContent = parseFloat($("cov").value).toFixed(2);
  $("v_wind").textContent = parseFloat($("wind").value).toFixed(2) + "×";
  $("v_elev").textContent = parseFloat($("elev").value).toFixed(1) + "°";
  $("v_sunx").textContent = parseFloat($("sunx").value).toFixed(2);
  $("v_rays").textContent = parseFloat($("rays").value).toFixed(2);
}

function selectPreset(name) {
  preset = name;
  const p = meta.presets.find((x) => x.name === name);
  $("cov").value = p.coverage; $("wind").value = p.wind;
  $("elev").value = p.sun_elevation_deg; $("sunx").value = p.sun_x; $("rays").value = p.rays;
  $("seed").value = p.seed;
  document.querySelectorAll(".pbtn").forEach((b) => b.classList.toggle("active", b.dataset.name === name));
  $("desc").textContent = p.title + " — " + p.description;
  labels(); refresh();
}

async function boot() {
  meta = await (await fetch("/api/meta")).json();
  const box = $("presets");
  meta.presets.forEach((p, i) => {
    const b = document.createElement("button");
    b.className = "pbtn"; b.dataset.name = p.name;
    b.innerHTML = '<span class="n">' + String(i + 1).padStart(2, "0") + '</span><span>' + p.title + '</span>';
    b.onclick = () => selectPreset(p.name);
    box.appendChild(b);
  });
  selectPreset(preset);
}

["cov", "wind", "elev", "sunx", "rays"].forEach((id) => $(id).addEventListener("input", () => { labels(); refresh(); }));
$("seed").addEventListener("change", refresh);
$("res").addEventListener("change", refresh);

function seek() {
  if (!validControls()) return;
  $("time").max = String(clock().period);
  playStart = performance.now() - Number($("time").value) * 1000;
  refresh();
}

$("time").addEventListener("input", seek);
["fmt", "dur", "fps"].forEach(id => $(id).addEventListener("change", seek));
$("reset").onclick = () => selectPreset(preset);
$("play").onclick = () => {
  if (!playing && !validControls()) return;
  playing = !playing;
  $("play").textContent = playing ? "❚❚ Pause" : "▶ Play";
  if (timer) clearInterval(timer);
  if (!playing) { refresh(); return; }
  playStart = performance.now() - Number($("time").value) * 1000;
  timer = setInterval(() => {
    if (!validControls()) return;
    const elapsed = (performance.now() - playStart) / 1000;
    $("time").value = String(elapsed % clock().period);
    refresh();
  }, 120);
};

$("export").onclick = async () => {
  for (const field of ["seed", "dur", "fps"]) if (!$(field).reportValidity()) return;
  const btn = $("export"); btn.disabled = true;
  $("status").textContent = "rendering export… (CPU render, this can take a while)";
  const body = Object.fromEntries(params().entries());
  try {
    const res = await fetch("/api/export", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!res.ok) throw new Error(await res.text());
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "cloudscape-" + body.preset + "." + body.format;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    $("status").textContent = "exported " + a.download;
  } catch (e) {
    $("status").textContent = "export failed: " + e.message;
  }
  btn.disabled = false;
};
boot();
</script>
</body>
</html>
"""


def _one(q: dict, key: str, default: str) -> str:
    v = q.get(key, default)
    return v[0] if isinstance(v, list) else str(v)


def _float(q: dict, key: str) -> float | None:
    v = q.get(key)
    if v is None:
        return None
    v = v[0] if isinstance(v, list) else v
    if v in ("", "null", "None"):
        return None
    number = float(v)
    if not math.isfinite(number):
        raise ValueError(f"{key} must be finite")
    return number


def parse_request(q: dict) -> tuple[str, dict, dict]:
    """Return (preset, scene overrides, render settings) from query/body values."""
    preset = _one(q, "preset", "golden-cumulus")
    if preset not in PRESETS:
        raise ValueError(f"unknown preset {preset!r}")
    ov: dict = {}
    cov = _float(q, "coverage")
    if cov is not None:
        ov["coverage"] = max(0.0, min(cov, 1.0))
    wind = _float(q, "wind")
    if wind is not None:
        ov["wind"] = max(0.0, min(wind, 4.0))
    elev = _float(q, "elev")
    if elev is not None:
        ov["sun_elevation_deg"] = max(-6.0, min(elev, 90.0))
    sunx = _float(q, "sunx")
    if sunx is not None:
        ov["sun_x"] = max(0.0, min(sunx, 1.0))
    rays = _float(q, "rays")
    if rays is not None:
        ov["rays"] = max(0.0, min(rays, 4.0))
    seed = _float(q, "seed")
    if seed is not None and (not seed.is_integer() or not 0 <= seed <= 2**32 - 1):
        raise ValueError("Seed must be an integer between 0 and 4294967295")
    duration = _float(q, "duration")
    fps = _float(q, "fps")
    if (duration is not None and duration <= 0) or (fps is not None and fps <= 0):
        raise ValueError("Duration and FPS must be positive")
    settings = {
        "seed": int(seed) if seed is not None else None,
        "time": _float(q, "time") or 0.0,
        "duration": max(0.2, min(duration or 6.0, 60.0)),
        "fps": max(1.0, min(fps or 24.0, 60.0)),
        "small": _one(q, "small", "0") == "1",
    }
    return preset, ov, settings


def meta() -> dict:
    return {
        "presets": [
            {
                "name": n,
                "title": PRESETS[n].title,
                "description": PRESETS[n].description,
                "coverage": PRESETS[n].coverage,
                "wind": PRESETS[n].wind,
                "sun_elevation_deg": PRESETS[n].sun_elevation_deg,
                "sun_x": PRESETS[n].sun_x,
                "rays": PRESETS[n].rays,
                "seed": PRESETS[n].seed,
            }
            for n in PRESET_NAMES
        ]
    }


def _resolution(value: str, limit: int | None = None) -> tuple[int, int]:
    parts = value.lower().split("x")
    if len(parts) != 2:
        raise ValueError("Resolution must look like 1280x720")
    w, h = map(int, parts)
    _check_size(w, h)
    if limit is not None and max(w, h) > limit:
        scale = limit / max(w, h)
        w, h = round(w * scale), round(h * scale)
        _check_size(w, h)
    return w, h


def render_preview_png(q: dict) -> bytes:
    preset, ov, s = parse_request(q)
    size = _one(q, "resolution", f"{PREVIEW_W}x{PREVIEW_H}")
    w, h = _resolution(size, 480 if s["small"] else PREVIEW_W)
    time, loop = s["time"], s["duration"]
    kind = _one(q, "format", "png")
    if kind in ("gif", "mp4"):
        count, rate, loop = _frame_clock(loop, s["fps"])
        # A preview samples the frame active at this time. Compare timestamps
        # after multiplication to handle e.g. (29 / 50) * 50 < 29.
        instant = time % loop
        index = min(count - 1, math.floor(instant * rate))
        if index + 1 < count and (index + 1) / rate <= instant:
            index += 1
        elif index / rate > instant:
            index -= 1
        time = index / rate
    elif kind != "png":
        raise ValueError(f"unknown preview format {kind!r}")
    img = render_still(preset, width=w, height=h, time=time, seed=s["seed"],
                       loop_seconds=loop, **ov)
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, "PNG")
    return buf.getvalue()


def export_bytes(body: dict) -> tuple[bytes, str, str]:
    """Render an export and return (data, filename, content_type)."""
    if not isinstance(body, dict):
        raise ValueError("Expected a JSON settings object")
    fmt = str(body.get("format", "mp4"))
    if fmt not in ("png", "gif", "mp4"):
        raise ValueError(f"unknown export format {fmt!r}")
    resolution = str(body.get("resolution", "1280x720"))
    width, height = _resolution(resolution, GIF_MAX_SIDE if fmt == "gif" else None)
    q = {k: str(v) for k, v in body.items()}
    preset, ov, s = parse_request(q)
    with tempfile.TemporaryDirectory(prefix="cloudscape-studio-") as tmp:
        out = Path(tmp) / f"cloudscape-{preset}.{fmt}"
        render_to_file(out, preset, fmt=fmt, width=width, height=height, duration=s["duration"],
                       fps=s["fps"], time=s["time"], seed=s["seed"], **ov)
        data = out.read_bytes()
    ctype = {"png": "image/png", "gif": "image/gif", "mp4": "video/mp4"}[fmt]
    return data, out.name, ctype


def create_studio_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        server_version = "cloudscape-studio/1.0"

        def log_message(self, fmt: str, *args: object) -> None:  # quiet by default
            return

        def _send(self, data: bytes, ctype: str, status: int = 200, filename: str | None = None) -> None:
            with suppress(BrokenPipeError, ConnectionResetError):
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                if filename:
                    self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
                self.end_headers()
                self.wfile.write(data)

        def do_GET(self) -> None:
            url = urlparse(self.path)
            try:
                if url.path in ("/", "/index.html"):
                    self._send(_STUDIO_HTML.encode("utf-8"), "text/html; charset=utf-8")
                elif url.path == "/api/meta":
                    self._send(json.dumps(meta()).encode(), "application/json")
                elif url.path == "/api/frame":
                    with lock:
                        png = render_preview_png(parse_qs(url.query))
                    self._send(png, "image/png")
                else:
                    self._send(b"not found", "text/plain", HTTPStatus.NOT_FOUND)
            except (ValueError, KeyError) as exc:
                self._send(f"bad request: {exc}".encode(), "text/plain", HTTPStatus.BAD_REQUEST)

        def do_POST(self) -> None:
            url = urlparse(self.path)
            if url.path != "/api/export":
                self._send(b"not found", "text/plain", HTTPStatus.NOT_FOUND)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 <= length <= 65536:
                    raise ValueError("Invalid settings size")
                data = self.rfile.read(length)
                if len(data) != length:
                    raise ValueError("Incomplete settings")
                body = json.loads(data or b"{}")
                with lock:
                    data, filename, ctype = export_bytes(body)
                self._send(data, ctype, filename=filename)
            except (ValueError, KeyError, RuntimeError, OverflowError) as exc:
                self._send(f"bad request: {exc}".encode(), "text/plain", HTTPStatus.BAD_REQUEST)

    return ThreadingHTTPServer((host, port), Handler)


def run_studio(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False) -> None:
    server = create_studio_server(host, port)
    url = f"http://{host}:{server.server_address[1]}/"
    print(f"cloudscape studio: {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
