"""Procedural volumetric sky, cloud, god-ray and weather renderer (CPU, NumPy)."""

from __future__ import annotations

import math
from numbers import Real

import numpy as np

from cloudscape.noise import PeriodicFBM, smoothstep
from cloudscape.presets import CloudLayer, SkyPreset, get_preset, with_overrides


def _finite_real(value: Real, name: str) -> float:
    message = f"{name} must be a finite real number"
    if not isinstance(value, Real) or isinstance(value, (bool, np.bool_)):
        raise ValueError(message)
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(message) from exc
    if not math.isfinite(number):
        raise ValueError(message)
    return number


def to_uint8(img: np.ndarray) -> np.ndarray:
    return np.clip(img * 255.0 + 0.5, 0, 255).astype(np.uint8)


def _box_blur_x(a: np.ndarray, k: int) -> np.ndarray:
    if k <= 1:
        return a
    k = int(k) | 1
    pad = k // 2
    ap = np.pad(a, ((0, 0), (pad, pad)), mode="edge")
    c = np.cumsum(ap, axis=1)
    c = np.concatenate([np.zeros_like(c[:, :1]), c], axis=1)
    return ((c[:, k:] - c[:, :-k]) / k)[:, : a.shape[1]]


def _blur2d(a: np.ndarray, k: int) -> np.ndarray:
    out = _box_blur_x(a, k)
    return _box_blur_x(out.T, k).T


def _rgb(c) -> np.ndarray:
    return np.asarray(c, dtype=np.float32).reshape(1, 1, 3)


def bilinear(img: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Sample ``img`` (H, W) or (H, W, C) at floating pixel coords, clamped to edges."""
    h, w = img.shape[:2]
    x = np.clip(x, 0, w - 1.001)
    y = np.clip(y, 0, h - 1.001)
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    fx = (x - x0).astype(np.float32)
    fy = (y - y0).astype(np.float32)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    if img.ndim == 3:
        fx = fx[..., None]
        fy = fy[..., None]
    a = img[y0, x0]
    b = img[y0, x1]
    c = img[y1, x0]
    d = img[y1, x1]
    top = a + (b - a) * fx
    bot = c + (d - c) * fx
    return top + (bot - top) * fy


def _shadow_reach(layer: CloudLayer, height: int) -> float:
    return (0.035 + layer.thickness * 0.22) * height


def _cycles(x: float) -> int:
    """Whole drift steps per nominal cycle; stretched noise has distinct periods."""
    return int(math.floor(x + 0.5))


def _hash2(ix: np.ndarray, iy: np.ndarray, seed: int) -> np.ndarray:
    n = (ix.astype(np.int64) * 374761393 + iy.astype(np.int64) * 668265263 + seed * 1442695041)
    n = (n ^ (n >> 13)) * 1274126177
    n = n ^ (n >> 16)
    return ((n & 0xFFFFFF) / float(0xFFFFFF)).astype(np.float32)


class SkyScene:
    """A sky preset prepared for rendering stills or periodically sampled time-lapses."""

    def __init__(self, preset: str | SkyPreset = "golden-cumulus", *, seed: int | None = None,
                 loop_seconds: float = 8.0, tile_drift: bool = False, snow_neighbors: bool = False, **overrides):
        self.base_coverage = float(get_preset(preset).coverage)
        self.p = with_overrides(preset, **overrides)
        selected_seed = self.p.seed if seed is None else seed
        if (not isinstance(selected_seed, (int, np.integer)) or isinstance(selected_seed, (bool, np.bool_))
                or selected_seed < 0):
            raise ValueError("seed must be a non-negative integer")
        self.seed = int(selected_seed)
        for name in ("coverage", "wind", "sun_elevation_deg", "sun_x", "rays"):
            _finite_real(getattr(self.p, name), name)
        self.loop_seconds = _finite_real(loop_seconds, "loop_seconds")
        if self.loop_seconds <= 0:
            raise ValueError("loop_seconds must be a positive finite number")
        if not isinstance(tile_drift, bool):
            raise ValueError("tile_drift must be a boolean")
        self.tile_drift = tile_drift
        if type(snow_neighbors) is not bool:
            raise ValueError("snow_neighbors must be a boolean")
        self.snow_neighbors = snow_neighbors
        if snow_neighbors:
            def bound_snow(value, lo, hi, name):
                msg = f"snow_neighbors {name} must be a finite real scalar in {lo}..{hi}"
                if not isinstance(value, Real) or isinstance(value, (bool, np.bool_)):
                    raise ValueError(msg)
                try:
                    result = float(value)
                except (TypeError, ValueError, OverflowError) as exc:
                    raise ValueError(msg) from exc
                if not lo <= result <= hi:
                    raise ValueError(msg)
                return result

            self._snow_amount = bound_snow(self.p.snow, 0, 1, "snow")
            self._snow_slant = bound_snow(self.p.snow_slant, -4, 4, "snow_slant")
        if tile_drift:
            # Limits of this opt-in research mode, not a global scene budget.
            def bounded(value, lo: float, hi: float, name: str) -> float:
                msg = f"tile_drift {name} must be a finite real scalar in {lo}..{hi}"
                if not isinstance(value, Real) or isinstance(value, (bool, np.bool_)):
                    raise ValueError(msg)
                try:
                    value = float(value)
                except (TypeError, ValueError, OverflowError) as exc:
                    raise ValueError(msg) from exc
                if not lo <= value <= hi:
                    raise ValueError(msg)
                return value

            self._tile_wind = bounded(self.p.wind, 0, 4, "wind")
            for layer in self.p.layers:
                bounded(layer.speed, 0, 4, "speed")
                bounded(layer.stretch, .1, 16, "stretch")
        self._noise: dict[int, PeriodicFBM] = {}

    def phase(self, t: float) -> float:
        """One binary64 periodic clock for clouds, lightning, rain and snow."""
        seconds = _finite_real(t, "time")
        # Keep the ordinary in-cycle division exactly as before. Remainder
        # first outside the cycle avoids overflow and drifting weather hashes.
        reduced = seconds if 0 <= seconds < self.loop_seconds else seconds % self.loop_seconds
        result = reduced / self.loop_seconds
        # A negative subnormal remainder can round to the period itself.
        return result if result < 1.0 else 0.0

    # ------------------------------------------------------------------ noise
    def noise(self, key: int, octaves: int = 6, base_period: int = 3) -> PeriodicFBM:
        k = key
        if k not in self._noise:
            self._noise[k] = PeriodicFBM(self.seed * 7919 + key * 104729 + 17, octaves=octaves,
                                         base_period=base_period)
        return self._noise[k]

    # ------------------------------------------------------------------- sky
    def sun_position(self, width: int, height: int) -> tuple[float, float]:
        p = self.p
        horizon_px = p.horizon * height
        # elevation maps onto the sky above the horizon (90 deg -> top edge)
        el = max(-6.0, min(89.0, p.sun_elevation_deg))
        sy = horizon_px - (el / 90.0) * horizon_px * 1.05
        return p.sun_x * width, sy

    def sky_gradient(self, xn, yn, width, height) -> np.ndarray:
        p = self.p
        hy = p.horizon
        s = np.clip((hy - yn) / max(hy, 1e-3), 0.0, 1.0)  # 0 horizon .. 1 top
        below = np.clip((yn - hy) / max(1e-3, 1 - hy), 0.0, 1.0)
        zen, mid, hor = _rgb(p.zenith), _rgb(p.mid), _rgb(p.horizon_color)
        t1 = smoothstep(0.0, 0.45, s)[..., None]
        t2 = smoothstep(0.25, 1.0, s)[..., None]
        sky = hor * (1 - t1) + mid * t1
        sky = sky * (1 - t2) + zen * t2
        # horizon glow concentrated toward the sun azimuth
        sx, _ = self.sun_position(width, height)
        dx = (xn - sx / width) * (width / height)
        glow_v = np.exp(-s / max(p.glow_spread, 1e-3))
        glow_h = 0.45 + 0.55 * np.exp(-(dx * dx) / 0.35)
        glow = (glow_v * glow_h * p.glow_strength)[..., None]
        sky = sky * (1 - np.clip(glow, 0, 1)) + _rgb(p.glow_color) * np.clip(glow, 0, 1)
        # ground below horizon: darkened horizon tone
        ground = hor * 0.55
        sky = np.where((yn > hy)[..., None], hor * (1 - below[..., None] * 0.5) * 0.7 + ground * 0.0, sky)
        return sky.astype(np.float32)

    # ---------------------------------------------------------------- clouds
    def layer_coords(self, layer: CloudLayer, xn, yn, width, height, phase: float):
        """Sky-plane texture coordinates with mild perspective foreshortening."""
        p = self.p
        aspect = width / height
        hy = p.horizon
        s = (hy - yn) / max(hy, 1e-3)
        s_c = np.clip(s, 0.0, 1.3)
        # mild perspective: features shrink toward the horizon without exploding
        # A shadow ray can pass the zenith and sample above the frame.
        # Perspective depends on distance from the zenith. Keep the signed
        # texture coordinate below so the deck continues through that point.
        persp = 1.0 + 0.45 * layer.perspective * np.abs(1.0 - s_c) ** 2.2
        # cap foreshortening so horizon clouds never degenerate into streaks
        persp = np.minimum(persp, 1.0 + 0.9 * layer.perspective * 0.6)
        drift = 0.0 if self.tile_drift else phase * _cycles(layer.speed * p.wind)
        lf = 0.55 if layer.kind == "cumulus" else 1.0
        u = (xn - 0.5) * aspect * persp * layer.scale * lf - drift
        v = (1.0 - s_c) * persp * layer.scale * lf * 0.85
        return u.astype(np.float32), v.astype(np.float32), s

    def layer_fields(self, layer: CloudLayer, xn, yn, width, height, phase: float,
                     coverage: float, detail: bool = True):
        """Return (coverage mask, relative thickness 0..1) for one cloud layer."""
        u, v, s = self.layer_coords(layer, xn, yn, width, height, phase)
        ang = 2.0 * math.pi * phase
        ox, oy = 0.18 * math.cos(ang), 0.18 * math.sin(ang)

        key = layer.seed_offset + 1
        n_main = self.noise(key, octaves=6, base_period=3)
        n_warp = self.noise(key + 50, octaves=4, base_period=2)
        if layer.kind == "cirrus":
            su, sv = layer.stretch, 0.45
        else:
            su, sv = layer.stretch, 1.0
        if self.tile_drift:
            # Interpret wind as whole base lattice tiles, each secondary band
            # approximating that world velocity with its own whole tile count.
            # Signed phase keeps numerical cancellation small at the loop seam.
            signed = phase if phase < .5 else phase - 1.0
            su = float(su)
            n_tiles = _cycles(float(layer.speed) * self._tile_wind)
            base_drift = signed * n_tiles * su
            u = u - base_drift
            cirrus_delta = base_drift - signed * _cycles(n_tiles / .6) * (su * .6)
            detail_delta = base_drift - signed * _cycles(n_tiles / .35) * (su * .35)
        else:
            cirrus_delta = detail_delta = 0.0
        wu = n_warp(u + ox, v + oy, stretch_u=su, stretch_v=sv * 1.4) - 0.5
        wv = n_warp(u + ox + 3.7, v + oy + 1.9, stretch_u=su, stretch_v=sv * 1.4) - 0.5
        uu = u + layer.warp * wu * 0.35 * su
        vv = v + layer.warp * wv * 0.30
        field = n_main(uu, vv, stretch_u=su, stretch_v=sv, octaves=5)
        if layer.kind == "cirrus":
            cu = uu + cirrus_delta if self.tile_drift else uu
            field = 0.7 * field + 0.3 * n_main(cu + 5.5, vv + 0.7, stretch_u=su * 0.6,
                                               stretch_v=sv * 0.6, octaves=3)
        if detail:
            du = uu + detail_delta if self.tile_drift else uu
            det = n_main(du + 7.1, vv + 4.2, stretch_u=su * 0.35, stretch_v=sv * 0.35)
            field = field + layer.detail * (det - 0.5) * 0.35

        env_lo = smoothstep(layer.bottom - 0.08, layer.bottom + 0.10, s)
        env_hi = 1.0 - smoothstep(layer.top - 0.12, layer.top + 0.05, s)
        env = env_lo * env_hi
        # scale each deck relative to the preset's own coverage so --coverage works
        scale = float(np.clip(coverage, 0.0, 1.0)) / max(self.base_coverage, 1e-3)
        cov = layer.coverage * scale
        cov = float(np.clip(cov, 0.02, 0.99))
        thr = 1.0 - cov
        f = field + (env - 1.0) * 0.6
        mask = smoothstep(thr - layer.softness * 0.5, thr + layer.softness, f)
        mask = mask * smoothstep(-0.03, 0.04, s)
        thick = np.clip((f - thr) / max(1e-3, (1.0 - thr) * 0.8), 0.0, 1.0)
        thick = thick * mask
        return mask.astype(np.float32), thick.astype(np.float32)

    def shade_layer(self, layer: CloudLayer, mask, thick, xn, yn, width, height, phase, coverage,
                    flash: float, sky, *, _visible_only: bool = False):
        p = self.p
        sx, sy = self.sun_position(width, height)
        px = xn * width
        py = yn * height
        dx = sx - px
        dy = sy - py
        dist = np.sqrt(dx * dx + dy * dy) + 1e-3
        dirx = dx / dist
        diry = dy / dist

        # --- height-field normals from the thickness field (billow relief)
        dens_s = thick
        gy, gx = np.gradient(dens_s)
        relief = height * (0.10 if layer.kind == "cumulus" else 0.03)
        nx = -gx * relief
        ny = -gy * relief
        nz = np.ones_like(nx)
        nl = np.sqrt(nx * nx + ny * ny + nz * nz)
        nx, ny, nz = nx / nl, ny / nl, nz / nl
        # sun direction in 3D: screen direction + a component toward the viewer
        sun_up = math.sin(math.radians(max(p.sun_elevation_deg, 0.0) + 12.0))
        lz = 0.45 + 0.55 * sun_up
        ndl = nx * dirx + ny * diry + nz * lz
        ndl = np.clip(ndl / math.sqrt(1.0 + lz * lz) * 1.25 + 0.12, 0.0, 1.0)

        # --- directional self-shadowing: march toward the sun through the deck
        steps = max(2, int(p.light_steps))
        reach = _shadow_reach(layer, height)
        # A zero thickness gives exactly zero output alpha for both cloud
        # types. Skip only the corresponding ray origins, keeping every sample
        # along the remaining rays and full-field normals at cloud edges.
        visible = thick != 0 if _visible_only else slice(None)
        ray_x, ray_y = px[visible], py[visible]
        ray_dx, ray_dy = dirx[visible], diry[visible]
        acc = np.zeros(ray_x.shape, dtype=thick.dtype)
        wsum = 0.0
        for k in range(1, steps + 1):
            f = k / steps
            w = 1.0 - 0.6 * f
            qx = (ray_x + ray_dx * reach * f) / width
            qy = (ray_y + ray_dy * reach * f) / height
            _, tk = self.layer_fields(layer, qx, qy, width, height, phase, coverage, detail=False)
            acc += tk * w
            wsum += w
        if _visible_only:
            dense = np.zeros_like(thick)
            dense[visible] = acc
            acc = dense
        tau = acc / wsum * layer.density * 1.1
        trans = np.exp(-tau * p.extinction / 2.6)

        sun_col = _rgb(p.sun_color)
        lit = _rgb(p.lit_color) * (0.80 + 0.20 * sun_col)
        shadow = _rgb(p.shadow_color)
        ambient = _rgb(p.ambient_color)

        # Beer-Lambert through the view column
        depth_shade = 1.0 - np.exp(-thick * layer.density * 0.7)
        direct = trans * (0.25 + 0.75 * ndl)
        # multiple scattering: thick clouds keep a soft glow
        multi = 0.35 * np.exp(-tau * 0.35)
        light = np.clip(direct * (1.0 - 0.35 * depth_shade) + multi * 0.5, 0.0, 1.0)
        light = light ** 0.9
        lc = light[..., None]
        col = shadow * (1 - lc) + lit * lc
        col = col + ambient * (1 - lc) * 0.22 * (1 - depth_shade[..., None] * 0.5)

        # silver lining: thin edges toward the sun scatter forward
        edge = smoothstep(0.02, 0.30, mask) * (1.0 - smoothstep(0.15, 0.70, thick))
        sun_prox = np.exp(-dist / (0.55 * height))
        rim = edge * np.exp(-tau * 0.9) * (0.35 + 0.65 * sun_prox) * p.silver
        col = col + sun_col * rim[..., None] * 0.6
        # brighten lit tops slightly
        col = col * (1.0 + 0.12 * (ndl * trans)[..., None])

        if p.underlight > 0:
            hs = np.clip((p.horizon - yn) / p.horizon, 0, 1)
            low = np.exp(-hs / 0.6)
            underside = np.clip(-ny * 0.8 + 0.5, 0.0, 1.0)
            under = np.clip(underside * low * p.underlight * 0.9, 0, 1)
            glow = _rgb(p.underlight_color) * (0.7 + 0.3 * (1 - depth_shade)[..., None])
            w = (under * (0.55 + 0.45 * (1 - light)))[..., None]
            col = col * (1 - w) + glow * w
            # amber rim on lower edges
            col = col + _rgb(p.underlight_color) * (edge * low * 0.5 * p.underlight)[..., None]

        if flash > 0:
            fx = p.lightning_x
            fd = np.sqrt(((xn - fx) * width / height) ** 2 + (yn - p.horizon * 0.45) ** 2)
            fl = np.clip(flash * np.exp(-fd / 0.32), 0, 1)
            inner = np.array([[[0.80, 0.86, 1.0]]], np.float32)
            col = col * (1 - fl[..., None] * 0.85) + inner * fl[..., None] * (1.25 - 0.5 * depth_shade[..., None])

        # aerial perspective near the horizon
        hs = np.clip((p.horizon - yn) / p.horizon, 0, 1)
        haze = (np.exp(-hs / 0.13) * 0.6)[..., None]
        col = col * (1 - haze) + sky * haze

        if layer.kind == "cirrus":
            alpha = np.clip(thick * layer.density * 0.75, 0.0, 1.0) * mask
        else:
            alpha = 1.0 - np.exp(-thick * layer.density * 1.6)
            alpha = np.clip(alpha, 0.0, 1.0) * smoothstep(0.0, 0.25, mask)
        alpha = np.clip(alpha * layer.opacity, 0.0, 1.0)
        return col, alpha

    # -------------------------------------------------------------- terrain
    def ridge(self, xn, idx: int) -> np.ndarray:
        n = self.noise(300 + idx, octaves=6, base_period=3)
        u = xn * (0.55 + 0.25 * idx) + idx * 0.37
        v = np.full_like(xn, 0.21 + idx * 0.13)
        f = n(u, v)
        r = 1.0 - np.abs(2.0 * n(u * 1.3 + 2.2, v + 0.5) - 1.0)
        h = 0.45 * f + 0.55 * r
        return np.clip((h - 0.62) * 2.6 + 0.5, 0.0, 1.0)

    def draw_mountains(self, img, xn, yn, width, height, phase, sky_horizon):
        p = self.p
        n_layers = p.mountains
        if n_layers <= 0:
            return img, None
        hy = p.horizon
        fog_mask_total = np.zeros_like(xn)
        multi = n_layers > 1
        for i in range(n_layers):
            frac = i / max(1, n_layers - 1) if multi else 1.0  # 0 farthest .. 1 nearest
            r = np.clip(self.ridge(xn, i), 0.0, 1.2)
            if multi:
                base = hy - p.mountain_height * 0.55 + frac * (1.0 - hy + p.mountain_height * 0.75)
                amp = p.mountain_height * (0.35 + 0.35 * frac)
            else:
                base = hy + 0.012
                amp = p.mountain_height
            line = base - amp * r
            m = smoothstep(-1.0 / height, 1.0 / height, yn - line)
            haze = float(np.clip(0.72 * (1.0 - frac) + (0.0 if multi else 0.35), 0.0, 0.88))
            col = _rgb(p.mountain_color) * (1.0 - 0.25 * frac)
            col = col * (1 - haze) + _rgb(p.mountain_haze) * haze
            # slope lighting: west-facing slopes catch the light
            slope = np.gradient(line, axis=1) * width / max(width, 1)
            lit = np.clip(0.5 - slope * width * 0.9 * (1 if p.sun_x < 0.5 else -1), 0.0, 1.0)
            lit = _box_blur_x(lit, max(9, width // 12))
            shade = (0.93 + 0.12 * lit)[..., None]
            col = col * shade
            # atmospheric fade toward the base of each ridge
            if multi:
                d = np.clip((yn - line) / 0.25, 0, 1)[..., None]
                col = col * (1 - 0.18 * d) + _rgb(p.mountain_haze) * (0.18 * d) * (1 - frac) 
            img = img * (1 - m[..., None]) + col * m[..., None]
            if p.fog > 0 and (i < n_layers - 1 or not multi):
                smooth_line = _box_blur_x(line, max(15, width // 9))
                fb = self.fog_bank(xn, yn, width, height, phase, i, smooth_line, frac)
                img = img * (1 - fb[..., None]) + _rgb(p.fog_color) * fb[..., None]
                fog_mask_total = np.maximum(fog_mask_total, fb)
        return img, fog_mask_total

    def fog_bank(self, xn, yn, width, height, phase, idx, ridge_line, frac=0.5):
        """Soft valley fog lying in front of ridge ``idx`` with a billowing top."""
        p = self.p
        aspect = width / height
        n = self.noise(400 + idx, octaves=5, base_period=3)
        n_tiles = _cycles((1 + idx % 2) * (self._tile_wind if self.tile_drift else p.wind))
        if self.tile_drift:
            signed = phase if phase < .5 else phase - 1.0
            drift = signed * n_tiles * 1.6
            fine_delta = drift - signed * _cycles(n_tiles * 1.6 / .7) * .7
        else:
            drift = phase * n_tiles
            fine_delta = 0.0
        u = xn * aspect * 0.8 - drift + idx * 0.5
        v = yn * 1.2
        f = n(u, v, stretch_u=1.6, stretch_v=0.8, octaves=4)
        fu = u + fine_delta if self.tile_drift else u
        f = f + 0.35 * (n(fu + 3.3, v + 1.1, stretch_u=0.7, stretch_v=0.5) - 0.5)
        f = np.clip((f - 0.5) * 1.6 + 0.5, 0, 1)
        # the fog surface sits just below the ridge line and billows
        top = ridge_line + 0.01 + 0.025 * idx - (f - 0.5) * 0.07
        band_top = smoothstep(-0.03, 0.09, yn - top)
        depth = np.clip((yn - top) / 0.22, 0, 1)
        body = 0.55 + 0.45 * smoothstep(0.0, 1.0, depth)
        dens = band_top * body * (0.75 + 0.25 * f)
        # thin wisps above the fog surface
        wisp = np.exp(-np.clip(top - yn, 0, None) / 0.035) * smoothstep(0.45, 0.8, f) * 0.45
        dens = np.maximum(dens, wisp * band_top.max() * 0 + wisp)
        return np.clip(dens * p.fog * 1.1, 0, 1).astype(np.float32)

    # -------------------------------------------------------------- weather
    def lightning_flash(self, t: float) -> float:
        p = self.p
        if p.lightning <= 0:
            return 0.0
        ph = self.phase(t)
        f = 0.0
        for c, w, a in ((0.31, 0.012, 1.0), (0.345, 0.008, 0.6), (0.72, 0.010, 0.8)):
            d = min(abs(ph - c), 1 - abs(ph - c))
            f += a * math.exp(-(d * d) / (2 * w * w))
        return float(min(1.0, f) * p.lightning)

    def rain_curtain(self, xn, yn, width, height, t, flash):
        """Distant rain shaft: soft grey veil with fine slanted streaks, fading with distance."""
        p = self.p
        if p.rain <= 0:
            return None
        aspect = width / height
        fall = self.phase(t)
        streaks = np.zeros_like(xn)
        for k, (freq, spd, amp, sharp) in enumerate(((46.0, 5, 1.0, 3.0), (73.0, 7, 0.7, 4.0),
                                                     (29.0, 3, 0.6, 2.0))):
            xs = (xn * aspect + (yn - p.horizon) * p.rain_slant) * freq
            jit = _hash2(np.floor(xs), np.full_like(xs, k), self.seed + k)
            col = 0.5 + 0.5 * np.sin(xs * 2 * math.pi + jit * 6.28)
            ys = yn * (5.0 + 2.0 * k) - fall * spd
            mod = 0.6 + 0.4 * np.sin(ys * 2 * math.pi + jit * 3.0)
            streaks += amp * col ** sharp * mod
        streaks = _blur2d(streaks, 2) / 2.3
        curtain = np.exp(-((xn - p.rain_center) / p.rain_width) ** 2)
        top = p.horizon - 0.40
        below = smoothstep(top, top + 0.16, yn)
        veil = curtain * below * p.rain
        a = (0.42 + 0.16 * streaks) * veil * (0.55 + 0.45 * smoothstep(top, p.horizon, yn))
        return np.clip(a, 0, 1).astype(np.float32)

    def snowfall(self, xn, yn, width, height, t):
        """Diagonal blowing snow: layered soft flakes stretched along the wind."""
        p = self.p
        amount = self._snow_amount if self.snow_neighbors else p.snow
        slant = self._snow_slant if self.snow_neighbors else p.snow_slant
        if amount <= 0:
            return None
        aspect = width / height
        fall = self.phase(t)
        out = np.zeros_like(xn)
        norm = math.hypot(slant, 1.0)
        ux, uy = slant / norm, 1.0 / norm
        layers = ((22, 1, 0.20, 1.0, 3.2), (36, 2, 0.16, 0.85, 2.8), (58, 3, 0.13, 0.6, 2.4),
                  (90, 4, 0.11, 0.4, 2.0))
        for k, (cells, spd, size, bright, stretch) in enumerate(layers):
            # integer cycles per loop keep the flurry seamless
            # snap the slant so the sideways drift is a whole number of cells per loop
            slant_cells = max(1, round(slant * cells))
            gx = xn * aspect * cells - yn * slant_cells - fall * spd * slant_cells
            gy = yn * cells - fall * spd
            ix = np.floor(gx)
            iy = np.floor(gy)
            fx = gx - ix
            fy = gy - iy
            # the lattice slides by (spd * slant_cells, spd) cells per loop, so hash on a
            # lattice period that is a multiple of that shift to keep the loop seamless
            px = float(spd * slant_cells)
            py = float(spd)
            # Existing flake support is smaller than one grid unit from
            # its center, but can cross the containing hash-cell boundary.
            # Include adjacent cells in this opt-in visual mode so a flake
            # remains visible as the query position crosses its cell edge.
            if self.snow_neighbors:
                # An adjacent cell cannot contribute if the ellipse's
                # projected semiaxis does not reach the nearest .3 offset.
                # Tiny conservative margin keeps numerical boundary cases.
                rx = size * math.hypot(stretch * ux, uy)
                ry = size * math.hypot(stretch * uy, ux)
                xs = (0,) if rx < .3 - 1e-5 else (-1, 0, 1)
                ys = (0,) if ry < .3 - 1e-5 else (-1, 0, 1)
                offsets = tuple((dx, dy) for dy in ys for dx in xs)
            else:
                offsets = ((0, 0),)
            for dx, dy in offsets:
                hx = np.mod(ix if dx==0 else ix+dx, px)
                hy = np.mod(iy if dy==0 else iy+dy, py)
                h1 = _hash2(hx, hy, self.seed + 11 * k)
                h2 = _hash2(hx, hy, self.seed + 17 * k + 3)
                h3 = _hash2(hx, hy, self.seed + 23 * k + 7)
                ddx = (fx if dx==0 else fx-dx) - (0.3 + 0.4 * h1)
                ddy = (fy if dy==0 else fy-dy) - (0.3 + 0.4 * h2)
                along = ddx * ux + ddy * uy
                across = -ddx * uy + ddy * ux
                d = np.sqrt((along / stretch) ** 2 + across ** 2)
                flake = np.clip(1.0 - d / size, 0, 1)
                flake = flake * flake * (3 - 2 * flake)
                present = (h3 > 0.62).astype(np.float32)
                out += flake * present * bright
        # gust bands
        gust = 0.75 + 0.25 * np.sin((xn * aspect * 0.8 + yn * 0.6 - fall * 2.0) * 2 * math.pi)
        return np.clip(out * gust * amount, 0, 1).astype(np.float32)

    def lightning_bolt(self, xn, yn, width, height, flash):
        """Faint distant bolt under the thunderhead, visible only during a flash."""
        p = self.p
        if flash < 0.15 or p.lightning <= 0:
            return None
        aspect = width / height
        x0 = p.lightning_x
        n = self.noise(900, octaves=5, base_period=4)
        yy = yn
        jag = (n(yy * 1.6 + 0.3, np.full_like(yy, 0.37)) - 0.5) * 0.10
        jag += (n(yy * 4.0 + 1.1, np.full_like(yy, 0.71)) - 0.5) * 0.03
        cx = x0 + jag + (yy - 0.3) * 0.05
        d = np.abs(xn - cx) * aspect
        core = np.exp(-(d / 0.0022) ** 2)
        glow = np.exp(-d / 0.025) * 0.35
        seg = smoothstep(p.horizon - 0.50, p.horizon - 0.42, yn) * (1 - smoothstep(p.horizon - 0.12, p.horizon - 0.05, yn))
        # branch
        bx = x0 + 0.02 + (yy - 0.45) * 0.25 + (n(yy * 3.0 + 2.0, np.full_like(yy, 0.2)) - 0.5) * 0.04
        db = np.abs(xn - bx) * aspect
        branch = np.exp(-(db / 0.0016) ** 2) * smoothstep(0.42, 0.46, yn) * (1 - smoothstep(0.56, 0.60, yn))
        bolt = (core + glow + branch * 0.7) * seg * min(1.0, flash * 1.2)
        return np.clip(bolt, 0, 1).astype(np.float32)

    # ------------------------------------------------------------- god rays
    def god_rays(self, occl, xn, yn, width, height):
        p = self.p
        sx, sy = self.sun_position(width, height)
        px = xn * width
        py = yn * height
        n = max(4, int(p.ray_samples))
        acc = np.zeros_like(occl)
        wsum = 0.0
        illum = 1.0
        for i in range(n):
            f = (i / n) * p.ray_length
            qx = px + (sx - px) * f
            qy = py + (sy - py) * f
            acc += bilinear(occl, qx, qy) * illum
            wsum += illum
            illum *= p.ray_decay
        return acc / max(wsum, 1e-6)

    def ray_spokes(self, xn, yn, width, height):
        """Angular modulation that breaks the radial blur into distinct crepuscular shafts."""
        sx, sy = self.sun_position(width, height)
        ang = np.arctan2(yn * height - sy, xn * width - sx)
        n = self.noise(97, octaves=3, base_period=5)
        # sample noise on a circle in noise space so it is periodic in angle
        cu = 0.5 + 0.16 * np.cos(ang)
        cv = 0.5 + 0.16 * np.sin(ang)
        sp = n(cu.astype(np.float32), cv.astype(np.float32))
        sp = smoothstep(0.34, 0.68, sp)
        dist = np.hypot((xn * width - sx) / height, (yn * height - sy) / height)
        return (0.45 + 1.1 * sp) * smoothstep(0.02, 0.18, dist)

    # --------------------------------------------------------------- render
    def render(self, t: float, width: int, height: int) -> np.ndarray:
        """Render one linear-light-ish RGB frame in [0, 1] at time ``t`` seconds."""
        p = self.p
        width, height = int(width), int(height)
        phase = self.phase(t)
        ys = (np.arange(height, dtype=np.float32) + 0.5) / height
        xs = (np.arange(width, dtype=np.float32) + 0.5) / width
        yn, xn = np.meshgrid(ys, xs, indexing="ij")
        flash = self.lightning_flash(t)

        img = self.sky_gradient(xn, yn, width, height)

        # sun disc + Mie aureole
        sx, sy = self.sun_position(width, height)
        dx = (xn * width - sx) / height
        dy = (yn * height - sy) / height
        r = np.sqrt(dx * dx + dy * dy)
        mie = p.mie_strength * 0.45 * np.exp(-r / 0.045) + p.mie_strength * 0.18 * np.exp(-r / 0.22)
        img = img + _rgb(p.sun_color) * mie[..., None]
        if p.sun_disc > 0:
            disc = 1.0 - smoothstep(p.sun_radius * 0.8, p.sun_radius * 1.25, r)
            img = img + _rgb(p.sun_color) * (disc * p.sun_disc * 1.4)[..., None]

        coverage = float(np.clip(p.coverage, 0.0, 1.0))
        occl = np.zeros((height, width), dtype=np.float32)  # light reaching camera through gaps
        gap = np.exp(-((r / 0.08) ** 2)) * (1.0 if p.sun_disc > 0 else 0.4) + 0.35 * np.exp(-r / 0.3)
        transmittance = np.ones((height, width), dtype=np.float32)

        for layer in p.layers:
            dens, rel = self.layer_fields(layer, xn, yn, width, height, phase, coverage)
            # Keep the full-grid path for rays that can cross the top edge.
            visible_only = sy >= _shadow_reach(layer, height)
            if visible_only and not np.any(rel):
                continue
            col, alpha = self.shade_layer(layer, dens, rel, xn, yn, width, height, phase, coverage,
                                          flash, img, _visible_only=visible_only)
            img = img * (1 - alpha[..., None]) + col * alpha[..., None]
            transmittance *= 1 - alpha
        occl = gap * transmittance + 0.10 * transmittance * np.exp(-r / 0.6)

        if flash > 0:
            img = img + np.array([[[0.55, 0.60, 0.75]]], np.float32) * flash * 0.25

        img, _ = self.draw_mountains(img, xn, yn, width, height, phase, None)

        rain = self.rain_curtain(xn, yn, width, height, t, flash)
        if rain is not None:
            rc = _rgb(p.rain_color) * (1.0 + flash * 1.5)
            img = img * (1 - rain[..., None] * 0.7) + rc * rain[..., None] * 0.7
            shade = np.exp(-((xn - p.rain_center) / p.rain_width) ** 2) * smoothstep(
                p.horizon - 0.4, p.horizon, yn)
            img = img * (1 - 0.25 * p.rain * shade[..., None])

        bolt = self.lightning_bolt(xn, yn, width, height, flash)
        if bolt is not None:
            img = img + np.array([[[0.85, 0.90, 1.0]]], np.float32) * bolt[..., None] * 1.3

        if p.rays > 0:
            rays = self.god_rays(occl.astype(np.float32), xn, yn, width, height)
            horizon_fade = smoothstep(p.horizon + 0.05, p.horizon - 0.25, yn)
            rays = rays * self.ray_spokes(xn, yn, width, height)
            img = img + _rgb(p.ray_color) * (rays * p.rays * horizon_fade)[..., None]

        snow = self.snowfall(xn, yn, width, height, t)
        if snow is not None:
            img = img * (1 - snow[..., None] * 0.85) + np.array([[[0.97, 0.98, 1.0]]], np.float32) * \
                snow[..., None] * 0.85

        if p.haze > 0:
            img = img * (1 - p.haze) + _rgb(p.haze_color) * p.haze

        # filmic tonemap, gamma, saturation, subtle dither against banding
        img = np.clip(img * p.exposure, 0, None)
        img = img * (1.0 + 0.15 * img) / (1.0 + 0.15 * img * img + 0.0)  # gentle highlight rolloff
        img = np.clip(img, 0, 1)
        lum = img @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
        img = lum[..., None] + (img - lum[..., None]) * p.saturation
        rng = np.random.default_rng(1234)
        img = img + (rng.random((height, width, 1)).astype(np.float32) - 0.5) / 255.0 * 1.5
        return np.clip(img, 0.0, 1.0).astype(np.float32)


def render_frame(preset: str | SkyPreset = "golden-cumulus", t: float = 0.0, width: int = 1280,
                 height: int = 720, seed: int | None = None, **overrides) -> np.ndarray:
    """Render a single frame as float32 RGB in [0, 1]."""
    return SkyScene(preset, seed=seed, **overrides).render(t, width, height)
