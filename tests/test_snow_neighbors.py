"""Snow cell boundary visibility: actual fixed numerical and rendered controls."""
import numpy as np
import pytest

from cloudscape.presets import PRESET_NAMES
from cloudscape.render import SkyScene


def grid(w,h):
    return np.meshgrid((np.arange(h,dtype=np.float32)+.5)/h,
                       (np.arange(w,dtype=np.float32)+.5)/w,indexing="ij")

@pytest.mark.parametrize("name",PRESET_NAMES)
def test_legacy_all_presets_exact(name):
    a=SkyScene(name,loop_seconds=6,snow_neighbors=False)
    b=SkyScene(name,loop_seconds=6)
    assert np.array_equal(a.render(2.,64,40),b.render(2.,64,40))

@pytest.mark.parametrize("w,h,t0,t1",[(39,18,3-1e-5,3+1e-5),(16,18,3-1e-5,3+1e-5),
                                      (36,33,6-1e-5,0),(96,54,3-1e-5,3+1e-5)])
def test_real_snow_hash_discontinuity(w,h,t0,t1):
    yn,xn=grid(w,h)
    a=SkyScene("winter-squall",loop_seconds=6,tile_drift=True)
    b=SkyScene("winter-squall",loop_seconds=6,tile_drift=True,snow_neighbors=True)
    a0=a.snowfall(xn,yn,w,h,t0)
    a1=a.snowfall(xn,yn,w,h,t1)
    b0=b.snowfall(xn,yn,w,h,t0)
    b1=b.snowfall(xn,yn,w,h,t1)
    assert np.abs(a0-a1).max()>.1
    assert np.abs(b0-b1).max()<.005 and np.abs(b0-b1).mean()<.00013
    # All previously evaluated center-cell contributions are retained.
    assert np.all(b0>=a0-1e-7)
    assert np.array_equal(b.render(0,w,h),b.render(6,w,h))

def test_non_snow_layers_unchanged():
    for name in ('golden-cumulus','winter-squall'):
        a=SkyScene(name,snow=0)
        b=SkyScene(name,snow=0,snow_neighbors=True)
        assert np.array_equal(a.render(1.4,48,32),b.render(1.4,48,32))

def test_boolean_required():
    for v in (0,1,None,"yes",np.bool_(True)):
        with pytest.raises(ValueError):
            SkyScene(snow_neighbors=v)

def test_neighbor_extent_is_bounded_analytically():
    # Each center lies in [.3,.7] by source hash construction.
    # Maximum semiaxis <= .64; nearest point of a cell two steps away is
    # 1.3 units from a query in its containing cell, beyond any orientation.
    for _,_,size,_,stretch in ((22,1,.2,1.,3.2),(36,2,.16,.85,2.8),
                               (58,3,.13,.6,2.4),(90,4,.11,.4,2.0)):
        assert max(size,size*stretch)<1.3

@pytest.mark.parametrize("bad",[1e10,10**400,float("nan"),float("inf"),True,np.array(1.),np.complex128(1.)])
def test_neighbor_numeric_restrictions(bad):
    with pytest.raises(ValueError):
        SkyScene(snow_neighbors=True,snow_slant=bad)
    with pytest.raises(ValueError):
        SkyScene(snow_neighbors=True,snow=bad)


def test_snow_neighbor_real_scalar_precision_normalization():
    v=np.float16(.3535)
    a=SkyScene("winter-squall",snow_neighbors=True,snow_slant=v)
    b=SkyScene("winter-squall",snow_neighbors=True,snow_slant=float(v))
    yn,xn=grid(20,17)
    assert np.array_equal(a.snowfall(xn,yn,20,17,1.37),b.snowfall(xn,yn,20,17,1.37))
