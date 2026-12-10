"""Автопроверка перед отправкой: локальные и (если переданы) публичные пункты, итог ✓/✗/⚠.

  python scripts/release_check.py --offline
  python scripts/release_check.py --repo owner/name --tag v1.0 --kaggle user/slug
  make release-check REPO=owner/name TAG=v1.0 KAGGLE=user/slug

Удалённые проверки идут анонимно (без заголовков авторизации), таймаут 15 с на запрос;
без сети они дают ⚠, а не падение. Ничего не скачивает целиком и ничего не меняет.
Код возврата 1, если есть ✗.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT = 15
MIN_ASSET_BYTES = 300 * 2**20
ASSETS = ("model.gguf", "model-full.gguf")
PLACEHOLDERS = re.compile(r"\[(?:ЦИФРА|ССЫЛКА|КВАНТ)\]")
SERVICE_WORDS = re.compile(r"жюри|хакатон|балл", re.I)
ORGANIZER_DOCS = {"docs/TZ.md", "docs/POLOZHENIE.md", "docs/PLAN.md"}
SHA = re.compile(r"\b[0-9a-f]{64}\b", re.I)

Result = tuple  # (знак, название, пояснение)
OK, BAD, WARN = "✓", "✗", "⚠"


def _git(root: Path, *args: str) -> tuple[int, str]:
    try:
        p = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                           encoding="utf-8", timeout=30)
        return p.returncode, p.stdout.strip()
    except Exception as e:  # noqa: BLE001 — git может отсутствовать
        return 127, str(e)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _md_files(root: Path) -> list[Path]:
    files = [root / "README.md"] if (root / "README.md").exists() else []
    docs = root / "docs"
    if docs.is_dir():
        files += sorted(docs.rglob("*.md"))
    return files


# ---------------------------------------------------------------- локальные проверки

def check_license(root: Path) -> Result:
    p = root / "LICENSE"
    if not p.exists():
        return BAD, "LICENSE", "файла нет"
    head = _read(p).lstrip()[:200]
    if head.lower().startswith("mit license"):
        return OK, "LICENSE", "MIT"
    return BAD, "LICENSE", "первая строка не «MIT License»"


def parse_bench_report(root: Path) -> tuple[str | None, str | None]:
    """(режим, sha256 модели) из таблицы BENCH_REPORT.md (формат bench/report.py)."""
    text = _read(root / "BENCH_REPORT.md")
    mode = re.search(r"^\|\s*Режим\s*\|\s*(.*?)\s*\|\s*$", text, re.M)
    sha = re.search(r"^\|\s*SHA-256 модели\s*\|\s*`?([0-9a-fA-F]{64})`?\s*\|", text, re.M)
    return (mode.group(1) if mode else None, sha.group(1).lower() if sha else None)


def check_bench_report(root: Path) -> list[Result]:
    p = root / "BENCH_REPORT.md"
    if not p.exists():
        return [(BAD, "BENCH_REPORT.md", "файла нет (make check-image его создаёт)")]
    rc, _ = _git(root, "ls-files", "--error-unmatch", "BENCH_REPORT.md")
    out = [(OK, "BENCH_REPORT.md в git", "закоммичен") if rc == 0
           else (BAD, "BENCH_REPORT.md в git", "файл есть, но не закоммичен")]
    mode, sha = parse_bench_report(root)
    if mode is None:
        out.append((BAD, "BENCH_REPORT.md: режим", "нет строки «Режим» (формат bench/report.py)"))
    elif mode.strip().lower() == "rule":
        out.append((BAD, "BENCH_REPORT.md: режим", "отчёт от rule-бэкенда, а не от модели"))
    else:
        out.append((OK, "BENCH_REPORT.md: режим", mode))
    if sha is None:
        out.append((BAD, "BENCH_REPORT.md: sha256 модели", "нет строки «SHA-256 модели»"))
    return out


def _known_shas(root: Path) -> set[str]:
    """sha256 из README (все 64-значные hex) и из numbers.json (ключи со словом sha)."""
    found: set[str] = set()
    if (root / "README.md").exists():
        found |= {s.lower() for s in SHA.findall(_read(root / "README.md"))}
    nj = root / "docs" / "numbers.json"
    if nj.exists():
        try:
            data = json.loads(_read(nj))
        except ValueError:
            data = {}
        if isinstance(data, dict):
            for k, v in data.items():
                if "sha" in k.lower() and v is not None:
                    found |= {s.lower() for s in SHA.findall(json.dumps(v))}
    return found


def check_sha_consistency(root: Path) -> Result:
    name = "sha256 модели: BENCH_REPORT = README/numbers.json"
    if not (root / "BENCH_REPORT.md").exists():
        return BAD, name, "нет BENCH_REPORT.md"
    _, sha = parse_bench_report(root)
    if sha is None:
        return BAD, name, "в BENCH_REPORT.md нет sha256 модели"
    known = _known_shas(root)
    if not known:
        return WARN, name, "в README и numbers.json sha256 модели не записан; впишите его и сверьте с релизом"
    if sha in known:
        return OK, name, sha[:16] + "…"
    return BAD, name, f"sha из отчёта {sha[:16]}… не найден среди {len(known)} sha в README/numbers.json"


def check_numbers_json(root: Path) -> Result:
    p = root / "docs" / "numbers.json"
    if not p.exists():
        return BAD, "numbers.json без null", "файла нет"
    try:
        data = json.loads(_read(p))
    except ValueError as e:
        return BAD, "numbers.json без null", f"не разобрать: {e}"
    nulls = [k for k, v in data.items() if v is None]
    if nulls:
        return BAD, "numbers.json без null", f"null: {len(nulls)} из {len(data)} ({', '.join(nulls[:4])}…)"
    return OK, "numbers.json без null", f"{len(data)} ключей"


def check_project_numbers(root: Path) -> Result:
    name = "project_numbers.py --check"
    script = root / "scripts" / "project_numbers.py"
    if not script.exists():
        return BAD, name, "скрипта нет"
    try:
        p = subprocess.run([sys.executable, str(script), "--check", "--root", str(root)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                               env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=60)
    except Exception as e:  # noqa: BLE001
        return BAD, name, str(e)
    last = ((p.stdout or "").strip().splitlines() or [(p.stderr or "").strip()])[-1]
    return (OK, name, last) if p.returncode == 0 else (BAD, name, last)


def _hits(root: Path, pattern: re.Pattern, skip=frozenset()) -> list[str]:
    hits = []
    for f in _md_files(root):
        rel = f.relative_to(root).as_posix()
        if rel in skip:
            continue
        for i, line in enumerate(_read(f).splitlines(), 1):
            if pattern.search(line):
                hits.append(f"{rel}:{i}")
    return hits


def _fmt(hits: list[str]) -> str:
    return f"{len(hits)} ({', '.join(hits[:4])}{'…' if len(hits) > 4 else ''})"


def check_placeholders(root: Path) -> Result:
    name = "нет меток [ЦИФРА]/[ССЫЛКА]"
    hits = _hits(root, PLACEHOLDERS)
    return (BAD, name, "найдено: " + _fmt(hits)) if hits else (OK, name, "в README и docs чисто")


def check_service_words(root: Path) -> Result:
    # та же логика, что шаг 7/7 в scripts/verify.sh
    name = "служебные слова в README и docs"
    hits = _hits(root, SERVICE_WORDS, ORGANIZER_DOCS)
    return (BAD, name, "строк: " + _fmt(hits)) if hits else (OK, name, "нет (кроме документов организатора)")


def check_git_clean(root: Path) -> Result:
    rc, out = _git(root, "status", "--porcelain")
    if rc != 0:
        return BAD, "рабочее дерево чистое", "не git-репозиторий или git недоступен"
    if out:
        return BAD, "рабочее дерево чистое", f"изменённых файлов: {len(out.splitlines())}"
    return OK, "рабочее дерево чистое", ""


def check_head_pushed(root: Path) -> Result:
    name = "HEAD запушен"
    rc, head = _git(root, "rev-parse", "HEAD")
    if rc != 0:
        return BAD, name, "нет коммитов"
    rc, remotes = _git(root, "branch", "-r", "--contains", head)
    refs = [r.strip() for r in remotes.splitlines() if r.strip() and "->" not in r] if rc == 0 else []
    if refs:
        return OK, name, f"{head[:8]} есть в {refs[0]}"
    return BAD, name, f"{head[:8]} нет ни в одной удалённой ветке"


def local_checks(root: Path) -> list[Result]:
    res = [check_license(root)]
    res += check_bench_report(root)
    res += [check_sha_consistency(root), check_numbers_json(root), check_project_numbers(root),
            check_placeholders(root), check_git_clean(root), check_head_pushed(root),
            check_service_words(root)]
    return res


# ---------------------------------------------------------------- удалённые проверки

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def http_get(url: str) -> tuple[int, dict, bytes]:
    """Анонимный GET без заголовков авторизации и без перехода по редиректам.
    Возвращает (код, заголовки, тело до 1 МБ); код 0 — нет сети или таймаут."""
    req = urllib.request.Request(url, headers={"User-Agent": "release-check", "Accept": "*/*"})
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(req, timeout=TIMEOUT) as r:
            return r.status, dict(r.headers), r.read(1 << 20)
    except urllib.error.HTTPError as e:
        try:
            body = e.read(65536)
        except Exception:  # noqa: BLE001
            body = b""
        return e.code, dict(e.headers or {}), body
    except Exception:  # noqa: BLE001 — нет сети, таймаут, DNS
        return 0, {}, b""


def _json(body: bytes):
    try:
        return json.loads(body.decode("utf-8"))
    except ValueError:
        return None


def check_remote(repo, tag, kaggle, local_sha, get=http_get, kaggle_runner=None) -> list[Result]:
    out: list[Result] = []
    if repo:
        code, _, _ = get(f"https://github.com/{repo}")
        if code == 200:
            out.append((OK, "репозиторий открывается анонимно", f"github.com/{repo}"))
        elif code == 0:
            out.append((WARN, "репозиторий открывается анонимно", "нет сети, проверить вручную"))
        else:
            out.append((BAD, "репозиторий открывается анонимно", f"HTTP {code} (приватный или нет такого)"))
        if tag:
            out += _check_release(repo, tag, local_sha, get)
        code, _, body = get(f"https://raw.githubusercontent.com/{repo}/HEAD/README.md")
        if code == 200:
            out += _check_readme_links(body.decode("utf-8", "replace"), repo, kaggle)
        elif code == 0:
            out.append((WARN, "README в публичном репо", "нет сети, проверить вручную"))
        else:
            out.append((BAD, "README в публичном репо", f"HTTP {code}"))
    if kaggle:
        out += _check_kaggle(kaggle, get, kaggle_runner)
    return out


def _check_release(repo: str, tag: str, local_sha: str | None, get) -> list[Result]:
    code, _, body = get(f"https://api.github.com/repos/{repo}/releases/tags/{tag}")
    if code == 0:
        return [(WARN, f"релиз {tag}", "нет сети, проверить вручную")]
    if code == 403:
        return [(WARN, f"релиз {tag}", "лимит анонимных запросов GitHub API, повторить позже")]
    data = _json(body) if code == 200 else None
    if not isinstance(data, dict):
        return [(BAD, f"релиз {tag}", f"HTTP {code}: релиза нет или он не опубликован")]
    if data.get("draft"):
        out = [(BAD, f"релиз {tag}", "это черновик, анонимно недоступен")]
    else:
        out = [(OK, f"релиз {tag}", "открывается анонимно")]
    assets = {a.get("name"): a for a in data.get("assets", [])}
    for name in ASSETS:
        a = assets.get(name)
        if not a:
            out.append((BAD, f"ассет {name}", "нет в релизе"))
            continue
        size = a.get("size", 0)
        if size > MIN_ASSET_BYTES:
            out.append((OK, f"ассет {name}", f"{size / 2**20:.0f} МБ"))
        else:
            out.append((BAD, f"ассет {name}", f"{size / 2**20:.1f} МБ, меньше 300 МБ: файл неполный?"))
        digest = a.get("digest") or ""
        if digest.startswith("sha256:"):
            d = digest[7:].lower()
            if name == "model.gguf" and local_sha:
                out.append((OK, "sha256 model.gguf в релизе", "совпадает с BENCH_REPORT.md") if d == local_sha
                           else (BAD, "sha256 model.gguf в релизе", f"{d[:16]}… ≠ BENCH_REPORT {local_sha[:16]}…"))
            else:
                out.append((WARN, f"sha256 {name}", f"digest {d[:16]}… получен, эталона для сверки нет"))
        else:
            out.append((WARN, f"sha256 {name}",
                        "GitHub не отдал digest; сверить вручную командой: curl -sL "
                        f"https://github.com/{repo}/releases/download/{tag}/{name} | sha256sum"))
    return out


def _check_readme_links(readme: str, repo: str, kaggle: str | None) -> list[Result]:
    out = []
    if re.search(rf"github\.com/{re.escape(repo)}/releases", readme, re.I):
        out.append((OK, "README ссылается на релиз", ""))
    else:
        out.append((BAD, "README ссылается на релиз", f"нет ссылки на github.com/{repo}/releases"))
    if kaggle:
        if re.search(rf"kaggle\.com/code/{re.escape(kaggle)}", readme, re.I):
            out.append((OK, "README ссылается на Kaggle", ""))
        else:
            out.append((BAD, "README ссылается на Kaggle", f"нет ссылки на kaggle.com/code/{kaggle}"))
    return out


def _check_kaggle(kaggle: str, get, runner=None) -> list[Result]:
    name = "Kaggle-ноутбук открывается анонимно"
    url = f"https://www.kaggle.com/code/{kaggle}"
    code, headers, _ = get(url)
    loc = headers.get("Location") or headers.get("location") or ""
    if code == 200:
        out = [(OK, name, url)]
    elif code == 0:
        out = [(WARN, name, "нет сети, проверить вручную")]
    elif 300 <= code < 400:
        if re.search(r"login|signin|account", loc, re.I):
            out = [(BAD, name, "редирект на вход: ноутбук приватный")]
        else:
            out = [(WARN, name, f"редирект {code} на {loc[:80]}, проверить вручную")]
    else:
        out = [(BAD, name, f"HTTP {code}")]
    out.append(_kaggle_status(kaggle, runner))
    return out


def _kaggle_status(kaggle: str, runner=None) -> Result:
    name = "последняя версия ноутбука"
    exe = shutil.which("kaggle")
    if not exe and runner is None:
        return WARN, name, f"нет kaggle CLI; проверить вручную: kaggle kernels status {kaggle}"
    try:
        if runner:
            text = runner(kaggle)
        else:
            p = subprocess.run([exe, "kernels", "status", kaggle], capture_output=True, text=True,
                               encoding="utf-8", timeout=TIMEOUT)
            text = (p.stdout + p.stderr).strip()
    except Exception as e:  # noqa: BLE001
        return WARN, name, f"kaggle kernels status не ответил ({type(e).__name__}); проверить вручную"
    m = re.search(r'status\s+"?([A-Za-z_.]+)"?', text)
    raw = m.group(1) if m else (text[:80] or "неизвестен")
    st = raw.lower()
    if "complete" in st:
        return OK, name, "статус COMPLETE"
    if "error" in st or "cancel" in st:
        return BAD, name, f"последний запуск: {raw}"
    return WARN, name, f"статус: {raw}; убедиться вручную"


# ---------------------------------------------------------------- запуск и вывод

def run(root: Path, repo=None, tag=None, kaggle=None, offline=False, get=http_get,
        kaggle_runner=None) -> list[Result]:
    results = local_checks(root)
    if offline:
        results.append((WARN, "удалённые проверки", "пропущены (--offline)"))
    elif not (repo or tag or kaggle):
        results.append((WARN, "удалённые проверки", "не переданы REPO/TAG/KAGGLE"))
    else:
        sha = parse_bench_report(root)[1] if (root / "BENCH_REPORT.md").exists() else None
        if tag and not repo:
            results.append((WARN, f"релиз {tag}", "REPO не передан"))
        results += check_remote(repo, tag, kaggle, sha, get, kaggle_runner)
    return results


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default="", help="owner/name публичного репозитория")
    ap.add_argument("--tag", default="", help="тег релиза, например v1.0")
    ap.add_argument("--kaggle", default="", help="user/slug Kaggle-ноутбука")
    ap.add_argument("--offline", action="store_true", help="только локальные проверки")
    ap.add_argument("--root", default=str(ROOT))
    a = ap.parse_args(argv)
    results = run(Path(a.root), a.repo or None, a.tag or None, a.kaggle or None, a.offline)
    for mark, name, note in results:
        print(f"{mark} {name}" + (f" — {note}" if note else ""))
    bad = sum(r[0] == BAD for r in results)
    warn = sum(r[0] == WARN for r in results)
    ok = sum(r[0] == OK for r in results)
    verdict = ("Всё пройдено." if not bad and not warn else
               "Без ошибок, ⚠ проверить вручную." if not bad else "Есть непройденные пункты (✗).")
    print(f"\nИТОГ: ✓ {ok}, ⚠ {warn}, ✗ {bad}. {verdict}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
