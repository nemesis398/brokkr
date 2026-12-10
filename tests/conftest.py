"""The plain fixture package, built once per session from python-pptx's default template."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "fixtures" / "plain"))
import build  # noqa: E402

from brokkr import deck  # noqa: E402
from brokkr.package import load  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def plain(tmp_path_factory):
    """Every test builds with the plain package; returns it."""
    pkg = load(build.build(tmp_path_factory.mktemp("plain")))
    deck.use(pkg)
    yield pkg
    deck.use(None)
