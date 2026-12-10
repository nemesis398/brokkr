"""Icon export: web, PWA, Android and iOS icon sets from one square source.

The source is an SVG (drawn at each size, so nothing is upscaled) or a square PNG of at
least 1024 px (so no size asks for more pixels than the source has). The ground color
and the theme color come from the package's roles; the iOS set follows Flutter's default
`AppIcon.appiconset` file list.
"""
import io
import json
import struct
from pathlib import Path

import cairosvg
from PIL import Image

MIN_PNG = 1024
SETS = ("web", "pwa", "android", "ios")
ICO_SIZES = (16, 32, 48)
TOUCH = 180
PWA = (("icon-192.png", 192, "any"), ("icon-512.png", 512, "any"), ("icon-maskable-512.png", 512, "maskable"))
MASKABLE_SAFE = 0.8  # the art fills the central 80 percent of a maskable icon
ANDROID = (("mdpi", 48), ("hdpi", 72), ("xhdpi", 96), ("xxhdpi", 144), ("xxxhdpi", 192))
# Flutter's default AppIcon.appiconset: (idiom, point size, scale); one file per pixel size and name.
IOS = (
    ("iphone", "20x20", 2), ("iphone", "20x20", 3), ("iphone", "29x29", 1), ("iphone", "29x29", 2),
    ("iphone", "29x29", 3), ("iphone", "40x40", 2), ("iphone", "40x40", 3), ("iphone", "60x60", 2),
    ("iphone", "60x60", 3),
    ("ipad", "20x20", 1), ("ipad", "20x20", 2), ("ipad", "29x29", 1), ("ipad", "29x29", 2),
    ("ipad", "40x40", 1), ("ipad", "40x40", 2), ("ipad", "76x76", 1), ("ipad", "76x76", 2),
    ("ipad", "83.5x83.5", 2),
    ("ios-marketing", "1024x1024", 1),
)


class IconError(ValueError):
    """The source or the requested sets cannot be exported."""


class Source:
    """The art, drawn at any size up to what the source allows."""

    def __init__(self, path):
        self.path = Path(path)
        suffix = self.path.suffix.lower()
        if suffix == ".svg":
            self.svg = self.path.read_bytes()
            try:
                natural = Image.open(io.BytesIO(cairosvg.svg2png(bytestring=self.svg)))
            except Exception as e:
                raise IconError(f"{self.path}: not a readable SVG ({e})") from None
            self.limit = None
            size = natural.size
        elif suffix == ".png":
            self.svg = None
            try:
                self.image = Image.open(self.path).convert("RGBA")
            except OSError as e:
                raise IconError(f"{self.path}: not a readable PNG ({e})") from None
            size = self.limit = self.image.size
        else:
            raise IconError(f"{self.path}: the source is an SVG or a PNG, not {suffix or 'a file without suffix'}")
        if size[0] != size[1]:
            raise IconError(f"{self.path}: the source must be square, it is {size[0]}x{size[1]}")
        if self.limit and self.limit[0] < MIN_PNG:
            raise IconError(f"{self.path}: a PNG source needs at least {MIN_PNG} px, it has {size[0]}")

    def art(self, px):
        """The art at px by px, transparent where it has no color."""
        if self.svg is not None:
            data = cairosvg.svg2png(bytestring=self.svg, output_width=px, output_height=px)
            return Image.open(io.BytesIO(data)).convert("RGBA")
        if px > self.limit[0]:
            raise IconError(f"{self.path}: {px} px would upscale a {self.limit[0]} px source")
        return self.image.resize((px, px), Image.LANCZOS)

    def on_ground(self, px, ground, fill=1.0):
        """The art on an opaque square of the ground color, scaled to `fill` of its side, centered."""
        inner = round(px * fill)
        canvas = Image.new("RGBA", (px, px), ground + (255,))
        art = self.art(inner)
        offset = (px - inner) // 2
        canvas.alpha_composite(art, (offset, offset))
        return canvas


def _png(img, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="PNG")
    return path


def _ico(images, path):
    """A .ico of PNG-compressed images, each at its own size (no resampling from a larger one)."""
    blobs = []
    for img in images:
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        blobs.append((img.size[0], buf.getvalue()))
    head = struct.pack("<HHH", 0, 1, len(blobs))
    offset = 6 + 16 * len(blobs)
    entries = b""
    for px, blob in blobs:
        entries += struct.pack("<BBBBHHII", px, px, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    path.write_bytes(head + entries + b"".join(blob for _, blob in blobs))
    return path


def _web(src, ground, out):
    files = [_ico([src.art(px) for px in ICO_SIZES], out / "favicon.ico")]
    if src.svg is not None:
        (out / "icon.svg").write_bytes(src.svg)
        files.append(out / "icon.svg")
    files.append(_png(src.on_ground(TOUCH, ground), out / "apple-touch-icon.png"))
    return files


def _pwa(pkg, src, ground, out):
    files = []
    for name, px, purpose in PWA:
        files.append(_png(src.on_ground(px, ground, MASKABLE_SAFE if purpose == "maskable" else 1.0), out / name))
    manifest = {
        "name": pkg.name,
        "icons": [{"src": name, "sizes": f"{px}x{px}", "type": "image/png", "purpose": purpose}
                  for name, px, purpose in PWA],
        "theme_color": "#" + pkg.color("accent"),
        "background_color": "#" + pkg.color("ground"),
    }
    path = out / "manifest.webmanifest"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return files + [path]


def _android(src, ground, out):
    return [_png(src.on_ground(px, ground), out / f"mipmap-{d}" / "ic_launcher.png") for d, px in ANDROID]


def _pixels(size, scale):
    return round(float(size.split("x")[0]) * scale)


def _ios(src, ground, out):
    folder = out / "AppIcon.appiconset"
    images, files, done = [], [], set()
    for idiom, size, scale in IOS:
        name = f"Icon-App-{size}@{scale}x.png"
        if name not in done:
            done.add(name)
            px = _pixels(size, scale)
            # the App Store refuses an alpha channel
            files.append(_png(src.on_ground(px, ground).convert("RGB"), folder / name))
        images.append({"size": size, "idiom": idiom, "filename": name, "scale": f"{scale}x"})
    contents = folder / "Contents.json"
    contents.write_text(json.dumps({"images": images, "info": {"version": 1, "author": "xcode"}}, indent=2) + "\n",
                        encoding="utf-8")
    return files + [contents]


def _stated_size(path):
    """The pixel size a written file has to have, from its name and place, or None when it states none."""
    name = path.name
    if name == "ic_launcher.png":
        return dict(ANDROID)[path.parent.name.removeprefix("mipmap-")]
    if path.parent.name == "AppIcon.appiconset" and name.endswith(".png"):
        size, scale = name[len("Icon-App-"):-len(".png")].split("@")
        return _pixels(size, int(scale.rstrip("x")))
    if name == "apple-touch-icon.png":
        return TOUCH
    for pwa, px, _ in PWA:
        if name == pwa:
            return px
    return None


def check(files):
    """Problems, one line each: a written image whose pixel size is not the one it states."""
    problems = []
    for path in files:
        if path.name == "favicon.ico":
            with Image.open(path) as ico:
                if sorted(ico.info.get("sizes", ())) != [(px, px) for px in ICO_SIZES]:
                    problems.append(f"{path}: the icon holds {sorted(ico.info.get('sizes', ()))}, not {ICO_SIZES}")
            continue
        want = _stated_size(path)
        if want is None:
            continue
        with Image.open(path) as im:
            if im.size != (want, want):
                problems.append(f"{path}: {im.size[0]}x{im.size[1]}, not {want}x{want}")
            if path.parent.name == "AppIcon.appiconset" and im.mode != "RGB":
                problems.append(f"{path}: has an alpha channel ({im.mode}), the App Store refuses it")
    return problems


def export(pkg, source, out_dir, sets=None):
    """Write the icon sets for `source` into out_dir; returns the files written."""
    sets = list(sets) if sets else list(SETS)
    unknown = [s for s in sets if s not in SETS]
    if unknown:
        raise IconError(f"unknown icon set {unknown[0]!r}; the sets are {', '.join(SETS)}")
    src = Source(source)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ground = tuple(bytes.fromhex(pkg.color("ground")))
    files = []
    if "web" in sets:
        files += _web(src, ground, out)
    if "pwa" in sets:
        files += _pwa(pkg, src, ground, out)
    if "android" in sets:
        files += _android(src, ground, out)
    if "ios" in sets:
        files += _ios(src, ground, out)
    problems = check(files)
    if problems:
        raise IconError("\n".join(problems))
    return files
