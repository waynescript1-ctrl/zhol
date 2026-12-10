#!/usr/bin/env python3
"""Ролик «Жол» на 2:00 в стиле клипа Apple: чёрная сцена, светлые окна продукта, текстовые карточки, своя музыка.

Шаги (каждый можно запустить отдельно, результаты — в --work):
  record  — кабинет учителя и тренажёр заново, светлая тема (функции из montage.py, модель отвечает по-настоящему);
  cards   — текстовые карточки и подложки окна: HTML → Playwright, покадрово (анимации на паузе, currentTime = t);
  audio   — музыка офлайн: MIDI (до мажор, 108 BPM, C–G–Am–F; фортепиано, струнные, челеста, тихие ударные,
            арфа на стыках) → video/render_music.swift (встроенные инструменты macOS, gs_instruments.dls) → loudnorm −16 LUFS;
  build   — сборка: окна продукта целиком (скругление, тень, медленный дрейф 1.00→1.03 без наездов),
            переходы через чёрный, звук, ровно 120 с.

  Нужны macOS (swift и встроенный банк инструментов), ffmpeg, Playwright и запущенный сервис с моделью.
  python video/keynote.py all --url http://127.0.0.1:8000      # результат — в video/out/ (в git не попадает)

Текст на экране — только из списка фактов (см. CARDS/CAPTIONS ниже). Ответы в окнах — настоящие ответы модели.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

FF = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
FP = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"
W, H, FPS = 1920, 1080, 30
TOTAL = 120.0


def run(cmd: list[str], quiet: bool = True) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit("ошибка: " + " ".join(cmd[:6]) + "\n" + (r.stderr or r.stdout)[-2500:])
    return r.stderr


def duration(path: Path) -> float:
    out = subprocess.run([FP, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(json.loads(out)["format"]["duration"])


# ================================================================== record
def cmd_record(args) -> None:
    """Кабинет учителя и тренажёр — светлая тема. Записи и отрезки (без ожидания модели) → work/rec.json."""
    import montage
    from playwright.sync_api import sync_playwright

    base_rec = montage.Rec

    class LightRec(base_rec):  # тот же Rec, только светлая тема
        def __init__(self, pw, tmp, lang="ru", dark=False, storage=None):
            super().__init__(pw, tmp, lang=lang, dark=False, storage=storage)

    montage.Rec = LightRec
    # класс из 22 записей модель разбирает долго (машина нагружена) — ждём до 15 минут, ожидание вырезается
    orig_wait = None
    from playwright.sync_api import Page
    orig_wait = Page.wait_for_selector

    def long_wait(self, selector, **kw):
        if kw.get("timeout", 0) >= 120000:
            kw["timeout"] = 900000
        return orig_wait(self, selector, **kw)

    Page.wait_for_selector = long_wait
    work = Path(args.work)
    out = json.loads((work / "rec.json").read_text()) if (work / "rec.json").exists() else {}
    with sync_playwright() as pw:
        for key, fn, sub in (("practice", montage.record_practice, "rec_pr"), ("teacher", montage.record_teacher, "rec_te")):
            if key in out and Path(out[key]["src"]).exists():
                continue
            print("запись:", key, flush=True)
            t0 = time.monotonic()
            src, spans = fn(pw, work / sub, args.url)
            out[key] = {"src": str(src), "spans": spans}
            (work / "rec.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
            print(f"  готово за {time.monotonic() - t0:.0f} с:", spans, flush=True)


# ================================================================== стиль
FONT = "-apple-system, BlinkMacSystemFont, 'SF Pro Display', 'SF Pro Text', system-ui, sans-serif"
BLUE, BLUE2, GRAY = "#3D6BFF", "#8AB4FF", "#86868B"
WIN = dict(x=208, y=176, w=1504, h=846, r=16)       # окно продукта: 78 % ширины; над ним заголовок и пояснение
SRC_W, SRC_H = 1280, 720
LOGO = ('<svg viewBox="0 0 24 24" class="logo"><defs><filter id="bl" x="-300%" y="-300%" width="700%" height="700%">'
        '<feGaussianBlur stdDeviation="1.7"/></filter></defs>'
        f'<circle class="bloom" cx="20" cy="12" r="3.2" fill="{BLUE}" filter="url(#bl)"/>'
        '<path class="road" pathLength="1" d="M4 18 C9 18 9 6 14 6 S20 12 20 12" '
        'fill="none" stroke="#fff" stroke-width="1.5" stroke-linecap="round"/>'
        '<circle class="dot a" cx="4" cy="18" r="2" fill="#000" stroke="#fff" stroke-width="1.5"/>'
        f'<circle class="dot b" cx="20" cy="12" r="2" fill="#000" stroke="{BLUE}" stroke-width="1.5"/>'
        f'<circle class="core" cx="20" cy="12" r="1.1" fill="{BLUE2}"/></svg>')

BASE_CSS = f"""
html,body{{margin:0;width:{W}px;height:{H}px;background:#000;overflow:hidden}}
#stage{{position:absolute;inset:0;background:#000}}
#glow{{position:absolute;inset:0;background:
  radial-gradient(ellipse 58% 46% at 50% -10%, rgba(61,107,255,.30) 0%, rgba(61,107,255,.13) 38%, rgba(61,107,255,.04) 62%, rgba(61,107,255,0) 78%)}}
#grain{{position:absolute;inset:0;opacity:.05;mix-blend-mode:screen;background-image:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='256' height='256'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 .55 0'/></filter><rect width='256' height='256' filter='url(%23n)'/></svg>")}}
.card{{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;
  font-family:{FONT};color:#fff;text-align:center;-webkit-font-smoothing:antialiased;text-rendering:geometricPrecision}}
.line{{white-space:nowrap}}
.xl{{font-weight:700;font-size:124px;letter-spacing:-.04em;line-height:1.1}}
.l{{font-weight:700;font-size:112px;letter-spacing:-.036em;line-height:1.1}}
.m{{font-weight:600;font-size:50px;letter-spacing:-.02em;line-height:1.25;margin-top:20px;color:{GRAY}}}
.kz{{font-weight:700;font-size:78px;letter-spacing:-.03em;line-height:1.15}}
.ru{{font-weight:500;font-size:44px;letter-spacing:-.015em;line-height:1.3;margin-top:18px;color:{GRAY}}}
.w{{display:inline-block;white-space:pre;padding-bottom:.14em;margin-bottom:-.14em}}
.g{{color:{GRAY}}}
.brand{{display:flex;align-items:center;gap:32px}}
.brand .logo{{width:150px;height:150px;overflow:visible}}
.brand .word{{font-weight:700;font-size:172px;letter-spacing:-.04em;line-height:1;display:inline-block;text-align:center;white-space:nowrap}}
.brand.small{{margin-bottom:54px;gap:20px}} .brand.small .logo{{width:88px;height:88px}} .brand.small .word{{font-size:96px}}
.tag{{margin-top:40px;font-weight:300;font-size:30px;letter-spacing:.42em;text-transform:uppercase;color:{GRAY};padding-left:.42em}}
.title{{position:absolute;left:0;right:0;font-family:{FONT};text-align:center;-webkit-font-smoothing:antialiased;white-space:nowrap}}
"""

# Карточки: строки (класс, [(текст, стиль)]); стиль: "w" белый, "g" серый, "grad" градиент бренда.
CARDS = {
    "c_logo": dict(dur=5.8, brand="big", glow_in=True, tag="ИИ-репетитор", lines=[]),
    "c_err": dict(dur=3.5, lines=[("xl", [("Ученик ошибся.", "w")])]),
    "c_ready": dict(dur=4.1, lines=[("xl", [("Готовый ответ", "w")]), ("xl", [("ничему не научит.", "grad")])]),
    "c_path": dict(dur=3.9, lines=[("xl", [("Жол ", "w"), ("показывает путь.", "grad")])]),
    "c_teacher": dict(dur=3.0, lines=[("xl", [("Для учителя.", "w")])]),
    "c_student": dict(dur=3.0, lines=[("xl", [("Для ученика.", "w")])]),
    "c_f1": dict(dur=3.3, lines=[("l", [("Без интернета.", "w")]), ("m", [("Работает на обычном компьютере.", "g")])]),
    "c_f2": dict(dur=3.3, lines=[("l", [("4 ядра. 8 ГБ.", "w")]), ("m", [("Без видеокарты.", "g")])]),
    "c_f3": dict(dur=3.3, lines=[("l", [("Qwen3.5-0.8B", "grad")]), ("m", [("Дообучена методом LoRA.", "g")])]),
    "c_f4": dict(dur=3.3, lines=[("l", [("354 МБ.", "w")]), ("m", [("Файл модели.", "g")])]),
    "c_f5": dict(dur=3.3, lines=[("l", [("Русский и казахский.", "w")])]),
    "c_end": dict(dur=10.0, brand="small", exit=False, lines=[
        ("kz", [("Жауапты айтпайды — ", "w"), ("жолды көрсетеді.", "grad")]),
        ("ru", [("Не говорит ответ — показывает путь.", "g")])]),
}

ANIM_JS = r"""
window.setup = (o) => {
  const E = 'cubic-bezier(.16,1,.3,1)', IO = 'cubic-bezier(.65,0,.35,1)';
  // градиент бренда: один на всю фразу, у каждого слова — своё смещение фона
  document.querySelectorAll('.card .line').forEach(ln => {
    const gs = [...ln.querySelectorAll('.w.grad')];
    if (!gs.length) return;
    const L = Math.min(...gs.map(g => g.getBoundingClientRect().left));
    const R = Math.max(...gs.map(g => g.getBoundingClientRect().right));
    gs.forEach(g => {
      const r = g.getBoundingClientRect();
      Object.assign(g.style, {backgroundImage: 'linear-gradient(90deg,#3D6BFF,#8AB4FF)',
        backgroundSize: (R - L) + 'px 100%', backgroundPosition: (L - r.left) + 'px 0', backgroundRepeat: 'no-repeat',
        webkitBackgroundClip: 'text', backgroundClip: 'text', color: 'transparent'});
    });
  });
  let last = 0;
  const A = (el, kf, dur, delay, ease) => { el.animate(kf, {duration: dur*1000, delay: delay*1000, easing: ease || E, fill: 'both'});
                                            last = Math.max(last, dur + delay); };
  const brand = document.querySelector('.brand');
  let base = o.start;
  if (brand) {
    const word = brand.querySelector('.word');
    word.style.width = word.getBoundingClientRect().width + 'px';
    const road = brand.querySelector('.road');
    road.style.strokeDasharray = '1';
    const fit = (c) => { c.style.transformBox = 'fill-box'; c.style.transformOrigin = 'center'; };
    brand.querySelectorAll('circle').forEach(fit);
    A(brand.querySelector('.dot.a'), [{opacity:0, transform:'scale(.3)'}, {opacity:1, transform:'scale(1)'}], .5, .1);
    A(road, [{strokeDashoffset: 1}, {strokeDashoffset: 0}], 1.2, .3, IO);
    A(brand.querySelector('.dot.b'), [{opacity:0, transform:'scale(.3)'}, {opacity:1, transform:'scale(1)'}], .45, 1.38);
    A(brand.querySelector('.core'), [{opacity:0}, {opacity:1}], .5, 1.5, 'ease-out');
    A(brand.querySelector('.bloom'), [{opacity:0, transform:'scale(.4)'}, {opacity:.95, transform:'scale(1.5)', offset:.35},
                                      {opacity:.55, transform:'scale(1.1)'}], 1.4, 1.5, 'ease-out');
    A(word, [{opacity:0, filter:'blur(14px)', letterSpacing:'.16em'}, {opacity:1, filter:'blur(0px)', letterSpacing:'-.04em'}],
      1.25, 1.55, 'cubic-bezier(.2,.8,.2,1)');
    base = 2.6;
  }
  const tag = document.querySelector('.tag');
  if (tag) A(tag, [{opacity:0, transform:'translateY(10px)', letterSpacing:'.62em'}, {opacity:1, transform:'none', letterSpacing:'.42em'}],
             1.1, 2.9, 'cubic-bezier(.2,.8,.2,1)');
  const lineOf = new Map();
  document.querySelectorAll('.card .line').forEach((ln, li) => ln.querySelectorAll('.w').forEach(w => lineOf.set(w, li)));
  let k = 0, prev = -1;
  for (const w of document.querySelectorAll('.card .line .w')) {
    const li = lineOf.get(w);
    if (li !== prev) { if (prev >= 0) base += o.lineGap; prev = li; k = 0; }
    A(w, [{opacity:0, transform:'translateY(20px)', filter:'blur(12px)'}, {opacity:1, transform:'translateY(0)', filter:'blur(0px)'}],
      .9, base + k * 0.09);
    k++;
  }
  if (o.glowIn) document.getElementById('glow').animate([{opacity:0},{opacity:1}], {duration: 1600, easing: 'ease-out', fill: 'both'});
  if (o.exit) document.querySelector('.card').animate(
      [{opacity:1, filter:'blur(0px)', transform:'translateY(0)'}, {opacity:0, filter:'blur(10px)', transform:'translateY(-12px)'}],
      {duration: 500, delay: (o.dur - 0.5)*1000, easing: 'cubic-bezier(.4,0,1,1)', fill: 'both'});
  document.getAnimations().forEach(a => a.pause());
  return last;
};
window.seek = (t) => { document.getAnimations().forEach(a => { a.currentTime = t * 1000; }); };
"""


def esc(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def words_html(segs) -> str:
    out = []
    for text, st in segs:
        parts = text.split(" ")
        for i, wd in enumerate(parts):
            if not wd:
                continue
            sp = " " if i < len(parts) - 1 or text.endswith(" ") else ""
            cls = {"w": "", "g": " g", "grad": " grad"}[st]
            out.append(f'<span class="w{cls}">{esc(wd)}{sp}</span>')
    return "".join(out)


def card_html(spec) -> str:
    body = ""
    if spec.get("brand"):
        cls = "brand" + (" small" if spec["brand"] == "small" else "")
        body += f'<div class="{cls}">{LOGO}<span class="word">Жол</span></div>'
    if spec.get("tag"):
        body += f'<div class="tag">{esc(spec["tag"])}</div>'
    for cls, segs in spec["lines"]:
        body += f'<div class="line {cls}">{words_html(segs)}</div>'
    return (f"<html><head><meta charset='utf-8'><style>{BASE_CSS}</style></head><body><div id='stage'>"
            f"<div id='glow'></div><div id='grain'></div><div class='card'>{body}</div></div>"
            f"<script>{ANIM_JS}</script></body></html>")


# Планы продукта: заголовок и пояснение — только то, что видно в кадре и есть в списке фактов.
# zoom — прежние цели наезда (v2); в v3 не используется: окно всегда целиком, только дрейф 1.00 → 1.03.
SECTIONS = {
    "s_live": [
        dict(src="live", span=(10.3, 17.8), title="Ошибку находит модель.", sub="Ответ ученика — 18. Разбор пишет модель.",
             zoom=(669, 360, 1.1, 1.6, 2.2)),
        dict(src="live", span=(22.0, 31.6), title="По-русски и по-казахски.", sub="Тот же разбор — на казахском языке.",
             zoom=(669, 360, 1.1, 1.8, 2.4)),
        dict(src="live", span=(33.9, 40.9), title="Ученик решает сам.", sub="Выбирает задачу и вписывает свой ответ.",
             zoom=(556, 407, 1.15, 1.8, 1.8)),
        dict(src="live", span=(46.85, 55.0), title="Подсказки — по одной.", sub="Верный ответ модель не называет.",
             zoom=(836, 330, 1.6, 1.0, 1.8)),
        dict(src="live", span=(55.6, 62.4), title="Ответ ученик находит сам.", sub="Вторая попытка — верно.",
             zoom=(834, 330, 1.6, 2.4, 1.6)),
        dict(src="live", span=(62.3, 67.95), title="Итог — для учителя.", sub="Путь ученика: задача решена после подсказок.",
             zoom=(640, 380, 1.3, 2.5, 1.8)),
    ],
    "s_teacher": [
        dict(src="teacher", span=(1.2, 5.6), title="Кабинет учителя.", sub="Ответы класса — из CSV.",
             zoom=(640, 300, 1.6, 0.6, 1.8)),
        dict(src="teacher", span=(189.5, 194.4), title="Сводка по классу.", sub="Ответы по предметам и языкам.",
             zoom=(640, 430, 1.3, 1.4, 1.8)),
        dict(src="teacher", span=(194.4, 198.8), title="Кому помочь первым.", sub="Список для учителя — по ответам класса.",
             zoom=(630, 350, 1.28, 1.2, 1.8)),
    ],
    "s_practice": [
        dict(src="practice", span=(2.6, 8.9), title="Тренажёр.", sub="Ученик решает задачу и проверяет ответ.",
             zoom=(640, 370, 1.3, 1.0, 1.8)),
        dict(src="practice", span=(34.25, 41.35), title="Ошибка — в «Тетрадь ошибок».", sub="И снова подсказки — по одной.",
             zoom=(640, 420, 1.3, 0.9, 1.8)),
    ],
}
ORDER = ["c_logo", "c_err", "c_ready", "c_path", "s_live", "c_teacher", "s_teacher", "c_student", "s_practice",
         "c_f1", "c_f2", "c_f3", "c_f4", "c_f5", "c_end"]
XF = 0.5   # мягкий сдвиг между планами одного раздела


def cmd_cards(args) -> None:
    """Карточки (PNG-последовательности 30 к/с), подложка окна с тенью, маска скругления, заголовки планов."""
    from playwright.sync_api import sync_playwright
    work = Path(args.work) / "v2"
    work.mkdir(parents=True, exist_ok=True)
    durs = json.loads((work / "durs.json").read_text()) if (work / "durs.json").exists() else {}
    only = set(args.only.split(",")) if args.only else None
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        pg = br.new_page(viewport={"width": W, "height": H})
        x, y, w, h, r = (WIN[k] for k in ("x", "y", "w", "h", "r"))
        pg.set_content(f"<html><head><style>{BASE_CSS}</style></head><body><div id='stage'><div id='glow'></div>"
                       f"<div id='grain'></div><div style='position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px;"
                       f"border-radius:{r}px;background:#0b0c10;box-shadow:0 50px 140px rgba(0,0,0,.85),0 18px 50px rgba(0,0,0,.6),"
                       f"0 0 0 1px rgba(255,255,255,.07),0 0 120px rgba(61,107,255,.10)'></div></div></body></html>")
        pg.screenshot(path=str(work / "bgwin.png"))
        pg.set_content(f"<html><body style='margin:0;background:#000'><div style='width:{w}px;height:{h}px;"
                       f"border-radius:{r}px;background:#fff'></div></body></html>")
        pg.set_viewport_size({"width": w, "height": h})
        pg.screenshot(path=str(work / "mask.png"))
        pg.set_viewport_size({"width": W, "height": y})
        for sec, shots in SECTIONS.items():
            for i, sh in enumerate(shots):
                pg.set_content(f"<html><head><meta charset='utf-8'><style>{BASE_CSS} html,body{{height:{y}px;background:transparent}}</style>"
                               f"</head><body><div class='title' style='top:34px;font-size:64px;font-weight:700;letter-spacing:-.03em;"
                               f"line-height:76px;color:#fff'>{esc(sh['title'])}</div>"
                               f"<div class='title' style='top:114px;font-size:30px;font-weight:500;letter-spacing:-.01em;"
                               f"line-height:36px;color:{GRAY}'>{esc(sh['sub'])}</div></body></html>")
                pg.evaluate("document.fonts.ready")
                pg.screenshot(path=str(work / f"title_{sec}_{i}.png"), omit_background=True)
        pg.set_viewport_size({"width": W, "height": H})
        for name, spec in CARDS.items():
            if only and name not in only:
                continue
            dur = durs.get(name, spec["dur"])
            n = round(dur * FPS)
            d = work / name
            shutil.rmtree(d, ignore_errors=True)
            d.mkdir()
            pg.set_content(card_html(spec))
            pg.evaluate("document.fonts.ready")
            exit_ = spec.get("exit", True)
            t_in = pg.evaluate("o => window.setup(o)", {"start": 0.15, "lineGap": 0.42, "exit": exit_, "dur": dur,
                                                       "glowIn": spec.get("glow_in", False)}) + 0.05
            hold = None
            for i in range(n):
                t = i / FPS
                f = d / f"{i:05d}.png"
                static = t_in < t < dur - 0.55 if exit_ else t > t_in
                if static and hold is not None:
                    os.link(hold, f)
                    continue
                pg.evaluate("t => window.seek(t)", t)
                pg.screenshot(path=str(f))
                if static:
                    hold = f
            print(f"карточка {name}: {n} кадров (анимация {t_in:.2f} с)", flush=True)
        br.close()


# ================================================================== audio
# Музыка на встроенных инструментах macOS: Python сочиняет MIDI (SMF type 1, вручную), video/render_music.swift
# рендерит его офлайн через AVAudioEngine + AVAudioUnitSampler из gs_instruments.dls (General MIDI) с реверберацией
# Large Hall; ffmpeg доводит громкость до −16 LUFS. До мажор, 108 BPM, I–V–vi–IV по такту.
# Фортепиано (GM 0) — аккорды и арпеджио восьмыми; струнные (GM 48) — тянущиеся аккорды; челеста (GM 8) — мелодия
# во второй половине; ударные (канал 10) — только в продуктовой части, тихо; на каждом стыке — глиссандо арфы (GM 46)
# по нотам текущего аккорда. Финал — аккорд C с педалью и долгим затуханием.
import random

BPM = 108
SPB = 60 / BPM
BAR = 4 * SPB
PPQ = 480
PIANO = {"C": [60, 64, 67], "G": [59, 62, 67], "Am": [60, 64, 69], "F": [60, 65, 69]}
LHN = {"C": 48, "G": 43, "Am": 45, "F": 41}
ARPN = {"C": [72, 76, 79, 76], "G": [71, 74, 79, 74], "Am": [72, 76, 81, 76], "F": [72, 77, 81, 77]}
STR = {"C": [48, 55, 64], "G": [43, 50, 59], "Am": [45, 52, 60], "F": [41, 48, 57]}
HARP = {"C": [60, 64, 67, 72, 76], "G": [59, 62, 67, 71, 74], "Am": [60, 64, 69, 72, 76], "F": [60, 65, 69, 72, 77]}
CEL = {"C": [(0, 76), (2, 79)], "G": [(0, 74)], "Am": [(0, 72), (2, 76)], "F": [(0, 72)]}
PROG = ["C", "G", "Am", "F"]


def vlq(n: int) -> bytes:
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append(0x80 | (n & 0x7F))
        n >>= 7
    return bytes(reversed(out))


def smf_track(events) -> bytes:
    """events: (секунды, порядок, байты) → MTrk (порядок: 0 — note off / педаль вверх, 1 — остальное)."""
    data, last = b"", 0
    for sec, _, ev in sorted(events, key=lambda e: (round(max(e[0], 0) / SPB * PPQ), e[1])):
        tk = round(max(sec, 0) / SPB * PPQ)
        data += vlq(tk - last) + ev
        last = tk
    data += b"\x00\xff\x2f\x00"
    return b"MTrk" + len(data).to_bytes(4, "big") + data


def compose_midi(plan: dict, path: Path) -> None:
    rnd = random.Random(7)
    ie, prod_end = plan["intro_end"], plan["starts"]["c_f1"]
    cel0, total = plan["starts"]["s_teacher"], plan["total"]
    final_bar = int((total - 9.0) // BAR) + 1          # последний такт — тоника до конца
    t_final = final_bar * BAR
    piano, strings, cel, harp, drums = [], [], [], [], []

    def note(lst, ch, t, n, v, d):
        v = max(1, min(127, int(v)))
        lst.append((t, 1, bytes([0x90 | ch, n, v])))
        lst.append((t + d, 0, bytes([0x80 | ch, n, 0])))

    for b in range(final_bar):
        t0 = b * BAR
        c = PROG[b % 4]
        hum = lambda: rnd.uniform(-0.008, 0.008)  # noqa: E731
        piano.append((t0 + 0.01, 1, bytes([0xB0, 64, 127])))           # педаль на такт
        piano.append((t0 + BAR - 0.03, 0, bytes([0xB0, 64, 0])))
        note(piano, 0, t0 + hum(), LHN[c], rnd.randint(54, 62), BAR - 0.05)
        for n in PIANO[c]:
            note(piano, 0, t0 + hum(), n, rnd.randint(56, 66), 1.6)
        if t0 < ie:      # вступление: только фортепиано и струнные, второй мягкий аккорд на третью долю
            for n in PIANO[c]:
                note(piano, 0, t0 + 2 * SPB + hum(), n, rnd.randint(48, 56), 1.0)
        else:            # арпеджио восьмыми
            for k in range(8):
                note(piano, 0, t0 + k * SPB / 2 + hum(), ARPN[c][k % 4], rnd.randint(50, 62) + (6 if k % 2 == 0 else 0), SPB * 0.9)
        for n in STR[c]:
            note(strings, 1, t0 + 0.02, n, rnd.randint(36, 44) if t0 >= ie else 34, BAR - 0.02)
        if cel0 <= t0 < t_final - BAR:
            for beat, n in CEL[c]:
                note(cel, 2, t0 + beat * SPB, n, rnd.randint(50, 58), SPB * 1.6)
        if ie - 0.01 <= t0 < prod_end - 0.5:   # ударные — только в продуктовой части
            for k in range(8):
                tt = t0 + k * SPB / 2
                note(drums, 9, tt, 42, rnd.randint(20, 28), 0.08)
                if k in (0, 4):
                    note(drums, 9, tt, 36, rnd.randint(40, 48), 0.15)
                if k in (2, 6):
                    note(drums, 9, tt, 37, rnd.randint(30, 38), 0.1)
    # финал: аккорд C с педалью, долгое затухание; челеста — тоника сверху
    piano.append((t_final, 1, bytes([0xB0, 64, 127])))
    for n in [36, 48] + PIANO["C"] + [72]:
        note(piano, 0, t_final, n, 62 if n > 40 else 56, total + 4 - t_final)
    for n in STR["C"]:
        note(strings, 1, t_final + 0.02, n, 38, total - t_final - 1.0)
    note(cel, 2, t_final + 2 * SPB, 84, 48, 3.0)
    # стыки: глиссандо арфы по нотам текущего аккорда, ровно со стыка
    for tc, _ in plan["cuts"]:
        c = "C" if tc >= t_final else PROG[int(tc // BAR) % 4]
        for i, n in enumerate(HARP[c]):
            note(harp, 3, tc + i * 0.065, n, rnd.randint(36, 44), 1.4)
    tempo = (b"\x00\xff\x51\x03" + round(60e6 / BPM).to_bytes(3, "big") + b"\x00\xff\x58\x04\x04\x02\x18\x08")
    tr0 = b"MTrk" + (len(tempo) + 4).to_bytes(4, "big") + tempo + b"\x00\xff\x2f\x00"
    progs = [(0, 0), (1, 48), (2, 8), (3, 46), (9, 0)]
    tracks = [tr0]
    for (ch, pg), evs in zip(progs, (piano, strings, cel, harp, drums)):
        tracks.append(smf_track([(0.0, 0, bytes([0xC0 | ch, pg]))] + evs))
    path.write_bytes(b"MThd" + (6).to_bytes(4, "big") + (1).to_bytes(2, "big") + len(tracks).to_bytes(2, "big")
                     + PPQ.to_bytes(2, "big") + b"".join(tracks))


def cmd_audio(args) -> None:
    work = Path(args.work)
    plan = json.loads((work / "plan.json").read_text())
    total = plan["total"]
    a = work / "audio4"
    a.mkdir(exist_ok=True)
    mid, caf = a / "music.mid", a / "music.caf"
    compose_midi(plan, mid)
    t0 = time.monotonic()
    r = subprocess.run(["/usr/bin/swift", str(Path(__file__).resolve().parent / "render_music.swift"), str(mid), str(caf),
                        f"{total + 5}"], capture_output=True, text=True)
    if r.returncode:
        sys.exit("swift: " + (r.stderr or r.stdout)[-2000:])
    print(r.stdout.strip(), f"({time.monotonic() - t0:.0f} с)", flush=True)
    pre = f"atrim=0:{total},lowpass=f=12000,afade=t=in:st=0:d=1.0,afade=t=out:st={total - 3.5:.2f}:d=3.5"
    err = subprocess.run([FF, "-v", "info", "-i", str(caf), "-af", pre + ",loudnorm=I=-16:TP=-1.6:LRA=11:print_format=json",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    js = json.loads(err[err.rindex("{"):err.rindex("}") + 1])
    ln = (f"loudnorm=I=-16:TP=-1.6:LRA=11:measured_I={js['input_i']}:measured_TP={js['input_tp']}:"
          f"measured_LRA={js['input_lra']}:measured_thresh={js['input_thresh']}:offset={js['target_offset']}:linear=true")
    run([FF, "-y", "-v", "error", "-i", str(caf), "-af", pre + "," + ln + ",aresample=48000", "-c:a", "pcm_s16le",
         str(a / "music.wav")])
    # тест 25 с: начало (фортепиано и струнные) + кусок с ударными
    mid_t = plan["starts"]["s_live"] + 8
    run([FF, "-y", "-v", "error", "-i", str(a / "music.wav"), "-filter_complex",
         f"[0]atrim=0:12.5,asetpts=N/SR/TB[a];[0]atrim={mid_t}:{mid_t + 12.5},asetpts=N/SR/TB[b];"
         "[a][b]acrossfade=d=0.6,afade=t=out:st=23.4:d=1[o]", "-map", "[o]", "-c:a", "aac", "-b:a", "192k",
         str(work / "music_test.m4a")])
    print("музыка:", a / "music.wav", flush=True)


# ================================================================== план и сборка
def sources(args) -> dict:
    rec = json.loads((Path(args.work) / "rec.json").read_text())
    return {"live": str(Path(args.rec) / "zhol-demo.mp4"), "teacher": rec["teacher"]["src"], "practice": rec["practice"]["src"]}


def make_plan(args) -> dict:
    work = Path(args.work) / "v2"
    work.mkdir(parents=True, exist_ok=True)
    src = sources(args)
    segs = []
    for name in ORDER:
        if name.startswith("c_"):
            segs.append(dict(kind="card", name=name, dur=CARDS[name]["dur"]))
        else:
            shots = [dict(sh, src=src[sh["src"]], dur=sh["span"][1] - sh["span"][0]) for sh in SECTIONS[name]]
            segs.append(dict(kind="sec", name=name, shots=shots))
    def sec_len(sg):
        return sum(round(s["dur"] * FPS) for s in sg["shots"]) / FPS - XF * (len(sg["shots"]) - 1)
    for sg in segs:
        if sg["kind"] == "sec":
            sg["dur"] = sec_len(sg)
    rest = TOTAL - sum(sg["dur"] for sg in segs)
    by = {sg["name"]: sg for sg in segs}
    for name, cap in (("c_end", 10.5), ("c_f1", 3.6), ("c_f2", 3.6), ("c_f3", 3.6), ("c_f4", 3.5), ("c_f5", 3.6),
                      ("c_logo", 6.4), ("c_path", 4.2), ("c_end", 12.0)):
        if rest <= 0:
            break
        add = min(rest, cap - by[name]["dur"])
        if add > 0:
            by[name]["dur"] += add
            rest -= add
    if rest < 0:   # длиннее 120 с — укоротить последний план живого показа
        last = by["s_live"]["shots"][-1]
        last["dur"] += rest
        by["s_live"]["dur"] = sec_len(by["s_live"])
    for sg in segs:
        if sg["kind"] == "card":
            sg["frames"] = round(sg["dur"] * FPS)
        else:
            for s in sg["shots"]:
                s["frames"] = round(s["dur"] * FPS)
            sg["frames"] = sum(s["frames"] for s in sg["shots"]) - round(XF * FPS) * (len(sg["shots"]) - 1)
    segs[-1]["frames"] += round(TOTAL * FPS) - sum(sg["frames"] for sg in segs)
    segs[-1]["dur"] = segs[-1]["frames"] / FPS
    for i, sg in enumerate(segs):
        prev = segs[i - 1]["kind"] if i else None
        nxt = segs[i + 1]["kind"] if i + 1 < len(segs) else None
        sg["fade_in"] = sg["kind"] == "sec" or prev == "sec"
        sg["fade_out"] = sg["kind"] == "sec" or nxt == "sec" or nxt is None
    # стыки (для звука): границы частей и середины сдвигов внутри разделов
    cuts, f = [], 0
    for sg in segs:
        if sg["kind"] == "sec":
            g = f
            for s in sg["shots"][:-1]:
                g += s["frames"] - round(XF * FPS)
                cuts.append([(g + round(XF * FPS) / 2) / FPS, 0.5])
        f += sg["frames"]
        if sg is not segs[-1]:
            cuts.append([f / FPS, 0.9])
    cuts.sort()
    starts, f = {}, 0
    for sg in segs:
        starts[sg["name"]] = f / FPS
        f += sg["frames"]
    plan = dict(total=TOTAL, segs=segs, cuts=cuts, starts=starts, intro_end=starts["s_live"], outro=starts["c_f4"],
                bell_start=starts["s_teacher"],
                test_from=60.0)
    (work / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1))
    (Path(args.work) / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1))
    (work / "durs.json").write_text(json.dumps({sg["name"]: sg["frames"] / FPS for sg in segs if sg["kind"] == "card"}))
    return plan


def punch(z: tuple, n: int) -> dict:
    """Наезд на главное место: центр и масштаб плавно (ease-in-out) от всего кадра к (cx, cy, s)."""
    cx, cy, s, t0, d = z
    hw, hh = SRC_W / 2, SRC_H / 2
    cx = min(max(cx, hw / s), SRC_W - hw / s)
    cy = min(max(cy, hh / s), SRC_H - hh / s)
    e = f"(clip((in/{FPS}-{t0})/{d},0,1)*clip((in/{FPS}-{t0})/{d},0,1)*(3-2*clip((in/{FPS}-{t0})/{d},0,1)))"
    sc = f"(1+{s - 1:.4f}*{e})"
    X = f"({hw}+{cx - hw:.2f}*{e})"
    Y = f"({hh}+{cy - hh:.2f}*{e})"
    return dict(x0=f"{X}-{hw}/{sc}", y0=f"{Y}-{hh}/{sc}", x1=f"{X}+{hw}/{sc}", y1=f"{Y}-{hh}/{sc}",
                x2=f"{X}-{hw}/{sc}", y2=f"{Y}+{hh}/{sc}", x3=f"{X}+{hw}/{sc}", y3=f"{Y}+{hh}/{sc}")


def drift(n: int, cx: float, cy: float, s1: float = 1.03) -> dict:
    """Очень медленный дрейф масштаба всего кадра 1.00 → 1.03 за план (центр — середина окна); окно видно целиком."""
    sc = f"(1+{s1 - 1:.4f}*in/{max(n - 1, 1)})"
    return dict(x0=f"{cx}-{cx}/{sc}", y0=f"{cy}-{cy}/{sc}", x1=f"{cx}+{W - cx}/{sc}", y1=f"{cy}-{cy}/{sc}",
                x2=f"{cx}-{cx}/{sc}", y2=f"{cy}+{H - cy}/{sc}", x3=f"{cx}+{W - cx}/{sc}", y3=f"{cy}+{H - cy}/{sc}")


def render_shot(work: Path, sec: str, i: int, sh: dict, out: Path) -> None:
    """План: окно целиком (без кадрирования внутрь), дрейф 1.00 → 1.03; заголовок над окном неподвижен."""
    n = sh["frames"]
    x, y, w, h = WIN["x"], WIN["y"], WIN["w"], WIN["h"]
    a, b = sh["span"]
    pe = drift(n, W / 2, y + h / 2)
    filt = [f"[1:v]setpts=PTS-STARTPTS,fps={FPS},scale={SRC_W}:{SRC_H},tpad=stop_mode=clone:stop_duration=3,"
            f"trim=end_frame={n},scale={w}:{h}:flags=lanczos,format=rgba[v]",
            f"[2:v]format=gray,trim=end_frame={n}[m]", "[v][m]alphamerge[vm]",
            f"[0:v]format=rgba,trim=end_frame={n}[bg]", f"[bg][vm]overlay={x}:{y},format=yuv444p,"
            "perspective=" + ":".join(f"{k}='{v}'" for k, v in pe.items()) + ":interpolation=cubic:eval=frame[c]",
            f"[3:v]format=rgba,trim=end_frame={n}[tt]", "[c][tt]overlay=0:0:format=yuv444,format=yuv420p[out]"]
    run([FF, "-y", "-v", "error", "-loop", "1", "-framerate", str(FPS), "-i", str(work / "bgwin.png"),
         "-ss", f"{a:.3f}", "-t", f"{b - a + 0.5:.3f}", "-i", sh["src"],
         "-loop", "1", "-framerate", str(FPS), "-i", str(work / "mask.png"),
         "-loop", "1", "-framerate", str(FPS), "-i", str(work / f"title_{sec}_{i}.png"),
         "-filter_complex", ";".join(filt), "-map", "[out]", "-frames:v", str(n), "-r", str(FPS),
         "-c:v", "libx264", "-preset", "fast", "-crf", "13", "-pix_fmt", "yuv420p", "-an", str(out)])


def render_section(work: Path, sg: dict, out: Path) -> None:
    parts = []
    for i, sh in enumerate(sg["shots"]):
        p = work / "shots" / f"{sg['name']}_{i}.mp4"
        p.parent.mkdir(exist_ok=True)
        t0 = time.monotonic()
        render_shot(work, sg["name"], i, sh, p)
        print(f"  план {sg['name']}_{i}: {sh['frames'] / FPS:.2f} с ({time.monotonic() - t0:.0f} с)", flush=True)
        parts.append(p)
    inputs, filt, prev, off = [], [], "0:v", 0
    for p in parts:
        inputs += ["-i", str(p)]
    for i in range(1, len(parts)):
        off += sg["shots"][i - 1]["frames"] - round(XF * FPS)
        filt.append(f"[{prev}][{i}:v]xfade=transition=smoothleft:duration={XF}:offset={off / FPS:.4f}[x{i}]")
        prev = f"x{i}"
    d = sg["frames"] / FPS
    filt.append(f"[{prev}]fade=t=in:st=0:d=0.6,fade=t=out:st={d - 0.45:.3f}:d=0.45,format=yuv420p[out]")
    run([FF, "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filt), "-map", "[out]", "-frames:v", str(sg["frames"]),
         "-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", "-an", str(out)])


def render_card(work: Path, sg: dict, out: Path) -> None:
    n = sg["frames"]
    d = n / FPS
    fl = []
    if sg["fade_in"]:
        fl.append("fade=t=in:st=0:d=0.4")
    if sg["fade_out"]:
        fo = 1.6 if sg["name"] == "c_end" else 0.45
        fl.append(f"fade=t=out:st={d - fo:.3f}:d={fo}")
    vf = ",".join(["format=yuv444p", *fl, "format=yuv420p"])
    run([FF, "-y", "-v", "error", "-framerate", str(FPS), "-i", str(work / sg["name"] / "%05d.png"), "-vf", vf,
         "-frames:v", str(n), "-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-tune", "grain",
         "-pix_fmt", "yuv420p", "-an", str(out)])


def cmd_plan(args) -> None:
    plan = make_plan(args)
    for sg in plan["segs"]:
        st = plan["starts"][sg["name"]]
        print(f"{st:6.2f}–{st + sg['frames'] / FPS:6.2f}  {sg['name']}  {sg['frames'] / FPS:.2f} с", flush=True)


def cmd_build(args) -> None:
    work = Path(args.work) / "v2"
    plan = json.loads((work / "plan.json").read_text())
    clips = work / "clips"
    clips.mkdir(exist_ok=True)
    only = set(args.only.split(",")) if args.only else None
    for sg in plan["segs"]:
        out = clips / f"{sg['name']}.mp4"
        if only and sg["name"] not in only and out.exists():
            continue
        t0 = time.monotonic()
        (render_section if sg["kind"] == "sec" else render_card)(work, sg, out)
        print(f"клип {sg['name']}: {duration(out):.2f} с ({time.monotonic() - t0:.0f} с)", flush=True)
    lst = work / "concat.txt"
    lst.write_text("".join(f"file '{clips / (sg['name'] + '.mp4')}'\n" for sg in plan["segs"]))
    music = Path(args.work) / "audio4" / "music.wav"
    run([FF, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(music),
         "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{TOTAL}",
         "-movflags", "+faststart", str(args.out)])
    print(f"готово: {args.out} · {duration(Path(args.out)):.2f} с", flush=True)
    if args.phone:
        run([FF, "-y", "-v", "error", "-i", str(args.out), "-c:v", "libx264", "-preset", "medium", "-crf", "25",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(args.phone)])
        print(f"копия: {args.phone} · {Path(args.phone).stat().st_size / 1e6:.1f} МБ", flush=True)


# (остальные шаги ниже)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=["record", "plan", "cards", "audio", "build", "all"])
    ap.add_argument("--fresh-audio", action="store_true", help="audio: синтезировать дорожки заново")
    ap.add_argument("--only", default="", help="build: пересобрать только эти клипы (через запятую)")
    ap.add_argument("--rec", default="video/out/rec", help="каталог живой записи record_demo.py")
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--work", default="video/out/keynote")
    ap.add_argument("--out", default="video/out/zhol-keynote.mp4")
    ap.add_argument("--phone", default="video/out/zhol-keynote-phone.mp4")
    args = ap.parse_args(argv)
    Path(args.work).mkdir(parents=True, exist_ok=True)
    steps = ["record", "plan", "cards", "audio", "build"] if args.step == "all" else [args.step]
    for s in steps:
        globals()["cmd_" + s](args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
