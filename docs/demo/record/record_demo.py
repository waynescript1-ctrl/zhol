#!/usr/bin/env python3
"""Запись демо «Жол»: Playwright пишет окно 1280×720, ffmpeg делает mp4 и GIF.

В ролик попадает только то, что реально отвечает запущенный сервис: скрипт нажимает
клавиши и кнопки на странице и ждёт настоящий ответ (POST /demo/tutor, /demo/check).
Подписей, цифр и подставных ответов скрипт не добавляет.

Сценарий видео (60–70 с) — шаги 3.1–3.10 из docs/pitch/SCRIPT.md:
  1. показ /?tour=1&n=2: обложка, две задачи, листаем пробелом; на экране «думает»
     (aria-busy="true") ждём ответ модели; после «Проверь себя» второй задачи — Esc;
  2. главная: химия №56, режим «С вопросами», ответ 35 → «Разобрать» → подсказки по одной
     → «Думаю» в «Как ты оцениваешь свой ответ?» → в «Новом ответе» 70 + Enter → «Верно» → «Мой вывод» → «Сохранить» → «Итог занятия».
GIF (20–25 с) — отдельная короткая запись только части 2, с меньшими паузами.

Профиль (вымышленное имя, язык РУС, галочка «Пауза „Подумай“» снята) заполняется до записи в отдельном окне без видео,
поэтому окна знакомства в ролике нет.

Примеры:
  python docs/demo/record/record_demo.py --url http://127.0.0.1:8127            # пробный, rule
  python docs/demo/record/record_demo.py --require-model                          # финал, модель
  python docs/demo/record/record_demo.py --require-model --out-docs               # + копия в docs/img
  python docs/demo/record/record_demo.py --recut                                   # пересобрать mp4/GIF

Результат в каталоге (аргумент, по умолчанию /private/tmp/claude-501/rec/):
  zhol-demo.mp4, zhol-demo.gif, *.raw.webm (исходники Playwright), zhol-demo.timeline.json.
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
GIF_MAX_BYTES = 8 * 1024 * 1024
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}
TUTOR_PATH = re.compile(r"/(demo/)?tutor/?$")
CHECK_PATH = re.compile(r"/(demo/)?check/?$")
DEFAULT_OUT = "/private/tmp/claude-501/rec"
REPO = Path(__file__).resolve().parents[3]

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
      + 'opacity:0;transition:background .12s';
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

def http_json(url: str, timeout: float = 5.0):
    with urllib.request.urlopen(url, timeout=timeout) as res:  # noqa: S310 — только локальный сервис
        return json.loads(res.read().decode())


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
    except (OSError, ValueError, urllib.error.URLError):
        backend = "?"
    if backend == "rule":
        msg = ("сервис отвечает шаблонами (TUTOR_BACKEND=rule), а не моделью; "
               "на главной будет плашка «без модели». Для финала запустите образ с моделью.")
        if require_model:
            raise RecordError("--require-model: " + msg)
        log("ВНИМАНИЕ: " + msg)
    elif backend == "?" and require_model:
        raise RecordError("--require-model: не удалось узнать бэкенд через /demo/info.")
    return backend


# --------------------------------------------------------------------------- сеть

class NetTracker:
    """Пропускает только локальные запросы, считает их и запоминает ответы сервиса."""

    def __init__(self, allowed_hosts: set[str]):
        self.allowed = allowed_hosts
        self.local = 0
        self.blocked: list[str] = []
        self.responses: list[dict] = []
        self.js_errors: list[str] = []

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

    def on_response(self, res, clock):
        path = urlparse(res.url).path
        if res.request.method == "POST" and (TUTOR_PATH.search(path) or CHECK_PATH.search(path)):
            try:
                body = res.json()
            except Exception:  # noqa: BLE001
                body = None
            self.responses.append({"t": clock(), "path": path, "status": res.status, "body": body})


# --------------------------------------------------------------------------- действия на странице

class Actor:
    """Паузы с «долгом»: ожидание модели сверх FREE_WAIT с на ответ вычитается из следующих
    пауз (не больше DEBT_CUT от каждой), чтобы ролик с моделью тоже уложился в 60–70 с."""
    FREE_WAIT, DEBT_CUT = 1.5, 0.4

    def __init__(self, page, args, mark, scale: float = 1.0, use_debt: bool = True):
        self.page, self.args, self.mark, self.scale = page, args, mark, scale
        self.use_debt, self.debt = use_debt, 0.0

    def waited(self, sec: float) -> None:
        if self.use_debt:
            self.debt += max(sec - self.FREE_WAIT, 0.0)

    def pause(self, sec: float) -> None:
        d = sec * self.scale
        cut = min(self.debt, d * self.DEBT_CUT)
        self.debt -= cut
        self.page.wait_for_timeout(int((d - cut) * 1000))

    def glide(self, loc) -> None:
        loc.scroll_into_view_if_needed()
        box = loc.bounding_box()
        if box:
            self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=22)
            self.page.wait_for_timeout(200)

    def click(self, loc) -> None:
        self.glide(loc)
        loc.click()

    def park(self) -> None:
        self.page.mouse.move(0, 0, steps=12)

    def wait_visible(self, css: str, what: str, timeout: float | None = None):
        timeout = self.args.timeout if timeout is None else timeout
        loc = self.page.locator(css).first
        try:
            loc.wait_for(state="visible", timeout=timeout * 1000)
        except Exception:  # noqa: BLE001
            raise RecordError(f"{what}: не появилось за {timeout:.0f} с ({css}).")
        return loc

    def wait_gone(self, css: str, what: str) -> None:
        try:
            self.page.locator(css).first.wait_for(state="detached", timeout=self.args.timeout * 1000)
        except Exception:  # noqa: BLE001
            raise RecordError(f"{what}: ответ сервиса не пришёл за {self.args.timeout:.0f} с ({css} на месте).")


def tour_part(a: Actor, base: str) -> None:
    """Показ /?tour=1&n=N: пробелом по слайдам, ждём по aria-busy, Esc после последней «Проверь себя»."""
    page, args = a.page, a.args
    url = f"{base}/?tour=1&n={args.tour_n}"
    log(f"→ показ {url}")
    page.goto(url, wait_until="load")
    a.wait_visible(".zt-cover", "обложка показа", 10)
    page.wait_for_timeout(600)
    a.mark("start")
    a.mark("tour:cover")
    a.pause(args.pause_cover)
    seen_checks = 0
    for n in range(1, 60):
        page.keyboard.press("Space")
        page.wait_for_timeout(250)
        t0 = time.monotonic()
        busy = page.locator('[aria-busy="true"]')
        if busy.count():
            log(f"  слайд {n}: репетитор думает…")
            try:
                busy.first.wait_for(state="detached", timeout=args.timeout * 1000)
            except Exception:  # noqa: BLE001
                raise RecordError(f"показ, слайд {n}: ответ не пришёл за {args.timeout:.0f} с "
                                  "(aria-busy не снят).")
            log(f"  ответ за {fmt_s(time.monotonic() - t0)}")
            a.waited(time.monotonic() - t0)
            page.wait_for_timeout(300)
        if page.locator(".zt-end").count():
            log("  дошли до последнего слайда")
            a.pause(args.pause_step)
            break
        kind = page.evaluate("() => (document.querySelector('[class*=\"zt-k-\"]') || {}).className || ''")
        a.mark(f"tour:{n}:{kind.replace('zt-slide ', '').strip() or '?'}")
        if "zt-k-check" in kind:
            seen_checks += 1
            a.pause(args.pause_read)
            if seen_checks >= args.tour_n:
                break
        elif "zt-k-diag" in kind or "zt-k-task" in kind:
            a.pause(args.pause_read)
        else:
            a.pause(args.pause_step)
    page.keyboard.press("Escape")
    a.mark("tour:esc")
    try:
        page.locator(".zt-root").first.wait_for(state="detached", timeout=3000)
    except Exception:  # noqa: BLE001
        pass
    page.wait_for_timeout(500)


def page_part(a: Actor, base: str, open_first: bool) -> None:
    """Главная: задача, «С вопросами», 35 → «Разобрать» → подсказки → «Думаю» → 70 + Enter → «Мой вывод» → итог."""
    page, args = a.page, a.args
    if open_first:
        page.goto(base + "/", wait_until="load")
        a.wait_visible("#sampleSelect", "список задач", 10)
        page.wait_for_timeout(500)
        a.mark("start")
    a.mark("page:home")
    a.pause(args.pause_step)

    sel = a.wait_visible("#sampleSelect", "список задач", 10)
    if not sel.locator(f'option[value="{args.sample_id}"]').count():
        raise RecordError(f"в списке задач нет задачи №{args.sample_id}.")
    a.glide(sel)
    sel.select_option(value=args.sample_id)
    a.mark("page:task")
    a.pause(args.pause_read)

    soc = page.locator('[data-mode="socrates"]').first
    if soc.get_attribute("aria-checked") != "true":
        a.click(soc)
        a.pause(args.pause_step * 0.6)

    inp = page.locator("#studentAnswer")
    a.click(inp)
    inp.fill("")
    a.mark("page:answer")
    inp.press_sequentially(args.answer, delay=170)
    a.pause(args.pause_step * 0.6)

    run = page.locator("#runBtn")
    log("→ «Разобрать», жду ответ…")
    t0 = time.monotonic()
    a.click(run)
    a.mark("page:run")
    a.park()
    page.wait_for_timeout(300)
    a.wait_gone("#waiting", "разбор")
    btn = a.wait_visible(".tail .next", "кнопка «Подсказка»", 5)
    log(f"← ответ за {fmt_s(time.monotonic() - t0)}")
    a.waited(time.monotonic() - t0)
    a.mark("page:response")
    a.pause(args.pause_read)

    hints = 0
    while hints < args.max_hints:
        btn = page.locator(".tail .next")
        if not btn.count() or not btn.first.is_visible():
            break
        a.click(btn.first)
        hints += 1
        a.mark(f"page:hint{hints}")
        a.park()
        # первая подсказка — полная пауза на чтение, следующие короче (с моделью их до 5)
        a.pause(args.pause_read * (1.0 if hints == 1 else 0.75))
    log(f"  подсказок: {hints}")
    if args.conf:
        # «Как ты оцениваешь свой ответ?» (web/confid.js) — необязательный выбор под «Новым ответом»
        conf = page.locator(f'.tail.retry-entry [data-conf="{args.conf}"]')
        if conf.count():
            a.click(conf.first)
            a.mark("page:conf")
            a.pause(args.pause_step * 0.5)
            a.click(page.locator(".tail.retry-entry form.retry input").first)
        else:
            log("ВНИМАНИЕ: выбора уверенности под «Новым ответом» нет — пропускаю.")
    focused = page.evaluate("() => document.activeElement && document.activeElement.closest('.retry-entry') ? 1 : 0")
    if not focused:
        log("ВНИМАНИЕ: курсор не встал в «Новый ответ» сам — ставлю щелчком.")
        a.click(page.locator(".tail.retry-entry form.retry input").first)
    a.mark("page:retry")
    page.keyboard.type(args.retry, delay=190)
    a.pause(args.pause_step * 0.5)
    page.keyboard.press("Enter")
    area = a.wait_visible(".takeaway-entry textarea", "«Верно» и поле «Мой вывод»")
    a.mark("page:correct")
    a.pause(args.pause_read)

    if not page.evaluate("() => document.activeElement && document.activeElement.matches('.takeaway-entry textarea') ? 1 : 0"):
        a.click(area)
    page.keyboard.type(args.takeaway, delay=85)
    a.pause(args.pause_step * 0.5)
    a.click(page.locator(".takeaway-entry button[type=submit]").first)
    a.mark("page:saved")
    a.park()
    a.pause(args.pause_step)

    a.click(page.locator("#lessonBtn"))
    a.wait_visible("#lessonView", "«Итог занятия»", 5)
    a.park()
    a.mark("page:lesson")
    a.pause(args.pause_end)
    a.mark("end")
    if a.debt > 0.5:
        log(f"  ожидание модели не уместилось в паузы на {fmt_s(a.debt)} — ролик будет длиннее")


# --------------------------------------------------------------------------- запись

def make_profile(pw, base: str, args, state_path: Path) -> None:
    """Окно знакомства — до записи, в отдельном окне без видео: имя, язык РУС, пауза «Подумай» снята."""
    browser = pw.chromium.launch()
    ctx = browser.new_context(viewport={"width": VIEW_W, "height": VIEW_H}, locale="ru-RU")
    page = ctx.new_page()
    page.goto(base + "/", wait_until="load")
    dlg = page.locator("#onboarding")
    dlg.wait_for(state="visible", timeout=10000)
    dlg.locator('.ob-lang [data-lang="ru"]').click()
    page.fill("#obName", args.name)
    # «Пауза „Подумай“» (web/think.js, ключ tutor.think): как в сценарии выступления — снята,
    # иначе каждая следующая подсказка ждёт 5 с (в показе — 2 с). --think оставляет её.
    think = dlg.locator("#obThink")
    if think.count():
        think.set_checked(bool(args.think))
    page.click("#obSubmit")
    dlg.wait_for(state="hidden", timeout=5000)
    page.locator('.top [data-lang="ru"]').first.click()
    page.wait_for_timeout(300)
    ctx.storage_state(path=str(state_path))
    browser.close()


def record(args, base: str, backend: str, part: str, raw_path: Path) -> dict:
    """part: 'video' (показ + главная) или 'gif' (только главная, быстрее)."""
    from playwright.sync_api import sync_playwright

    net = NetTracker(set(LOCAL_HOSTS) | {urlparse(base).hostname or ""})
    marks: dict[str, float] = {}
    tmp = Path(tempfile.mkdtemp(prefix="zhol-rec-"))
    state_path = tmp / "state.json"

    with sync_playwright() as pw:
        make_profile(pw, base, args, state_path)
        browser = pw.chromium.launch(headless=not args.headed)
        context = browser.new_context(
            viewport={"width": VIEW_W, "height": VIEW_H}, storage_state=str(state_path),
            record_video_dir=str(tmp), record_video_size={"width": VIEW_W, "height": VIEW_H},
            locale="ru-RU", color_scheme="light")
        context.route("**/*", net.route)
        context.add_init_script(CURSOR_JS)
        page = context.new_page()
        t0 = time.monotonic()
        clock = lambda: round(time.monotonic() - t0, 3)  # noqa: E731

        def mark(name: str):
            marks[name] = clock()

        page.on("response", lambda r: net.on_response(r, clock))
        page.on("pageerror", lambda e: net.js_errors.append(str(e)))
        page.on("console", lambda m: net.js_errors.append(m.text) if m.type == "error" else None)
        page.set_default_timeout(15000)
        a = Actor(page, args, mark, scale=1.0 if part == "video" else args.gif_scale, use_debt=part == "video")
        err = None
        try:
            if part == "video":
                tour_part(a, base)
                page_part(a, base, open_first=False)
            else:
                page_part(a, base, open_first=True)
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
                dest = raw_path.with_suffix("").with_suffix(".error.webm") if err else raw_path
                shutil.move(video.path(), dest)
        shutil.rmtree(tmp, ignore_errors=True)
        if err:
            raise err

    if net.blocked:
        log(f"ВНИМАНИЕ: заблокировано {len(net.blocked)} внешних запросов: {net.blocked[:5]}")
    if net.js_errors:
        log(f"ВНИМАНИЕ: ошибки JS на странице: {net.js_errors[:5]}")
    if not any(TUTOR_PATH.search(r["path"]) for r in net.responses):
        log("ВНИМАНИЕ: за запись не было ни одного ответа /demo/tutor.")
    return {"part": part, "marks": marks, "requests_local": net.local, "requests_blocked": net.blocked,
            "js_errors": net.js_errors, "responses": net.responses}


# --------------------------------------------------------------------------- ffmpeg

def ffprobe(ffprobe_bin: str, path: Path) -> dict:
    out = subprocess.run(
        [ffprobe_bin, "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height:format=duration", "-of", "json", str(path)],
        check=True, capture_output=True, text=True).stdout
    j = json.loads(out)
    st = (j.get("streams") or [{}])[0]
    return {"w": st.get("width"), "h": st.get("height"), "dur": float(j.get("format", {}).get("duration") or 0)}


def run_ff(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RecordError("ffmpeg завершился с ошибкой:\n" + r.stderr[-2000:])


def cut_window(marks: dict) -> tuple[float, float | None]:
    start = max(marks.get("start", 0.0) - 0.2, 0.0)
    end = marks.get("end")
    return start, (end + 0.2 if end is not None else None)


def make_mp4(ffmpeg: str, raw: Path, out: Path, marks: dict) -> None:
    start, end = cut_window(marks)
    cmd = [ffmpeg, "-y", "-v", "error", "-ss", f"{start:.3f}", "-i", str(raw)]
    if end is not None:
        cmd += ["-t", f"{max(end - start, 1):.3f}"]
    cmd += ["-an", "-vf", f"fps=25,scale={VIEW_W}:{VIEW_H}:flags=lanczos,format=yuv420p",
            "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-profile:v", "high",
            "-movflags", "+faststart", str(out)]
    run_ff(cmd)


def make_gif(ffmpeg: str, raw: Path, out: Path, marks: dict, target: float) -> tuple[int, float]:
    """GIF 960 px, 12 fps; длиннее target — ускоряем (setpts); больше 8 МБ — уменьшаем палитру."""
    start, end = cut_window(marks)
    length = (end or start + target) - start
    speed = max(length / target, 1.0)
    if speed > 1.0:
        log(f"  GIF: запись {fmt_s(length)} — ускоряю в {speed:.2f} раза до {fmt_s(target)}")
    size = 0
    for colors in (128, 96, 64, 48):
        vf = (f"setpts=PTS/{speed:.4f},fps=12,scale=960:-1:flags=lanczos,split[a][b];"
              f"[a]palettegen=max_colors={colors}:stats_mode=diff[p];"
              f"[b][p]paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle")
        run_ff([ffmpeg, "-y", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{length:.3f}",
                "-i", str(raw), "-vf", vf, "-loop", "0", str(out)])
        size = out.stat().st_size
        if size <= GIF_MAX_BYTES:
            break
        log(f"  GIF {fmt_mb(size)} > 8 МБ при {colors} цветах — уменьшаю палитру")
    return size, speed


# --------------------------------------------------------------------------- main

def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Запись демо «Жол»: видео 60–70 с и GIF 20–25 с (Playwright + ffmpeg).")
    p.add_argument("out_dir", nargs="?", default=DEFAULT_OUT, help="каталог для файлов (по умолчанию %(default)s)")
    p.add_argument("--url", default="http://127.0.0.1:8000", help="адрес сервиса (по умолчанию %(default)s)")
    p.add_argument("--part", choices=["both", "video", "gif"], default="both", help="что записывать")
    p.add_argument("--tour-n", type=int, default=2, help="задач в показе (&n=, по умолчанию %(default)s)")
    p.add_argument("--sample-id", default="56", help="задача на главной (по умолчанию %(default)s, химия)")
    p.add_argument("--answer", default="35", help="первый ответ ученика")
    p.add_argument("--retry", default="70", help="новый ответ после подсказок")
    p.add_argument("--takeaway", default="Атомов Fe в формуле два", help="текст «Мой вывод»")
    p.add_argument("--conf", default="think", choices=["sure", "think", "guess", ""],
                   help="кнопка «Как ты оцениваешь свой ответ?» перед новым ответом (\"\" — не нажимать)")
    p.add_argument("--name", default="Айгерім", help="имя в профиле (вымышленное)")
    p.add_argument("--think", action="store_true",
                   help="оставить паузу «Подумай» перед следующей подсказкой (по умолчанию снята в профиле)")
    p.add_argument("--max-hints", type=int, default=6, help="не больше стольких щелчков «Подсказка»")
    p.add_argument("--pause-cover", type=float, default=3.0, help="обложка показа, с")
    p.add_argument("--pause-read", type=float, default=2.8, help="экран с текстом репетитора, с")
    p.add_argument("--pause-step", type=float, default=1.6, help="короткий шаг, с")
    p.add_argument("--pause-end", type=float, default=3.5, help="итог занятия в конце, с")
    p.add_argument("--gif-scale", type=float, default=0.45, help="множитель пауз для записи GIF")
    p.add_argument("--gif-len", type=float, default=23.0, help="длина GIF не больше, с (20–25)")
    p.add_argument("--timeout", type=float, default=30.0, help="сколько ждать ответ модели, с")
    p.add_argument("--require-model", action="store_true", help="остановиться, если сервис на шаблонах (rule)")
    p.add_argument("--out-docs", action="store_true",
                   help="скопировать итог в docs/img/demo.mp4 и docs/img/demo.gif (только для финала с моделью)")
    p.add_argument("--recut", action="store_true", help="не записывать: пересобрать mp4/GIF из .raw.webm")
    p.add_argument("--headed", action="store_true", help="показывать окно браузера")
    p.add_argument("--ffmpeg", default=shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg")
    a = p.parse_args(argv)
    if not (20 <= a.gif_len <= 25):
        p.error("--gif-len: от 20 до 25 с")
    return a


def main(argv=None) -> int:
    args = parse_args(argv)
    base = args.url.rstrip("/")
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    tl_path = out_dir / "zhol-demo.timeline.json"
    mp4, gif = out_dir / "zhol-demo.mp4", out_dir / "zhol-demo.gif"
    raws = {"video": out_dir / "zhol-demo.video.raw.webm", "gif": out_dir / "zhol-demo.gif.raw.webm"}
    parts = ["video", "gif"] if args.part == "both" else [args.part]
    ffmpeg = args.ffmpeg
    if not Path(ffmpeg).exists() and not shutil.which(ffmpeg):
        log(f"ОШИБКА: не найден ffmpeg ({ffmpeg}). Установите его или передайте --ffmpeg.")
        return 2
    ffprobe_bin = str(Path(ffmpeg).with_name("ffprobe")) if "/" in ffmpeg else "ffprobe"
    try:
        tl = json.loads(tl_path.read_text(encoding="utf-8")) if tl_path.exists() else {}
        if args.recut:
            if not tl:
                raise RecordError(f"для --recut нужен {tl_path}.")
        else:
            backend = preflight(base, args.require_model)
            log(f"Сервис {base}: бэкенд {backend}")
            tl.update({"url": base, "backend": backend, "recorded_at": datetime.now().isoformat(timespec="seconds")})
            for part in parts:
                log(f"\n=== запись: {part} ===")
                tl[part] = record(args, base, backend, part, raws[part])
        out = {}
        if "video" in parts and "video" in tl:
            make_mp4(ffmpeg, raws["video"], mp4, tl["video"]["marks"])
            out["mp4"] = {"path": str(mp4), **ffprobe(ffprobe_bin, mp4), "bytes": mp4.stat().st_size}
        if "gif" in parts and "gif" in tl:
            size, speed = make_gif(ffmpeg, raws["gif"], gif, tl["gif"]["marks"], args.gif_len)
            out["gif"] = {"path": str(gif), **ffprobe(ffprobe_bin, gif), "bytes": size, "speed": round(speed, 3)}
        tl["output"] = out
        tl_path.write_text(json.dumps(tl, ensure_ascii=False, indent=2), encoding="utf-8")
    except RecordError as e:
        log(f"ОШИБКА: {e}")
        return 2

    log("\nГотово.")
    if "mp4" in out:
        m = out["mp4"]
        ok = "" if 60 <= m["dur"] <= 70 else "  ← вне 60–70 с, поправьте --pause-*"
        log(f"  mp4: {m['path']}\n       {fmt_s(m['dur'])}, {m['w']}×{m['h']}, {fmt_mb(m['bytes'])}{ok}")
    if "gif" in out:
        g = out["gif"]
        ok = "" if g["bytes"] <= GIF_MAX_BYTES else "  ← больше 8 МБ"
        log(f"  gif: {g['path']}\n       {fmt_s(g['dur'])}, {g['w']}×{g['h']}, 12 fps, {fmt_mb(g['bytes'])}{ok}")
    log(f"  разметка и ответы сервиса: {tl_path}")
    log(f"  бэкенд: {tl.get('backend')}{' — ШАБЛОНЫ, НЕ МОДЕЛЬ' if tl.get('backend') == 'rule' else ''}")
    for part in parts:
        r = tl.get(part) or {}
        log(f"  {part}: запросов к сервису {r.get('requests_local')}, внешних (заблокировано) "
            f"{len(r.get('requests_blocked') or [])}, ошибок JS {len(r.get('js_errors') or [])}")
    if args.out_docs:
        if tl.get("backend") == "rule":
            log("  --out-docs пропущен: запись на шаблонах (rule) в docs/img не кладём.")
        else:
            img = REPO / "docs" / "img"
            for src, name in ((mp4, "demo.mp4"), (gif, "demo.gif")):
                if src.exists():
                    shutil.copy2(src, img / name)
                    log(f"  скопировано: {img / name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
