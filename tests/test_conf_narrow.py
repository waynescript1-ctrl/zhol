"""Кнопки «Насколько уверен?» на узком телефоне (320–359 px) — столбиком: kk-слова не рвутся посередине."""
import re
from pathlib import Path

CSS = (Path(__file__).resolve().parents[1] / "web" / "confid.css").read_text(encoding="utf-8")


def test_narrow_phone_stacks_confidence_buttons():
    m = re.search(r"@media \(max-width: 359px\) \{(.*?)\n\}", CSS, re.S)
    assert m, "нет правила для узкого телефона"
    body = m.group(1)
    assert ".conf-seg { flex-direction: column; }" in body
    assert ".conf-seg button + button { margin-left: 0; margin-top: -1px; }" in body
