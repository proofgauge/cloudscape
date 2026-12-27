"""Opt-in bounded stretched-noise loop research — not a meteorology model."""
import numpy as np
import pytest

from cloudscape.export import iter_frames
from cloudscape.presets import PRESET_NAMES
from cloudscape.render import SkyScene


@pytest.mark.parametrize("name",PRESET_NAMES)
def test_opt_in_actual_render_left_limit_and_half_cycle(name):
    old=SkyScene(name,loop_seconds=6)
    tile=SkyScene(name,loop_seconds=6,tile_drift=True)
    explicit_legacy=SkyScene(name,loop_seconds=6,tile_drift=False)
    origin=old.render(0,48,32)
    assert np.array_equal(origin,tile.render(0,48,32))
    assert np.array_equal(old.render(1.5,48,32),explicit_legacy.render(1.5,48,32))
    assert np.array_equal(origin,tile.render(6,48,32))
    previous=old.render(6-1e-5,48,32)
    new_previous=tile.render(6-1e-5,48,32)
    diff=np.abs(new_previous-origin)
    assert diff.mean()<2e-5 and diff.max()<7e-4
    assert diff.mean()<np.abs(previous-origin).mean()/100
    # Signed phase must not introduce a second seam at the half-cycle.
    a=tile.render(3-1e-5,48,32)
    b=tile.render(3+1e-5,48,32)
    assert np.abs(a-b).mean()<3e-5 and np.abs(a-b).max()<8e-4
    assert np.abs(tile.render(1.5,48,32)-origin).mean()>.005

def test_nonzero_wind_motion_and_wind_zero_legacy():
    for name in ('golden-cumulus','alpine-mist'):
        a=SkyScene(name,wind=0)
        b=SkyScene(name,wind=0,tile_drift=True)
        assert np.array_equal(a.render(1.25,48,32),b.render(1.25,48,32))

def test_explicit_api_type_and_export():
    for v in (0,1,None,'true',np.bool_(True)):
        with pytest.raises(ValueError):
            SkyScene(tile_drift=v)
    frames=list(iter_frames('dawn-cirrus',width=48,height=32,duration=.5,fps=4,tile_drift=True))
    assert len(frames)==2 and all(x.shape==(32,48,3) for x in frames)

@pytest.mark.parametrize("wind",[-1.,4.01,10**400,float("nan"),float("inf"),True,np.array(1.)])
def test_opt_in_wind_bounds(wind):
    with pytest.raises(ValueError):
        SkyScene(tile_drift=True,wind=wind)

def test_tile_custom_layer_numeric_contract():
    from dataclasses import replace

    from cloudscape.presets import get_preset
    source=get_preset("dawn-cirrus")
    bad=replace(source,layers=(replace(source.layers[0],stretch=10**400),))
    with pytest.raises(ValueError):
        SkyScene(bad,tile_drift=True)
    a=replace(source,layers=(replace(source.layers[0],stretch=np.float16(16),speed=np.float16(2)),))
    b=replace(source,layers=(replace(source.layers[0],stretch=16.,speed=2.),))
    assert np.array_equal(SkyScene(a,tile_drift=True).render(2,48,32),SkyScene(b,tile_drift=True).render(2,48,32))

def test_snow_layer_is_not_modified_or_claimed_continuous():
    name="winter-squall"
    old=SkyScene(name,loop_seconds=6)
    new=SkyScene(name,loop_seconds=6,tile_drift=True)
    w,h=39,18
    yn,xn=np.meshgrid((np.arange(h,dtype=np.float32)+.5)/h,
                      (np.arange(w,dtype=np.float32)+.5)/w,indexing="ij")
    for t in (0,3-1e-5,3+1e-5,6-1e-5):
        assert np.array_equal(old.snowfall(xn,yn,w,h,t),new.snowfall(xn,yn,w,h,t))
    # Known snow-cell discontinuity is independent of stretched-noise drift.
    assert np.max(np.abs(new.snowfall(xn,yn,w,h,3-1e-5)-
                         new.snowfall(xn,yn,w,h,3+1e-5))) > .1
    snowless=SkyScene(name,loop_seconds=6,tile_drift=True,snow=0)
    a=snowless.render(3-1e-5,w,h)
    b=snowless.render(3+1e-5,w,h)
    assert np.abs(a-b).mean()<1e-5 and np.abs(a-b).max()<2e-4
