"""The mail signature: filled from the package's template and a person file, then checked."""
import shutil

import pytest
import yaml

from brokkr import signature
from brokkr.__main__ import main
from brokkr.package import PackageError, load

HTML = """<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
@media (prefers-color-scheme: dark) {
  .ink { color: ${color_paper} !important; }
}
</style></head>
<body>
<table width="480" style="background-color:${color_night}; width:480px"><tr><td>
<p class="ink" style="color:${color_paper}; margin:0">${name}</p>
<p style="color:${color_mist}; margin:0">${role}, ${company}</p>
<p style="color:${color_paper}; margin:0"><a href="mailto:${mail}" style="color:${color_mist}">${mail}</a>
 | <a href="https://${web}" style="color:${color_mist}">${web}</a></p>
<img src="https://assets.example.org/logo.png" width="120" alt="">
</td></tr></table>
</body></html>
"""
TEXT = "${name}\n${role}, ${company}\n${mail} | ${web}\n"
PERSON = {"name": "Ada Example", "role": "Head of Examples", "company": "Example Works & Sons",
          "mail": "ada@example.com", "web": "www.example.org"}


@pytest.fixture
def pkg_dir(plain, tmp_path):
    root = tmp_path / "pkg"
    shutil.copytree(plain.root, root)
    (root / "sig.html").write_text(HTML, encoding="utf-8")
    (root / "sig.txt").write_text(TEXT, encoding="utf-8")
    return root


def setup(root, section=None, html=None, text=None):
    manifest = yaml.safe_load((root / "design.yaml").read_text())
    manifest["signature"] = section or {"html": "sig.html", "text": "sig.txt",
                                        "logo_url_prefix": "https://assets.example.org/"}
    (root / "design.yaml").write_text(yaml.safe_dump(manifest))
    if html is not None:
        (root / "sig.html").write_text(html, encoding="utf-8")
    if text is not None:
        (root / "sig.txt").write_text(text, encoding="utf-8")
    return load(root)


def person(tmp_path, **changes):
    data = {**PERSON, **changes}
    path = tmp_path / "person.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def build(root, tmp_path, **kw):
    return signature.build(setup(root, **kw), person(tmp_path), tmp_path / "out")


def fails(root, tmp_path, match, **kw):
    with pytest.raises(signature.SignatureError, match=match) as e:
        build(root, tmp_path, **kw)
    return str(e.value)


def test_builds_both_files(pkg_dir, tmp_path):
    paths = build(pkg_dir, tmp_path)
    assert [p.name for p in paths] == ["signature.html", "signature.txt"]
    html = paths[0].read_text()
    assert "Ada Example" in html and "#FFFFFF" in html and "${" not in html
    assert "Example Works &amp; Sons" in html  # escaped in the HTML
    assert "Example Works & Sons" in paths[1].read_text()  # raw in the twin


def test_missing_person_field_is_named(pkg_dir, tmp_path):
    pkg = setup(pkg_dir)
    p = tmp_path / "p.yaml"
    p.write_text(yaml.safe_dump({k: v for k, v in PERSON.items() if k != "role"}))
    with pytest.raises(signature.SignatureError, match=r"role"):
        signature.build(pkg, p, tmp_path / "out")


def test_unknown_color_is_named(pkg_dir, tmp_path):
    fails(pkg_dir, tmp_path, "color_nope", html=HTML.replace("${color_mist}", "${color_nope}", 1))


def test_section_is_validated(pkg_dir, tmp_path):
    with pytest.raises(PackageError, match=r"signature\.text"):
        setup(pkg_dir, section={"html": "sig.html"})
        signature.build(load(pkg_dir), person(tmp_path), tmp_path / "out")
    with pytest.raises(PackageError, match=r"signature\.html"):
        signature.build(setup(pkg_dir, section={"html": "gone.html", "text": "sig.txt"}), person(tmp_path),
                        tmp_path / "out")
    with pytest.raises(PackageError, match="logo_url_prefix"):
        signature.build(setup(pkg_dir, section={"html": "sig.html", "text": "sig.txt", "logo_url_prefix": "ftp://x"}),
                        person(tmp_path), tmp_path / "out")


def test_stylesheet_other_than_dark_rule_refused(pkg_dir, tmp_path):
    fails(pkg_dir, tmp_path, "style block", html=HTML.replace("</style>", "p { margin: 0 }\n</style>"))
    fails(pkg_dir, tmp_path, "style block", html=HTML.replace("</head>", "<style>p{margin:0}</style></head>"))
    fails(pkg_dir, tmp_path, "stylesheet", html=HTML.replace("</head>", '<link rel="stylesheet" href="https://x">'))


def test_dark_rule_required(pkg_dir, tmp_path):
    no_style = HTML[:HTML.index("<style>")] + HTML[HTML.index("</style>") + 8:]
    fails(pkg_dir, tmp_path, "prefers-color-scheme: dark", html=no_style)


def test_external_resources(pkg_dir, tmp_path):
    fails(pkg_dir, tmp_path, "src", html=HTML.replace("https://assets.example.org/", "https://cdn.example.net/"))
    fails(pkg_dir, tmp_path, "href", html=HTML.replace('"https://${web}"', '"http://${web}"'))
    fails(pkg_dir, tmp_path, "href", html=HTML.replace('"https://${web}"', '"javascript:void(0)"'))
    fails(pkg_dir, tmp_path, "url", html=HTML.replace("margin:0\">${name}", "background:url(https://x.example.net/a.png)\">${name}"))
    # without a prefix no image may load
    fails(pkg_dir, tmp_path, "src", section={"html": "sig.html", "text": "sig.txt"})


def test_tel_link_allowed(pkg_dir, tmp_path):
    build(pkg_dir, tmp_path, html=HTML.replace("</td>", '<a href="tel:+10000000000" style="color:${color_mist}">call</a></td>'))


def test_width_over_600(pkg_dir, tmp_path):
    fails(pkg_dir, tmp_path, "600", html=HTML.replace('width="480"', 'width="620"'))
    fails(pkg_dir, tmp_path, "600", html=HTML.replace("width:480px", "max-width: 700px"))
    build(pkg_dir, tmp_path, html=HTML.replace('width="480"', 'width="100%"'))


def test_contrast(pkg_dir, tmp_path):
    msg = fails(pkg_dir, tmp_path, "contrast", html=HTML.replace('color:${color_mist}; margin:0', 'color:#222222; margin:0'))
    assert "\n" not in msg.strip()
    # a text color with no background declared is measured against roles.ground (night)
    plain = "<style>@media (prefers-color-scheme: dark) { p { color: #fff } }</style>"
    body = lambda c: f'<html><head>{plain}</head><body><p style="color:{c}">${{name}} ${{role}} ${{company}} ${{mail}} ${{web}}</p></body></html>'
    fails(pkg_dir, tmp_path, "roles.ground", html=body("#333333"))
    build(pkg_dir, tmp_path, html=body("#ffffff"))
    fails(pkg_dir, tmp_path, "color", html=body("var(--x)"))


def test_text_twin(pkg_dir, tmp_path):
    fails(pkg_dir, tmp_path, "empty", text="  \n")
    msg = fails(pkg_dir, tmp_path, "mail", text="${name}\n${role}, ${company}\n${web}\n")
    assert "ada@example.com" in msg


def test_cli(pkg_dir, tmp_path, capsys):
    setup(pkg_dir)
    out = tmp_path / "o"
    assert main(["signature", "--package", str(pkg_dir), str(person(tmp_path)), str(out)]) == 0
    assert (out / "signature.html").is_file() and (out / "signature.txt").is_file()
    assert str(out / "signature.html") in capsys.readouterr().out
    with pytest.raises(SystemExit) as e:
        main(["signature", "--package", str(pkg_dir), str(person(tmp_path, name="")), str(out)])
    assert "name" in str(e.value)


def test_person_file_that_is_not_utf8_is_one_line(pkg_dir, tmp_path, capsys):
    setup(pkg_dir)
    bad = tmp_path / "bad.yaml"
    bad.write_bytes(b"name: Ada \xe9\n")
    with pytest.raises(signature.SignatureError, match=r"bad\.yaml.*UTF-8.*byte 10"):
        signature.build(load(pkg_dir), bad, tmp_path / "out")
    with pytest.raises(SystemExit) as e:
        main(["signature", "--package", str(pkg_dir), str(bad), str(tmp_path / "out")])
    assert "bad.yaml" in str(e.value) and "\n" not in str(e.value).strip()


def test_inherited_color_is_checked(pkg_dir, tmp_path):
    head = "<style>@media (prefers-color-scheme: dark) { p { color: #fff } }</style>"
    body = lambda tag: (f'<html><head>{head}</head><body>{tag}</body></html>')
    words = "${name} ${role} ${company} ${mail} ${web}"
    msg = fails(pkg_dir, tmp_path, "contrast", html=body(f'<table><tr><td style="color:#333333"><p>{words}</p></td></tr></table>'))
    assert "\n" not in msg.strip()
    # the nearest declared color wins, and the nearest declared background
    build(pkg_dir, tmp_path, html=body(f'<div style="color:#333333"><p style="color:#ffffff">{words}</p></div>'))
    build(pkg_dir, tmp_path, html=body(f'<div style="color:#333333; background-color:#ffffff"><p>{words}</p></div>'))
    fails(pkg_dir, tmp_path, "contrast", html=body(f'<div style="color:#ffffff; background-color:#ffffff"><p>{words}</p></div>'))


def test_logo_url_prefix_ends_in_a_slash(pkg_dir, tmp_path):
    section = {"html": "sig.html", "text": "sig.txt", "logo_url_prefix": "https://assets.example.org"}
    with pytest.raises(PackageError, match=r"logo_url_prefix.*/"):
        signature.build(setup(pkg_dir, section=section), person(tmp_path), tmp_path / "out")


def test_srcset_and_background_attributes_are_held_to_the_prefix(pkg_dir, tmp_path):
    ok = "https://assets.example.org/logo.png"
    off = "https://cdn.example.net/logo.png"
    img = lambda attr: HTML.replace("</td></tr>", f"<img {attr} alt=\"\"></td></tr>", 1)
    build(pkg_dir, tmp_path, html=img(f'srcset="{ok} 1x, {ok} 2x"'))
    fails(pkg_dir, tmp_path, "srcset", html=img(f'srcset="{ok} 1x, {off} 2x"'))
    fails(pkg_dir, tmp_path, "background", html=HTML.replace("<td>", f'<td background="{off}">', 1))
    build(pkg_dir, tmp_path, html=HTML.replace("<td>", f'<td background="{ok}">', 1))
