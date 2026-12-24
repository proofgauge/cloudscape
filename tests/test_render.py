import numpy as np
import pytest

from cloudscape import PRESET_NAMES, PRESETS, SkyScene, get_preset, render_frame, to_uint8
from cloudscape.noise import PeriodicFBM, smoothstep
from cloudscape.presets import CloudLayer, with_overrides
from cloudscape.render import _cycles

W, H = 160, 90
EXPECTED = ("golden-cumulus", "dawn-cirrus", "storm-anvil", "alpine-mist", "crimson-dusk", "winter-squall")


def test_six_presets_present():
    assert PRESET_NAMES == EXPECTED
    assert len(PRESETS) == 6


@pytest.mark.parametrize("name", EXPECTED)
def test_preset_metadata(name):
    p = PRESETS[name]
    assert p.name == name
    assert p.title and p.description
    assert p.layers and all(isinstance(layer, CloudLayer) for layer in p.layers)
    assert 0.3 < p.horizon <= 1.0


@pytest.mark.parametrize("name", EXPECTED)
def test_render_shape_range_dtype(name):
    img = SkyScene(name).render(0.7, W, H)
    assert img.shape == (H, W, 3)
    assert img.dtype == np.float32
    assert np.isfinite(img).all()
    assert img.min() >= 0.0 and img.max() <= 1.0
    assert img.std() > 0.02


@pytest.mark.parametrize("name", EXPECTED)
def test_seamless_loop(name):
    s = SkyScene(name, loop_seconds=6.0)
    a = s.render(0.0, W, H)
    b = s.render(6.0, W, H)
    assert np.abs(a - b).max() < 1e-3


@pytest.mark.parametrize("name", EXPECTED)
def test_time_changes_frame(name):
    s = SkyScene(name, loop_seconds=6.0)
    a = s.render(0.0, W, H)
    b = s.render(2.5, W, H)
    assert np.abs(a - b).mean() > 0.002


def test_deterministic_for_seed():
    a = SkyScene("golden-cumulus", seed=3).render(1.0, W, H)
    b = SkyScene("golden-cumulus", seed=3).render(1.0, W, H)
    assert np.array_equal(a, b)


def test_different_seed_changes_image():
    a = SkyScene("golden-cumulus", seed=3).render(1.0, W, H)
    b = SkyScene("golden-cumulus", seed=4).render(1.0, W, H)
    assert np.abs(a - b).mean() > 0.005


def test_presets_look_different():
    imgs = [SkyScene(n).render(1.0, 96, 54) for n in EXPECTED]
    for i in range(len(imgs)):
        for j in range(i + 1, len(imgs)):
            assert np.abs(imgs[i] - imgs[j]).mean() > 0.03


def test_coverage_changes_cloud_amount():
    low = SkyScene("golden-cumulus", coverage=0.1).render(1.0, W, H)
    high = SkyScene("golden-cumulus", coverage=0.95).render(1.0, W, H)
    yn, xn = np.mgrid[0:H, 0:W].astype(np.float32) / np.float32(H)
    xn = xn * (W / H)

    def cloud_fraction(cov):
        sc = SkyScene("golden-cumulus", coverage=cov)
        return float(np.mean([sc.layer_fields(layer, xn, yn, W, H, 0.1, cov)[0].mean()
                              for layer in sc.p.layers]))

    assert cloud_fraction(0.95) > cloud_fraction(0.5) > cloud_fraction(0.1)
    assert np.abs(low - high).mean() > 0.02


def test_sun_elevation_moves_sun():
    lo = SkyScene("dawn-cirrus", sun_elevation_deg=2.0)
    hi = SkyScene("dawn-cirrus", sun_elevation_deg=60.0)
    assert lo.sun_position(W, H)[1] > hi.sun_position(W, H)[1]


def test_sun_x_moves_sun():
    a = SkyScene("golden-cumulus", sun_x=0.2).sun_position(W, H)[0]
    b = SkyScene("golden-cumulus", sun_x=0.8).sun_position(W, H)[0]
    assert a < b


@pytest.mark.parametrize("wind", [0.5, 1.5, 2.4])
def test_fractional_wind_still_loops(wind):
    s = SkyScene("alpine-mist", wind=wind, loop_seconds=5.0)
    a = s.render(0.0, 128, 72)
    b = s.render(5.0, 128, 72)
    assert np.abs(a - b).max() < 1e-3


def test_cycles_rounding():
    assert _cycles(0.0) == 0
    assert _cycles(1.4) == 1
    assert _cycles(1.6) == 2


def test_rays_brighten():
    off = SkyScene("golden-cumulus", rays=0.0).render(1.0, W, H)
    on = SkyScene("golden-cumulus", rays=2.0).render(1.0, W, H)
    assert on.mean() > off.mean()


def test_lightning_flash_periodic_and_peaks():
    s = SkyScene("storm-anvil", loop_seconds=8.0)
    assert s.lightning_flash(0.31 * 8.0) > 0.5
    assert s.lightning_flash(0.0) < 0.05
    assert s.lightning_flash(0.31 * 8.0) == pytest.approx(s.lightning_flash(0.31 * 8.0 + 8.0))
    calm = SkyScene("storm-anvil", loop_seconds=8.0).render(0.0, W, H)
    flash = SkyScene("storm-anvil", loop_seconds=8.0).render(0.31 * 8.0, W, H)
    assert flash.mean() > calm.mean()


def test_no_lightning_for_other_presets():
    assert SkyScene("golden-cumulus").lightning_flash(2.0) == 0.0


def test_weather_layers_optional():
    s = SkyScene("winter-squall")
    yn, xn = np.mgrid[0:H, 0:W].astype(np.float32)
    assert s.rain_curtain(xn / W, yn / H, W, H, 0.0, 0.0) is None
    snow = s.snowfall(xn / W, yn / H, W, H, 0.0)
    assert snow is not None and snow.shape == (H, W)
    assert SkyScene("golden-cumulus").snowfall(xn / W, yn / H, W, H, 0.0) is None


def test_portrait_and_square_resolutions():
    for w, h in ((54, 96), (80, 80), (240, 100)):
        img = SkyScene("crimson-dusk").render(0.5, w, h)
        assert img.shape == (h, w, 3)


def test_render_frame_helper():
    img = render_frame("alpine-mist", t=1.0, width=64, height=36, seed=2)
    assert img.shape == (36, 64, 3)


def test_to_uint8():
    out = to_uint8(np.array([[[-1.0, 0.5, 2.0]]], dtype=np.float32))
    assert out.dtype == np.uint8
    assert out[0, 0].tolist() == [0, 128, 255]


def test_get_preset_and_overrides():
    assert get_preset("dawn-cirrus").name == "dawn-cirrus"
    assert get_preset(PRESETS["dawn-cirrus"]) is PRESETS["dawn-cirrus"]
    with pytest.raises(ValueError):
        get_preset("nope")
    p = with_overrides("dawn-cirrus", coverage=0.3, rays=None)
    assert p.coverage == 0.3
    with pytest.raises(ValueError):
        with_overrides("dawn-cirrus", bogus=1)


def test_noise_periodic_in_tile_units():
    n = PeriodicFBM(5, octaves=4)
    u = np.linspace(0, 1, 40, dtype=np.float32)
    v = np.linspace(0.1, 0.9, 40, dtype=np.float32)
    a = n(u, v)
    b = n(u + 1.0, v)
    assert np.allclose(a, b, atol=1e-4)
    assert a.min() >= 0.0 and a.max() <= 1.0


def test_noise_stretch_and_octaves():
    n = PeriodicFBM(9)
    u = np.linspace(0, 2, 32, dtype=np.float32)
    a = n(u, u, stretch_u=2.0, octaves=2)
    assert a.shape == (32,)
    assert np.isfinite(a).all()


def test_smoothstep_bounds():
    x = np.array([-1.0, 0.0, 0.5, 1.0, 2.0], dtype=np.float32)
    y = smoothstep(0.0, 1.0, x)
    assert y[0] == 0.0 and y[-1] == 1.0
    assert y[2] == pytest.approx(0.5)
