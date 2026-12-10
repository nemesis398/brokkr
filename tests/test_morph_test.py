import importlib
import zipfile
from pathlib import Path

from brokkr import morph_test


def test_pptx_has_two_slides_on_measured_size(tmp_path):
    out = tmp_path / "m.pptx"
    morph_test.build(out)
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
        assert "ppt/slides/slide1.xml" in z.namelist() and "ppt/slides/slide2.xml" in z.namelist()
        assert f'cx="{morph_test.CX}" cy="{morph_test.CY}"' in z.read("ppt/presentation.xml").decode()


def test_slide2_carries_morph_slide1_does_not(tmp_path):
    out = tmp_path / "m.pptx"
    morph_test.build(out)
    with zipfile.ZipFile(out) as z:
        s2 = z.read("ppt/slides/slide2.xml").decode()
        s1 = z.read("ppt/slides/slide1.xml").decode()
    assert "<p159:morph" in s2 and "mc:AlternateContent" in s2 and 'Requires="p159"' in s2
    assert "morph" not in s1
    assert morph_test.has_morph(out, 2) and not morph_test.has_morph(out, 1)


def test_builder_dir_and_image_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("BROKKR_BUILDER_DIR", "/srv/builder")
    monkeypatch.setenv("BROKKR_IMAGE", "example.org/builder:1")
    try:
        mod = importlib.reload(morph_test)
        assert mod.BUILDER_DIR == Path("/srv/builder") and mod.IMAGE == "example.org/builder:1"
    finally:
        monkeypatch.delenv("BROKKR_BUILDER_DIR")
        monkeypatch.delenv("BROKKR_IMAGE")
        mod = importlib.reload(morph_test)
    assert mod.IMAGE == "docker.io/library/debian:stable-slim"
    assert mod.BUILDER_DIR == Path.home() / "Work" / "onlyoffice-documentbuilder-10.0.0"
