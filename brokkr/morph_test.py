"""Build a two-slide pptx with a Morph transition and round-trip it through
ONLYOFFICE Document Builder 10.0.0 (release archive in a Debian container, podman, no
network). Plain text only. The render and pdf helpers of the generators use the same release
and container, but convert with its x2t (x2t_command), because every file docbuilder saves
carries an "Unregistered Version" stamp. BROKKR_BUILDER_DIR names the unpacked Document
Builder release, BROKKR_IMAGE the image.

  python3 -m brokkr.morph_test build OUT.pptx
  python3 -m brokkr.morph_test roundtrip WORKDIR [--image IMAGE] [--package DIR]

The builder sees only the fonts of its container; the package's font folders (paths.fonts,
from --package) are mounted read-only at /fonts/<n> and handed over with --fonts-dir.
"""
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

CX, CY = 12192000, 6858000  # a 16:9 slide

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')

# Morph as PowerPoint writes it: p159:morph inside mc:AlternateContent,
# with a plain fade as the fallback.
MORPH = (
    '<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
    '<mc:Choice xmlns:p159="http://schemas.microsoft.com/office/powerpoint/2015/09/main" Requires="p159">'
    '<p:transition spd="slow" p14:dur="2000" '
    'xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main">'
    '<p159:morph option="byObject"/></p:transition></mc:Choice>'
    '<mc:Fallback><p:transition spd="slow"><p:fade/></p:transition></mc:Fallback>'
    '</mc:AlternateContent>')


def slide(text, x, with_morph):
    sp = (f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="Box"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
          f'<p:spPr><a:xfrm><a:off x="{x}" y="2000000"/><a:ext cx="4000000" cy="1200000"/></a:xfrm>'
          f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
          f'<a:solidFill><a:srgbClr val="4472C4"/></a:solidFill></p:spPr>'
          f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="2800"/>'
          f'<a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>')
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<p:sld {NS}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            f'<p:grpSpPr/>{sp}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>'
            f'{MORPH if with_morph else ""}</p:sld>')


def build(out):
    R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    PK = "http://schemas.openxmlformats.org/package/2006/relationships"
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
          '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>'
          '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>'
          '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
          '<Override PartName="/ppt/slides/slide1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
          '<Override PartName="/ppt/slides/slide2.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
          '</Types>')

    def rels(*items):
        body = "".join(f'<Relationship Id="{i}" Type="{t}" Target="{g}"/>' for i, t, g in items)
        return f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="{PK}">{body}</Relationships>'

    pres = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:presentation {NS}>'
            '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            '<p:sldIdLst><p:sldId id="256" r:id="rId2"/><p:sldId id="257" r:id="rId3"/></p:sldIdLst>'
            f'<p:sldSz cx="{CX}" cy="{CY}"/><p:notesSz cx="{CY}" cy="{CX}"/></p:presentation>')
    empty_tree = ('<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
                  '<p:grpSpPr/></p:spTree></p:cSld>')
    master = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sldMaster {NS}>{empty_tree}'
              '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" '
              'accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
              '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>')
    layout = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sldLayout {NS} type="blank">{empty_tree}'
              '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>')
    clr = "".join(f'<a:{n}><a:srgbClr val="{v}"/></a:{n}>' for n, v in [
        ("dk1", "000000"), ("lt1", "FFFFFF"), ("dk2", "44546A"), ("lt2", "E7E6E6"),
        ("accent1", "4472C4"), ("accent2", "ED7D31"), ("accent3", "A5A5A5"), ("accent4", "FFC000"),
        ("accent5", "5B9BD5"), ("accent6", "70AD47"), ("hlink", "0563C1"), ("folHlink", "954F72")])
    font = '<a:latin typeface="Arial"/><a:ea typeface=""/><a:cs typeface=""/>'
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    ln = '<a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
    theme = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Plain"><a:themeElements>'
             f'<a:clrScheme name="Plain">{clr}</a:clrScheme>'
             f'<a:fontScheme name="Plain"><a:majorFont>{font}</a:majorFont><a:minorFont>{font}</a:minorFont></a:fontScheme>'
             f'<a:fmtScheme name="Plain"><a:fillStyleLst>{fill}{fill}{fill}</a:fillStyleLst>'
             f'<a:lnStyleLst>{ln}{ln}{ln}</a:lnStyleLst>'
             '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle>'
             '<a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
             f'<a:bgFillStyleLst>{fill}{fill}{fill}</a:bgFillStyleLst></a:fmtScheme>'
             '</a:themeElements></a:theme>')
    parts = {
        "[Content_Types].xml": ct,
        "_rels/.rels": rels(("rId1", f"{R}/officeDocument", "ppt/presentation.xml")),
        "ppt/presentation.xml": pres,
        "ppt/_rels/presentation.xml.rels": rels(
            ("rId1", f"{R}/slideMaster", "slideMasters/slideMaster1.xml"),
            ("rId2", f"{R}/slide", "slides/slide1.xml"),
            ("rId3", f"{R}/slide", "slides/slide2.xml"),
            ("rId4", f"{R}/theme", "theme/theme1.xml")),
        "ppt/slideMasters/slideMaster1.xml": master,
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": rels(
            ("rId1", f"{R}/slideLayout", "../slideLayouts/slideLayout1.xml"),
            ("rId2", f"{R}/theme", "../theme/theme1.xml")),
        "ppt/slideLayouts/slideLayout1.xml": layout,
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": rels(
            ("rId1", f"{R}/slideMaster", "../slideMasters/slideMaster1.xml")),
        "ppt/theme/theme1.xml": theme,
        "ppt/slides/slide1.xml": slide("Morph test one", 800000, False),
        "ppt/slides/slide2.xml": slide("Morph test one", 6800000, True),
    }
    for n in (1, 2):
        parts[f"ppt/slides/_rels/slide{n}.xml.rels"] = rels(
            ("rId1", f"{R}/slideLayout", "../slideLayouts/slideLayout1.xml"))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)


def has_morph(pptx, n=2):
    with zipfile.ZipFile(pptx) as z:
        xml = z.read(f"ppt/slides/slide{n}.xml").decode()
    return bool(re.search(r"<(\w+:)?morph\b", xml)) and "AlternateContent" in xml


BUILDER_JS = """builder.OpenFile("/work/in.pptx", "pptx");
builder.SaveFile("png", "/work/out.png");
builder.SaveFile("pdf", "/work/out.pdf");
builder.SaveFile("pptx", "/work/out.pptx");
builder.CloseFile();
"""

IMAGE = os.environ.get("BROKKR_IMAGE") or "docker.io/library/debian:stable-slim"
BUILDER_DIR = Path(os.environ.get("BROKKR_BUILDER_DIR") or "~/Work/onlyoffice-documentbuilder-10.0.0").expanduser()


def builder_command(podman, work, fonts=(), image=None, builder_dir=None):
    """The command that runs /work/run.docbuilder in the builder's container with no network.

    Each font folder is mounted read-only at /fonts/<n> and named with --fonts-dir=/fonts/<n>
    (shared label, so parallel renders of one package can read it). The builder's own font
    cache in the read-only /opt stays as it is. --all-fonts-path gives error code="open" only
    when the file it names is missing; x2t_command hands it an empty one to fill.
    """
    cmd = [podman, "run", "--rm", "--network=none",
           "-v", f"{Path(builder_dir or BUILDER_DIR) / 'opt'}:/opt:ro", "-v", f"{work}:/work:Z"]
    for n, folder in enumerate(fonts):
        cmd += ["-v", f"{folder}:/fonts/{n}:ro,z"]
    return (cmd + [image or IMAGE, "/opt/onlyoffice/documentbuilder/docbuilder"]
            + [f"--fonts-dir=/fonts/{n}" for n in range(len(fonts))] + ["/work/run.docbuilder"])


# The step markers the x2t script writes to stderr before each step; the last one names the step that failed.
X2T_STEP = "brokkr-step: "
X2T_PARAMS = """<?xml version="1.0" encoding="utf-8"?>
<TaskQueueDataConvert>
<m_sFileFrom>/work/in.{fmt}</m_sFileFrom>
<m_sFileTo>/work/out.pdf</m_sFileTo>
<m_nFormatTo>513</m_nFormatTo>
<m_sFontDir>/work/cache</m_sFontDir>
<m_sAllFontsPath>/work/cache/AllFonts.js</m_sAllFontsPath>
</TaskQueueDataConvert>
"""


def x2t_command(podman, work, fonts=(), image=None, builder_dir=None):
    """The command that turns /work/in.<fmt> into /work/out.pdf with the release's x2t, in one
    container run with no network; it expects /work/params.xml (X2T_PARAMS) and an empty
    /work/fonts.docbuilder.

    x2t needs a font cache. docbuilder writes one into /work/cache when --all-fonts-path names
    an empty AllFonts.js there (a missing file gives error code="open"), from the font folders
    mounted at /fonts/<n> as in builder_command. The cache holds absolute font paths, so it is
    built in the same run as the conversion. m_sFontDir names the cache folder: the font
    folder itself crashes x2t (exit 139). All output goes to stderr, in order: before each
    step the script writes X2T_STEP and the step's name ("fonts", "x2t"), so the last marker
    names the step that failed; set -e ends it with that step's exit code.
    """
    cmd = [podman, "run", "--rm", "--network=none",
           "-v", f"{Path(builder_dir or BUILDER_DIR) / 'opt'}:/opt:ro", "-v", f"{work}:/work:Z"]
    for n, folder in enumerate(fonts):
        cmd += ["-v", f"{folder}:/fonts/{n}:ro,z"]
    exe = "/opt/onlyoffice/documentbuilder/"
    script = "\n".join([
        "set -e",
        "exec 1>&2",
        f"echo '{X2T_STEP}fonts'",
        "mkdir -p /work/cache",
        ": > /work/cache/AllFonts.js",
        " ".join([exe + "docbuilder", "--all-fonts-path=/work/cache/AllFonts.js"]
                 + [f"--fonts-dir=/fonts/{n}" for n in range(len(fonts))] + ["/work/fonts.docbuilder"]),
        f"echo '{X2T_STEP}x2t'",
        exe + "x2t /work/params.xml",
    ])
    return cmd + [image or IMAGE, "sh", "-c", script]


def roundtrip(work, image=IMAGE, builder_dir=BUILDER_DIR, fonts=()):
    """Run the unpacked Document Builder release archive in a plain container.

    A probe only: it checks that Morph survives docbuilder, so it keeps docbuilder, the one
    tool here that saves a pptx. Every file it saves (out.pptx, out.pdf, out.png) carries the
    "Unregistered Version" stamp; render and pdf convert through x2t_command instead.

    SaveFile("png") writes the first slide only, so the per-slide PNGs come from
    the PDF (one page per slide) through pdftoppm on the host (slide-1.png, ...).
    """
    work = Path(work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    build(work / "in.pptx")
    (work / "run.docbuilder").write_text(BUILDER_JS)
    cmd = builder_command("podman", work, fonts, image, builder_dir)
    r = subprocess.run(cmd, capture_output=True, text=True)
    print(r.stdout[-2000:], r.stderr[-2000:], sep="\n")
    out = work / "out.pptx"
    if (work / "out.pdf").exists():
        subprocess.run(["pdftoppm", "-png", "-r", "60", str(work / "out.pdf"), str(work / "slide")])
    print("exit", r.returncode, "| out.pptx exists:", out.exists(),
          "| slide PNGs:", sorted(p.name for p in work.glob("slide-*.png")),
          "| morph kept:", has_morph(out) if out.exists() else None)
    return r.returncode


def _flag(argv, name):
    """The value after `name` in argv, None when the flag is absent; a flag without a value ends the run."""
    if name not in argv:
        return None
    at = argv.index(name) + 1
    if at >= len(argv) or argv[at].startswith("--"):
        sys.exit(f"{name} needs a value")
    return argv[at]


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "build":
        build(sys.argv[2])
    elif len(sys.argv) >= 3 and sys.argv[1] == "roundtrip":
        img = _flag(sys.argv, "--image") or IMAGE
        package_dir = _flag(sys.argv, "--package")
        fonts = ()
        if package_dir is not None:
            from .package import PackageError, load
            try:
                fonts = load(package_dir).fonts()
            except PackageError as e:
                sys.exit(str(e))
        sys.exit(roundtrip(sys.argv[2], img, fonts=fonts))
    else:
        sys.exit(__doc__)
