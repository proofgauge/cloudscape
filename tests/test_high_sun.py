"""High sun shadow rays can cross the top edge of the frame."""

import numpy as np
import pytest

from cloudscape.render import SkyScene


def test_perspective_depends_on_distance_but_texture_crosses_zenith():
    scene = SkyScene("golden-cumulus")
    layer = scene.p.layers[0]
    x = np.full(3, 0.75, dtype=np.float32)
    y = np.array([-0.04, 0, 0.04], dtype=np.float32)
    with np.errstate(invalid="raise"):
        u, v, _ = scene.layer_coords(layer, x, y, 83, 53, 0)
    assert u[0] == pytest.approx(u[2])
    assert u[0] > u[1]
    assert v[0] < 0 == v[1] < v[2]
    assert v[0] == pytest.approx(-v[2], abs=2e-7)


@pytest.mark.parametrize("elevation,coverage", [(82, 0), (90, 0), (90, 1)])
def test_clear_and_overcast_zenith_remain_finite(elevation, coverage):
    scene = SkyScene("golden-cumulus", sun_elevation_deg=elevation, coverage=coverage)
    with np.errstate(invalid="raise"):
        frame = scene.render(0.27, 83, 53)
    assert np.isfinite(frame).all()
    assert frame.min() >= 0 and frame.max() <= 1
