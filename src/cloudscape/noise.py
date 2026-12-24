"""Tileable periodic noise utilities (pure NumPy) for seamless sky loops."""

from __future__ import annotations

import numpy as np


class PeriodicFBM:
    """Fractal gradient (Perlin) noise on lattices that repeat every ``period`` cells per octave.

    Coordinates are given in *tile units*: ``1.0`` spans one full base period, so a
    horizontal translation of exactly ``1.0`` reproduces the field. That is what makes
    drifting cloud layers loop seamlessly.
    """

    def __init__(self, seed: int, octaves: int = 5, base_period: int = 3, gain: float = 0.5,
                 lacunarity: int = 2):
        rng = np.random.default_rng(seed)
        self.seed = seed
        self.octaves = octaves
        self.base_period = base_period
        self.gain = gain
        self.lacunarity = lacunarity
        self.grids: list[np.ndarray] = []
        self.grads: list[tuple[np.ndarray, np.ndarray]] = []
        p = base_period
        for _ in range(octaves):
            self.grids.append(rng.random((p, p)).astype(np.float32))
            ang = rng.random((p, p)).astype(np.float32) * np.float32(2.0 * np.pi)
            self.grads.append((np.cos(ang).astype(np.float32), np.sin(ang).astype(np.float32)))
            p *= lacunarity

    def __call__(self, u, v, stretch_u: float = 1.0, stretch_v: float = 1.0,
                 octaves: int | None = None) -> np.ndarray:
        u = np.asarray(u, dtype=np.float32)
        v = np.asarray(v, dtype=np.float32)
        total = np.zeros(np.broadcast(u, v).shape, dtype=np.float32)
        amp = 1.0
        norm = 0.0
        grids = self.grids if octaves is None else self.grids[: max(1, octaves)]
        for gi, grid in enumerate(grids):
            p = grid.shape[0]
            gx, gy = self.grads[gi]
            x = u * p / stretch_u
            y = v * p / stretch_v
            x0 = np.floor(x)
            y0 = np.floor(y)
            fx = (x - x0).astype(np.float32)
            fy = (y - y0).astype(np.float32)
            sx = fx * fx * fx * (fx * (fx * 6.0 - 15.0) + 10.0)
            sy = fy * fy * fy * (fy * (fy * 6.0 - 15.0) + 10.0)
            ix0 = x0.astype(np.int64) % p
            iy0 = y0.astype(np.int64) % p
            ix1 = (ix0 + 1) % p
            iy1 = (iy0 + 1) % p

            n00 = gx[iy0, ix0] * fx + gy[iy0, ix0] * fy
            n10 = gx[iy0, ix1] * (fx - 1.0) + gy[iy0, ix1] * fy
            n01 = gx[iy1, ix0] * fx + gy[iy1, ix0] * (fy - 1.0)
            n11 = gx[iy1, ix1] * (fx - 1.0) + gy[iy1, ix1] * (fy - 1.0)
            top = n00 + (n10 - n00) * sx
            bot = n01 + (n11 - n01) * sx
            val = top + (bot - top) * sy  # roughly within [-0.7, 0.7]
            total += amp * np.clip(val * 1.05 + 0.5, 0.0, 1.0)
            norm += amp
            amp *= self.gain
        return total / norm


def smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)
