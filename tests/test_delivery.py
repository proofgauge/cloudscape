"""Verify the requested format, encoded raster and failure behavior."""

import json
import shutil
import subprocess

import pytest
from PIL import Image

from cloudscape import export


@pytest.mark.parametrize("name", ["still", "still.jpg"])
def test_forced_png_selects_the_actual_format(tmp_path, name):
    out = tmp_path / name
    report = export.render_to_file(out, "dawn-cirrus", fmt="png", width=95, height=53)
    with Image.open(out) as img:
        assert img.format == "PNG" and img.size == (95, 53)
    assert report["output"] == str(out)
    assert report["resolution"] == report["encoded_resolution"] == "95x53"


@pytest.mark.parametrize("mode", ["error", "empty", "short"])
def test_encoding_failure_keeps_previous_movie(tmp_path, monkeypatch, mode):
    out = tmp_path / "approved.mp4"
    out.write_bytes(b"good")
    monkeypatch.setattr(export, "_require_ffmpeg", lambda: None)
    if mode == "short":
        monkeypatch.setattr(export, "iter_frames", lambda *a, **kw: iter(()))

    def fail(cmd, **kwargs):
        from pathlib import Path

        if mode == "short":
            pytest.fail("Encoder started with a truncated sequence")
        stage = Path(cmd[-1])
        stage.write_bytes(b"" if mode == "empty" else b"partial")
        assert out.read_bytes() == b"good"
        if mode == "error":
            raise subprocess.CalledProcessError(1, cmd, stderr=b"disk full")

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(RuntimeError, match="disk full|no data|Expected"):
        export.render_to_file(out, "dawn-cirrus", width=48, height=32, duration=0.2, fps=10)
    assert out.read_bytes() == b"good"
    assert list(tmp_path.iterdir()) == [out]


@pytest.mark.skipif(
    not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe")), reason="needs FFmpeg and ffprobe"
)
def test_report_includes_padded_video_size(tmp_path):
    out = tmp_path / "padded.mp4"
    report = export.render_to_file(out, "dawn-cirrus", width=95, height=53, duration=0.3, fps=10)
    stream = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_streams",
                "-of",
                "json",
                str(out),
            ]
        )
    )["streams"][0]
    assert report["resolution"] == "95x53"
    assert report["encoded_resolution"] == f"{stream['width']}x{stream['height']}" == "96x54"
    assert int(stream["nb_frames"]) == report["frames"] == 3
