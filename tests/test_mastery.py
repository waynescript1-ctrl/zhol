"""«Освоено» по теме и «Цель на сегодня» в тренажёре (web/practice.js): строки ru/kk, разметка и логика.

Логика — отдельный блок без DOM между метками mastery:begin / mastery:end. Его запускаем в node
(скрипт пишем во временный .js файл) с подменёнными данными прогресса и номером дня."""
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

MS_KEYS = ["ms_done", "ms_next", "ms_run", "ms_note", "ms_win", "ms_just", "ms_just_next", "ms_restart",
           "goal_toggle", "goal_line"]


def _dict(lang):
    m = re.search(r"\n    %s: \{\n(.*?)\n    \}," % lang, JS, re.S)
    assert m, lang
    return dict(re.findall(r"^\s+(\w+): '((?:[^'\\]|\\.)*)',$", m.group(1), re.M))


def _block():
    return JS.split("/* mastery:begin")[1].split("/* mastery:end */")[0]


def test_strings_ru_kk():
    ru, kk = _dict("ru"), _dict("kk")
    for k in MS_KEYS:
        assert ru.get(k, "").strip() and kk.get(k, "").strip(), k
        assert ru[k] != kk[k], k
    assert ru["ms_done"] == "Освоено" and kk["ms_done"] == "Меңгерілді"
    assert ru["ms_next"] == "можно идти дальше"
    assert ru["goal_line"] == "Сегодня: {n} из {total} задач"
    for k in ("ms_run", "ms_win", "goal_line"):
        assert "{n}" in ru[k] and "{n}" in kk[k], k
    assert "{topic}" in ru["ms_just_next"] and "{topic}" in kk["ms_just_next"]
    # мягко: без слов о провале, без наград и сравнения с другими
    soft = " ".join(ru[k] for k in MS_KEYS).lower()
    for bad in ("провал", "неудач", "плохо", "награ", "рейтинг", "лучше других", "очк"):
        assert bad not in soft, bad
    soft_kk = " ".join(kk[k] for k in MS_KEYS).lower()
    for bad in ("сәтсіз", "жүлде", "рейтинг"):
        assert bad not in soft_kk, bad


def test_markup():
    setup = re.search(r'<section class="card setup-card".*?</section>', HTML, re.S).group(0)
    assert 'id="goal-on"' in setup and 'type="checkbox"' in setup
    assert 'data-i18n="goal_toggle"' in setup and 'id="goal-line"' in setup
    assert re.search(r'<input type="checkbox" id="goal-on">', setup), "цель по умолчанию выключена"
    task = re.search(r'<section class="card" id="task-card".*?</section>', HTML, re.S).group(0)
    assert 'id="task-ms"' in task and 'id="ms-msg"' in task
    prog = re.search(r'<section class="card" id="progress".*?</section>', HTML, re.S).group(0)
    assert 'data-i18n="ms_note"' in prog and 'id="progress-list"' in prog
    # тетрадь ошибок на месте
    assert HTML.index('id="task-card"') < HTML.index('id="mistakes"') < HTML.index('id="progress"')
    for need in ('id="mk-list"', 'id="mk-review"', 'id="mk-msg"'):
        assert need in HTML, need


def test_wiring_and_storage():
    block = _block()
    assert "Date.now" not in block and "localStorage" not in block and "document" not in block
    main = JS.split("/* mastery:end */")[1]
    assert main.count("Date.now()") == 1  # время — только через now(), как в тетради ошибок
    assert "JolMistakes.dayNum(now())" in main
    # без новой схемы: тот же ключ, новые поля в том же объекте
    assert "const KEY = 'zhol.practice.v1';" in JS
    assert "mastery: state.mastery, goal: state.goal" in main
    assert "M.clean(saved.mastery)" in main and "M.goalClean(saved.goal)" in main
    # серия считается до record(): иначе старые данные посчитают эту же попытку дважды
    chk = main[main.index("async function check("):main.index("function topicOrder")]
    assert chk.index("M.hit(") < chk.index("record(x,")


def test_css():
    for m in re.finditer(r"font-size:\s*([\d.]+)px", CSS):
        assert float(m.group(1)) >= 12, m.group(0)
    part = CSS.split("/* ---------- «Освоено» по теме и цель на сегодня ---------- */")[1]
    for need in (".ms-dot.on", ".ms-chip", ".ms-next-topic", ".goal-toggle", "min-height: 44px"):
        assert need in part, need


NODE = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const block = src.slice(src.indexOf('/* mastery:begin'), src.indexOf('/* mastery:end */'));
const ctx = {}; ctx.globalThis = ctx;
vm.runInNewContext(block, ctx);
const M = ctx.JolMastery;
const out = {};
const R = (topic, tries, solved) => ({ topic, lang: 'ru', tries, first: '1', first_ok: tries === 1 && solved, solved });

// серия: 1-я и 2-я попытки закрашивают кружок, третья верная — нет
let m = {}; const p = {};
const seq = (topic, list) => list.map(([a, ok]) => { const r = M.hit(m, 'c', topic, p, a, ok); return [r.event, r.run, r.done, r.justDone, r.restarted]; });
out.run = seq('A', [[1, true], [1, false], [2, true]]);
out.afterTwo = M.topicState(m, 'c', 'A', p);
// вторая неверная попытка — серия заново, мягко (restarted), третья неверная ничего не меняет
out.miss = seq('A', [[1, false], [2, false], [3, false], [4, true]]);
out.again = seq('A', [[1, true], [2, true], [1, true]]);
out.stored = m;
// освоенная тема остаётся освоенной после новой неудачи
out.keep = seq('A', [[1, false], [2, false]]);
out.keepState = M.topicState(m, 'c', 'A', p);
out.capped = seq('A', [[1, true], [1, true], [1, true], [1, true]]).map((x) => x[1]);
// «можно идти дальше»: первая неосвоенная тема по порядку, пока ничего не освоено — нет
out.nextNone = M.nextTopic({}, 'c', ['A', 'B', 'C'], {});
out.next = M.nextTopic(m, 'c', ['A', 'B', 'C'], {});
out.nextAll = M.nextTopic({ c: { A: { run: 3, done: true }, B: { run: 0, done: true } } }, 'c', ['A', 'B'], {});
out.otherCourse = M.topicState(m, 'x', 'A', {});

// старый прогресс без серии: решённые не позже второй попытки, по теме
const old = { 1: R('A', 1, true), 2: R('A', 2, true), 3: R('A', 4, true), 4: R('B', 1, true), 5: R('A', 1, false), 6: null, 7: 'x' };
out.seedA = M.topicState({}, 'c', 'A', old);
out.seedB = M.topicState({}, 'c', 'B', old);
old[8] = R('A', 1, true);
out.seedDone = M.topicState({}, 'c', 'A', old);
// записанная серия важнее старого прогресса; первая попытка опирается на прогресс до неё
out.entryWins = M.topicState({ c: { A: { run: 1, done: false } } }, 'c', 'A', old);
const m2 = {};
out.fromSeed = M.hit(m2, 'c', 'B', old, 1, true).run;

// битые данные читаются без ошибок
const bad = {};
for (const [name, raw] of Object.entries({ und: undefined, nul: null, str: 'x', arr: [1], num: 5,
  mixed: { c: { A: { run: 9, done: true }, B: { run: -1 }, C: 'x', D: null, E: { run: 1.5, done: 'yes' } }, d: [1], e: 3 } })) {
  try { bad[name] = M.clean(raw); } catch (e) { bad[name] = 'ERR ' + e; }
}
out.bad = bad;
try { out.badProgress = [M.topicState(null, 'c', 'A', null), M.topicState('x', 'c', 'A', [1, 2]), M.nextTopic(null, 'c', [], null)]; }
catch (e) { out.badProgress = 'ERR ' + e; }

// цель на сегодня: выключена по умолчанию, счёт по календарному дню
const g = M.goalClean(undefined);
out.goalDefault = Object.assign({}, g);
out.goalBad = [M.goalClean('x'), M.goalClean({ on: 'yes', day: 1.5, n: -2 }), M.goalClean({ on: true, day: 20000, n: 2 })];
const D = 20432;
M.goalHit(g, D); M.goalHit(g, D);
out.today2 = M.goalToday(g, D);
out.tomorrow0 = M.goalToday(g, D + 1);
M.goalHit(g, D + 1);
out.newDay = [M.goalToday(g, D + 1), M.goalToday(g, D)];
out.GOAL = M.GOAL; out.NEED = M.NEED;
process.stdout.write(JSON.stringify(out));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node не найден")
def test_logic(tmp_path):
    script = tmp_path / "mastery_check.js"
    script.write_text(NODE, encoding="utf-8")
    r = subprocess.run(["node", str(script), str(WEB / "practice.js")], capture_output=True,
                       text=True, encoding="utf-8", timeout=30)
    assert r.returncode == 0, r.stderr
    o = json.loads(r.stdout)
    assert o["NEED"] == 3 and o["GOAL"] == 3
    # [event, run, done, justDone, restarted]
    assert o["run"] == [["win", 1, False, False, False], [None, 1, False, False, False],
                        ["win", 2, False, False, False]]
    assert o["afterTwo"] == {"run": 2, "done": False}
    assert o["miss"] == [[None, 2, False, False, False], ["miss", 0, False, False, True],
                         [None, 0, False, False, False], [None, 0, False, False, False]]
    assert o["again"] == [["win", 1, False, False, False], ["win", 2, False, False, False],
                          ["win", 3, True, True, False]]
    assert o["stored"] == {"c": {"A": {"run": 3, "done": True}}}
    assert o["keep"] == [[None, 3, True, False, False], ["miss", 0, True, False, True]]
    assert o["keepState"] == {"run": 0, "done": True}
    assert o["capped"] == [1, 2, 3, 3]
    assert o["nextNone"] is None and o["next"] == "B" and o["nextAll"] is None
    assert o["otherCourse"] == {"run": 0, "done": False}
    assert o["seedA"] == {"run": 2, "done": False} and o["seedB"] == {"run": 1, "done": False}
    assert o["seedDone"] == {"run": 3, "done": True}
    assert o["entryWins"] == {"run": 1, "done": False}
    assert o["fromSeed"] == 2
    for name in ("und", "nul", "str", "arr", "num"):
        assert o["bad"][name] == {}, name
    assert o["bad"]["mixed"] == {"c": {"A": {"run": 3, "done": True}, "B": {"run": 0, "done": False},
                                       "E": {"run": 0, "done": False}}}
    assert o["badProgress"] == [{"run": 0, "done": False}, {"run": 0, "done": False}, None]
    assert o["goalDefault"] == {"on": False, "day": 0, "n": 0}
    assert o["goalBad"] == [{"on": False, "day": 0, "n": 0}, {"on": False, "day": 0, "n": 0},
                            {"on": True, "day": 20000, "n": 2}]
    assert o["today2"] == 2 and o["tomorrow0"] == 0 and o["newDay"] == [1, 0]
