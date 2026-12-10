#!/usr/bin/env python3
"""Переснять 12 скриншотов docs/img/*.png одной командой.

Нужен запущенный сервис (для кадров без модели достаточно бэкенда rule):
  TUTOR_BACKEND=rule python -m uvicorn app.server:app --port 8198
  python docs/demo/record/shoot_docs.py [--url http://127.0.0.1:8198] [--only site-desktop-ru,teacher]

Профиль вымышленный (имя «Айгерім», класс «10 А»), пауза «Подумай» снята. Всё на экране приходит от сервиса:
скрипт нажимает кнопки и вводит тексты, подписей и ответов не добавляет. На rule в кадре плашка «Без модели».
Нужен Playwright (chromium). PNG пережимаются без потерь (PIL optimize), если PIL есть и файл от этого
становится меньше; без PIL скрипт об этом пишет.
"""
from __future__ import annotations

import argparse
import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[2] / "img"


def new_ctx(pw, w, h, scale, theme, lang, mobile=False):
    b = pw.chromium.launch()
    c = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=scale,
                      locale="ru-RU" if lang == "ru" else "kk-KZ", is_mobile=mobile, has_touch=mobile)
    c.add_init_script(f"try{{localStorage.setItem('tutor.theme','{theme}')}}catch(e){{}}")
    return b, c


def set_ui(c, lang):
    """Язык интерфейса без анкеты (тренажёр, «Вопрос классу»)."""
    c.add_init_script(f"try{{localStorage.setItem('tutor.ui',JSON.stringify('{lang}'))}}catch(e){{}}")


def onboard(c, base, lang):
    p = c.new_page()
    p.goto(base + "/")
    p.wait_for_selector("#onboarding[open]")
    p.locator(f'#onboarding .ob-lang [data-lang="{lang}"]').click()
    p.fill("#obName", "Айгерім")
    p.fill("#obGroup", "10 А")
    p.locator("#obThink").set_checked(False)
    p.click("#obSubmit")
    p.wait_for_selector("#onboarding", state="hidden")
    sw = p.locator(f'.top [data-lang="{lang}"]').first
    if sw.is_visible():
        sw.click()
    p.wait_for_timeout(400)
    return p


def clean(p):
    """Убрать фокус-кольца и курсор из кадра."""
    p.mouse.move(0, 0)
    p.evaluate("document.activeElement && document.activeElement.blur && document.activeElement.blur()")
    p.wait_for_timeout(500)


def save(p, name, element=None, **kw):
    """Кадр страницы или одного блока (element — CSS-селектор)."""
    clean(p)
    path = OUT / name
    if element:
        p.locator(element).screenshot(path=str(path), **kw)
    else:
        p.screenshot(path=str(path), **kw)
    try:  # пережатый файл оставляем, только если он меньше снятого Chromium
        from PIL import Image
        tmp = path.with_suffix(".opt.png")
        Image.open(path).save(tmp, optimize=True)
        if tmp.stat().st_size < path.stat().st_size:
            tmp.replace(path)
        else:
            tmp.unlink()
    except ImportError:
        print("  PIL нет: PNG не пережат")
    print("OK", name, path.stat().st_size // 1024, "КБ")


def solve_to_hint(p, sample, lang, thought):
    """Задача, «С вопросами», пример ошибки → «Разобрать» → подсказка → «Моя мысль» → ещё подсказка."""
    p.select_option("#sampleSelect", sample)
    p.locator('[data-mode="socrates"]').first.click()
    p.click("#exampleBtn")
    p.click("#runBtn")
    p.wait_for_selector(".tail .next")
    p.click(".tail .next")
    p.wait_for_timeout(500)
    p.locator(".thought-more summary").click()
    p.fill("[id^=thought-]", thought)
    p.locator(".thought-more button").last.click()
    p.wait_for_timeout(700)
    p.click(".tail .next")
    p.wait_for_timeout(900)
    # как в прежних кадрах: ответ ученика у верхнего края листа
    p.evaluate("""() => {
      const el = [...document.querySelectorAll('#dialog *')].find(e => e.children.length === 0
        && /пример ошибки|қате мысалы/.test(e.textContent));
      if (el) el.scrollIntoView({block: 'start'});
    }""")
    p.wait_for_timeout(400)


def site_desktop(pw, base, lang):
    b, c = new_ctx(pw, 1280, 720, 1, "dark", lang)
    p = onboard(c, base, lang)
    if lang == "ru":
        solve_to_hint(p, "63", lang, "Кажется, я перепутал знак")
    else:
        solve_to_hint(p, "9", lang, "Менің ойымша, таңбаны шатастырдым")
    save(p, f"site-desktop-{lang}.png")
    b.close()


def site_mobile(pw, base, lang):
    b, c = new_ctx(pw, 390, 844, 2, "dark", lang, mobile=True)
    p = onboard(c, base, lang)
    solve_to_hint(p, "63" if lang == "ru" else "9", lang,
                  "Кажется, я перепутал знак" if lang == "ru" else "Менің ойымша, таңбаны шатастырдым")
    p.evaluate("window.scrollBy(0, -70)")
    p.wait_for_timeout(300)
    save(p, f"site-mobile-{lang}.png")
    b.close()


def tour(pw, base, lang):
    b, c = new_ctx(pw, 1280, 720, 1, "dark", lang)
    p = c.new_page()
    p.goto(base + "/?tour=1")
    p.wait_for_selector(".zt-cover")
    p.wait_for_timeout(500)
    target = "Подсказка 2 / 2" if lang == "ru" else "Кеңес 2 / 2"
    if lang == "kk":  # задача 2: клавиша «2» ведёт к ней
        p.keyboard.press("Space")
        p.keyboard.press("2")
    else:
        p.keyboard.press("Space")
    for _ in range(12):
        p.wait_for_function("!document.querySelector('[aria-busy=\"true\"]')", timeout=60000)
        p.wait_for_timeout(400)
        if target in p.inner_text(".zt-root"):
            break
        p.keyboard.press("Space")
    else:
        raise SystemExit("не дошли до экрана " + target)
    save(p, f"tour-desktop-{lang}.png")
    b.close()


def practice(pw, base):
    """«Цель на сегодня», кружки темы, неверный ответ → строка о тетради ошибок и первая подсказка."""
    b, c = new_ctx(pw, 1180, 1160, 1, "dark", "ru")
    onboard(c, base, "ru")
    p = c.new_page()
    p.goto(base + "/web/practice.html")
    p.wait_for_selector("#task-box:not([hidden])")
    p.check("#goal-on")
    p.fill("#answer", "100000")
    p.click("#check")
    p.wait_for_selector("#feedback:not([hidden])")
    p.wait_for_timeout(600)
    # кнопки под разбором целиком в кадре
    p.evaluate("document.querySelector('#feedback').scrollIntoView({block: 'end'})")
    save(p, "practice.png")
    b.close()


def practice_mistakes(pw, base):
    """Тетрадь ошибок на следующий день: две задачи с неверным ответом в списке «Вернуться»."""
    b, c = new_ctx(pw, 1180, 900, 1, "dark", "ru")
    set_ui(c, "ru")
    p = c.new_page()
    p.goto(base + "/web/practice.html")
    for wrong in ("100000", "7"):
        p.wait_for_selector("#task-box:not([hidden])")
        p.fill("#answer", wrong)
        p.click("#check")
        p.wait_for_selector("#feedback:not([hidden])")
        p.click("#next-task")
        p.wait_for_timeout(500)
    # повтор через 1 день: новая вкладка, часы браузера на сутки вперёд
    q = c.new_page()
    q.clock.set_system_time(datetime.datetime.now() + datetime.timedelta(days=1, hours=1))
    q.goto(base + "/web/practice.html")
    q.wait_for_selector("#mk-due:not([hidden])")
    q.wait_for_timeout(600)
    save(q, "practice-mistakes.png", element="#mistakes")
    b.close()


def poll(pw, base):
    """«Вопрос классу» на экране класса: четыре варианта, руки посчитаны клавишами 1–3."""
    b, c = new_ctx(pw, 1280, 760, 1, "dark", "ru")
    set_ui(c, "ru")
    p = c.new_page()
    p.goto(base + "/web/poll.html")
    p.wait_for_selector("#editView")
    p.fill("#question", "Сколько будет 2³ · 2²?")
    p.click("#addOpt")
    p.click("#addOpt")
    for i, text in enumerate(("32", "64", "10", "16")):
        p.locator("#optList .poll-opt input.poll-input").nth(i).fill(text)
    p.locator(".poll-typical input").nth(1).check()  # пометка только для учителя, классу не видна
    p.click("#showBtn")
    p.wait_for_selector("#showView:not([hidden])")
    for key in "1" * 17 + "2" * 7 + "3":
        p.keyboard.press(key)
    p.wait_for_timeout(600)
    save(p, "poll.png")
    b.close()


def teacher(pw, base):
    b, c = new_ctx(pw, 1280, 900, 1, "dark", "ru")
    p = c.new_page()
    p.emulate_media(reduced_motion="reduce")  # статичное облако: кадр не зависит от момента съёмки
    p.goto(base + "/web/teacher.html")
    p.locator('[data-lang="ru"]:visible').first.click()
    p.click("#demo")
    p.wait_for_selector("#report:not([hidden])")
    p.wait_for_timeout(1500)
    # кадр — сводка по примеру класса (куда кабинет сам прокручивает после проверки), а не пустая загрузка
    p.evaluate("""() => { const r = document.querySelector('#report');
      const top = r.getBoundingClientRect().top + window.scrollY;
      const head = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--sticky-top')) || 120;
      window.scrollTo(0, Math.max(0, top - head - 12)); }""")
    p.wait_for_timeout(400)
    save(p, "teacher.png")
    b.close()


def lesson(pw, base):
    """Два кадра из одного занятия: similar-task-ru и lesson-path-ru (светлая тема)."""
    b, c = new_ctx(pw, 1280, 720, 1, "light", "ru")
    p = onboard(c, base, "ru")
    p.select_option("#sampleSelect", "56")
    p.locator('[data-mode="socrates"]').first.click()
    p.fill("#studentAnswer", "35")
    p.click("#runBtn")
    p.wait_for_selector(".tail .next")
    p.click(".tail .next")
    p.wait_for_timeout(500)
    p.click(".tail .next")
    p.wait_for_timeout(500)
    p.fill(".tail.retry-entry form.retry input", "70")
    p.keyboard.press("Enter")
    p.wait_for_selector(".takeaway-entry textarea")
    p.fill(".takeaway-entry textarea", "Массовая доля Fe = 2·56/160, у меня вышло 70")
    p.click(".takeaway-entry button[type=submit]")
    p.wait_for_timeout(900)
    save(p, "similar-task-ru.png")
    # второй шаг занятия: «Закрепить: похожая задача» → верный ответ → «Итог занятия»
    p.get_by_role("button", name="Закрепить: похожая задача").click()
    p.wait_for_timeout(800)
    # верный ответ с первой попытки (H₃PO₄: 4·16/98 ≈ 65,3 %) → итог занятия
    p.fill("#studentAnswer", "65,3")
    p.click("#runBtn")
    p.wait_for_selector("#waiting", state="detached")
    p.wait_for_timeout(1200)
    p.click("#lessonBtn")
    p.wait_for_selector("#lessonView:not([hidden])")
    p.wait_for_timeout(1200)
    save(p, "lesson-path-ru.png")
    b.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8198")
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    only = set(filter(None, a.only.split(",")))
    jobs = {
        "site-desktop-ru": lambda pw: site_desktop(pw, a.url, "ru"),
        "site-desktop-kk": lambda pw: site_desktop(pw, a.url, "kk"),
        "site-mobile-ru": lambda pw: site_mobile(pw, a.url, "ru"),
        "site-mobile-kk": lambda pw: site_mobile(pw, a.url, "kk"),
        "tour-desktop-ru": lambda pw: tour(pw, a.url, "ru"),
        "tour-desktop-kk": lambda pw: tour(pw, a.url, "kk"),
        "practice": lambda pw: practice(pw, a.url),
        "practice-mistakes": lambda pw: practice_mistakes(pw, a.url),
        "poll": lambda pw: poll(pw, a.url),
        "teacher": lambda pw: teacher(pw, a.url),
        "similar-task-ru": lambda pw: lesson(pw, a.url),  # заодно снимает lesson-path-ru
        "lesson-path-ru": lambda pw: lesson(pw, a.url),
    }
    run = [k for k in jobs if not only or k in only]
    if "similar-task-ru" in run and "lesson-path-ru" in run:
        run.remove("lesson-path-ru")  # одно занятие даёт оба кадра
    with sync_playwright() as pw:
        for k in run:
            jobs[k](pw)


if __name__ == "__main__":
    main()
