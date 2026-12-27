"""Studio framing, GIF colors, frame timing and streaming transitions."""

import io
import shutil

import numpy as np
import pytest
from PIL import Image

from cloudscape import export, sheet, studio

requires_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="requires FFmpeg")


@pytest.mark.parametrize("requested, expected", [
    ("1280x720", (960, 540)), ("1920x1080", (960, 540)),
    ("1080x1920", (540, 960)), ("1080x1080", (960, 960)), ("96x54", (96, 54)),
])
def test_studio_preview_and_gif_share_aspect(requested, expected, monkeypatch):
    def still(*args, width, height, **kw):
        return np.zeros((height, width, 3), dtype=np.uint8)

    def capture(out, *args, width, height, **kw):
        assert (width, height) == expected
        out.write_bytes(b"captured")

    monkeypatch.setattr(studio, "render_still", still)
    monkeypatch.setattr(studio, "render_to_file", capture)
    with Image.open(io.BytesIO(studio.render_preview_png({"resolution": [requested]}))) as im:
        assert im.size == expected
    assert studio.export_bytes(dict(resolution=requested, format="gif"))[0] == b"captured"


@pytest.mark.parametrize("bad", [
    [], dict(duration=0), dict(fps=-1), dict(seed=1.2), dict(wind="nan"),
    dict(coverage="inf"), dict(resolution="0x720"),
])
def test_reject_invalid_studio_requests(bad):
    with pytest.raises(ValueError):
        studio.export_bytes(bad)


@requires_ffmpeg
@pytest.mark.parametrize("count, fps", [(1, 24), (2, 24), (3, 24), (5, 12), (7, 30)])
def test_gif_reads_back_last_color_and_cumulative_duration(tmp_path, monkeypatch, count, fps):
    out = tmp_path / "100% finished" / "clouds.gif"

    def render(*args, **kw):
        for i in range(count):
            color = (0, 0, 255) if i == count - 1 else (255, 0, 0)
            yield np.full((33, 47, 3), color, dtype=np.uint8)

    monkeypatch.setattr(export, "iter_frames", render)
    report = export.render_to_file(out, width=47, height=33, duration=count / fps, fps=fps)
    with Image.open(out) as result:
        assert result.size == (47, 33)
        assert result.n_frames == count
        elapsed = 0
        for i in range(count):
            result.seek(i)
            elapsed += result.info["duration"]
            assert abs(elapsed - 1000 * (i + 1) / fps) <= 5.001
            expected = (0, 0, 255) if i == count - 1 else (255, 0, 0)
            assert result.convert("RGB").getpixel((0, 0)) == expected
        assert elapsed / 1000 == report["gif_duration"]
        assert report["duration"] == count / fps


@pytest.mark.parametrize("fps", [0.001, 101])
def test_unrepresentable_gif_delays_do_not_begin_a_render(tmp_path, fps):
    out = tmp_path / "new" / "demo.gif"
    with pytest.raises(ValueError, match="centiseconds"):
        export.render_to_file(out, fps=fps)
    assert not out.parent.exists()


def test_montage_advances_the_incoming_scene_through_each_fade(monkeypatch):
    seen = []

    class Scene:
        def __init__(self, name, seed, loop_seconds):
            self.name = name
            assert loop_seconds == 1.5

        def render(self, t, w, h):
            seen.append((self.name, t))
            return np.zeros((h, w, 3), np.float32)

    monkeypatch.setattr(sheet, "SkyScene", Scene)
    frames = sheet._montage(["a", "b"], None, 48, 32, 4, 2, 4)
    next(frames)
    assert seen == [("a", .5)]
    assert len(list(frames)) == 7
    assert [t for scene, t in seen if scene == "b"] == [0, .25, .5, .75, 1, 1.25]
    assert [t for scene, t in seen if scene == "a"] == [.5, .75, 1, 1.25, 0, .25]


def test_failed_montage_keeps_completed_file(tmp_path, monkeypatch):
    out = tmp_path / "demo.gif"
    out.write_bytes(b"completed")

    def fail(seq, path, fps, total):
        assert total == 2
        path.write_bytes(b"incomplete")
        raise RuntimeError("no space")

    monkeypatch.setattr(sheet, "_require_ffmpeg", lambda: None)
    monkeypatch.setattr(sheet, "_encode_gif", fail)
    with pytest.raises(RuntimeError, match="no space"):
        sheet.build_demo_gif(out, width=48, fps=10, seconds_per_preset=.2, presets=("dawn-cirrus",))
    assert out.read_bytes() == b"completed"
    assert list(tmp_path.iterdir()) == [out]
