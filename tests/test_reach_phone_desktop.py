"""Зоны нажатия и досягаемость «Разобрать» в браузере (Playwright, если установлен; иначе пропуск).

1. Широкий экран: у кнопок уверенности под полем ответа реальная зона нажатия (elementFromPoint)
   не меньше 44 px по вертикали и не заходит на поле ответа и на «Подставить пример ошибки».
2. Телефон: после выбора задачи, ответа и режима «С вопросами» кнопка «Разобрать» видна на экране
   (360×640, 360×740, 390×844, 412×915), выбор режима ею не закрыт."""
from __future__ import annotations

import pytest

from tests.test_run_reach import _fe, _open, base_url, browser  # noqa: F401  (фикстуры)

CONF_ZONE = """() => Array.from(document.querySelectorAll('.answer-field .conf-seg button')).map((e) => {
  const b = e.getBoundingClientRect(), x = b.left + b.width / 2;
  let top = null, bot = null;
  for (let y = Math.floor(b.top) - 15; y <= b.bottom + 15; y++) {
    const t = document.elementFromPoint(x, y);
    if (t === e || e.contains(t)) { if (top === null) top = y; bot = y; }
  }
  const inp = document.getElementById('studentAnswer').getBoundingClientRect();
  const ex = document.getElementById('exampleBtn').getBoundingClientRect();
  return { zone: bot - top + 1, top, bot, inputBottom: inp.bottom,
           exampleTop: ex.height ? ex.top : 1e9 };
})"""


@pytest.mark.parametrize("w,h", [(1280, 720), (1366, 768)])
def test_confidence_hit_zone_desktop(base_url, browser, w, h):  # noqa: F811
    pg, errors, _ = _open(browser, base_url, w, h)
    pg.wait_for_timeout(400)
    zones = pg.evaluate(CONF_ZONE)
    pg.close()
    assert len(zones) == 3
    for z in zones:
        assert z["zone"] >= 44, z
        assert z["top"] > z["inputBottom"], z
        assert z["bot"] < z["exampleTop"], z
    assert not errors


RUN_STATE = """() => {
  const r = document.getElementById('runBtn').getBoundingClientRect();
  const s = document.querySelector('.mode-switch').getBoundingClientRect();
  return { runVisible: r.top >= 0 && r.bottom <= innerHeight,
           coversSwitch: r.top < s.bottom && r.bottom > s.top };
}"""


@pytest.mark.parametrize("w,h", [(360, 640), (360, 740), (390, 844), (412, 915)])
def test_run_visible_after_mode_on_phone(base_url, browser, w, h):  # noqa: F811
    pg, errors, _ = _open(browser, base_url, w, h)
    fe = _fe(pg)
    if not fe:
        pg.close()
        pytest.skip("нет задачи Fe₂O₃ в списке")
    pg.select_option("#sampleSelect", fe)
    pg.wait_for_timeout(400)
    pg.fill("#studentAnswer", "35")
    pg.click("[data-mode=socrates]")
    pg.wait_for_timeout(1000)  # плавная прокрутка
    got = pg.evaluate(RUN_STATE)
    pg.close()
    assert got == {"runVisible": True, "coversSwitch": False}
    assert not errors
