"""Каждая русская тема, которую может увидеть kk-пользователь, имеет казахское название в TOPIC_KK."""
import csv
import glob
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# тема -> причина, по которой перевода пока нет (нужен носитель)
EXCEPTIONS = {
    "мёртвая петля": "школьный термин не подтверждён носителем",
}


def _topic_kk() -> set:
    src = (ROOT / "web" / "phrases.js").read_text(encoding="utf-8")
    block = src[src.index("window.TOPIC_KK"):src.index("window.ERROR_TYPE_NAME")]
    return set(re.findall(r'^\s*"([^"]+)":', block, re.M))


def _csv_topics(path) -> set:
    with open(path, encoding="utf-8", newline="") as f:
        return {r["topic"] for r in csv.DictReader(f) if r.get("topic")}


def _all_topics() -> dict:
    found = {}
    paths = [ROOT / "data" / "check.csv", ROOT / "web" / "teacher.demo.csv"]
    paths += [Path(p) for p in glob.glob(str(ROOT / "courses" / "*" / "tasks.csv"))]
    for p in paths:
        for t in _csv_topics(p):
            found.setdefault(t, p.name)
    lessons = json.loads((ROOT / "web" / "teacher.demo.lessons.json").read_text(encoding="utf-8"))
    for e in lessons.get("entries", []):
        for task in e.get("tasks", []):
            if task.get("topic"):
                found.setdefault(task["topic"], "teacher.demo.lessons.json")
    demo = (ROOT / "app" / "demo.py").read_text(encoding="utf-8")
    for t in re.findall(r"'topic': '([^']+)'", demo):
        found.setdefault(t, "app/demo.py")
    return found


def test_every_topic_has_kazakh_name():
    have = _topic_kk()
    missing = {t: s for t, s in _all_topics().items() if t not in have and t not in EXCEPTIONS}
    assert not missing, f"нет перевода в TOPIC_KK: {missing}"


def test_exceptions_are_real():
    topics = _all_topics()
    for t in EXCEPTIONS:
        assert t in topics and t not in _topic_kk(), f"исключение устарело: {t}"
