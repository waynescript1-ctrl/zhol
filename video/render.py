"""Рендер кадров video/cards/index.html в клипы 1080×1080 без звука.

Каждый кадр сцены снимается отдельно: страница получает точное время (window.ZHOL.seek),
Playwright делает скриншот, ffmpeg собирает поток в mp4 (H.264, yuv420p). Время не «живое»,
поэтому клипы одинаковые при каждом запуске и не теряют кадров на медленной машине.

    python video/render.py                    # все 16 кадров, ru → video/out/NN.mp4 + full.mp4 + sheet.jpg
    python video/render.py --lang kk          # казахские подписи → video/out/kk/
    python video/render.py --scenes 3 16      # только выбранные кадры
    python video/render.py --fps 30 --jobs 2
    python video/render.py --out /private/tmp/claude-501/video/cards   # другой каталог

Числа берутся из docs/numbers.json; блок с пустым значением в кадре не показывается.
Нужны: playwright (python -m playwright install chromium) и ffmpeg в PATH.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "video" / "cards" / "index.html"
NUMBERS = ROOT / "docs" / "numbers.json"
SIZE = 1080


def _url(lang: str) -> str:
    return PAGE.as_uri() + f"?render=1&lang={lang}"


def _open(pw, lang: str):
    browser = pw.chromium.launch()
    page = browser.new_page(viewport={"width": SIZE, "height": SIZE}, device_scale_factor=1)
    numbers = json.loads(NUMBERS.read_text(encoding="utf-8")) if NUMBERS.exists() else {}
    page.add_init_script(f"window.NUMBERS = {json.dumps(numbers, ensure_ascii=False)};")
    page.goto(_url(lang))
    page.evaluate("document.fonts.ready")
    return browser, page


def render_scene(args: tuple[int, str, int, str]) -> str:
    """Снять одну сцену (номер с 1) в mp4. Возвращает путь к клипу."""
    n, lang, fps, out_dir = args
    from playwright.sync_api import sync_playwright

    out = Path(out_dir) / f"{n:02d}.mp4"
    with sync_playwright() as pw:
        browser, page = _open(pw, lang)
        dur = page.evaluate(f"ZHOL.dur({n - 1})")
        frames = round(dur / 1000 * fps)
        ff = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-c:v", "png", "-framerate", str(fps),
             "-i", "-", "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
             "-movflags", "+faststart", str(out)],
            stdin=subprocess.PIPE,
        )
        for f in range(frames):
            page.evaluate(f"ZHOL.seek({n - 1}, {f * 1000 / fps})")
            ff.stdin.write(page.screenshot(type="png"))
        ff.stdin.close()
        if ff.wait() != 0:
            raise RuntimeError(f"ffmpeg завершился с ошибкой на кадре {n}")
        browser.close()
    return str(out)


def concat(clips: list[Path], out: Path) -> None:
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{c.as_posix()}'\n" for c in clips), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", str(out)], check=True)
    lst.unlink()


def sheet(clips: list[Path], out: Path, tmp: Path) -> None:
    """Контактный лист: кадр за 0,5 с до конца каждого клипа, сетка 4×4."""
    tmp.mkdir(parents=True, exist_ok=True)
    for c in clips:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-sseof", "-0.5", "-i", str(c), "-frames:v", "1",
                        str(tmp / f"{c.stem}.png")], check=True)
    cols = 4
    rows = -(-len(clips) // cols)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "1", "-pattern_type", "sequence",
                    "-start_number", str(int(clips[0].stem)), "-i", str(tmp / "%02d.png"),
                    "-vf", f"scale=540:540,tile={cols}x{rows}:padding=8:color=0x222222", "-frames:v", "1",
                    "-q:v", "3", str(out)], check=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lang", choices=["ru", "kk"], default="ru")
    ap.add_argument("--scenes", type=int, nargs="*", help="номера кадров 1..16 (по умолчанию все)")
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--out", type=Path, help="каталог для клипов (по умолчанию video/out, для kk — video/out/kk)")
    ap.add_argument("--no-full", action="store_true", help="не склеивать full.mp4 и не делать sheet.jpg")
    a = ap.parse_args()

    out_dir = (a.out.resolve() if a.out else ROOT / "video" / "out") / ("" if a.lang == "ru" else a.lang)
    out_dir.mkdir(parents=True, exist_ok=True)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser, page = _open(pw, a.lang)
        count = page.evaluate("ZHOL.count")
        browser.close()
    scenes = a.scenes or list(range(1, count + 1))
    jobs = [(n, a.lang, a.fps, str(out_dir)) for n in scenes]
    with ProcessPoolExecutor(max_workers=max(1, a.jobs)) as ex:
        for path in ex.map(render_scene, jobs):
            print("готово", path)
    if not a.no_full and not a.scenes:
        clips = [out_dir / f"{n:02d}.mp4" for n in range(1, count + 1)]
        concat(clips, out_dir / "full.mp4")
        sheet(clips, out_dir / "sheet.jpg", out_dir / "frames")
        print("готово", out_dir / "full.mp4", out_dir / "sheet.jpg")
    return 0


if __name__ == "__main__":
    sys.exit(main())
