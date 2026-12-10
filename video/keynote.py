#!/usr/bin/env python3
"""Ролик «Жол» на 2:00 в стиле клипа Apple: чёрная сцена, светлые окна продукта, текстовые карточки, своя музыка.

Шаги (каждый можно запустить отдельно, результаты — в --work):
  record  — кабинет учителя и тренажёр заново, светлая тема (функции из montage.py, модель отвечает по-настоящему);
  cards   — текстовые карточки и подложки окна: HTML → Playwright, покадрово (анимации на паузе, currentTime = t);
  audio   — музыка офлайн через ffmpeg (aevalsrc: pad, бас, арпеджио; реверб свёрткой с затухающим шумом; whoosh на переходах);
  build   — сборка: окна продукта (скругление, тень, наезд 1.00→1.04), переходы только через чёрный, звук, ровно 120 с.

  python video/keynote.py all --rec /private/tmp/claude-501/vid/rec --url http://127.0.0.1:8000 \
      --out /private/tmp/claude-501/vid/zhol-keynote.mp4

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
# zoom: (cx, cy, масштаб, начало наезда, длительность) — в координатах записи 1280×720.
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
# Светлая музыка в духе «inspiring corporate», офлайн, только ffmpeg (numpy нет): до мажор, 120 BPM,
# I–V–vi–IV (C–G–Am–F) по половине такта. Ведёт «фортепиано» аддитивным синтезом: 5 гармоник с лёгкой
# неравномерностью частот, у каждой своё затухание (верхние гаснут быстрее), щелчок «молоточка» — шум 5–10 мс.
# Аккорды, арпеджио восьмыми, мелодия из 5 нот во второй половине; мягкий pad; тихая бочка на 1 и 3 и хлопок
# на 2 и 4 только в середине; финал — тоника с длинным затуханием. Переходы — тихий щипок «калимбы» в тон аккорда
# ровно на стыке, на 11 дБ тише музыки. Сведение: lowpass 9 кГц, лёгкий реверб свёрткой, −16 LUFS, пик ≤ −1,5 dBFS.
SR = 32000
BEAT = 0.5                     # 120 BPM
SLOT = 1.0                     # аккорд — половина такта
FINAL = 114.0                  # с этой точки — тоника до конца
LH = [130.81, 98.00, 110.00, 87.31]                                    # левая рука: C3 G2 A2 F2
RH = [[261.63, 329.63, 392.00], [246.94, 293.66, 392.00], [261.63, 329.63, 440.00], [261.63, 349.23, 440.00]]
ARPN = [[523.25, 659.25, 783.99], [493.88, 587.33, 783.99], [523.25, 659.25, 880.00], [523.25, 698.46, 880.00]]
PADV = [[130.81, 196.00], [98.00, 146.83], [110.00, 164.81], [87.31, 130.81]]
MEL = [(0.0, 659.25), (1.0, 587.33), (2.0, 659.25), (2.5, 783.99), (3.0, 523.25)]   # E5 D5 E5 G5 C5 на цикл 4 с
ROOT5 = [523.25, 392.00, 440.00, 349.23]                                  # щипок перехода: тон текущего аккорда
AMP = [1.0, 0.42, 0.2, 0.1, 0.05]
DEC = [1.3, 2.2, 3.4, 4.8, 6.5]
INH = 0.0004


def sel(k: str, vals) -> str:
    e = f"{vals[-1]}"
    for i in range(len(vals) - 2, -1, -1):
        e = f"if(eq({k},{i}),{vals[i]},{e})"
    return e


def piano(f: str, q: str, dmul: float = 1.0, parts: int = 5) -> str:
    """Нота «фортепиано»: f и q — выражения (частота, время от удара)."""
    terms = "+".join(f"{AMP[n]}*exp(-{q}*{DEC[n] * dmul:.3f})*sin(2*PI*{f}*{(n + 1) * (1 + INH * (n + 1) ** 2):.5f}*{q})"
                     for n in range(parts))
    return f"(1-exp(-{q}*700))*({terms})"


def hammer(q: str) -> str:
    return f"0.09*exp(-{q}*600)*(2*random(9)-1)"


def chords_expr() -> str:
    # ffmpeg eval: переменных всего 10 (0–9); 9 — зерно шума «молоточка».
    # два голоса по очереди: A — I/vi на чётных половинах такта, B — V/IV на нечётных; у каждого — 2 с до следующего удара
    out = []
    for v, (off, ch) in enumerate(((0.0, (0, 2)), (1.0, (1, 3)))):
        qi, ki = 2 * v, 2 * v + 1
        q = f"ld({qi})"
        k = f"if(mod(floor((t-{off})/2),2),{ch[1]},{ch[0]})"
        setk = f"st({qi},mod(t-{off}+2,2));st({ki},{k})"
        notes = [sel(f"ld({ki})", LH)] + [sel(f"ld({ki})", [c[j] for c in RH]) for j in range(3)]
        body = "+".join(f"{0.8 if j == 0 else 0.55}*{piano(n, q, 1.0 if j else 0.8, 4 if j else 3)}" for j, n in enumerate(notes))
        rel = f"clip((2-{q})/0.08,0,1)"
        out.append(f"{setk};st(4,ld(4)+if(lt(t,{FINAL + off})*gte(t,{off}),{rel}*({body}+{hammer(q)}),0))")
    fin_notes = [LH[0]] + RH[0] + [523.25]
    fq = f"(t-{FINAL})"
    fin = "+".join(f"0.6*{piano(n, fq, 0.45, 4)}" for n in fin_notes)
    return "st(4,0);" + ";".join(out) + f";0.05*(ld(4)+if(gte(t,{FINAL}),{fin}+{hammer(fq)},0))"


def arp_expr(ie: float, outro: float) -> str:
    out = []
    pat = [0, 1, 2, 1]
    for v in range(2):
        off = v * BEAT / 2   # восьмые: два голоса через одну
        q = f"ld({v})"
        setq = (f"st({v},mod(t-{off}+0.5,0.5));st(4,floor((t-{off})/0.25));"
                f"st({2 + v},{sel('mod(ld(4),4)', pat)});st(5,mod(floor((t-{off})/{SLOT}),4))")
        f = sel("ld(5)", [sel(f"ld({2 + v})", c) for c in ARPN])
        out.append(f"{setq};st(6,{f});st(7,ld(7)+clip((0.5-{q})/0.05,0,1)*({piano('ld(6)', q, 1.6, 3)}+{hammer(q)}))")
    g = f"clip((t-{ie})/2,0,1)*clip(({outro + 3}-t)/3,0,1)"
    return "st(7,0);" + ";".join(out) + f";0.022*{g}*ld(7)"


def melody_expr(start: float, outro: float) -> str:
    on = [m[0] for m in MEL] + [4.0]
    p = "mod(t,4)"
    idx = "+".join(f"gte({p},{o})" for o in on[1:-1])
    setp = f"st(1,{p});st(2,{idx});st(3,{sel('ld(2)', on[:-1])});st(4,{sel('ld(2)', on[1:])});st(5,{sel('ld(2)', [m[1] for m in MEL])})"
    q = "(ld(1)-ld(3))"
    g = f"clip((t-{start})/3,0,1)*clip(({outro + 2}-t)/3,0,1)"
    return f"{setp};0.06*{g}*clip((ld(4)-ld(1))/0.06,0,1)*({piano('ld(5)', q, 0.9, 5)}+{hammer(q)})"


def pad_expr3() -> str:
    terms = []
    for c, notes in enumerate(PADV):
        p = f"mod(t+4-{c},4)"
        a, b = f"clip({p}/0.35,0,1)", f"clip((1.3-{p})/0.35,0,1)"
        env = f"({a}*{a}*(3-2*{a}))*({b}*{b}*(3-2*{b}))"
        v = "+".join(f"sin(2*PI*{f * 0.998:.4f}*t)+sin(2*PI*{f * 1.002:.4f}*t)" for f in notes)
        terms.append(f"st(6,{env});st(7,ld(7)+if(gt(ld(6),0),ld(6)*({v}),0))")
    cfin = "+".join(f"sin(2*PI*{f * 0.998:.4f}*t)+sin(2*PI*{f * 1.002:.4f}*t)" for f in PADV[0])
    return "st(7,0);" + ";".join(terms) + f";0.014*if(gte(t,{FINAL + 0.35}),{cfin},ld(7))"


def kick_only(ie: float, outro: float) -> str:
    g = f"clip((t-{ie + 4})/2,0,1)*clip(({outro}-t)/2,0,1)"
    return (f"st(0,mod(t,1.0));0.16*{g}*(1-exp(-ld(0)*500))*exp(-ld(0)*12)"
            f"*sin(2*PI*(44*ld(0)+3.2*(1-exp(-ld(0)*30))))")


def clap_only(ie: float, outro: float) -> str:
    g = f"clip((t-{ie + 8})/2,0,1)*clip(({outro - 4}-t)/2,0,1)"
    return (f"st(1,mod(t-0.5+1,1.0));0.025*{g}*(exp(-ld(1)*70)+0.6*exp(-abs(ld(1)-0.011)*350)"
            f"+0.5*exp(-abs(ld(1)-0.023)*350))*(2*random(3)-1)")


def pluck_expr(f: float) -> str:
    # «калимба»: основной тон + 3-я и 4-я гармоники, мягкая атака 5 мс, затухание ~0,6 с
    return (f"(1-exp(-t*200))*(exp(-t*6)*sin(2*PI*{f}*t)+0.22*exp(-t*14)*sin(2*PI*{3 * f}*t)"
            f"+0.12*exp(-t*20)*sin(2*PI*{4.02 * f:.3f}*t))")


def chord_at(t: float) -> int:
    return 0 if t >= FINAL else int(t // SLOT) % 4


def loud(path: Path, extra: str = "") -> dict:
    err = subprocess.run([FF, "-hide_banner", "-i", str(path), "-af", (extra + "," if extra else "") + "ebur128=peak=true",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    tail = err[err.rindex("Summary:"):]
    i = float(tail.split("I:")[1].split("LUFS")[0])
    pk = float(tail.split("Peak:")[1].split("dBFS")[0])
    ms = []
    for x in err.split(" M:")[1:]:
        try:
            ms.append(float(x.split("S:")[0]))
        except ValueError:
            pass
    return {"I": i, "peak": pk, "Mmax": max(ms) if ms else -70.0}


def cmd_audio(args) -> None:
    work = Path(args.work)
    plan = json.loads((work / "plan.json").read_text())
    total = plan["total"]
    cuts = [c[0] for c in plan["cuts"]]
    ie, outro = plan.get("intro_end", 16.5), plan.get("outro", 106.0)
    mel0 = plan.get("bell_start", 58.0)
    a = work / "audio3"
    a.mkdir(exist_ok=True)
    t0 = time.monotonic()
    stems = {"chords": (chords_expr(), "lowpass=f=7000"),
             "arp": (arp_expr(ie, outro), "lowpass=f=7000"),
             "melody": (melody_expr(mel0, outro), "lowpass=f=7500"),
             "pad": (pad_expr3(), "lowpass=f=1500"),
             "kick": (kick_only(ie, outro), "lowpass=f=700"),
             "clap": (clap_only(ie, outro), "bandpass=f=1500:width_type=o:w=1.6,lowpass=f=6000")}
    for name, (expr, post) in stems.items():
        out = a / f"{name}.wav"
        if out.exists() and not args.fresh_audio:
            continue
        run([FF, "-y", "-v", "error", "-f", "lavfi", "-i", f"aevalsrc=exprs='{expr}':s={SR}:d={total}:c=mono",
             "-af", post, "-c:a", "pcm_f32le", str(out)])
        print(f"  дорожка {name}: {time.monotonic() - t0:.0f} с", flush=True)
    run([FF, "-y", "-v", "error", "-f", "lavfi", "-i",
         f"aevalsrc=exprs='(2*random(0)-1)*exp(-t*2.6)|(2*random(1)-1)*exp(-t*2.6)':s={SR}:d=2.6",
         "-af", "lowpass=f=5500,highpass=f=180", "-c:a", "pcm_f32le", str(a / "ir.wav")])
    # музыка: фортепиано и pad — в стерео через лёгкий реверб; бочка и хлопок — почти сухие, по центру
    ins = []
    for n in ("chords", "arp", "melody", "pad", "kick", "clap"):
        ins += ["-i", str(a / f"{n}.wav")]
    ins += ["-i", str(a / "ir.wav")]
    filt = ["[1]pan=stereo|c0=0.8*c0|c1=1.0*c0[arp]", "[2]pan=stereo|c0=1.0*c0|c1=0.85*c0[mel]",
            "[0]aformat=channel_layouts=stereo[ch]", "[3]aformat=channel_layouts=stereo[pd]",
            "[ch][arp][mel][pd]amix=inputs=4:weights='1 1 1 1':normalize=0,asplit=2[d][r]",
            "[r][6]afir=dry=0:wet=1[w]", "[d][w]amix=inputs=2:weights='1 0.38':normalize=0[ton]",
            "[4]aformat=channel_layouts=stereo[k]", "[5]aformat=channel_layouts=stereo[c]",
            "[ton][k][c]amix=inputs=3:weights='1 1 1':normalize=0,lowpass=f=9000,"
            "acompressor=threshold=0.1:ratio=2.5:attack=15:release=250:makeup=1,alimiter=limit=0.6:attack=4:release=60:level=0,"
            f"afade=t=in:st=0:d=1.2,afade=t=out:st={total - 4:.2f}:d=4[m]"]
    run([FF, "-y", "-v", "error", *ins, "-filter_complex", ";".join(filt), "-map", "[m]", "-c:a", "pcm_f32le",
         str(a / "music_raw.wav")])
    # щипок на каждом стыке: нота текущего аккорда, на 11 дБ тише музыки (по максимуму моментальной громкости)
    run([FF, "-y", "-v", "error", "-f", "lavfi", "-i", f"aevalsrc=exprs='{pluck_expr(523.25)}':s={SR}:d=1.6:c=mono",
         "-af", "lowpass=f=7000,aformat=channel_layouts=stereo", "-c:a", "pcm_f32le", str(a / "pluck_ref.wav")])
    mus, pl = loud(a / "music_raw.wav"), loud(a / "pluck_ref.wav")
    vol = 10 ** ((mus["I"] - 11 - pl["Mmax"]) / 20)
    inputs, filt, mix = ["-i", str(a / "music_raw.wav")], [], ["[0]"]
    for i, tc in enumerate(cuts):
        f = ROOT5[chord_at(tc + 0.01)]
        inputs += ["-f", "lavfi", "-i", f"aevalsrc=exprs='{pluck_expr(f)}':s={SR}:d=1.6:c=mono"]
        ms = max(0, int(round(tc * 1000)))
        filt.append(f"[{1 + i}]lowpass=f=7000,volume={vol:.5f},aformat=channel_layouts=stereo,adelay={ms}|{ms},apad[p{i}]")
        mix.append(f"[p{i}]")
    filt.append("".join(mix) + f"amix=inputs={len(mix)}:normalize=0:duration=first,atrim=0:{total}[m]")
    run([FF, "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filt), "-map", "[m]", "-ar", "48000",
         "-c:a", "pcm_f32le", str(a / "mix.wav")])
    err = subprocess.run([FF, "-v", "info", "-i", str(a / "mix.wav"), "-af",
                          "loudnorm=I=-16:TP=-1.7:LRA=11:print_format=json", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    js = json.loads(err[err.rindex("{"):err.rindex("}") + 1])
    ln = (f"loudnorm=I=-16:TP=-1.7:LRA=11:measured_I={js['input_i']}:measured_TP={js['input_tp']}:"
          f"measured_LRA={js['input_lra']}:measured_thresh={js['input_thresh']}:offset={js['target_offset']}:linear=true")
    run([FF, "-y", "-v", "error", "-i", str(a / "mix.wav"), "-af", ln + ",aresample=48000",
         "-c:a", "pcm_s16le", str(a / "music.wav")])
    t_a = plan.get("test_from", 60.0)
    run([FF, "-y", "-v", "error", "-ss", f"{t_a}", "-t", "20", "-i", str(a / "music.wav"), "-af",
         "afade=t=in:d=0.4,afade=t=out:st=19:d=1", "-c:a", "aac", "-b:a", "192k", str(work / "audio_test.m4a")])
    fin = loud(a / "music.wav")
    print(f"музыка: {a / 'music.wav'} · {fin['I']} LUFS · пик {fin['peak']} dBFS · щипок ×{vol:.4f}", flush=True)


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


def render_shot(work: Path, sec: str, i: int, sh: dict, out: Path) -> None:
    n = sh["frames"]
    x, y, w, h = WIN["x"], WIN["y"], WIN["w"], WIN["h"]
    a, b = sh["span"]
    pe = punch(sh["zoom"], n)
    filt = [f"[1:v]setpts=PTS-STARTPTS,fps={FPS},scale={SRC_W}:{SRC_H},format=yuv444p,tpad=stop_mode=clone:stop_duration=3,"
            f"trim=end_frame={n},perspective=" + ":".join(f"{k}='{v}'" for k, v in pe.items()) +
            f":interpolation=cubic:eval=frame,scale={w}:{h}:flags=lanczos,format=rgba[v]",
            f"[2:v]format=gray,trim=end_frame={n}[m]", "[v][m]alphamerge[vm]",
            f"[0:v]format=rgba,trim=end_frame={n}[bg]", f"[bg][vm]overlay={x}:{y}[c]",
            f"[3:v]format=rgba,trim=end_frame={n}[tt]", "[c][tt]overlay=0:0,format=yuv420p[out]"]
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
    music = Path(args.work) / "audio3" / "music.wav"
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
    ap.add_argument("--rec", default="/private/tmp/claude-501/vid/rec", help="каталог живой записи record_demo.py")
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--work", default="/private/tmp/claude-501/vid/kn")
    ap.add_argument("--out", default="/private/tmp/claude-501/vid/zhol-keynote-v2.mp4")
    ap.add_argument("--phone", default="/private/tmp/claude-501/vid/zhol-keynote-v2-phone.mp4")
    args = ap.parse_args(argv)
    Path(args.work).mkdir(parents=True, exist_ok=True)
    steps = ["record", "plan", "cards", "audio", "build"] if args.step == "all" else [args.step]
    for s in steps:
        globals()["cmd_" + s](args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
