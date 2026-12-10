"""Число примеров в промпте можно задать отдельно для языка запроса."""
from app.tutor import Tutor


class _Retr:
    def top(self, row, k):
        return [{"id": i} for i in range(k)]


def _tutor(monkeypatch, **env):
    for key in ("FEWSHOT_K", "FEWSHOT_K_RU", "FEWSHOT_K_KK", "FEWSHOT_MODE", "FEWSHOT_CSV"):
        monkeypatch.delenv(key, raising=False)
    for key, val in env.items():
        monkeypatch.setenv(key, val)
    return Tutor("rule")


def test_default_no_shots(monkeypatch):
    t = _tutor(monkeypatch)
    assert t._shots({"language": "kk"}) == [] and t._shots({"language": "ru"}) == []


def test_kk_only_retrieval(monkeypatch):
    t = _tutor(monkeypatch, FEWSHOT_K_KK="2")
    t.retriever = _Retr()
    assert len(t._shots({"language": "kk"})) == 2
    assert t._shots({"language": "ru"}) == []


def test_lang_override_beats_global(monkeypatch):
    t = _tutor(monkeypatch, FEWSHOT_K="1", FEWSHOT_K_RU="0")
    t.retriever = _Retr()
    assert t._shots({"language": "ru"}) == []
    assert len(t._shots({"language": "kk"})) == 1
