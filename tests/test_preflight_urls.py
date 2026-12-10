"""Проверка страниц в preflight: пространства имён XML не считаются внешними ссылками."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import preflight  # noqa: E402


def test_xml_namespaces_are_not_external():
    for s in ('xmlns="http://www.w3.org/2000/svg"', "'http://www.w3.org/1999/xlink'",
              "http://www.w3.org/XML/1998/namespace"):
        assert not preflight.EXTERNAL_URL.search(s), s


def test_real_external_urls_caught():
    for s in ('src="https://cdn.example.com/x.js"', "http://www.w3.org/2000/svgevil.com/x",
              "https://www.w3.org/TR/css/", "http://localhostevil.com/a"):
        assert preflight.EXTERNAL_URL.search(s), s
