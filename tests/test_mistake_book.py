"""Тетрадь ошибок в тренажёре (web/practice.js): строки ru/kk, разметка и интервалы повтора.

Логика тетради — отдельный блок без DOM между метками mistakes:begin / mistakes:end.
Его запускаем в node с поддельным localStorage и подставной датой now()."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1] / "web"
JS = (WEB / "practice.js").read_text(encoding="utf-8")
HTML = (WEB / "practice.html").read_text(encoding="utf-8")
CSS = (WEB / "practice.css").read_text(encoding="utf-8")

MK_KEYS = ["nav_mistakes", "mk_eyebrow", "mk_title", "mk_note", "mk_back", "mk_offer", "mk_open",
           "mk_empty", "mk_none_due", "mk_count", "mk_added", "mk_next", "mk_done"]


def _dict(lang):
    m = re.search(r"\n    %s: \{\n(.*?)\n    \}," % lang, JS, re.S)
    assert m, lang
    return dict(re.findall(r"^\s+(\w+): '((?:[^'\\]|\\.)*)',$", m.group(1), re.M))


def test_strings_ru_kk():
    ru, kk = _dict("ru"), _dict("kk")
    for k in MK_KEYS:
        assert ru.get(k, "").strip() and kk.get(k, "").strip(), k
        assert ru[k] != kk[k], k
    assert ru["mk_title"] == "Тетрадь ошибок" and kk["mk_title"] == "Қате дәптері"
    assert ru["mk_back"] == "Вернуться" and kk["mk_back"] == "Қайталау"
    assert ru["mk_offer"] == "Повтори — теперь без подсказок?"
    assert "{n}" in ru["mk_count"] and "{n}" in kk["mk_count"]


def test_markup():
    sec = re.search(r'<section class="card" id="mistakes".*?</section>', HTML, re.S)
    assert sec, "нет карточки тетради"
    sec = sec.group(0)
    for need in ('data-i18n="mk_title"', 'data-i18n="mk_back"', 'data-i18n="mk_offer"',
                 'id="mk-list"', 'id="mk-count"', 'id="mk-none"'):
        assert need in sec, need
    assert '<a href="#mistakes" data-i18n="nav_mistakes">' in HTML
    # карточка — между задачей и прогрессом
    assert HTML.index('id="task-card"') < HTML.index('id="mistakes"') < HTML.index('id="progress"')
    assert 'id="mk-review"' in HTML and 'id="mk-msg"' in HTML


def test_no_network_and_time_through_now():
    assert not re.search(r"https?://", JS + HTML + CSS)
    # дата берётся только через now()
    main = JS.split("/* mistakes:end */")[1]
    assert main.count("Date.now()") == 1 and "function now()" in main
    block = JS.split("/* mistakes:begin")[1].split("/* mistakes:end */")[0]
    assert "Date.now" not in block and "now()" in block
    # тетрадь — в своём ключе рядом с прогрессом, прогресс-ключ не меняется
    assert "const KEY = 'zhol.practice.v1';" in JS and "'zhol.mistakes.v1'" in block


def test_css_sizes():
    for m in re.finditer(r"font-size:\s*([\d.]+)px", CSS):
        assert float(m.group(1)) >= 12, m.group(0)
    phone = CSS.split("/* ---------- Тетрадь ошибок ---------- */")[1]
    assert ".mk-task" in phone and "overflow-wrap: anywhere" in phone
    assert "flex: 1 1 100%" in phone  # кнопка на телефоне во всю ширину строки


NODE = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[1], 'utf8');
const block = src.slice(src.indexOf('/* mistakes:begin'), src.indexOf('/* mistakes:end */'));
const ctx = { globalThis: {} };
ctx.globalThis = ctx;
vm.runInNewContext(block, ctx);
const M = ctx.JolMistakes;
const DAY = 864e5;
function mem(init) { const d = Object.assign({}, init || {}); return { getItem: (k) => (k in d ? d[k] : null), setItem: (k, v) => { d[k] = String(v); }, d }; }
let T = new Date(2026, 11, 10, 19, 30).getTime(); // вечер: «через 1 день» — уже утром следующего дня
const now = () => T;
const out = {};
const task = { id: 't1', topic: 'Дроби', task: '1/2 + 1/3 = ?', language: 'ru', correct_answer: 'нет' };

let s = mem(); let b = M.create(s, now);
b.add('c', task);
const saved = JSON.parse(s.d[M.KEY]).items[0];
out.fields = Object.keys(saved).sort();
out.dueSameDay = b.due('c').length;
T = new Date(2026, 11, 11, 8, 0).getTime();
out.dueNextMorning = b.due('c').length;
out.otherCourse = b.due('x').length;
// повтор с ошибкой — дата ошибки новая, шаг снова 0
b.add('c', task);
out.afterWrongDue = b.due('c').length;
out.afterWrongStep = b.get('c', 't1').step;
T += DAY;
out.passed1 = b.passed('c', 't1');
out.step1 = b.get('c', 't1').step;
out.dueRightAfter = b.due('c').length;
out.passedNotDue = b.passed('c', 't1');
T += DAY; out.dueDay2 = b.due('c').length;
T += DAY; out.dueDay3 = b.due('c').length;
// перечитываем из хранилища: шаг сохранился
b = M.create(s, now);
out.reloadedStep = b.get('c', 't1').step;
out.passed2 = b.passed('c', 't1');
out.leftAfterDone = b.list('c').length;
out.storedAfterDone = JSON.parse(s.d[M.KEY]).items.length;

// битые и старые данные
const bad = {};
for (const [name, raw] of Object.entries({
  broken: '{not json', nul: 'null', arr: '[1,2]', str: '"x"', noItems: '{"v":1}',
  itemsObj: '{"items":{"a":1}}',
  mixed: JSON.stringify({ items: [null, 5, { id: 'a' }, { course: 'c', id: 'ok', at: 1, step: 9 }, { course: 'c', id: 'ok', at: 2 },
    { course: 'c', id: 7, at: 3, step: 1, extra: 'drop' }, { course: 'c', id: 'z', at: 'x' }] }),
})) {
  try { const bb = M.create(mem({ [M.KEY]: raw }), now); bad[name] = bb.list('c').map((x) => [x.id, x.step, Object.keys(x).length]); }
  catch (e) { bad[name] = 'ERR ' + e; }
}
out.bad = bad;
// без хранилища: не падает
const thrower = { getItem() { throw new Error('denied'); }, setItem() { throw new Error('denied'); } };
try { const bb = M.create(thrower, now); bb.add('c', task); out.noStore = bb.list('c').length; } catch (e) { out.noStore = 'ERR ' + e; }
// предел размера
b = M.create(mem(), now);
for (let i = 0; i < 230; i++) b.add('c', { id: 'n' + i, topic: 't', task: 'x' });
out.capped = b.list('c').length;
out.oldestDropped = !b.get('c', 'n0') && !!b.get('c', 'n229');
process.stdout.write(JSON.stringify(out));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node не найден")
def test_intervals_and_migration():
    r = subprocess.run(["node", "-e", NODE, str(WEB / "practice.js")], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout)
    # храним только нужное: тема, текст, дата, шаг (+ пакет и номер задачи для связи)
    assert o["fields"] == ["at", "course", "id", "step", "task", "topic"]
    assert o["dueSameDay"] == 0 and o["dueNextMorning"] == 1 and o["otherCourse"] == 0
    assert o["afterWrongDue"] == 0 and o["afterWrongStep"] == 0
    assert o["passed1"] == "next" and o["step1"] == 1
    assert o["dueRightAfter"] == 0 and o["passedNotDue"] is None
    assert o["dueDay2"] == 0 and o["dueDay3"] == 1  # второй раз — через 3 дня после ошибки
    assert o["reloadedStep"] == 1 and o["passed2"] == "done"
    assert o["leftAfterDone"] == 0 and o["storedAfterDone"] == 0
    for name in ("broken", "nul", "arr", "str", "noItems", "itemsObj"):
        assert o["bad"][name] == [], name
    # дубль и битые записи отброшены, неверный шаг -> 0, число в id -> строка, лишние поля не берём
    assert o["bad"]["mixed"] == [["ok", 0, 6], ["7", 1, 6]]
    assert o["noStore"] == 1
    assert o["capped"] == 200 and o["oldestDropped"]
