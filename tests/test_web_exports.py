"""Every key a web/*.js module puts on window is called from somewhere else in the repo
(another page script, the slides or a test): no exported function without a caller."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
MODULES = ["errmap.js", "qr.js", "class.js", "confid.js", "think.js", "path.js", "glow.js", "similar.js"]


def exported(src):
    """window.Name = { a, b: ..., c } -> ("Name", ["a", "b", "c"]): only top-level keys of the object."""
    m = re.search(r"window\.([A-Za-z]+) = \{", src)
    assert m, "no window.* export"
    i, depth, buf, keys = m.end(), 1, "", []
    while depth:
        ch = src[i]
        if ch in "{([":
            depth += 1
        elif ch in "})]":
            depth -= 1
        if depth == 1 and ch == "," or depth == 0:
            keys.append(re.match(r"\s*([A-Za-z_]\w*)", buf).group(1))
            buf = ""
        elif depth >= 1:
            buf += ch
        i += 1
    return m.group(1), keys


def other_sources(skip):
    files = [p for p in WEB.glob("*.js") if p.name != skip] + list(WEB.glob("*.html"))
    files += [ROOT / "docs" / "pitch" / "slides.html"] + list((ROOT / "tests").glob("*.py"))
    return "\n".join(p.read_text(encoding="utf-8") for p in files if p.name != "test_web_exports.py")


@pytest.mark.parametrize("name", MODULES)
def test_every_export_has_a_caller(name):
    obj, keys = exported((WEB / name).read_text(encoding="utf-8"))
    rest = other_sources(name)
    # window.Name.key, Name.key or a local alias (const EM = window.ErrMap; EM.key)
    names = [obj] + re.findall(rf"(?:const|let|var) (\w+) = window\.{obj}\b", rest)
    for k in keys:
        assert re.search(rf"\b(?:{'|'.join(names)})\.{k}\b", rest), f"{obj}.{k} is not used outside web/{name}"


def test_projector_exports_nothing():
    assert "window.Jol" not in (WEB / "projector.js").read_text(encoding="utf-8")


def test_slides_load_glow_instead_of_copy():
    html = (ROOT / "docs" / "pitch" / "slides.html").read_text(encoding="utf-8")
    assert '<script src="../../web/glow.js"></script>' in html
    assert (ROOT / "docs" / "pitch" / "../../web/glow.js").resolve() == WEB / "glow.js"
    assert "function attach" not in html  # no inline copy of glow.js
    assert html.index("ZHOL_GLOW_MANUAL = true") < html.index("../../web/glow.js") < html.index("ZholGlow.attach(cv[i]")
