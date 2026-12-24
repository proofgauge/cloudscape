"""One periodic phase and an integer nominal frame clock for silent visual loops."""
import math
from pathlib import Path
import shutil
import subprocess
import json
import numpy as np
import pytest

from cloudscape.export import frame_times, iter_frames, render_to_file, _frame_clock
from cloudscape.presets import PRESET_NAMES
from cloudscape.render import SkyScene, to_uint8


@pytest.mark.parametrize("x,y",[(0.,10.),(1.,0.),(-1.,10.),(float("nan"),10.),
    (1.,float("inf")),(float("inf"),1.),(True,2.),(1.,False),(1e308,1e308),
    (1e6,1000.),(1.,float(np.nextafter(0.,1.)))])
def test_bad_clock_rejects_before_allocation(x,y):
    with pytest.raises(ValueError):
        frame_times(x,y)


@pytest.mark.parametrize("preset",PRESET_NAMES)
def test_exact_cycle_endpoint_for_all_visual_layers(preset):
    s=SkyScene(preset,loop_seconds=6.)
    zero=s.render(0.,96,54)
    for t in (6.,-6.,6000000.):
        assert np.array_equal(zero,s.render(t,96,54))
    s2=SkyScene(preset,loop_seconds=.0005)
    assert np.array_equal(s2.render(0.,96,54),s2.render(.0005,96,54))
    assert 0<=s.phase(-np.nextafter(0.,1.))<1.
    assert 0<=s.phase(np.finfo(float).max)<1.


@pytest.mark.parametrize("preset",["storm-anvil","winter-squall"])
def test_fractional_duration_uses_one_period_per_nominal_frame_sequence(preset):
    n,rate,loop=_frame_clock(.43,10)
    assert (n,rate,loop)==(4,10.,.4)
    ts=frame_times(.43,10)
    assert ts==[0.,.1,.2,.3]
    s=SkyScene(preset,loop_seconds=loop)
    frames=list(iter_frames(preset,width=96,height=54,duration=.43,fps=10))
    assert len(frames)==n
    for t,actual in zip(ts,frames,strict=True):
        assert np.array_equal(actual,to_uint8(s.render(t,96,54)))
    # Nominal inter-frame phase is equal even across wrap.
    assert np.allclose(np.diff(np.r_[np.array(ts)/loop,1.]),.25,atol=1e-15)


def test_phase_rejects_nonfinite_values():
    for t in (0.,-1.,float("nan"),float("inf"),True):
        with pytest.raises(ValueError):
            SkyScene(loop_seconds=t)
    s=SkyScene()
    assert s.phase(0.)==0. and s.phase(-1.)==.875
    for t in (float("nan"),float("inf"),True):
        with pytest.raises(ValueError):
            s.phase(t)


def test_render_bad_clock_does_not_create_output_parent(tmp_path):
    p=tmp_path/"not-created"/"bad.mp4"
    with pytest.raises(ValueError):
        render_to_file(p,duration=float("nan"),fps=24,width=96,height=54)
    assert not p.parent.exists()


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,reason="existing codec unavailable")
def test_fractional_mp4_nominal_report_and_decoded_video_clock(tmp_path):
    p=tmp_path/"loop.mp4"
    report=render_to_file(p,"dawn-cirrus",width=96,height=54,duration=.43,fps=10)
    assert report["frames"]==4 and report["duration"]==.4
    assert report["requested_duration"]==.43 and report["duration_basis"]=="nominal_frame_clock"
    res=subprocess.run(["ffprobe","-v","error","-show_streams","-of","json",str(p)],capture_output=True,check=True)
    streams=json.loads(res.stdout)["streams"]
    assert len(streams)==1 and streams[0]["codec_type"]=="video"
    assert int(streams[0]["nb_frames"])==4 and abs(float(streams[0]["duration"])-.4)<1e-3

@pytest.mark.parametrize("value", ["1", 1+0j, np.complex128(1+2j), np.array(1.), np.array([1.]), np.bool_(True), None])
def test_clock_rejects_non_real_scalar(value):
    for fn in (lambda: SkyScene(loop_seconds=value), lambda: SkyScene().phase(value),
               lambda: frame_times(value, 12), lambda: frame_times(1, value)):
        with pytest.raises(ValueError):
            fn()

def test_numpy_real_scalars_use_binary64_clock():
    assert SkyScene(loop_seconds=np.float32(6)).phase(np.float32(2.3)) == float(np.float32(2.3))/6.
    assert frame_times(np.float32(.5), np.int64(8)) == [0., .125, .25, .375]
