"""scripts/release_check.py: локальная часть на временном git-репозитории, удалённая — на подменённом GET."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("release_check", ROOT / "scripts" / "release_check.py")
rc = importlib.util.module_from_spec(spec)
sys.modules["release_check"] = rc
spec.loader.exec_module(rc)

SHA = "a" * 64


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


def report(mode="сервис http://x", sha=SHA):
    rows = f"| Режим | {mode} |\n"
    if sha:
        rows += f"| SHA-256 модели | `{sha}` |\n"
    return "# Отчёт\n\n| Параметр | Значение |\n|---|---|\n" + rows


@pytest.fixture
def repo(tmp_path):
    """Чистый репозиторий с удалённым (bare) и всем, что нужно для зелёной локальной части."""
    bare = tmp_path / "remote.git"
    work = tmp_path / "work"
    work.mkdir()
    subprocess.run(["git", "init", "--bare", "-q", str(bare)], check=True)
    git(work, "init", "-q", "-b", "main")
    git(work, "config", "user.email", "t@t")
    git(work, "config", "user.name", "t")
    (work / "LICENSE").write_text("MIT License\n\nCopyright", encoding="utf-8")
    (work / "README.md").write_text(f"# Проект\n\nSHA-256: {SHA}\n", encoding="utf-8")
    (work / "docs").mkdir()
    (work / "docs" / "numbers.json").write_text(json.dumps({"k": {"raw": 1, "text": "1"}}), encoding="utf-8")
    (work / "BENCH_REPORT.md").write_text(report(), encoding="utf-8")
    (work / "scripts").mkdir()
    shutil.copy(ROOT / "scripts" / "project_numbers.py", work / "scripts" / "project_numbers.py")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "init")
    git(work, "remote", "add", "origin", str(bare))
    git(work, "push", "-q", "origin", "main")
    git(work, "fetch", "-q", "origin")
    return work


def by_name(results):
    return {name: (mark, note) for mark, name, note in results}


def test_all_local_green(repo):
    res = rc.local_checks(repo)
    bad = [r for r in res if r[0] != rc.OK]
    assert not bad, bad


def test_license_not_mit(repo):
    (repo / "LICENSE").write_text("Apache License", encoding="utf-8")
    assert rc.check_license(repo)[0] == rc.BAD


def test_rule_backend_report_rejected(repo):
    (repo / "BENCH_REPORT.md").write_text(report(mode="rule"), encoding="utf-8")
    res = rc.check_bench_report(repo)
    assert any(m == rc.BAD and "rule" in n for m, _, n in res)


def test_report_missing_or_untracked(repo):
    git(repo, "rm", "-q", "--cached", "BENCH_REPORT.md")
    res = rc.check_bench_report(repo)
    assert res[0][0] == rc.BAD and "не закоммичен" in res[0][2]
    (repo / "BENCH_REPORT.md").unlink()
    assert rc.check_bench_report(repo)[0][0] == rc.BAD


def test_sha_mismatch_and_missing(repo):
    (repo / "BENCH_REPORT.md").write_text(report(sha="b" * 64), encoding="utf-8")
    assert rc.check_sha_consistency(repo)[0] == rc.BAD
    (repo / "README.md").write_text("# без sha\n", encoding="utf-8")
    assert rc.check_sha_consistency(repo)[0] == rc.WARN
    (repo / "docs" / "numbers.json").write_text(json.dumps({"model_sha256": "b" * 64}), encoding="utf-8")
    assert rc.check_sha_consistency(repo)[0] == rc.OK


def test_numbers_null(repo):
    (repo / "docs" / "numbers.json").write_text(json.dumps({"a": None, "b": None}), encoding="utf-8")
    mark, _, note = rc.check_numbers_json(repo)
    assert mark == rc.BAD and "2 из 2" in note


def test_placeholders_and_service_words(repo):
    (repo / "README.md").write_text("Ссылка: [ССЫЛКА] и [ЦИФРА]\n", encoding="utf-8")
    assert rc.check_placeholders(repo)[0] == rc.BAD
    (repo / "docs" / "A.md").write_text("для жюри\n", encoding="utf-8")
    (repo / "docs" / "TZ.md").write_text("жюри хакатон балл\n", encoding="utf-8")
    mark, _, note = rc.check_service_words(repo)
    assert mark == rc.BAD and "A.md" in note and "TZ.md" not in note


def test_dirty_tree_and_unpushed_head(repo):
    assert rc.check_git_clean(repo)[0] == rc.OK
    (repo / "new.txt").write_text("x", encoding="utf-8")
    assert rc.check_git_clean(repo)[0] == rc.BAD
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "more")
    assert rc.check_head_pushed(repo)[0] == rc.BAD
    git(repo, "push", "-q", "origin", "main")
    git(repo, "fetch", "-q", "origin")
    assert rc.check_head_pushed(repo)[0] == rc.OK


def test_offline_skips_remote(repo, capsys):
    def boom(url):
        raise AssertionError("сеть не должна вызываться")
    res = rc.run(repo, "o/r", "v1", "u/s", offline=True, get=boom)
    assert any(n == "удалённые проверки" and m == rc.WARN for m, n, _ in res)


def test_main_exit_code(repo, capsys):
    assert rc.main(["--offline", "--root", str(repo)]) == 0
    (repo / "LICENSE").unlink()
    assert rc.main(["--offline", "--root", str(repo)]) == 1
    assert "ИТОГ" in capsys.readouterr().out


# ---- удалённая часть

REL = {"draft": False, "assets": [
    {"name": "model.gguf", "size": 500 * 2**20, "digest": "sha256:" + SHA},
    {"name": "model-full.gguf", "size": 800 * 2**20, "digest": "sha256:" + "d" * 64},
]}
README_OK = "[релиз](https://github.com/o/r/releases/tag/v1) [ноутбук](https://www.kaggle.com/code/u/s)"


def fake_get(routes):
    def get(url):
        return routes.get(url, (404, {}, b""))
    return get


def routes(**over):
    r = {
        "https://github.com/o/r": (200, {}, b""),
        "https://api.github.com/repos/o/r/releases/tags/v1": (200, {}, json.dumps(REL).encode()),
        "https://raw.githubusercontent.com/o/r/HEAD/README.md": (200, {}, README_OK.encode()),
        "https://www.kaggle.com/code/u/s": (200, {}, b""),
    }
    r.update(over)
    return r


def test_remote_all_green():
    res = rc.check_remote("o/r", "v1", "u/s", SHA, fake_get(routes()),
                          kaggle_runner=lambda s: 'has status "KernelWorkerStatus.COMPLETE"')
    marks = by_name(res)
    assert {m for m, _ in marks.values()} <= {rc.OK, rc.WARN}, marks  # q8: эталона sha нет, ⚠
    assert "ассет model-full.gguf" in marks


def test_remote_problems():
    rel = {"assets": [{"name": "model.gguf", "size": 10 * 2**20, "digest": "sha256:" + "c" * 64}]}
    r = routes(**{
        "https://api.github.com/repos/o/r/releases/tags/v1": (200, {}, json.dumps(rel).encode()),
        "https://raw.githubusercontent.com/o/r/HEAD/README.md": (200, {}, b"nothing"),
        "https://www.kaggle.com/code/u/s": (302, {"Location": "https://www.kaggle.com/account/login"}, b""),
    })
    marks = by_name(rc.check_remote("o/r", "v1", "u/s", SHA, fake_get(r), kaggle_runner=lambda s: "error"))
    assert marks["ассет model.gguf"][0] == rc.BAD
    assert marks["ассет model-full.gguf"][0] == rc.BAD
    assert marks["sha256 model.gguf в релизе"][0] == rc.BAD
    assert marks["README ссылается на релиз"][0] == rc.BAD
    assert marks["README ссылается на Kaggle"][0] == rc.BAD
    assert marks["Kaggle-ноутбук открывается анонимно"][0] == rc.BAD


def test_remote_no_digest_gives_manual_command():
    rel = {"assets": [{"name": "model.gguf", "size": 500 * 2**20}, {"name": "model-full.gguf", "size": 500 * 2**20}]}
    r = routes(**{"https://api.github.com/repos/o/r/releases/tags/v1": (200, {}, json.dumps(rel).encode())})
    marks = by_name(rc.check_remote("o/r", "v1", None, SHA, fake_get(r)))
    mark, note = marks["sha256 model.gguf"]
    assert mark == rc.WARN and "sha256sum" in note and "releases/download/v1/model.gguf" in note


def test_remote_no_network_never_fails():
    res = rc.check_remote("o/r", "v1", "u/s", SHA, lambda url: (0, {}, b""), kaggle_runner=lambda s: "")
    assert res and all(m == rc.WARN for m, _, _ in res)


def test_private_repo_is_bad():
    r = routes(**{"https://github.com/o/r": (404, {}, b"")})
    assert by_name(rc.check_remote("o/r", None, None, None, fake_get(r)))["репозиторий открывается анонимно"][0] == rc.BAD


def test_requests_carry_no_auth(monkeypatch):
    seen = []

    class Opener:
        def open(self, req, timeout):
            seen.append((dict(req.header_items()), timeout))
            raise OSError("нет сети")

    monkeypatch.setattr(rc.urllib.request, "build_opener", lambda *a: Opener())
    assert rc.http_get("https://github.com/o/r") == (0, {}, b"")
    headers, timeout = seen[0]
    assert timeout == 15
    assert not any(k.lower() in ("authorization", "cookie") for k in headers)
