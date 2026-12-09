#!/usr/bin/env python3
"""Запись демо-видео репетитора «Жол»: Playwright пишет окно 1280×720, ffmpeg делает mp4 и GIF.

В ролик попадает только то, что реально отвечает запущенный сервис: скрипт нажимает
кнопки на странице и ждёт настоящий ответ POST /demo/tutor (или /tutor). Подписей,
цифр и подставных ответов скрипт не добавляет.

Режимы:
  page — главная страница: язык интерфейса, режим «Объяснить», пример задачи из списка,
         ответ ученика вводится с клавиатуры, кнопка разбора, ожидание ответа, шаги.
  tour — /?tour=1: показ листается пробелом; после каждого нажатия скрипт ждёт, пока
         закончатся запросы к сервису, исчезнет индикатор «думает» и текст перестанет меняться.

Примеры:
  python docs/demo/record/record_demo.py --url http://127.0.0.1:8000 --mode page --lang ru
  python docs/demo/record/record_demo.py --mode page --lang kk,ru --require-model
  python docs/demo/record/record_demo.py --mode tour --pause 3 --require-model
  python docs/demo/record/record_demo.py --recut --mode page --lang ru --gif-start 4 --gif-len 22

Результат в --out-dir: <имя>.mp4, <имя>.gif, <имя>.raw.webm (исходник Playwright)
и <имя>.timeline.json (метки времени и полученные от сервиса ответы).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

VIEW_W, VIEW_H = 1280, 720
RESPONSE_TIMEOUT = 30.0          # сек на ответ сервиса (меняется --timeout)
GIF_MAX_BYTES = 8 * 1024 * 1024
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}
TUTOR_PATH = re.compile(r"/(demo/)?tutor/?$")

# Индикаторы «репетитор думает». Если новый дизайн использует другой — добавьте сюда
# или передайте --busy-selector.
BUSY_SELECTORS = [
    '[aria-busy="true"]', "[data-thinking]", '[data-state="thinking"]',
    ".thinking", ".is-thinking", ".typing", ".loading", ".spinner",
]

# Видимый курсор: Playwright не рисует указатель мыши в видео.
CURSOR_JS = r"""
(() => {
  const add = () => {
    if (document.getElementById('__rec_cursor')) return;
    const c = document.createElement('div');
    c.id = '__rec_cursor';
    c.setAttribute('aria-hidden', 'true');
    c.style.cssText = 'position:fixed;left:0;top:0;width:22px;height:22px;margin:-11px 0 0 -11px;'
      + 'border-radius:50%;background:rgba(30,30,30,.28);border:2px solid rgba(255,255,255,.95);'
      + 'box-shadow:0 0 0 1px rgba(0,0,0,.45);pointer-events:none;z-index:2147483647;'
      + 'transform:translate(-200px,-200px);transition:background .12s';
    document.documentElement.appendChild(c);
    addEventListener('mousemove', (e) => {
      // (0, 0) — «припаркованный» курсор: прячем, чтобы не закрывал текст
      c.style.opacity = e.clientX <= 1 && e.clientY <= 1 ? '0' : '1';
      c.style.transform = `translate(${e.clientX}px,${e.clientY}px)`;
    }, true);
    addEventListener('mousedown', () => { c.style.background = 'rgba(200,40,40,.55)'; }, true);
    addEventListener('mouseup', () => { c.style.background = 'rgba(30,30,30,.28)'; }, true);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', add);
  else add();
})();
"""


class RecordError(Exception):
    """Понятная ошибка сценария: печатается без трассировки."""


def log(msg: str) -> None:
    print(msg, flush=True)


def fmt_s(x: float) -> str:
    return f"{x:.1f}".replace(".", ",") + " с"


def fmt_mb(n: int) -> str:
    return f"{n / 1024 / 1024:.1f}".replace(".", ",") + " МБ"


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


# --------------------------------------------------------------------------- сервис

def http_json(url: str, body: dict | None = None, timeout: float = 5.0):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=timeout) as res:  # noqa: S310 — только локальный сервис
        return json.loads(res.read().decode())


def http_status(url: str, timeout: float = 5.0) -> int:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as res:  # noqa: S310
            return res.status
    except urllib.error.HTTPError as e:
        return e.code
    except OSError:
        return 0


def preflight(base: str, require_model: bool) -> str:
    """Сервис жив? Какой бэкенд? Возвращает имя бэкенда ('?' если не узнали)."""
    try:
        http_json(base + "/health")
    except (OSError, ValueError) as e:
        raise RecordError(
            f"Сервис {base} не отвечает на /health ({e}).\n"
            "  Запустите его: make docker-run (модель) или make serve (без модели) и повторите.")
    try:
        backend = str(http_json(base + "/demo/info").get("backend", "?"))
    except (OSError, ValueError):
        backend = "?"
    if backend == "rule":
        msg = ("сервис отвечает шаблонами (TUTOR_BACKEND=rule), а не моделью. "
               "Для финальных роликов запустите образ с моделью (make docker-run).")
        if require_model:
            raise RecordError("--require-model: " + msg)
        log("ВНИМАНИЕ: " + msg)
    elif backend == "?" and require_model:
        raise RecordError("--require-model: не удалось узнать бэкенд через /demo/info.")
    return backend


# --------------------------------------------------------------------------- поиск элементов

class Finder:
    """Ищет видимый элемент по списку кандидатов; --sel NAME=CSS ставит свой кандидат первым."""

    def __init__(self, page, overrides: dict[str, str]):
        self.page = page
        self.overrides = overrides

    def find(self, name: str, what: str, candidates: list, timeout: float = 8.0, required: bool = True):
        if name in self.overrides:
            css = self.overrides[name]
            candidates = [(f"--sel {name}={css}", self.page.locator(css))] + candidates
        deadline = time.monotonic() + timeout
        while True:
            for _desc, loc in candidates:
                try:
                    n = min(loc.count(), 10)
                    for i in range(n):
                        item = loc.nth(i)
                        if item.is_visible():
                            return item
                except Exception:  # noqa: BLE001 — кандидат не подошёл, пробуем следующий
                    pass
            if time.monotonic() > deadline:
                break
            self.page.wait_for_timeout(200)
        tried = "; ".join(desc for desc, _ in candidates)
        msg = (f"на странице не найден элемент «{what}».\n  Пробовал: {tried}.\n"
               f"  Если дизайн изменился, передайте свой селектор: --sel {name}=CSS "
               f"или поправьте кандидатов в {Path(__file__).name}.")
        if required:
            raise RecordError(msg)
        log("ВНИМАНИЕ: " + msg)
        return None


def glide_click(page, loc, cursor: bool) -> None:
    """Плавно ведёт мышь к элементу и кликает (чтобы в видео было видно, куда нажали)."""
    loc.scroll_into_view_if_needed()
    box = loc.bounding_box()
    if cursor and box:
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=25)
        page.wait_for_timeout(250)
    loc.click()


def park_cursor(page, cursor: bool) -> None:
    """Уводит курсор в угол, там он скрывается и не закрывает ответ."""
    if cursor:
        page.mouse.move(0, 0, steps=20)


def dismiss_modal(page, name: str, slow: bool) -> None:
    """Окно знакомства при первом входе: ввести имя в первое пустое поле и закрыть.

    Трогаем только модальное окно с пустым текстовым полем (анкета); окно без полей —
    например, сам показ /?tour=1 — не трогаем."""
    modal = page.locator('dialog[open], [role="dialog"][aria-modal="true"]')
    try:
        modal.first.wait_for(state="visible", timeout=1500)
    except Exception:  # noqa: BLE001 — окна нет, и хорошо
        return
    for _ in range(5):
        box = modal.first
        if not box.is_visible():
            return
        inputs = box.locator('input[type="text"], input:not([type])')
        empty = [inputs.nth(i) for i in range(inputs.count())
                 if inputs.nth(i).is_visible() and not inputs.nth(i).input_value()]
        if not empty:
            return
        empty[0].click()
        if slow:
            empty[0].press_sequentially(name, delay=110)
        else:
            empty[0].fill(name)
        btn = box.locator('button[type="submit"]')
        if not btn.count():
            btn = box.locator("button")
        btn.last.click()
        page.wait_for_timeout(500)
    if modal.first.is_visible():
        raise RecordError("не удалось закрыть окно знакомства при первом входе (dialog): "
                          "после 5 попыток оно всё ещё открыто.")


# --------------------------------------------------------------------------- ожидание ответа

class NetTracker:
    """Считает запросы страницы: незавершённые POST к сервису и попытки уйти наружу."""

    def __init__(self, allowed_hosts: set[str]):
        self.allowed = allowed_hosts
        self.pending: set = set()
        self.local = 0
        self.blocked: list[str] = []
        self.responses: list[dict] = []

    def route(self, route):
        url = route.request.url
        p = urlparse(url)
        if p.scheme in ("data", "blob", "about"):
            return route.continue_()
        if (p.hostname or "") in self.allowed:
            self.local += 1
            return route.continue_()
        self.blocked.append(url)
        return route.abort()

    def on_request(self, req):
        if req.method == "POST":
            self.pending.add(req)

    def on_done(self, req):
        self.pending.discard(req)

    def on_response(self, res):
        if res.request.method == "POST" and TUTOR_PATH.search(urlparse(res.url).path):
            try:
                body = res.json()
            except Exception:  # noqa: BLE001
                body = None
            self.responses.append({"path": urlparse(res.url).path, "status": res.status, "body": body})


def wait_settled(page, net: NetTracker, busy_selectors: list[str], what: str) -> None:
    """Ждёт: запросы к сервису завершились, индикатор «думает» исчез, текст перестал меняться."""
    deadline = time.monotonic() + RESPONSE_TIMEOUT
    while net.pending:
        if time.monotonic() > deadline:
            paths = ", ".join(sorted({urlparse(r.url).path for r in net.pending}))
            raise RecordError(f"{what}: сервис не ответил за {RESPONSE_TIMEOUT:.0f} с (ждём {paths}).")
        page.wait_for_timeout(100)
    sel = ", ".join(busy_selectors)
    busy_js = """(sel) => [...document.querySelectorAll(sel)].some(
        (n) => n.id !== '__rec_cursor' && n.getClientRects().length > 0
               && getComputedStyle(n).visibility !== 'hidden')"""
    while page.evaluate(busy_js, sel):
        if time.monotonic() > deadline:
            raise RecordError(f"{what}: индикатор «думает» ({sel}) не исчез за {RESPONSE_TIMEOUT:.0f} с.")
        page.wait_for_timeout(100)
    # текст перестал меняться 0,8 с подряд (анимация печати и т. п.), не дольше 15 с
    stable_since, last = time.monotonic(), None
    cap = time.monotonic() + 15
    while time.monotonic() < cap:
        cur = page.evaluate("() => document.body ? document.body.innerText : ''")
        if cur != last:
            last, stable_since = cur, time.monotonic()
        elif time.monotonic() - stable_since >= 0.8:
            return
        page.wait_for_timeout(100)


def open_page(page, url: str) -> None:
    """Открывает страницу и ждёт тишины в сети (не дольше 5 с: вдруг страница что-то опрашивает)."""
    page.goto(url, wait_until="load")
    try:
        page.wait_for_load_state("networkidle", timeout=5000)
    except Exception:  # noqa: BLE001
        pass


def wait_text(page, text: str, timeout: float) -> bool:
    snippet = norm(text)[:40]
    if not snippet:
        return True
    try:
        page.wait_for_function(
            "(s) => document.body && document.body.innerText.replace(/\\s+/g, ' ').includes(s)",
            arg=snippet, timeout=timeout * 1000)
        return True
    except Exception:  # noqa: BLE001
        return False


# --------------------------------------------------------------------------- сценарии

def scenario_page(page, args, base, net, finder: Finder, mark, samples: list[dict], langs: list[str]):
    log(f"→ открываю {base}/")
    open_page(page, base + "/")
    if args.show_onboarding:
        mark("start")
    dismiss_modal(page, args.name, slow=args.show_onboarding)
    page.wait_for_timeout(300)

    results = []
    for i, lang in enumerate(langs):
        sample = pick_sample(samples, lang, args.sample_id[i] if i < len(args.sample_id) else None)
        answer = args.answer or sample["student_answer"]
        log(f"→ [{lang}] задача #{sample['id']}: {sample['task'][:60]}")

        btn = finder.find("lang", f"переключатель языка {lang}", [
            (f'[data-lang="{lang}"]', page.locator(f'[data-lang="{lang}"]')),
            ("кнопка ҚАЗ/РУС", page.get_by_role("button", name=re.compile(
                r"^\s*(ҚАЗ|Қаз|KZ|KK)\s*$" if lang == "kk" else r"^\s*(РУС|Рус|RU)\s*$"))),
        ], timeout=3, required=False)
        if i == 0:
            if btn:
                btn.click()
            page.wait_for_timeout(400)
        mode_btn = finder.find("mode", "режим «Объяснить»", [
            ('[data-mode="explain"]', page.locator('[data-mode="explain"]')),
            ("radio «Объяснить/Түсіндір»", page.get_by_role("radio", name=re.compile(r"Объяснить|Түсіндір"))),
            ("tab «Объяснить/Түсіндір»", page.get_by_role("tab", name=re.compile(r"Объяснить|Түсіндір"))),
        ], timeout=3, required=False)
        if i == 0:
            if mode_btn and (mode_btn.get_attribute("aria-checked") or mode_btn.get_attribute("aria-pressed")) != "true":
                mode_btn.click()
            park_cursor(page, args.cursor)
            page.wait_for_timeout(500)
            if not args.show_onboarding:
                mark("start")
            page.wait_for_timeout(int(args.pause * 1000))
        else:
            # второй язык показываем в кадре: переключаем интерфейс мышью
            if btn:
                glide_click(page, btn, args.cursor)
                page.wait_for_timeout(int(args.pause * 1000))

        task_snip = norm(sample["task"])[:40]
        sel = finder.find("sample", "выбор задачи из списка", [
            (f'select:has(option[value="{sample["id"]}"])',
             page.locator(f'select:has(option[value="{sample["id"]}"])')),
            (f'элемент с текстом задачи «{task_snip}»', page.get_by_text(task_snip)),
        ])
        if sel.evaluate("n => n.tagName") == "SELECT":
            # нативный выпадающий список в видео не виден: подводим курсор и выбираем значение
            if args.cursor:
                box = sel.bounding_box()
                if box:
                    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=25)
            sel.select_option(value=sample["id"])
        else:
            glide_click(page, sel, args.cursor)
        mark(f"{lang}:task")
        page.wait_for_timeout(int(args.pause * 1000))

        inp = finder.find("answer", "поле «Ответ ученика»", [
            ("#studentAnswer", page.locator("#studentAnswer")),
            ("label «Ответ ученика/Оқушының жауабы»",
             page.get_by_label(re.compile(r"Ответ ученика|Оқушының жауабы", re.I))),
            ('input[name*="student"]', page.locator('input[name*="student" i]')),
        ])
        glide_click(page, inp, args.cursor)
        inp.fill("")
        page.wait_for_timeout(300)
        mark(f"{lang}:answer")
        inp.press_sequentially(answer, delay=160)
        page.wait_for_timeout(int(args.pause * 600))

        run = finder.find("run", "кнопка разбора", [
            ("#runBtn", page.locator("#runBtn")),
            ("кнопка «Разобрать/Объяснить/Талдау/Түсіндір»",
             page.locator("button:not([data-mode]):not([role=radio]):not([role=tab])").filter(
                 has_text=re.compile(r"^\s*(Разобрать|Объяснить|Талдау|Түсіндір\w*)\s*$"))),
        ])
        log("→ жду ответ сервиса…")
        try:
            with page.expect_response(
                    lambda r: r.request.method == "POST" and bool(TUTOR_PATH.search(urlparse(r.url).path)),
                    timeout=RESPONSE_TIMEOUT * 1000) as info:
                glide_click(page, run, args.cursor)
                t_click = time.monotonic()
                mark(f"{lang}:run")
        except Exception as e:  # noqa: BLE001
            if "Timeout" in type(e).__name__ or "Timeout" in str(e):
                raise RecordError(f"[{lang}] сервис не ответил на разбор за {RESPONSE_TIMEOUT:.0f} с.")
            raise
        res = info.value
        elapsed = time.monotonic() - t_click
        park_cursor(page, args.cursor)
        if res.status != 200:
            raise RecordError(f"[{lang}] сервис ответил HTTP {res.status} на {urlparse(res.url).path}.")
        data = res.json()
        mark(f"{lang}:response")
        log(f"← ответ за {fmt_s(elapsed)}: {norm(data.get('diagnosis', ''))[:70]}")
        if not norm(data.get("diagnosis", "")):
            raise RecordError(f"[{lang}] сервис вернул пустой диагноз — в ролик такое не годится, повторите.")
        if not wait_text(page, data["diagnosis"], 10):
            raise RecordError(f"[{lang}] ответ сервиса пришёл, но его текст не появился на странице за 10 с.")
        steps = data.get("hint_steps") or []
        if steps and not wait_text(page, steps[-1], 5):
            log("ВНИМАНИЕ: шаги из ответа не видны на странице (режим «Сократ»?).")
        if data.get("check_question"):
            wait_text(page, data["check_question"], 3)
        page.wait_for_timeout(600)  # плавная прокрутка страницы к последнему блоку
        mark(f"{lang}:shown")
        results.append({"lang": lang, "sample_id": sample["id"], "student_answer": answer,
                        "path": urlparse(res.url).path, "elapsed_s": round(elapsed, 2), "answer": data})
        page.wait_for_timeout(int(args.hold * 1000))
    mark("end")
    return results


def pick_sample(samples: list[dict], lang: str, sample_id: str | None) -> dict:
    if sample_id:
        for s in samples:
            if s["id"] == sample_id:
                return s
        raise RecordError(f"нет примера с id {sample_id} в /demo/samples.")
    for s in samples:  # первые примеры каждого языка в списке — с неверным ответом
        if s["language"] == lang:
            return s
    raise RecordError(f"в /demo/samples нет примеров на языке {lang}.")


def scenario_tour(page, args, base, net, mark):
    url = base + "/?tour=1"
    log(f"→ открываю {url}")
    open_page(page, url)
    has_tour = page.evaluate("""() =>
        [...document.scripts].some((s) => /tour/i.test(s.src || ''))
        || performance.getEntriesByType('resource').some((e) => /tour[^/]*\\.js/i.test(e.name))""")
    if not has_tour:
        st = http_status(base + "/web/tour.js")
        raise RecordError(
            f"режим показа не найден: страница {url} не загрузила tour.js "
            f"(GET /web/tour.js → {st or 'нет ответа'}).\n"
            "  Нужна ветка с web/tour.js, либо запишите главную страницу: --mode page.")
    dismiss_modal(page, args.name, slow=False)  # окно знакомства перехватило бы пробел
    wait_settled(page, net, args.busy, "показ, начало")
    mark("start")
    page.wait_for_timeout(int(args.pause * 1000))

    sig = lambda: page.url + "\n" + page.evaluate("() => document.body ? document.body.innerText : ''")  # noqa: E731
    prev, idle, results = sig(), 0, []
    t_last, exited_at = time.monotonic(), None
    for n in range(1, args.tour_steps + 1):
        before = time.monotonic()
        page.keyboard.press(args.tour_key)
        page.wait_for_timeout(400)
        wait_settled(page, net, args.busy, f"показ, шаг {n}")
        if "tour=1" not in page.url:
            log(f"→ шаг {n}: показ закрылся, останавливаюсь")
            exited_at = before
            break
        cur = sig()
        if cur == prev:
            idle += 1
            log(f"→ шаг {n}: без изменений")
            if idle >= 2:
                break
            continue
        idle, prev, t_last = 0, cur, time.monotonic()
        mark(f"step{n}")
        log(f"→ шаг {n}: готово за {fmt_s(t_last - before)}")
        page.wait_for_timeout(int(args.pause * 1000))
    # последний кадр показа держим --hold секунд; после выхода из показа ролик не продолжаем
    end_at = t_last + max(args.hold, args.pause)
    if exited_at is not None:
        end_at = min(end_at, exited_at)
    elif end_at > time.monotonic():
        page.wait_for_timeout(int((end_at - time.monotonic()) * 1000))
    mark("end", at=end_at)
    for r in net.responses:
        results.append({"path": r["path"], "status": r["status"], "answer": r["body"]})
    if not results:
        log("ВНИМАНИЕ: за показ не было ни одного запроса к /tutor или /demo/tutor — "
            "проверьте, что показ берёт ответы у сервиса, а не из готового текста.")
    return results


# --------------------------------------------------------------------------- запись

def record(args, base: str, backend: str, raw_path: Path) -> dict:
    from playwright.sync_api import sync_playwright

    samples = []
    if args.mode == "page":
        try:
            samples = http_json(base + "/demo/samples")
        except (OSError, ValueError) as e:
            raise RecordError(f"не удалось получить примеры {base}/demo/samples ({e}).")

    allowed = set(LOCAL_HOSTS) | {urlparse(base).hostname or ""}
    net = NetTracker(allowed)
    marks: dict[str, float] = {}
    tmp = Path(tempfile.mkdtemp(prefix="zhol-rec-"))

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not args.headed)
        context = browser.new_context(
            viewport={"width": VIEW_W, "height": VIEW_H},
            record_video_dir=str(tmp), record_video_size={"width": VIEW_W, "height": VIEW_H},
            locale="ru-RU", color_scheme="light")
        context.route("**/*", net.route)
        if args.cursor and args.mode == "page":
            context.add_init_script(CURSOR_JS)
        page = context.new_page()
        t0 = time.monotonic()

        def mark(name: str, at: float | None = None):
            marks[name] = round((at or time.monotonic()) - t0, 3)

        page.on("request", net.on_request)
        page.on("requestfinished", net.on_done)
        page.on("requestfailed", net.on_done)
        page.on("response", net.on_response)
        page.set_default_timeout(15000)
        err = None
        results = []
        try:
            if args.mode == "page":
                finder = Finder(page, args.sel)
                results = scenario_page(page, args, base, net, finder, mark, samples, args.lang)
            else:
                results = scenario_tour(page, args, base, net, mark)
        except RecordError as e:
            err = e
            try:
                shot = raw_path.with_suffix("").with_suffix(".error.png")
                page.screenshot(path=str(shot))
                log(f"Снимок экрана в момент ошибки: {shot}")
            except Exception:  # noqa: BLE001
                pass
        finally:
            video = page.video
            context.close()
            browser.close()
            if video:
                # неудачную запись не кладём под именем .raw.webm, чтобы --recut её не взял
                dest = raw_path.with_suffix("").with_suffix(".error.webm") if err else raw_path
                shutil.move(video.path(), dest)
        shutil.rmtree(tmp, ignore_errors=True)
        if err:
            raise err

    if net.blocked:
        log(f"ВНИМАНИЕ: заблокировано {len(net.blocked)} внешних запросов: {net.blocked[:5]}")
    return {"url": base, "mode": args.mode, "langs": args.lang if args.mode == "page" else [],
            "backend": backend, "recorded_at": datetime.now().isoformat(timespec="seconds"),
            "marks": marks, "requests_local": net.local, "requests_blocked": net.blocked,
            "responses": results}


# --------------------------------------------------------------------------- ffmpeg

def ffprobe(ffprobe_bin: str, path: Path) -> dict:
    out = subprocess.run(
        [ffprobe_bin, "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height:format=duration", "-of", "json", str(path)],
        check=True, capture_output=True, text=True).stdout
    j = json.loads(out)
    st = (j.get("streams") or [{}])[0]
    return {"w": st.get("width"), "h": st.get("height"),
            "dur": float(j.get("format", {}).get("duration") or 0)}


def run_ff(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RecordError("ffmpeg завершился с ошибкой:\n" + r.stderr[-2000:])


def make_mp4(ffmpeg: str, raw: Path, out: Path, start: float, end: float | None) -> None:
    cmd = [ffmpeg, "-y", "-v", "error", "-ss", f"{start:.3f}", "-i", str(raw)]
    if end is not None:
        cmd += ["-t", f"{max(end - start, 1):.3f}"]
    cmd += ["-an", "-vf", f"fps=25,scale={VIEW_W}:{VIEW_H}:flags=lanczos,format=yuv420p",
            "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-profile:v", "high",
            "-movflags", "+faststart", str(out)]
    run_ff(cmd)


def make_gif(ffmpeg: str, mp4: Path, out: Path, start: float, length: float) -> int:
    """GIF 960 px, 12 fps; если больше 8 МБ — уменьшаем палитру."""
    size = 0
    for colors in (256, 160, 96, 64):
        vf = (f"fps=12,scale=960:-1:flags=lanczos,split[a][b];"
              f"[a]palettegen=max_colors={colors}:stats_mode=diff[p];"
              f"[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle")
        run_ff([ffmpeg, "-y", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{length:.3f}",
                "-i", str(mp4), "-vf", vf, "-loop", "0", str(out)])
        size = out.stat().st_size
        if size <= GIF_MAX_BYTES:
            break
        log(f"  GIF {fmt_mb(size)} > 8 МБ при {colors} цветах — уменьшаю палитру")
    return size


def default_gif_start(tl: dict) -> float:
    """Самый содержательный кусок: от ввода ответа ученика до показа шагов."""
    m, start = tl["marks"], tl["marks"].get("start", 0.0)
    for lang in tl.get("langs") or []:
        if f"{lang}:answer" in m:
            return max(m[f"{lang}:answer"] - start - 2.0, 0.0)
    return 0.0


def postprocess(args, tl: dict, raw: Path, mp4: Path, gif: Path) -> dict:
    ffmpeg = args.ffmpeg
    ffprobe_bin = str(Path(ffmpeg).with_name("ffprobe")) if "/" in ffmpeg else "ffprobe"
    m = tl["marks"]
    start = max(m.get("start", 0.0) - 0.3, 0.0)
    end = m.get("end")
    end = end + 0.3 if end is not None else None
    log(f"→ mp4: обрезаю начало {fmt_s(start)}")
    make_mp4(ffmpeg, raw, mp4, start, end)
    info = ffprobe(ffprobe_bin, mp4)
    dur = info["dur"]

    glen = args.gif_len
    gstart = args.gif_start if args.gif_start is not None else default_gif_start(tl)
    if gstart + glen > dur:  # окно не помещается — сдвигаем к концу ролика
        log(f"  окно GIF {fmt_s(gstart)} + {fmt_s(glen)} длиннее ролика ({fmt_s(dur)}) — сдвигаю к концу")
        gstart = max(dur - glen, 0.0)
        glen = min(glen, dur)
    log(f"→ gif: {fmt_s(gstart)} … {fmt_s(gstart + glen)}")
    gsize = make_gif(ffmpeg, mp4, gif, gstart, glen)
    ginfo = ffprobe(ffprobe_bin, gif)
    return {"mp4": {"path": str(mp4), "duration": round(dur, 2), "w": info["w"], "h": info["h"],
                    "bytes": mp4.stat().st_size, "trim_start": round(start, 2)},
            "gif": {"path": str(gif), "start": round(gstart, 2), "duration": round(ginfo["dur"] or glen, 2),
                    "w": ginfo["w"], "h": ginfo["h"], "bytes": gsize}}


# --------------------------------------------------------------------------- main

def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Запись демо-видео «Жол» (Playwright + ffmpeg).")
    p.add_argument("--url", default="http://127.0.0.1:8000", help="адрес сервиса (по умолчанию %(default)s)")
    p.add_argument("--mode", choices=["page", "tour"], default="page",
                   help="page — главная страница, tour — показ /?tour=1")
    p.add_argument("--lang", default="ru",
                   help="язык для page: kk, ru или оба через запятую (kk,ru) — по очереди в одном ролике")
    p.add_argument("--sample-id", default="",
                   help="id примеров из /demo/samples через запятую, по одному на язык "
                        "(по умолчанию первый пример этого языка)")
    p.add_argument("--answer", default="", help="ответ ученика (по умолчанию — из примера)")
    p.add_argument("--name", default="Дана", help="имя для окна знакомства при первом входе")
    p.add_argument("--show-onboarding", action="store_true", help="оставить в ролике окно знакомства")
    p.add_argument("--pause", type=float, default=2.0, help="пауза на шаг, сек (по умолчанию %(default)s)")
    p.add_argument("--hold", type=float, default=None,
                   help="сколько держать готовый ответ на экране, сек (по умолчанию 4 × pause)")
    p.add_argument("--tour-steps", type=int, default=40, help="максимум нажатий в режиме tour")
    p.add_argument("--tour-key", default="Space", help="клавиша «вперёд» в режиме tour")
    p.add_argument("--busy-selector", action="append", default=[],
                   help="CSS индикатора «думает» (можно несколько раз), добавляется к стандартным")
    p.add_argument("--sel", action="append", default=[], metavar="NAME=CSS",
                   help="свой селектор для page: lang, mode, sample, answer, run")
    p.add_argument("--out-dir", default="/tmp/zhol-video", help="куда писать (по умолчанию %(default)s)")
    p.add_argument("--out-name", default="", help="имя файлов без расширения (по умолчанию zhol-<mode>-<lang>)")
    p.add_argument("--gif-start", type=float, default=None,
                   help="начало GIF в секундах итогового mp4 (по умолчанию — с ввода ответа ученика)")
    p.add_argument("--gif-len", type=float, default=22.0, help="длина GIF, сек (по умолчанию %(default)s)")
    p.add_argument("--timeout", type=float, default=RESPONSE_TIMEOUT,
                   help="сколько ждать ответ сервиса, сек (по умолчанию %(default)s)")
    p.add_argument("--require-model", action="store_true",
                   help="остановиться, если сервис работает на шаблонах (rule), а не на модели")
    p.add_argument("--recut", action="store_true",
                   help="не записывать заново: пересобрать mp4/GIF из готовых .raw.webm и .timeline.json")
    p.add_argument("--headed", action="store_true", help="показывать окно браузера во время записи")
    p.add_argument("--no-cursor", dest="cursor", action="store_false", help="не рисовать курсор мыши")
    p.add_argument("--ffmpeg", default=shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg")
    a = p.parse_args(argv)
    a.lang = [x.strip() for x in a.lang.split(",") if x.strip()]
    if any(x not in ("kk", "ru") for x in a.lang) or not a.lang:
        p.error("--lang: kk, ru или kk,ru")
    a.sample_id = [x.strip() for x in a.sample_id.split(",") if x.strip()]
    sel = {}
    for item in a.sel:
        if "=" not in item:
            p.error(f"--sel ожидает NAME=CSS, получено {item!r}")
        k, v = item.split("=", 1)
        sel[k.strip()] = v.strip()
    a.sel = sel
    a.busy = BUSY_SELECTORS + a.busy_selector
    if a.hold is None:
        a.hold = 4 * a.pause
    if not (1 <= a.gif_len <= 60):
        p.error("--gif-len: от 1 до 60 с")
    return a


def main(argv=None) -> int:
    global RESPONSE_TIMEOUT
    args = parse_args(argv)
    RESPONSE_TIMEOUT = args.timeout
    base = args.url.rstrip("/")
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    name = args.out_name or (f"zhol-page-{'-'.join(args.lang)}" if args.mode == "page" else "zhol-tour")
    raw, tl_path = out_dir / f"{name}.raw.webm", out_dir / f"{name}.timeline.json"
    mp4, gif = out_dir / f"{name}.mp4", out_dir / f"{name}.gif"
    if not Path(args.ffmpeg).exists() and not shutil.which(args.ffmpeg):
        log(f"ОШИБКА: не найден ffmpeg ({args.ffmpeg}). Установите его или передайте --ffmpeg.")
        return 2
    try:
        if args.recut:
            if not raw.exists() or not tl_path.exists():
                raise RecordError(f"для --recut нужны {raw} и {tl_path}.")
            tl = json.loads(tl_path.read_text(encoding="utf-8"))
        else:
            backend = preflight(base, args.require_model)
            log(f"Сервис {base}: бэкенд {backend}")
            tl = record(args, base, backend, raw)
        out = postprocess(args, tl, raw, mp4, gif)
        tl["output"] = out
        tl_path.write_text(json.dumps(tl, ensure_ascii=False, indent=2), encoding="utf-8")
    except RecordError as e:
        log(f"ОШИБКА: {e}")
        return 2

    m, g = out["mp4"], out["gif"]
    log("")
    log("Готово.")
    log(f"  mp4: {m['path']}")
    log(f"       длина {fmt_s(m['duration'])}, {m['w']}×{m['h']}, {fmt_mb(m['bytes'])}")
    log(f"  gif: {g['path']}")
    log(f"       длина {fmt_s(g['duration'])} (с {fmt_s(g['start'])} в mp4), {g['w']}×{g['h']}, 12 fps, "
        f"{fmt_mb(g['bytes'])}{'' if g['bytes'] <= GIF_MAX_BYTES else ' — больше 8 МБ, укоротите --gif-len'}")
    log(f"  разметка и ответы сервиса: {tl_path}")
    log(f"  бэкенд: {tl.get('backend')}{' — ШАБЛОНЫ, НЕ МОДЕЛЬ' if tl.get('backend') == 'rule' else ''}; "
        f"запросов к сервису: {tl.get('requests_local')}, внешних (заблокировано): {len(tl.get('requests_blocked') or [])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
