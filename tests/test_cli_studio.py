import argparse
import json
import shutil
import threading
import urllib.error
import urllib.request

import pytest
from PIL import Image

from cloudscape.cli import build_parser, main, parse_resolution
from cloudscape.export import frame_times, infer_format, iter_frames, render_to_file
from cloudscape.sheet import build_proof_sheet
from cloudscape.studio import (
    create_studio_server,
    export_bytes,
    meta,
    parse_request,
    render_preview_png,
)

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def test_parse_resolution():
    assert parse_resolution("1920x1080") == (1920, 1080)
    with pytest.raises(argparse.ArgumentTypeError):
        parse_resolution("big")


def test_infer_format():
    assert infer_format("a.png") == "png"
    assert infer_format("a.gif") == "gif"
    assert infer_format("a.mp4") == "mp4"
    assert infer_format("a.bin", "gif") == "gif"
    with pytest.raises(ValueError):
        infer_format("a.txt")
    with pytest.raises(ValueError):
        infer_format("a.png", "avi")


def test_frame_times():
    assert frame_times(1.0, 4.0) == [0.0, 0.25, 0.5, 0.75]
    with pytest.raises(ValueError):
        frame_times(0, 4)


def test_iter_frames():
    frames = list(iter_frames("winter-squall", width=96, height=54, duration=0.2, fps=10))
    assert len(frames) == 2
    assert frames[0].shape == (54, 96, 3)
    assert frames[0].dtype.name == "uint8"


def test_render_to_file_rejects_bad_size(tmp_path):
    with pytest.raises(ValueError):
        render_to_file(tmp_path / "x.png", "dawn-cirrus", width=4, height=4)


def test_cli_render_png(tmp_path, capsys):
    out = tmp_path / "still.png"
    rc = main(["render", "-p", "crimson-dusk", "-o", str(out), "--resolution", "128x72",
               "--wind", "1.5", "--coverage", "0.6", "--sun-elevation", "3", "--sun-x", "0.4",
               "--rays", "0.5", "--json"])
    assert rc == 0
    report = json.loads(capsys.readouterr().out)
    assert report["preset"] == "crimson-dusk" and report["frames"] == 1
    with Image.open(out) as im:
        assert im.size == (128, 72)


def test_cli_render_bad_coverage(tmp_path, capsys):
    rc = main(["render", "-o", str(tmp_path / "x.png"), "--coverage", "3"])
    assert rc == 2
    assert "coverage" in capsys.readouterr().err


def test_cli_render_bad_preset():
    with pytest.raises(SystemExit):
        main(["render", "-p", "nope"])


def test_cli_list(capsys):
    assert main(["list"]) == 0
    out = capsys.readouterr().out
    assert "storm-anvil" in out and "winter-squall" in out


def test_cli_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
    assert "1.0.0" in capsys.readouterr().out


def test_cli_requires_command():
    with pytest.raises(SystemExit):
        build_parser().parse_args([])


@needs_ffmpeg
@pytest.mark.parametrize("ext", ["gif", "mp4"])
def test_cli_render_animation(tmp_path, ext):
    out = tmp_path / f"anim.{ext}"
    assert main(["render", "-p", "storm-anvil", "-o", str(out), "--resolution", "128x72",
                 "--duration", "0.3", "--fps", "10"]) == 0
    assert out.stat().st_size > 0
    if ext == "gif":
        with Image.open(out) as im:
            assert im.n_frames == 3


@needs_ffmpeg
def test_cli_format_override(tmp_path):
    out = tmp_path / "anim.bin"
    assert main(["render", "-o", str(out), "-f", "gif", "--resolution", "96x54",
                 "--duration", "0.2", "--fps", "10"]) == 0
    with Image.open(out) as im:
        assert im.format == "GIF"


def test_cli_sheet(tmp_path):
    out = tmp_path / "sheet.png"
    assert main(["sheet", "-o", str(out), "--cell-width", "160"]) == 0
    with Image.open(out) as im:
        assert im.size[0] > 3 * 160


def test_sheet_direct(tmp_path):
    p = build_proof_sheet(tmp_path / "s.png", cell_width=160, columns=2)
    assert p.exists()
    with pytest.raises(ValueError):
        build_proof_sheet(tmp_path / "x.png", cell_width=50)


@needs_ffmpeg
def test_cli_demo(tmp_path):
    out = tmp_path / "demo.gif"
    assert main(["demo", "-o", str(out), "--width", "160", "--fps", "6"]) == 0
    with Image.open(out) as im:
        assert im.size[0] == 160
        assert im.n_frames > 6


def test_studio_meta():
    m = meta()
    assert len(m["presets"]) == 6
    assert {"name", "title", "coverage", "wind", "sun_elevation_deg", "sun_x", "rays"} <= set(m["presets"][0])


def test_studio_parse_request():
    preset, ov, s = parse_request({"preset": ["storm-anvil"], "wind": ["2"], "coverage": ["0.7"],
                                   "elev": ["5"], "sunx": ["0.3"], "rays": ["1.2"], "seed": ["4"]})
    assert preset == "storm-anvil"
    assert ov["wind"] == 2 and ov["coverage"] == pytest.approx(0.7)
    assert ov["sun_elevation_deg"] == 5 and ov["sun_x"] == pytest.approx(0.3)
    assert ov["rays"] == pytest.approx(1.2)
    assert s["seed"] == 4
    with pytest.raises(ValueError):
        parse_request({"preset": ["nope"]})


def test_studio_parse_request_clamps():
    _, ov, s = parse_request({"coverage": ["5"], "wind": ["-2"], "duration": ["999"]})
    assert ov["coverage"] == 1.0 and ov["wind"] == 0.0
    assert s["duration"] == 60.0


def test_studio_preview_png():
    data = render_preview_png({"preset": ["alpine-mist"], "small": ["1"]})
    assert data[:8] == b"\x89PNG\r\n\x1a\n"


def test_studio_export_png():
    data, name, ctype = export_bytes({"preset": "dawn-cirrus", "format": "png", "resolution": "128x72"})
    assert name.endswith(".png") and ctype == "image/png" and data[:4] == b"\x89PNG"
    with pytest.raises(ValueError):
        export_bytes({"format": "avi"})


def test_studio_server_endpoints():
    server = create_studio_server("127.0.0.1", 0)
    port = server.server_address[1]
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    try:
        base = f"http://127.0.0.1:{port}"
        def get(path):
            with urllib.request.urlopen(base + path) as response:
                return response.read()

        html = get("/").decode()
        assert "CLOUDSCAPE" in html
        m = json.loads(get("/api/meta"))
        assert len(m["presets"]) == 6
        png = get("/api/frame?preset=golden-cumulus&small=1")
        assert png[:4] == b"\x89PNG"
        with pytest.raises(urllib.error.HTTPError) as e:
            get("/api/frame?preset=bad")
        e.value.close()
        assert e.value.code == 400
        with pytest.raises(urllib.error.HTTPError) as e:
            get("/missing")
        e.value.close()
        assert e.value.code == 404
        req = urllib.request.Request(base + "/api/export", data=json.dumps(
            {"preset": "winter-squall", "format": "png", "resolution": "96x54"}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req) as resp:
            assert resp.headers["Content-Type"] == "image/png"
            assert resp.read()[:4] == b"\x89PNG"
    finally:
        server.shutdown()
        th.join()
        server.server_close()
