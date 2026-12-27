"""Compare actual PNG pixels with the frames sent to video encoders."""

import io
import json
import shutil
import subprocess

import numpy as np
import pytest
from PIL import Image

from cloudscape import export, studio
from cloudscape.cli import main

SKY = {"preset": "dawn-cirrus", "resolution": "32x18", "duration": "0.5", "fps": "5", "seed": "11"}
ARGS = [
    "render",
    "-p",
    SKY["preset"],
    "--seed",
    "11",
    "--resolution",
    SKY["resolution"],
    "--duration",
    "0.5",
    "--fps",
    "5",
]


def _pixels(source):
    with Image.open(source) as image:
        assert image.format == "PNG" and image.size == (32, 18)
        return np.asarray(image).copy()


def test_studio_and_cli_still_use_the_same_nominal_frame_as_video(tmp_path, capsys, monkeypatch):
    # Half a second at 5 fps rounds to two frames and a 0.4 s nominal cycle.
    received = []

    def encode(directory, output, fps):
        assert fps == 5
        received.extend(_pixels(p) for p in sorted(directory.glob("frame_*.png")))
        output.write_bytes(b"stand-in")

    monkeypatch.setattr(export, "_require_ffmpeg", lambda: None)
    monkeypatch.setattr(export, "_encode_mp4", encode)
    studio.export_bytes({**SKY, "format": "mp4"})
    assert len(received) == 2 and not np.array_equal(received[0], received[1])
    for fmt in ("gif", "mp4"):
        png = studio.render_preview_png({**SKY, "format": fmt, "time": "0.2"})
        np.testing.assert_array_equal(_pixels(io.BytesIO(png)), received[1])
    out = tmp_path / "one.png"
    assert main([*ARGS, "--frame", "1", "-o", str(out), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["frame_index"], report["frame_time"], report["loop_seconds"]) == (1, 0.2, 0.4)
    np.testing.assert_array_equal(_pixels(out), received[1])


def test_free_time_png_keeps_the_requested_period(tmp_path):
    settings = {**SKY, "format": "png", "time": "0.2"}
    out = tmp_path / "free.png"
    assert main([*ARGS, "--time", "0.2", "-o", str(out)]) == 0
    expected = export.render_still(
        "dawn-cirrus", width=32, height=18, seed=11, time=0.2, loop_seconds=0.5
    )
    np.testing.assert_array_equal(_pixels(out), expected)
    np.testing.assert_array_equal(
        _pixels(io.BytesIO(studio.render_preview_png(settings))), expected
    )


@pytest.mark.parametrize(
    ("fps", "when", "expected"),
    [
        (5, "0.19999999999999998", 0),
        (5, "0.2", 0.2),
        (5, "0.3999999", 0.2),
        (5, "0.4", 0),
        (5, "-0.1", 0.2),
        (50, "0.58", 0.58),
        (50, "0.5799999999999998", 0.56),
    ],
)
def test_preview_uses_active_frame_at_boundaries(monkeypatch, fps, when, expected):
    def capture(preset, width, height, time, loop_seconds, **kw):
        assert loop_seconds == (0.4 if fps == 5 else 1.0)
        assert time == expected
        return np.zeros((height, width, 3), dtype=np.uint8)

    monkeypatch.setattr(studio, "render_still", capture)
    duration = 0.5 if fps == 5 else 1
    studio.render_preview_png(
        {**SKY, "format": "mp4", "fps": fps, "time": when, "duration": duration}
    )


@pytest.mark.parametrize("index", [-1, 2, 0.5, True])
def test_frame_outside_clip_preserves_existing_file(index, tmp_path):
    out = tmp_path / "prior.png"
    out.write_bytes(b"prior")
    with pytest.raises(ValueError, match="frame_index"):
        export.render_to_file(out, width=32, height=18, duration=0.5, fps=5, frame_index=index)
    assert out.read_bytes() == b"prior"


@pytest.mark.parametrize(
    "args",
    [
        ["--wind", "inf"],
        ["--wind", "5"],
        ["--sun-elevation", "nan"],
        ["--sun-x", "nan"],
        ["--rays", "inf"],
        ["--fps", "nan"],
        ["--seed", "-1"],
    ],
)
def test_invalid_cli_settings_do_not_publish_a_frame(args, tmp_path, capsys):
    out = tmp_path / "prior.png"
    out.write_bytes(b"prior")
    assert main(["render", "--resolution", "32x18", "-o", str(out), *args, "--json"]) == 2
    assert "error" in capsys.readouterr().err
    assert out.read_bytes() == b"prior"


@pytest.mark.parametrize("name", ["movie.gif", "movie.mp4", "notes.json", "notes"])
def test_force_format_cannot_destroy_an_unrelated_file(name, tmp_path):
    out = tmp_path / name
    out.write_bytes(b"prior")
    assert main([*ARGS, "-o", str(out), "-f", "png"]) == 2
    assert out.read_bytes() == b"prior"


def test_matching_extensionless_export_can_be_replaced(tmp_path):
    path = tmp_path / "sky"
    Image.new("RGB", (2, 2), "blue").save(path, format="PNG")
    assert main([*ARGS, "-o", str(path), "-f", "png"]) == 0
    _pixels(path)


@pytest.mark.skipif(not shutil.which("node"), reason="optional in-memory Studio clock test")
def test_studio_clock_uses_elapsed_time_and_ties_to_even():
    # Use a quantised slider, an in-memory image and a clock. No browser or server.
    harness = r"""
const vm=require("node:vm"), fs=require("node:fs");
const html=fs.readFileSync(0,"utf8");
const script=html.split("<script>")[1].split("</script>")[0].replace(/^boot\(\);/m,"");
const step=Number(html.match(/id="time"[^>]+step="([.0-9]+)"/)[1]);
const fields={};
let tick, now=0, position=0, image;
const get=id=>fields[id]??={value:"",validity:{valid:true}, classList:{add(){},remove(){}},
  addEventListener(){}, replaceWith(){}};
Object.defineProperty(get("time"),"value",{get(){return String(position)},
    set(v){position=Math.round(Number(v)/step)*step}});
get("dur").value="0.5";
get("fps").value="5";
get("fmt").value="mp4";
get("res").value="1280x720";
const ctx={document:{getElementById:get},URLSearchParams,performance:{now:()=>now},
    Image:class {constructor(){image=this;this.naturalWidth=32;this.naturalHeight=18;this.style={}}},
    setInterval:fn=>{tick=fn;return 1},clearInterval(){}};
vm.runInNewContext(script,ctx);
get("play").onclick();
const samples=[];
for(now of [120,240,360,480,600]){
    tick();
    image.onload();
    const q=new URLSearchParams(image.src.split("?")[1]);
    samples.push([q.get("format"),q.get("fps"),Number(q.get("time"))]);
}
console.log(JSON.stringify(samples));
"""
    output = subprocess.check_output(["node", "-e", harness], input=studio._STUDIO_HTML, text=True)
    assert json.loads(output) == [["mp4", "5", t] for t in (0, 0.2, 0.2, 0, 0.2)]
