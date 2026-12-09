"""Строгая проверка языка ответа на уровне слов.

Ответ должен быть целиком на языке записи (ru или kk). Для каждого поля (diagnosis, каждый
шаг hint_steps, check_question) каждое слово относим к одному из классов:

  kk       — есть буквы әғқңөұүһі или слово встречается в казахских эталонах/задачах train.csv;
  ru       — слово из русских эталонов/задач train.csv или его основа (5 букв) из app/ru_stems.txt,
             и при этом его нет в казахском словаре;
  neutral  — числа, латиница (формулы, единицы), обозначения единиц после числа и вокруг «/»,
             одиночные заглавные буквы (В, А, К, Н), окончания через дефис («4-ке», «мкФ-ты»),
             термины, общие для обоих словарей («масса», «моль»);
  unknown  — нет ни в одном словаре (выводится отдельно, смешением не считается).

Поле kk-записи смешано, если в нём есть хотя бы одно русское слово; поле ru-записи — если есть
хотя бы одно казахское. Запись смешана, если смешано хоть одно поле.

  python -m bench.lang_audit bench_results.json --csv data/check.csv
  python -m bench.lang_audit runs/a/bench_results.json runs/b/bench_results.json \\
      --csv data/check.csv --csv data/synth/holdout_topics.csv --fix-kk
  python -m bench.lang_audit --calibrate            # ложные срабатывания на эталонах

Язык записи берётся по id из того CSV (--csv), который покрывает больше id прогона.
--fix-kk дополнительно прогоняет kk-ответы через app.kk_fix.fix_kk_text и считает долю после.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRAIN = ROOT / "data" / "train.csv"
RU_STEMS_PATH = ROOT / "app" / "ru_stems.txt"
EXTRA_CLEAN = [ROOT / "data" / "check.csv", ROOT / "data" / "synth" / "holdout_topics.csv"]

KK_LETTERS = set("әғқңөұүһі")
REF_FIELDS = ("ref_diagnosis", "ref_hints", "ref_check")

_TOKEN = re.compile(r"[^\W\d_]+")
_CYR = re.compile(r"[а-яёәғқңөұүһі]", re.I)


@dataclass
class Token:
    word: str          # в нижнем регистре, ё -> е
    raw: str
    kind: str          # word | suffix | unit | latin


def tokens(text: str) -> list[Token]:
    """Слова поля с пометкой контекста: окончание через дефис, единица измерения, латиница."""
    text = str(text or "")
    out = []
    for m in _TOKEN.finditer(text):
        raw = m.group(0)
        s, e = m.start(), m.end()
        before = text[max(0, s - 2):s]
        after = text[e:e + 1]
        word = raw.lower().replace("ё", "е")
        if not _CYR.search(raw):
            kind = "latin"
        elif before.endswith("-") and len(before) == 2 and not before[0].isspace():
            kind = "suffix"                       # 4-ке, мкФ-ты, x-тің, 2-й
        elif len(raw) == 1 and (raw.isupper() or text[s - 1:s] in "(^_=+*/·" and s > 0
                                or after in ")^_=+*/·₀₁₂₃₄₅₆₇₈₉"):
            kind = "unit"                         # 12 В, 3 А, 300 К, log₂(а), 2^н
        elif (len(raw) <= 4 and (before.endswith("/") or after in "/²³·"
                                  or re.search(r"\d\s?$", text[max(0, s - 2):s]))):
            kind = "unit"                         # 5 м/с, 10 мин, м³, 20 кг
        else:
            kind = "word"
        out.append(Token(word, raw, kind))
    return out


def _words(text: str) -> set[str]:
    return {t.word for t in tokens(text) if t.kind == "word"}


def _ref_text(row: dict) -> str:
    return " ".join(str(row.get(f) or "") for f in REF_FIELDS)


def load_rows(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


@dataclass
class Vocab:
    """Документные частоты слов: в скольких записях каждого языка встречается слово."""
    kk: Counter = field(default_factory=Counter)
    ru: Counter = field(default_factory=Counter)
    ru_stems: frozenset = frozenset()
    _ru_pref: set | None = field(default=None, repr=False)

    @classmethod
    def build(cls, rows: list[dict], ru_stems: frozenset | None = None) -> "Vocab":
        v = cls(ru_stems=ru_stems if ru_stems is not None else load_ru_stems())
        for r in rows:
            v.add(r)
        return v

    def add(self, row: dict) -> None:
        target = self.kk if row.get("language") == "kk" else self.ru
        target.update(_words(_ref_text(row)) | _words(row.get("task", "")))

    def ru_prefixes(self) -> set[str]:
        if self._ru_pref is None:
            self._ru_pref = {w[:k] for w in self.ru for k in range(3, len(w) + 1)}
        return self._ru_pref

    def _known_stem(self, stem: str) -> bool:
        return (len(stem) >= 3 and (stem in self.kk or stem in self.ru or stem[:5] in self.ru_stems
                                    or stem[:max(3, len(stem) - 2)] in self.ru_prefixes()))

    def classify(self, tok: Token, lang: str, own: tuple[set, set] = (set(), set())) -> str:
        """Класс слова в поле языка lang: kk | ru | neutral | loan | unknown.

        own — слова самой записи, которые не считаются (калибровка leave-one-out).
        loan — русская основа без русской грамматики в kk-поле («интервал», «алгоритмді»):
        термин-заимствование, смешением не считается, но выводится отдельно.
        """
        w = tok.word
        if any(ch in KK_LETTERS for ch in w):
            return "kk"
        if tok.kind in ("latin", "unit"):
            return "neutral"
        own_kk, own_ru = own
        in_kk = self.kk[w] - (w in own_kk) > 0
        in_ru = self.ru[w] - (w in own_ru) > 0
        if lang == "kk":
            if tok.kind == "suffix":
                return "neutral"                  # 4-ке, мкФ-ты
            if w in RU_FUNCTION or w in RU_NOT_LOAN:
                return "ru"
            if in_kk:
                return "neutral" if in_ru else "kk"
            stem = strip_kk_suffix(w, KK_SUFFIXES)
            if stem != w and self.kk[stem] > 0:
                return "kk"                       # кему+лер, шарт+ымен
            if stem != w and self._known_stem(stem):
                return "ru" if ru_grammar(stem) else "loan"     # уравнениены / интервалды
            if in_ru or w[:5] in self.ru_stems:
                return "ru" if ru_grammar(w) else "loan"
            # нет в словарях, но русское окончание прилагательного/глагола (слабый, остаются)
            return "ru" if ru_grammar(w) else "unknown"
        # ru-поле
        if w in AMBIGUOUS:
            return "neutral"
        if tok.kind == "suffix":
            return "kk" if w in KK_SUFFIXES_STRICT else "neutral"   # 5-ке в ru-поле
        if in_ru:
            return "neutral" if in_kk else "ru"
        stem = strip_kk_suffix(w, KK_SUFFIXES_STRICT)
        if stem != w and (stem in self.kk or stem in self.ru):
            return "kk"                           # атомдар, формуламен
        if in_kk:
            # слово без казахских букв из kk-словаря; если похоже на русское (атом/атомы, байт) — термин
            return "neutral" if w[:max(3, len(w) - 2)] in self.ru_prefixes() else "kk"
        return "unknown"


# служебные русские слова: в kk-поле всегда смешение
# («от» — казахское «огонь», «же» — «ешь», «не», «он», «ал» тоже казахские — их здесь нет)
RU_FUNCTION = frozenset("""это и в во на до по за из к ко с со у о об для при или чтобы что как где когда
если то но а ли бы нет только тоже также уже еще все всё его ее их она они мы вы ты я тогда потому
поэтому значит чем чему почему сколько который которая которое которые каждый каждая каждое между после
перед через над под без""".split())
# русские слова без русских окончаний, которые казахский текст не заимствует (видели в ответах модели)
RU_NOT_LOAN = frozenset({"время"})
# в ru-поле слова, общие с казахским по написанию
AMBIGUOUS = frozenset({"да", "не", "он", "ал", "ма", "мен", "сан"})
# окончания: для kk-поля (снять и проверить основу) и однозначно казахские для ru-поля
KK_SUFFIXES = sorted("""ды ді ты ті ны ні ын ін н ға ге қа ке на не да де та те нда нде дан ден тан тен нан нен
ның нің дың дің тың тің мен бен пен лар лер дар дер тар тер ы і сы сі ымен імен сын сін ына іне ар ер""".split(),
                     key=len, reverse=True)
# без -ке/-ден/-тен/-ан: у русских слов те же концы (поиске, маске, найден, считан)
KK_SUFFIXES_STRICT = sorted("мен бен пен лар лер дар дер тар тер".split(),
                            key=len, reverse=True)
_RU_GRAM = ("ый", "ой", "ая", "яя", "ое", "ее", "ые", "ие", "ого", "его", "ому", "ему", "ых", "ую", "юю",
            "ыми", "ими", "ть", "ться", "тся", "ешь", "ишь", "ете", "ите", "ение", "ения", "ению", "ением",
            "ание", "ания", "анию", "ость", "ости", "остью", "ство", "ства", "ше")


def ru_grammar(word: str) -> bool:
    """Русское грамматическое окончание (прилагательное, глагол, отглагольное существительное...)."""
    return len(word) >= 4 and word.endswith(_RU_GRAM)


def strip_kk_suffix(word: str, suffixes, depth: int = 3) -> str:
    """Снимает до depth казахских окончаний, пока остаётся основа ≥3 букв."""
    for _ in range(depth):
        for suf in suffixes:
            if word.endswith(suf) and len(word) - len(suf) >= 3:
                word = word[:-len(suf)]
                break
        else:
            break
    return word


def load_ru_stems(path: Path = RU_STEMS_PATH) -> frozenset:
    return frozenset(path.read_text(encoding="utf-8").split())


def classify_field(text: str, lang: str, vocab: Vocab, own=(set(), set())) -> dict[str, list[str]]:
    """Слова поля по классам: {kk, ru, neutral, loan, unknown}."""
    out: dict[str, list[str]] = {c: [] for c in ("kk", "ru", "neutral", "loan", "unknown")}
    for t in tokens(text):
        out[vocab.classify(t, lang, own)].append(t.raw)
    return out


def foreign_words(text: str, lang: str, vocab: Vocab, own=(set(), set())) -> list[str]:
    """Слова чужого языка в поле."""
    return classify_field(text, lang, vocab, own)["ru" if lang == "kk" else "kk"]


def answer_fields(ans: dict | None) -> list[tuple[str, str]]:
    if not ans:
        return []
    out = [("diagnosis", str(ans.get("diagnosis") or ""))]
    for i, h in enumerate(ans.get("hint_steps") or []):
        out.append((f"hint{i + 1}", str(h.get("text", h) if isinstance(h, dict) else h)))
    out.append(("check_question", str(ans.get("check_question") or "")))
    return out


def audit_answer(ans: dict | None, lang: str, vocab: Vocab, own=(set(), set())) -> list[dict]:
    """Смешанные поля ответа: [{field, words, unknown}]."""
    hits = []
    for name, text in answer_fields(ans):
        bad = foreign_words(text, lang, vocab, own)
        if bad:
            hits.append({"field": name, "words": bad})
    return hits


def fix_answer_kk(ans: dict | None) -> dict | None:
    """Ответ после app.kk_fix.fix_kk_text по каждому полю (только для kk)."""
    if not ans:
        return ans
    from app.kk_fix import fix_kk_text
    out = dict(ans)
    out["diagnosis"] = fix_kk_text(str(ans.get("diagnosis") or ""))
    out["hint_steps"] = [fix_kk_text(str(h.get("text", h) if isinstance(h, dict) else h))
                         for h in ans.get("hint_steps") or []]
    out["check_question"] = fix_kk_text(str(ans.get("check_question") or ""))
    return out


# ------------------------------------------------------------------ прогон модели

def load_results(path: Path) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data["answers"] if isinstance(data, dict) else data


def language_map(results: list[dict], csv_paths: list[Path]) -> dict[str, str]:
    """id -> язык из CSV, покрывающего больше всего id прогона (id в разных CSV повторяются)."""
    ids = {str(a["id"]) for a in results}
    best, best_cov = {}, -1
    for p in csv_paths:
        m = {str(r["id"]): (r.get("language") or "").strip().lower() for r in load_rows(p)}
        cov = len(ids & m.keys())
        if cov > best_cov:
            best, best_cov = m, cov
    return best


def audit_run(results: list[dict], langs: dict[str, str], vocab: Vocab, fix_kk: bool = False) -> dict:
    per_lang = {"kk": [0, 0], "ru": [0, 0]}     # [смешанных, всего с ответом]
    items, top = [], {"kk": Counter(), "ru": Counter()}
    unknown = {"kk": Counter(), "ru": Counter()}
    loans = Counter()
    for a in results:
        lang = langs.get(str(a["id"]))
        ans = a.get("answer")
        if lang not in per_lang or not ans:
            continue
        if fix_kk and lang == "kk":
            ans = fix_answer_kk(ans)
        hits = audit_answer(ans, lang, vocab)
        per_lang[lang][1] += 1
        for _, text in answer_fields(ans):
            cls = classify_field(text, lang, vocab)
            unknown[lang].update(w.lower() for w in cls["unknown"])
            if lang == "kk":
                loans.update(w.lower() for w in cls["loan"])
        if hits:
            per_lang[lang][0] += 1
            for h in hits:
                top[lang].update(w.lower() for w in h["words"])
                items.append({"id": str(a["id"]), "lang": lang, **h})
    return {"per_lang": per_lang, "items": items, "top": top, "unknown": unknown, "loans": loans}


def _share(mixed: int, total: int) -> str:
    return f"{mixed}/{total} = {100 * mixed / total:.1f}%" if total else "0/0"


def format_run(name: str, rep: dict, show: int = 30) -> str:
    lines = [f"## {name}"]
    for lang in ("kk", "ru"):
        m, t = rep["per_lang"][lang]
        lines.append(f"- {lang}: смешанных записей {_share(m, t)}")
    for lang, other in (("kk", "русские"), ("ru", "казахские")):
        if rep["top"][lang]:
            top = ", ".join(f"{w} ({c})" for w, c in rep["top"][lang].most_common(25))
            lines.append(f"- {other} слова в {lang}-ответах: {top}")
    if rep.get("loans"):
        lines.append("- термины с русской основой в kk-ответах (не смешение): "
                     + ", ".join(f"{w} ({c})" for w, c in rep["loans"].most_common(20)))
    for lang in ("kk", "ru"):
        if rep["unknown"][lang]:
            lines.append(f"- нет в словарях ({lang}): "
                         + ", ".join(f"{w} ({c})" for w, c in rep["unknown"][lang].most_common(15)))
    for it in rep["items"][:show]:
        lines.append(f"  - {it['id']} [{it['lang']}] {it['field']}: {', '.join(it['words'])}")
    if len(rep["items"]) > show:
        lines.append(f"  - … ещё {len(rep['items']) - show}")
    return "\n".join(lines)


# ------------------------------------------------------------------ калибровка

def calibrate(train: list[dict], extra: list[list[dict]] | None = None, vocab: Vocab | None = None) -> dict:
    """Эталоны считаются чистыми: доля записей, где проверка нашла смешение.

    На train.csv — без собственных слов записи (leave-one-out), иначе проверка тривиальна;
    на extra (check.csv, holdout) — со словарём train как есть.
    """
    vocab = vocab or Vocab.build(train)
    out = {}

    def run(rows, loo):
        found, total = [], 0
        for r in rows:
            lang = (r.get("language") or "").strip().lower()
            if lang not in ("kk", "ru"):
                continue
            total += 1
            own = (set(), set())
            if loo:
                w = _words(_ref_text(r)) - _words(r.get("task", ""))
                own = (w, set()) if lang == "kk" else (set(), w)
            ans = {"diagnosis": r.get("ref_diagnosis", ""),
                   "hint_steps": [h.strip() for h in str(r.get("ref_hints") or "").split("|") if h.strip()],
                   "check_question": r.get("ref_check", "")}
            hits = audit_answer(ans, lang, vocab, own)
            if hits:
                found.append({"id": r["id"], "lang": lang, "hits": hits})
        return {"total": total, "false": found}

    out["train (leave-one-out)"] = run(train, True)
    for i, rows in enumerate(extra or []):
        out[f"extra{i}"] = run(rows, False)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("results", nargs="*", type=Path, help="bench_results.json")
    ap.add_argument("--csv", action="append", type=Path, help="CSV с id и language (можно несколько)")
    ap.add_argument("--train", type=Path, default=TRAIN, help="словари строятся по этому CSV")
    ap.add_argument("--fix-kk", action="store_true", help="ещё раз после app.kk_fix.fix_kk_text")
    ap.add_argument("--calibrate", action="store_true", help="ложные срабатывания на эталонах")
    ap.add_argument("--show", type=int, default=30, help="сколько смешанных полей выписать")
    ap.add_argument("--json", type=Path, help="сохранить полный отчёт в JSON")
    args = ap.parse_args(argv)

    train = load_rows(args.train)
    csvs = args.csv or [ROOT / "data" / "check.csv"]
    report: dict = {}
    if args.calibrate:
        extra_paths = [p for p in EXTRA_CLEAN if p.exists()]
        cal = calibrate(train, [load_rows(p) for p in extra_paths])
        names = ["train (leave-one-out)"] + [p.name for p in extra_paths]
        print("# Калибровка на эталонах")
        for key, name in zip(cal, names):
            c = cal[key]
            print(f"- {name}: ложных {_share(len(c['false']), c['total'])}")
            for f in c["false"][:args.show]:
                desc = "; ".join(f"{h['field']}: {', '.join(h['words'])}" for h in f["hits"])
                print(f"  - {f['id']} [{f['lang']}] {desc}")
        report["calibration"] = {n: cal[k] for k, n in zip(cal, names)}

    # словарь для ответов модели: эталоны и задачи train + задачи проверяемых CSV
    vocab = Vocab.build(train)
    for p in csvs:
        for r in load_rows(p):
            target = vocab.kk if r.get("language") == "kk" else vocab.ru
            target.update(_words(r.get("task", "")))
    status = 0
    for path in args.results:
        results = load_results(path)
        langs = language_map(results, csvs)
        name = str(path.parent.name or path)
        rep = audit_run(results, langs, vocab)
        print(format_run(name, rep, args.show))
        report[name] = rep
        if args.fix_kk:
            rep2 = audit_run(results, langs, vocab, fix_kk=True)
            print(format_run(name + " + fix_kk_text", rep2, args.show))
            report[name + " + fix_kk_text"] = rep2
        if any(m for m, _ in rep["per_lang"].values()):
            status = 1
    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=dict), encoding="utf-8")
    return 0 if not args.results else status


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
