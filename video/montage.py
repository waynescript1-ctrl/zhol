#!/usr/bin/env python3
"""Ролик «Жол» на 2:00 — монтаж из живой записи и слайдов питча, 1280×720, без звука.

Порядок: слайд 1 «Проблема» → слайд 2 «Решение» → живой показ и главная (запись
docs/demo/record/record_demo.py) → кабинет учителя → тренажёр → слайд 4 («Было / стало»
или запасной «Что улучшали») → слайд 6 «Команда». Между частями — плавный переход 0,6 с,
подписи разделов — плашкой в стиле сайта (точка и текст). Всё на экране — настоящая страница
и настоящие ответы модели: скрипт только нажимает кнопки и ждёт ответ; ожидание ответа
вырезается склейкой, сами ответы не меняются.

Нужны: запущенный сервис с моделью (README «Запуск без Docker» или `make docker-run`),
готовая запись record_demo.py (каталог с zhol-demo.mp4 и zhol-demo.timeline.json),
Playwright (chromium) и ffmpeg.

  python video/montage.py --rec /private/tmp/claude-501/vid/rec --url http://127.0.0.1:8000 \
      --out video/out/zhol-2min.mp4

Длина собирается ровно в --total секунд (по умолчанию 120): последний слайд добирает остаток.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "docs" / "demo" / "record"))
from record_demo import CURSOR_JS  # noqa: E402  видимый курсор, как в живой записи

W, H, FPS, XF = 1280, 720, 30, 0.6
SLIDES = REPO / "docs" / "pitch" / "slides.html"
FONT = "system-ui, -apple-system, 'Helvetica Neue', Arial, sans-serif"

CAPTIONS = {
    "live": ("Живой показ", "разбор пишет модель на процессоре этого ноутбука"),
    "page": ("Ученик решает сам", "подсказки по одной, верный ответ не называется"),
    "lesson": ("Итог занятия", "для учителя: где ошибся и что открыл"),
    "teacher": ("Кабинет учителя", "ответы класса из CSV — кому помочь первым"),
    "practice": ("Тренажёр", "ошибка попадает в тетрадь ошибок"),
}


def run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit("ffmpeg: " + (r.stderr or r.stdout)[-1500:])


def duration(ffprobe: str, path: Path) -> float:
    out = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(json.loads(out)["format"]["duration"])


# ------------------------------------------------------------------ подписи
def render_captions(pw, out: Path) -> dict[str, Path]:
    """Плашка внизу слева: тёмная капсула, синяя точка, заголовок и пояснение — PNG с прозрачным фоном."""
    br = pw.chromium.launch()
    pg = br.new_page(viewport={"width": W, "height": H})
    files = {}
    for key, (title, sub) in CAPTIONS.items():
        pg.set_content(f"""<html><body style="margin:0;background:transparent">
<div style="position:absolute;left:40px;bottom:34px;display:flex;align-items:center;gap:12px;
 padding:12px 20px 12px 16px;border-radius:999px;background:rgba(10,11,14,.82);color:#fff;
 font:600 21px/1.2 {FONT};letter-spacing:-.01em;box-shadow:0 10px 30px rgba(0,0,0,.28)">
 <span style="width:10px;height:10px;border-radius:50%;background:#3D6BFF;flex:none"></span>
 <span>{title}</span><span style="color:#B9BEC8;font-weight:500">· {sub}</span></div></body></html>""")
        f = out / f"cap_{key}.png"
        pg.screenshot(path=str(f), omit_background=True)
        files[key] = f
    br.close()
    return files


# ------------------------------------------------------------------ запись страниц
class Rec:
    """Контекст Playwright с записью видео; mark() — время от начала записи."""

    def __init__(self, pw, tmp: Path, lang="ru", dark=True, storage=None):
        self.br = pw.chromium.launch()
        self.ctx = self.br.new_context(viewport={"width": W, "height": H}, color_scheme="dark" if dark else "light",
                                       record_video_dir=str(tmp), record_video_size={"width": W, "height": H},
                                       storage_state=storage)
        self.ctx.add_init_script(CURSOR_JS)
        self.ctx.add_init_script(f"try{{localStorage.setItem('tutor.ui', JSON.stringify('{lang}'))}}catch(e){{}}")
        self.page = self.ctx.new_page()
        self.t0 = time.monotonic()
        self.marks: dict[str, float] = {}

    def mark(self, name: str) -> None:
        self.marks[name] = time.monotonic() - self.t0

    def close(self) -> Path:
        video = self.page.video
        self.ctx.close()
        self.br.close()
        return Path(video.path())


def glide(pg, sel: str, dur_ms: int = 600) -> None:
    """Курсор плавно к элементу (Playwright двигает мышь шагами) и щелчок."""
    box = pg.locator(sel).first.bounding_box()
    pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=max(8, dur_ms // 25))
    pg.wait_for_timeout(150)
    pg.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)


def scroll_to(pg, sel: str, block: str = "start", wait: int = 900) -> None:
    pg.evaluate(f"document.querySelector({json.dumps(sel)}).scrollIntoView({{behavior:'smooth', block:'{block}'}})")
    pg.wait_for_timeout(wait)


def record_slide(pw, tmp: Path, n: int, hold: float) -> tuple[Path, list[tuple[float, float]]]:
    r = Rec(pw, tmp)
    r.page.goto(SLIDES.as_uri() + f"#{n}", wait_until="load")
    r.page.mouse.move(0, 0)
    r.page.wait_for_timeout(1600)  # облако проявилось
    r.mark("a")
    r.page.wait_for_timeout(int(hold * 1000))
    r.mark("b")
    return r.close(), [(r.marks["a"], r.marks["b"])]


def record_teacher(pw, tmp: Path, base: str) -> tuple[Path, list[tuple[float, float]]]:
    r = Rec(pw, tmp)
    pg = r.page
    pg.goto(base + "/web/teacher.html", wait_until="load")
    pg.mouse.move(0, 0)
    pg.wait_for_timeout(1500)
    r.mark("a1")
    pg.wait_for_timeout(1800)
    glide(pg, "#demo")
    pg.wait_for_timeout(900)
    r.mark("b1")
    pg.wait_for_selector("#report:not([hidden])", timeout=240000)  # класс разбирает модель — ожидание вырезается
    pg.mouse.move(0, 0)
    pg.wait_for_timeout(300)
    r.mark("a2")
    scroll_to(pg, "#report", "start", 1200)
    pg.wait_for_timeout(3200)
    scroll_to(pg, "#rating-title", "start", 1200)
    pg.wait_for_timeout(3600)
    r.mark("b2")
    return r.close(), [(r.marks["a1"], r.marks["b1"]), (r.marks["a2"], r.marks["b2"])]


def record_practice(pw, tmp: Path, base: str) -> tuple[Path, list[tuple[float, float]]]:
    r = Rec(pw, tmp)
    pg = r.page
    pg.goto(base + "/web/practice.html", wait_until="load")
    pg.wait_for_selector("#task-box:not([hidden])")
    pg.mouse.move(0, 0)
    pg.wait_for_timeout(1400)
    r.mark("a1")
    pg.wait_for_timeout(1000)
    scroll_to(pg, "#task-box", "center", 1100)
    glide(pg, "#answer")
    pg.keyboard.type("100000", delay=110)
    pg.wait_for_timeout(400)
    glide(pg, "#check")
    pg.wait_for_timeout(700)
    r.mark("b1")
    pg.wait_for_selector("#feedback:not([hidden])", timeout=120000)
    pg.mouse.move(0, 0)
    pg.wait_for_timeout(200)
    r.mark("a2")
    scroll_to(pg, "#feedback", "center", 1000)
    pg.wait_for_timeout(2600)
    if pg.locator("#next-hint:visible").count():
        glide(pg, "#next-hint")
        pg.wait_for_timeout(2800)
    r.mark("b2")
    return r.close(), [(r.marks["a1"], r.marks["b1"]), (r.marks["a2"], r.marks["b2"])]


# ------------------------------------------------------------------ монтаж
VF = f"fps={FPS},scale={W}:{H}:flags=lanczos,setsar=1,format=yuv420p"
ENC = ["-an", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p"]


def cut(ff: str, src: Path, spans: list[tuple[float, float]], out: Path, inner_xf: float = 0.35) -> None:
    """Вырезать куски и склеить их коротким переходом (ожидание ответа модели — между кусками)."""
    if len(spans) == 1:
        a, b = spans[0]
        run([ff, "-y", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(src), "-vf", VF, *ENC, str(out)])
        return
    inputs, filt, off, prev = [], [], 0.0, None
    for i, (a, b) in enumerate(spans):
        inputs += ["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(src)]
        filt.append(f"[{i}:v]{VF}[s{i}]")
    lens = [b - a for a, b in spans]
    prev = "s0"
    for i in range(1, len(spans)):
        off += lens[i - 1] - (inner_xf if i > 1 else 0)
        off_i = sum(lens[:i]) - i * inner_xf
        filt.append(f"[{prev}][s{i}]xfade=transition=fade:duration={inner_xf}:offset={off_i:.3f}[j{i}]")
        prev = f"j{i}"
    run([ff, "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filt), "-map", f"[{prev}]", *ENC, str(out)])


def caption(ff: str, src: Path, png: Path, spans: list[tuple[float, float]], out: Path) -> None:
    """Плашка поверх клипа на отрезках spans (с, от начала клипа), появление и уход 0,35 с."""
    filt, prev = [], "0:v"
    inputs = ["-i", str(src)]
    for i, (a, b) in enumerate(spans, start=1):
        inputs += ["-loop", "1", "-i", str(png)]
        filt.append(f"[{i}:v]format=rgba,fade=t=in:st={a:.3f}:d=0.35:alpha=1,"
                    f"fade=t=out:st={max(a, b - 0.35):.3f}:d=0.35:alpha=1[c{i}]")
        filt.append(f"[{prev}][c{i}]overlay=0:0:shortest=1:enable='between(t,{a:.3f},{b:.3f})'[o{i}]")
        prev = f"o{i}"
    run([ff, "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filt), "-map", f"[{prev}]", *ENC, str(out)])


def caption_multi(ff: str, src: Path, items: list[tuple[Path, float, float]], out: Path) -> None:
    filt, prev, inputs = [], "0:v", ["-i", str(src)]
    for i, (png, a, b) in enumerate(items, start=1):
        inputs += ["-loop", "1", "-i", str(png)]
        filt.append(f"[{i}:v]format=rgba,fade=t=in:st={a:.3f}:d=0.35:alpha=1,"
                    f"fade=t=out:st={max(a, b - 0.35):.3f}:d=0.35:alpha=1[c{i}]")
        filt.append(f"[{prev}][c{i}]overlay=0:0:shortest=1:enable='between(t,{a:.3f},{b:.3f})'[o{i}]")
        prev = f"o{i}"
    run([ff, "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filt), "-map", f"[{prev}]", *ENC, str(out)])


def join(ff: str, clips: list[Path], lens: list[float], out: Path) -> None:
    """Все части — плавным переходом XF; в начале проявление из чёрного, в конце уход в чёрный."""
    inputs, filt = [], []
    for i, c in enumerate(clips):
        inputs += ["-i", str(c)]
        filt.append(f"[{i}:v]{VF}[s{i}]")
    prev = "s0"
    for i in range(1, len(clips)):
        off = sum(lens[:i]) - i * XF
        filt.append(f"[{prev}][s{i}]xfade=transition=fade:duration={XF}:offset={off:.3f}[j{i}]")
        prev = f"j{i}"
    total = sum(lens) - (len(clips) - 1) * XF
    filt.append(f"[{prev}]fade=t=in:st=0:d=0.5,fade=t=out:st={total - 0.9:.3f}:d=0.9[v]")
    run([ff, "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filt), "-map", "[v]",
         "-an", "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
         "-movflags", "+faststart", str(out)])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--rec", required=True, help="каталог записи record_demo.py (zhol-demo.mp4, *.timeline.json)")
    ap.add_argument("--url", default="http://127.0.0.1:8000", help="сервис с моделью")
    ap.add_argument("--out", default=str(REPO / "video" / "out" / "zhol-2min.mp4"))
    ap.add_argument("--total", type=float, default=120.0, help="длина ролика, с")
    ap.add_argument("--allow-rule", action="store_true", help="пробный прогон на шаблонах (без модели)")
    args = ap.parse_args(argv)

    ff = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
    fp = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"
    info = json.loads(urllib.request.urlopen(args.url + "/demo/info", timeout=5).read())
    if info.get("backend") == "rule" and not args.allow_rule:
        sys.exit("сервис на шаблонах (rule): для ролика нужна модель (или --allow-rule для пробы)")

    rec = Path(args.rec)
    live_src = rec / "zhol-demo.mp4"
    tl = json.loads((rec / "zhol-demo.timeline.json").read_text(encoding="utf-8"))
    m = tl["video"]["marks"] if "video" in tl else tl["marks"]
    z = max(m.get("start", 0.0) - 0.2, 0.0)  # так режет record_demo.make_mp4
    live_len = duration(fp, live_src)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="zhol-montage-"))
    with sync_playwright() as pw:
        caps = render_captions(pw, work)
        print("запись: слайды…", flush=True)
        s1 = record_slide(pw, work / "s1", 1, 6.0)
        s2 = record_slide(pw, work / "s2", 2, 7.0)
        s4 = record_slide(pw, work / "s4", 4, 12.0)
        s6 = record_slide(pw, work / "s6", 6, 12.0)
        print("запись: кабинет учителя (модель разбирает класс)…", flush=True)
        te = record_teacher(pw, work / "te", args.url)
        print("запись: тренажёр…", flush=True)
        pr = record_practice(pw, work / "pr", args.url)

    print("монтаж…", flush=True)
    parts: dict[str, Path] = {}
    for name, (src, spans) in {"s1": s1, "s2": s2, "s4": s4, "s6": s6, "te": te, "pr": pr}.items():
        cut(ff, src, spans, work / f"{name}.mp4")
        parts[name] = work / f"{name}.mp4"

    # подписи на живой записи: показ — до Esc, главная — до итога, итог — до конца
    t = lambda k, d=None: (m[k] - z) if k in m else d  # noqa: E731
    items = [(caps["live"], (t("tour:cover", 0.3) or 0.3) + 0.4, (t("tour:esc") or 30.0) - 0.2)]
    if t("page:home") is not None:
        items.append((caps["page"], t("page:home") + 0.3, (t("page:lesson") or live_len) - 0.2))
    if t("page:lesson") is not None:
        items.append((caps["lesson"], t("page:lesson") + 0.3, live_len - 0.4))
    caption_multi(ff, live_src, items, work / "live.mp4")
    for key, name in (("teacher", "te"), ("practice", "pr")):
        d = duration(fp, parts[name])
        caption(ff, parts[name], caps[key], [(0.5, d - 0.4)], work / f"{name}c.mp4")
        parts[name] = work / f"{name}c.mp4"

    order = ["s1", "s2", "live", "te", "pr", "s4", "s6"]
    parts["live"] = work / "live.mp4"
    lens = [duration(fp, parts[k]) for k in order]
    # последний слайд добирает длину до --total; слайд 4 — запас, если живых частей больше
    rest = args.total - (sum(lens[:-1]) - (len(order) - 1) * XF)
    if rest < 5.0:
        cut4 = max(5.0, lens[5] - (5.0 - rest))
        run([ff, "-y", "-v", "error", "-i", str(parts["s4"]), "-t", f"{cut4:.3f}", *ENC, str(work / "s4t.mp4")])
        parts["s4"] = work / "s4t.mp4"
        lens[5] = duration(fp, parts["s4"])
        rest = args.total - (sum(lens[:-1]) - (len(order) - 1) * XF)
    rest = min(rest, lens[-1])
    run([ff, "-y", "-v", "error", "-i", str(parts["s6"]), "-t", f"{rest:.3f}", *ENC, str(work / "s6t.mp4")])
    parts["s6"] = work / "s6t.mp4"
    lens[-1] = duration(fp, parts["s6"])
    join(ff, [parts[k] for k in order], lens, out)
    print(f"готово: {out} · {duration(fp, out):.1f} с · части: "
          + ", ".join(f"{k} {v:.1f}" for k, v in zip(order, lens)), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
