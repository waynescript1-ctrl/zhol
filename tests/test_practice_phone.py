"""Тренажёр на телефоне: короткий первый экран, темы прогресса свёрнуты, одна синяя кнопка."""
import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
HTML = (WEB / "practice.html").read_text(encoding="utf-8")
JS = (WEB / "practice.js").read_text(encoding="utf-8")
CSS = (WEB / "practice.css").read_text(encoding="utf-8")


def _section(sec_id):
    m = re.search(r'<section[^>]*id="%s".*?</section>' % sec_id, HTML, re.S)
    assert m, sec_id
    return m.group(0)


def test_topics_folded_into_details():
    prog = _section("progress")
    assert re.search(r'<details class="topics-fold" id="progress-fold">\s*<summary>', prog)
    assert prog.index("<summary>") < prog.index('id="progress-list"') < prog.index("</details>")
    # на широком экране список открыт, на телефоне свёрнут
    assert "matchMedia('(max-width: 720px)')" in JS and "progress-fold').open = true" in JS
    assert ".topics-fold > summary" in CSS and "min-height: 44px" in CSS.split(".topics-fold > summary {")[1].split("}")[0]


def test_name_field_in_report_card():
    # имя нужно для отчёта учителю — поле стоит рядом с кнопкой отчёта, а не перед задачей
    assert 'id="student"' in _section("report")
    setup = re.search(r'<section class="card setup-card".*?</section>', HTML, re.S).group(0)
    assert 'id="student"' not in setup


def test_one_blue_button_by_default():
    # синий — только у главного действия («Проверить»); отчёт — обычная кнопка
    assert re.search(r'<button type="submit" class="primary" id="check"', HTML)
    assert re.search(r'<button type="button" id="export"', HTML)


def test_phone_first_screen_compact():
    phone = CSS.split("@media (max-width: 720px)")[1]
    assert ".page-hero.practice-hero" in phone and "min-height: 0" in phone
    assert ".setup-card h2" in phone


def test_ready_backend_rule_label_matches_main_page():
    """Без модели готовность говорит то же, что главная («ответы по шаблонам»), и прямо — что модель
    не подключена (это предупреждение, а не «готово»: tests/test_poll_ready_polish.py)."""
    ready = (WEB / "ready.js").read_text(encoding="utf-8")
    main = (WEB / "phrases.js").read_text(encoding="utf-8")
    assert 'backendNote: "Без модели: ответы по шаблонам"' in main
    assert 'backendNote: "Модельсіз: жауаптар шаблон бойынша"' in main
    assert "backend_rule: 'Модель не подключена: ответы по шаблонам. Для показа запустите модель.'" in ready
    assert "backend_rule: 'Модель қосылмаған: жауаптар шаблон бойынша. Көрсету үшін модельді іске қосыңыз.'" in ready


def test_skip_hidden_after_correct_answer():
    """После верного ответа «Пропустить задачу» прячется: задача решена, остаётся «Следующая задача».
    syncMain вызывается и при новой задаче (отзыв скрыт) — кнопка возвращается."""
    js = (WEB / "practice.js").read_text(encoding="utf-8")
    fn = js[js.index("function syncMain()"):js.index("function revealHint()")]
    assert "$('skip').hidden = !fb.hidden && !wrong;" in fn
