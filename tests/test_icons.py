"""Icon export: web, PWA, Android and iOS sets from one source, every file at its stated size."""
import json

import pytest
from PIL import Image, ImageDraw

from brokkr import icons
from brokkr.__main__ import main

SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="100" height="100">'
       '<circle cx="50" cy="50" r="50" fill="#ff8800"/></svg>')
FLUTTER_IOS = {
    "Icon-App-20x20@1x.png": 20, "Icon-App-20x20@2x.png": 40, "Icon-App-20x20@3x.png": 60,
    "Icon-App-29x29@1x.png": 29, "Icon-App-29x29@2x.png": 58, "Icon-App-29x29@3x.png": 87,
    "Icon-App-40x40@1x.png": 40, "Icon-App-40x40@2x.png": 80, "Icon-App-40x40@3x.png": 120,
    "Icon-App-60x60@2x.png": 120, "Icon-App-60x60@3x.png": 180,
    "Icon-App-76x76@1x.png": 76, "Icon-App-76x76@2x.png": 152,
    "Icon-App-83.5x83.5@2x.png": 167, "Icon-App-1024x1024@1x.png": 1024,
}
ANDROID = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}


def png_source(tmp_path, size=1024):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((0, 0, size - 1, size - 1), fill=(255, 136, 0, 255))
    path = tmp_path / "art.png"
    img.save(path)
    return path


def svg_source(tmp_path):
    path = tmp_path / "art.svg"
    path.write_text(SVG, encoding="utf-8")
    return path


def size_of(path):
    with Image.open(path) as im:
        return im.size


@pytest.mark.parametrize("make", [png_source, svg_source])
def test_all_sets_at_their_stated_sizes(plain, tmp_path, make):
    out = tmp_path / "out"
    written = icons.export(plain, make(tmp_path), out)
    assert all(p.exists() for p in written)
    assert size_of(out / "apple-touch-icon.png") == (180, 180)
    with Image.open(out / "favicon.ico") as ico:
        assert sorted(ico.info["sizes"]) == [(16, 16), (32, 32), (48, 48)]
    assert size_of(out / "icon-192.png") == (192, 192)
    assert size_of(out / "icon-512.png") == (512, 512)
    assert size_of(out / "icon-maskable-512.png") == (512, 512)
    for density, px in ANDROID.items():
        assert size_of(out / f"mipmap-{density}" / "ic_launcher.png") == (px, px)
    ios = out / "AppIcon.appiconset"
    assert {p.name for p in ios.glob("*.png")} == set(FLUTTER_IOS)
    for name, px in FLUTTER_IOS.items():
        assert size_of(ios / name) == (px, px)


def test_icon_svg_only_for_an_svg_source(plain, tmp_path):
    icons.export(plain, svg_source(tmp_path), tmp_path / "a", ["web"])
    assert (tmp_path / "a" / "icon.svg").read_text(encoding="utf-8") == SVG
    icons.export(plain, png_source(tmp_path), tmp_path / "b", ["web"])
    assert not (tmp_path / "b" / "icon.svg").exists()


def test_ios_has_no_alpha_and_sits_on_the_ground(plain, tmp_path):
    out = tmp_path / "out"
    icons.export(plain, png_source(tmp_path), out, ["ios"])
    with Image.open(out / "AppIcon.appiconset" / "Icon-App-1024x1024@1x.png") as im:
        assert im.mode == "RGB"
        assert im.getpixel((0, 0)) == tuple(bytes.fromhex(plain.color("ground")))
        assert im.getpixel((512, 512)) == (255, 136, 0)


def test_contents_json_lists_flutters_files(plain, tmp_path):
    out = tmp_path / "out"
    icons.export(plain, png_source(tmp_path), out, ["ios"])
    data = json.loads((out / "AppIcon.appiconset" / "Contents.json").read_text(encoding="utf-8"))
    assert data["info"] == {"version": 1, "author": "xcode"}
    assert {i["filename"] for i in data["images"]} == set(FLUTTER_IOS)
    assert {i["idiom"] for i in data["images"]} == {"iphone", "ipad", "ios-marketing"}
    one = next(i for i in data["images"] if i["filename"] == "Icon-App-83.5x83.5@2x.png")
    assert (one["size"], one["scale"], one["idiom"]) == ("83.5x83.5", "2x", "ipad")


def test_maskable_keeps_the_art_in_the_central_80_percent(plain, tmp_path):
    out = tmp_path / "out"
    icons.export(plain, png_source(tmp_path), out, ["pwa"])
    with Image.open(out / "icon-maskable-512.png") as im:
        im = im.convert("RGB")
        ground = tuple(bytes.fromhex(plain.color("ground")))
        assert im.getpixel((0, 0)) == ground and im.getpixel((20, 256)) == ground
        orange = [(x, y) for y in range(0, 512, 4) for x in range(0, 512, 4) if im.getpixel((x, y)) == (255, 136, 0)]
        assert min(x for x, _ in orange) >= 512 * 0.1 - 4 and max(x for x, _ in orange) <= 512 * 0.9 + 4


def test_manifest_takes_its_colors_from_the_roles(plain, tmp_path):
    out = tmp_path / "out"
    icons.export(plain, png_source(tmp_path), out, ["pwa"])
    data = json.loads((out / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert data["theme_color"] == "#" + plain.color("accent")
    assert data["background_color"] == "#" + plain.color("ground")
    by_src = {i["src"]: i for i in data["icons"]}
    assert set(by_src) == {"icon-192.png", "icon-512.png", "icon-maskable-512.png"}
    assert by_src["icon-maskable-512.png"]["purpose"] == "maskable"
    assert by_src["icon-192.png"]["sizes"] == "192x192" and by_src["icon-192.png"]["type"] == "image/png"


def test_a_set_alone_writes_only_its_files(plain, tmp_path):
    out = tmp_path / "out"
    icons.export(plain, png_source(tmp_path), out, ["android"])
    assert sorted(p.name for p in out.iterdir()) == sorted(f"mipmap-{d}" for d in ANDROID)


def test_refuses_a_small_or_non_square_png(plain, tmp_path):
    with pytest.raises(icons.IconError, match="1024"):
        icons.export(plain, png_source(tmp_path, 512), tmp_path / "o")
    wide = tmp_path / "wide.png"
    Image.new("RGBA", (1200, 1024)).save(wide)
    with pytest.raises(icons.IconError, match="square"):
        icons.export(plain, wide, tmp_path / "o")
    skew = tmp_path / "skew.svg"
    skew.write_text(SVG.replace('width="100"', 'width="200"').replace('viewBox="0 0 100 100"', ""), encoding="utf-8")
    with pytest.raises(icons.IconError, match="square"):
        icons.export(plain, skew, tmp_path / "o")
    assert not (tmp_path / "o").exists()


def test_refuses_an_unknown_set_and_an_unknown_source(plain, tmp_path):
    with pytest.raises(icons.IconError, match="watch"):
        icons.export(plain, png_source(tmp_path), tmp_path / "o", ["web", "watch"])
    odd = tmp_path / "art.gif"
    odd.write_bytes(b"GIF89a")
    with pytest.raises(icons.IconError, match="SVG or a PNG"):
        icons.export(plain, odd, tmp_path / "o")


def test_cli(plain, tmp_path, capsys):
    out = tmp_path / "out"
    assert main(["icons", "--package", str(plain.root), str(svg_source(tmp_path)), str(out), "--set", "web,pwa"]) == 0
    assert (out / "favicon.ico").exists() and not (out / "AppIcon.appiconset").exists()
    assert str(out / "manifest.webmanifest") in capsys.readouterr().out
    with pytest.raises(SystemExit, match="watch"):
        main(["icons", "--package", str(plain.root), str(svg_source(tmp_path)), str(out), "--set", "watch"])


def exported(plain, tmp_path, sets):
    out = tmp_path / "out"
    icons.export(plain, png_source(tmp_path), out, sets)
    return out


def test_check_is_silent_on_a_sound_export(plain, tmp_path):
    out = exported(plain, tmp_path, ["web", "android", "ios"])
    assert icons.check([p for p in out.rglob("*") if p.is_file()]) == []


def test_check_reports_a_mis_sized_png(plain, tmp_path):
    out = exported(plain, tmp_path, ["android"])
    path = out / "mipmap-hdpi" / "ic_launcher.png"
    Image.new("RGB", (70, 70)).save(path)
    assert icons.check([path]) == [f"{path}: 70x70, not 72x72"]


def test_check_reports_an_ico_missing_a_size(plain, tmp_path):
    out = exported(plain, tmp_path, ["web"])
    path = out / "favicon.ico"
    Image.new("RGBA", (32, 32)).save(path, sizes=[(16, 16), (32, 32)])
    [problem] = icons.check([path])
    assert problem.startswith(f"{path}: the icon holds ") and "(48, 48)" not in problem.split("not")[0]


def test_check_reports_an_ios_png_with_alpha(plain, tmp_path):
    out = exported(plain, tmp_path, ["ios"])
    path = out / "AppIcon.appiconset" / "Icon-App-20x20@1x.png"
    Image.new("RGBA", (20, 20)).save(path)
    assert icons.check([path]) == [f"{path}: has an alpha channel (RGBA), the App Store refuses it"]
