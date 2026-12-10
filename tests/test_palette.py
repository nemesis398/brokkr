"""brokkr palette: the design.yaml `diagram:` section to the flat JSON profile galdr's diagram skill reads."""
import json
import shutil

import pytest
import yaml

from brokkr import palette
from brokkr.__main__ import main
from brokkr.package import PackageError, load

DIAGRAM = {
    "name": "plain-night",
    "description": "The plain package: night ink on paper.",
    "background": "paper", "text": "night", "muted": "night", "line": "night",
    "accents": ["signal", "night", "mist", "signal", "night", "mist"],
    "roles": {"primary": 0, "secondary": 1, "before": 5, "after": 4},
    "tint": 0.25, "font_family": 2, "roughness": 1,
}


@pytest.fixture
def pkg_dir(plain, tmp_path):
    dest = tmp_path / "pkg"
    shutil.copytree(plain.root, dest)
    return dest


def with_diagram(pkg_dir, **changes):
    manifest = pkg_dir / "design.yaml"
    data = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    section = {**DIAGRAM, **changes}
    data["diagram"] = {k: v for k, v in section.items() if v is not None}
    manifest.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return load(pkg_dir)


def test_profile_has_the_flat_keys_with_hex_colors(pkg_dir):
    prof = palette.profile(with_diagram(pkg_dir))
    assert prof == {
        "name": "plain-night", "description": "The plain package: night ink on paper.",
        "font_family": 2, "roughness": 1,
        "background": "#FFFFFF", "text": "#14213D", "muted": "#14213D", "line": "#14213D",
        "accents": ["#2B6CB0", "#14213D", "#C3DAF0", "#2B6CB0", "#14213D", "#C3DAF0"],
        "tint": 0.25, "roles": {"primary": 0, "secondary": 1, "before": 5, "after": 4},
    }


def test_optional_keys_fall_back(pkg_dir):
    prof = palette.profile(with_diagram(pkg_dir, name=None, description=None, roughness=None))
    assert prof["name"] == "plain" and "roughness" not in prof and prof["description"]


def test_written_byte_stable_to_the_default_path(pkg_dir):
    pkg = with_diagram(pkg_dir)
    out = palette.write(pkg)
    assert out == pkg.root / "diagram-profiles" / "plain-night.json"
    first = out.read_bytes()
    assert first.endswith(b"}\n") and b'\n  "accents": [' in first
    keys = list(json.loads(first))
    assert keys == sorted(keys)
    palette.write(pkg)
    assert out.read_bytes() == first


def test_galdr_accepts_the_profile(pkg_dir):
    """The diagram skill's own check, when its script is installed here."""
    import importlib.util
    from pathlib import Path
    script = Path.home() / ".local/state/ravnix/galdr-marketplace/plugins/diagram/skills/diagram/scripts/diagram.py"
    if not script.is_file():
        pytest.skip("galdr's diagram skill is not installed")
    spec = importlib.util.spec_from_file_location("galdr_diagram", script)
    mod = importlib.util.module_from_spec(spec)
    import sys
    sys.path.insert(0, str(script.parent))
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(str(script.parent))
    base = json.loads((mod.BUNDLED / f"{mod.DEFAULT_PROFILE}.json").read_text(encoding="utf-8"))
    mod.check_profile(palette.profile(with_diagram(pkg_dir)), base)


@pytest.mark.parametrize("changes, key", [
    ({"text": "nonesuch"}, "diagram.text"),
    ({"background": "nonesuch"}, "diagram.background"),
    ({"accents": ["signal"] * 5 + ["nonesuch"]}, "diagram.accents"),
    ({"accents": ["signal"] * 5}, "diagram.accents"),
    ({"roles": {"primary": 0, "secondary": 1, "before": 6, "after": 4}}, "diagram.roles.before"),
    ({"roles": {"primary": -1, "secondary": 1, "before": 5, "after": 4}}, "diagram.roles.primary"),
    ({"roles": {"primary": 0, "secondary": 1, "before": 5}}, "diagram.roles.after"),
    ({"tint": 1.5}, "diagram.tint"),
    ({"tint": -0.1}, "diagram.tint"),
    ({"tint": True}, "diagram.tint"),
    ({"font_family": "Virgil"}, "diagram.font_family"),
    ({"font_family": 0}, "diagram.font_family"),
    ({"roughness": 3}, "diagram.roughness"),
    ({"name": "Not A Name"}, "diagram.name"),
    ({"muted": None}, "diagram.muted"),
])
def test_refuses_by_key(pkg_dir, changes, key):
    pkg = with_diagram(pkg_dir, **changes)
    with pytest.raises(PackageError, match=key.replace(".", r"\.")):
        palette.profile(pkg)


def test_refuses_a_package_without_the_section(plain):
    with pytest.raises(PackageError, match=r"diagram"):
        palette.profile(plain)


def test_cli_writes_default_and_custom_out(pkg_dir, tmp_path, capsys):
    with_diagram(pkg_dir)
    assert main(["palette", "--package", str(pkg_dir)]) == 0
    default = pkg_dir / "diagram-profiles" / "plain-night.json"
    assert default.is_file() and str(default) in capsys.readouterr().out
    custom = tmp_path / "x" / "p.json"
    assert main(["palette", "--package", str(pkg_dir), "--out", str(custom)]) == 0
    assert custom.read_bytes() == default.read_bytes()


def test_cli_refusal_is_one_line(pkg_dir):
    with_diagram(pkg_dir, tint=2)
    with pytest.raises(SystemExit) as e:
        main(["palette", "--package", str(pkg_dir)])
    assert "diagram.tint" in str(e.value) and "\n" not in str(e.value)


def test_a_missing_tokens_file_is_named_not_blamed_on_a_color(pkg_dir):
    pkg = with_diagram(pkg_dir)
    tokens = yaml.safe_load((pkg_dir / "design.yaml").read_text(encoding="utf-8"))["paths"]["tokens"]
    (pkg_dir / tokens).unlink()
    with pytest.raises(PackageError) as e:
        palette.profile(pkg)
    assert "tokens" in str(e.value) and "do not hold" not in str(e.value)
