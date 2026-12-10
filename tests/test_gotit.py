"""Главная страница ученика: «Получилось!» и счёт задач темы, мягкая подпись разбора,
подсказки режима «С вопросами» по одной, язык одним нажатием на телефоне."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from _node import run_node

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
APP = (WEB / "app.js").read_text(encoding="utf-8")
PHRASES = (WEB / "phrases.js").read_text(encoding="utf-8")
INDEX = (WEB / "index.html").read_text(encoding="utf-8")
CSS = (WEB / "style.css").read_text(encoding="utf-8")
NODE = shutil.which("node")

# phrases.js в node: строки интерфейса и фраз репетитора, функции вызываются с примерами
DUMP = r"""
const window = {};
%s
const call = (v) => (typeof v === "function" ? v("Тема", 2) : v);
const ui = {};
for (const lang of ["ru", "kk"]) {
  ui[lang] = {};
  for (const [k, v] of Object.entries(window.UI[lang])) {
    if (typeof v === "string" || typeof v === "function") ui[lang][k] = String(call(v));
  }
}
const tone = {};
for (const lang of ["ru", "kk"]) {
  tone[lang] = {};
  for (const t of ["dos", "ustaz", "short"]) {
    tone[lang][t] = {};
    for (const [k, v] of Object.entries(window.TONE[lang][t])) if (v) tone[lang][t][k] = String(call(v));
  }
}
process.stdout.write(JSON.stringify({ ui, tone }));
"""


@pytest.fixture(scope="module")
def strings():
    if not NODE:
        pytest.skip("node не найден")
    out = run_node(NODE, DUMP % PHRASES)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_got_it_strings_ru_kk(strings):
    assert strings["ui"]["ru"]["gotIt"] == "Получилось!"
    assert strings["ui"]["kk"]["gotIt"] == "Шықты!"
    ru, kk = strings["ui"]["ru"]["topicSolved"], strings["ui"]["kk"]["topicSolved"]
    assert "«Тема»" in ru and ru.endswith("2") and "занятии" in ru
    assert "«Тема»" in kk and kk.endswith("2") and "сабақта" in kk
    for s in (ru, kk):   # только счёт решённых задач: без процентов и оценок
        assert "%" not in s and not re.search(r"молодец|умница|жарайсың|керемет", s, re.I)
    assert strings["ui"]["ru"]["langQuick"] and strings["ui"]["kk"]["langQuick"]


def test_no_harsh_verdict_in_student_strings(strings):
    harsh = re.compile(r"неверно|дұрыс емес", re.I)
    for lang in ("ru", "kk"):
        for t, phrases in strings["tone"][lang].items():
            for k, v in phrases.items():
                assert not harsh.search(v), (lang, t, k, v)
        for k in ("gotIt", "topicSolved", "errEmpty", "studentSaid"):
            assert not harsh.search(strings["ui"][lang][k]), (lang, k)
    visible = re.sub(r"<script.*?</script>|<!--.*?-->|<[^>]+>", " ", INDEX, flags=re.S)
    assert "Неверно" not in visible and "неверно" not in visible


def test_diag_intro_is_soft(strings):
    ru, kk = strings["tone"]["ru"], strings["tone"]["kk"]
    assert "разбер" in ru["ustaz"]["diagIntro"].lower() and "разбер" in ru["short"]["diagIntro"].lower()
    assert "талда" in kk["ustaz"]["diagIntro"].lower() and "талда" in kk["short"]["diagIntro"].lower()
    for lang in ("ru", "kk"):
        for t in ("dos", "ustaz", "short"):
            assert not re.match(r"(ошибка|қате)\b", strings["tone"][lang][t]["diagIntro"], re.I)


def test_verdict_lead_softened_in_app():
    """Подводка-вердикт модели («Ответ неверный:») на листе заменяется мягкой подводкой тона."""
    if not NODE:
        pytest.skip("node не найден")
    m = re.search(r"const VERDICT_LEAD = (/.*?/iu);", APP)
    assert m
    src = "const re = %s;\n" % m.group(1) + r"""
const soft = (d) => { const rest = d.replace(re, ""); return rest.trim() ? rest : d; };
process.stdout.write(JSON.stringify([
  soft("Ответ неверный: в одном из шагов решения есть ошибка."),
  soft("Жауабың дұрыс емес: шешудің бір қадамында қате бар."),
  soft("Неверно."),
  soft("Смотри: здесь знак."),
]));
"""
    out = run_node(NODE, src)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == ["в одном из шагов решения есть ошибка.", "шешудің бір қадамында қате бар.",
                                      "Неверно.", "Смотри: здесь знак."]
    assert "softDiag(r.data.diagnosis)" in APP


def test_got_it_only_where_answer_is_checked():
    turn = re.search(r"function renderTurn\(.*?\n  \}", APP, re.S).group(0)
    # «Получилось!» — только внутри ветки r.correct (ответ сверен сервисом)
    branch = turn[turn.index("if (r.correct) {"):turn.index("if (!r.data)")]
    assert "L.gotIt" in branch and turn.count("L.gotIt") == 1
    assert "topicProgress(x, lang)" in branch
    prog = re.search(r"function topicProgress\(.*?\n  \}", APP, re.S).group(0)
    assert "isSolved(y)" in prog and "if (!x.topic) return null" in prog
    # ответ на проверочный вопрос кодом не проверяется — у него нет «Получилось!»
    reply = re.search(r'case "reply":.*?break;', APP, re.S).group(0)
    assert "gotIt" not in reply


def test_socratic_hints_one_at_a_time():
    hint = re.search(r"function renderHint\(.*?\n  \}", APP, re.S).group(0)
    assert "sheet.revealed += 1" in hint and "sheet.list.append(li)" in hint
    assert hint.count(".append(li)") == 1 and "steps.forEach" not in hint
    soc = re.search(r"function socControls\(.*?\n  \}", APP, re.S).group(0)
    assert 'addEvent({ k: "hint" })' in soc and "p.next" in soc
    assert re.search(r'case "hint": renderHint\(\); break;', APP)


def test_lang_quick_one_tap_on_phone():
    assert 'id="langQuick"' in INDEX
    assert '$("langQuick").addEventListener("click"' in APP
    phone = CSS[CSS.index(".lang-quick { display: none; }"):]
    rule = re.search(r"\.top \.lang-quick \{(.*?)\}", phone, re.S).group(1)
    assert "height: 44px" in rule and "min-width: 48px" in rule and "font-size: 14px" in rule
