"""Compare sparse self-shadowing and periodic sampling with dense references."""

from dataclasses import replace

import numpy as np
import pytest

from cloudscape.noise import PeriodicFBM
from cloudscape.presets import get_preset
from cloudscape.render import SkyScene


def test_wrapped_corners_match_modulo_lookup():
    noise = PeriodicFBM(seed=110, base_period=3, octaves=1)
    u = np.array([[-1.001, -1.0, -0.01, 0.0, 0.34, 0.98, 1.0, 1.11]], np.float32)
    v = u.T
    x, y = u * 3, v * 3
    fx, fy = x - np.floor(x), y - np.floor(y)
    ix, iy = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    gx, gy = noise.grads[0]

    def dot(i, j):
        at = ((iy + j) % 3, (ix + i) % 3)
        return gx[at] * (fx - i) + gy[at] * (fy - j)

    def lerp(a, b, t):
        fade = t * t * t * (t * (t * 6.0 - 15.0) + 10.0)
        return a + (b - a) * fade

    top = lerp(dot(0, 0), dot(1, 0), fx)
    bottom = lerp(dot(0, 1), dot(1, 1), fx)
    expected = np.clip(lerp(top, bottom, fy) * 1.05 + 0.5, 0, 1)
    np.testing.assert_array_equal(noise(u, v), expected)


@pytest.mark.parametrize("name", ["golden-cumulus", "storm-anvil"])
def test_sparse_shadow_rays_match_full_frame(name):
    class MeasuredScene(SkyScene):
        samples = 0
        dense = False

        def layer_fields(self, layer, xn, *args, **kwargs):
            if kwargs.get("detail") is False:
                self.samples += xn.size
            return super().layer_fields(layer, xn, *args, **kwargs)

        def shade_layer(self, *args, **kwargs):
            if self.dense:
                kwargs.pop("_visible_only", None)
            return super().shade_layer(*args, **kwargs)

    sparse = MeasuredScene(name)
    dense = MeasuredScene(name)
    dense.dense = True
    assert sparse.render(0.27, 67, 39).tobytes() == dense.render(0.27, 67, 39).tobytes()
    assert 0 < sparse.samples < dense.samples


def test_clear_deck_skips_shading_without_changing_sky():
    class ClearScene(SkyScene):
        def layer_fields(self, layer, xn, *args, **kwargs):
            return np.zeros_like(xn), np.zeros_like(xn)

        def shade_layer(self, *args, **kwargs):
            pytest.fail("A clear deck needs no shadow rays")

    preset = get_preset("golden-cumulus")
    empty = SkyScene(replace(preset, layers=()))
    assert ClearScene(preset).render(0, 33, 21).tobytes() == empty.render(0, 33, 21).tobytes()
