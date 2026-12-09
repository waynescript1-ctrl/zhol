"""В отслеживаемых файлах нет маркеров незавершённого слияния."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARK = re.compile(r"^(<{7}|>{7})( |$)", re.M)
TEXT = {".py", ".md", ".json", ".sh", ".js", ".css", ".html", ".csv", ".txt", ".yml", ".yaml", ".ipynb", ".toml"}


def test_no_merge_conflict_markers():
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace").stdout.split("\n")
    bad = []
    for name in files:
        p = ROOT / name
        if name and p.suffix in TEXT and p.is_file():
            if MARK.search(p.read_text(encoding="utf-8", errors="replace")):
                bad.append(name)
    assert not bad, bad
