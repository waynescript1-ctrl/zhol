"""Несколько казахских кандидатов (TUTOR_KK_CANDIDATES): выбор лучшего, русские ответы без изменений,
бюджет времени, отсутствие утечек."""

import json

import pytest

from app.kk_select import kk_candidate_score, kk_features
from app.leak import leaks_answer
from app.tutor import Tutor, TutorAnswer

KK = {"id": "k1", "language": "kk", "subject": "physics", "level": "школа", "topic": "жол",
      "task": "Дене 5 м/с жылдамдықпен 3 секунд қозғалады. Жүрген жолды табыңыз.",
      "correct_answer": "15", "student_answer": "8"}
KK_RIGHT = dict(KK, student_answer="15")
RU = {"id": "r1", "language": "ru", "subject": "math", "task": "Сколько будет 9·10?",
      "correct_answer": "90", "student_answer": "91"}


def js(diag, steps, q):
    return json.dumps({"diagnosis": diag, "hint_steps": steps, "check_question": q}, ensure_ascii=False)


GOOD = js("Сен жылдамдықты уақытқа қостың, ал жолды табу үшін оларды көбейту керек.",
          ["Жылдамдық пен қозғалыс уақытын бөлек жаз", "Жолды жылдамдықты уақытқа көбейтіп табады"],
          "Жолды табу үшін қандай амалды қолдану керек?")
BAD = js("Дене жылдамдықпен қозғалады жылдамдықпен қозғалады жылдамдықпен қозғалады.",
         ["Дене 5 м/с жылдамдықпен 3 секунд қозғалады", "Жүрген жолды табыңыз"],
         "Жылдамдық бірдей.")
LEAKY = js("Сен қосу амалын қолдандың, дұрыс жауабы 15 болады.",
           ["Жылдамдықты уақытқа көбейтсең, жауабы 15 шығады", "Нәтиже 15 метр екенін жаз"],
           "Жол 15 метр бола ма?")


class Seq:
    """Фейковый бэкенд: тексты по очереди, помнит температуры; clock двигается на cost за вызов."""

    def __init__(self, *raws, clock=None, cost=0.0):
        self.raws, self.temps, self.calls = list(raws), [], 0
        self.clock, self.cost = clock, cost

    def generate(self, row, fewshot, timeout=None, temperature=None):
        self.temps.append(temperature)
        if self.clock is not None:
            self.clock.t += self.cost
        raw = self.raws[min(self.calls, len(self.raws) - 1)]
        self.calls += 1
        return raw


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def make(be, n, monkeypatch, **env):
    monkeypatch.setenv("TUTOR_KK_CANDIDATES", str(n))
    for k, v in env.items():
        monkeypatch.setenv(k, str(v))
    t = Tutor("rule")
    t.backend = be
    t.output = "json"
    return t


def to_ans(raw):
    d = json.loads(raw)
    return TutorAnswer(d["diagnosis"], d["hint_steps"], d["check_question"])


def test_scorer_prefers_clean_answer():
    assert kk_candidate_score(to_ans(GOOD), KK) > kk_candidate_score(to_ans(BAD), KK)
    assert kk_candidate_score(None, KK) == float("-inf")
    f = kk_features(to_ans(GOOD), KK)
    assert f["q_form"] == 1.0 and f["fb_diag"] == 0.0


def test_scorer_penalizes_fake_confirmation_and_bad_question():
    ok = TutorAnswer("Дұрыс жауап бердің, шешім жолы дұрыс.",
                     ["Жылдамдық пен уақытты бөлек жаз", "Жолды көбейту арқылы тексер"], "Жол қалай табылады?")
    fake = TutorAnswer("Дұрыс: s = v · t = 5 · 3", ok.hint_steps, ok.check_question)
    noq = TutorAnswer(ok.diagnosis, ok.hint_steps, "Жолды ескер.")
    assert kk_candidate_score(ok, KK_RIGHT) > kk_candidate_score(fake, KK_RIGHT)
    assert kk_candidate_score(ok, KK_RIGHT) > kk_candidate_score(noq, KK_RIGHT)


def test_default_is_single_generation(monkeypatch):
    be = Seq(GOOD, BAD)
    t = make(be, 1, monkeypatch)
    out, raw = t.answer(KK)
    assert be.calls == 1 and raw == GOOD
    monkeypatch.delenv("TUTOR_KK_CANDIDATES")
    assert Tutor("rule").kk_candidates == 1


def test_n1_same_as_plain_flow(monkeypatch):
    out1, raw1 = make(Seq(BAD), 1, monkeypatch).answer(KK)
    t = Tutor("rule")
    t.backend = Seq(BAD)
    t.output = "json"
    out0, raw0 = t.answer(KK)
    assert out1.to_dict() == out0.to_dict() and raw1 == raw0


def test_best_of_n_picks_good_candidate(monkeypatch):
    be = Seq(BAD, GOOD, BAD)
    t = make(be, 3, monkeypatch)
    out, raw = t.answer(KK)
    assert be.calls == 3 and raw == GOOD
    assert out.diagnosis == json.loads(GOOD)["diagnosis"]
    assert be.temps[0] is None and all(x == t.kk_temperature for x in be.temps[1:])
    assert t.last_stats["kk_candidates"] == 3 and t.last_stats["kk_chosen"] == 1


def test_first_kept_when_best(monkeypatch):
    be = Seq(GOOD, BAD, BAD)
    out, raw = make(be, 3, monkeypatch).answer(KK)
    assert raw == GOOD and out.diagnosis == json.loads(GOOD)["diagnosis"]


def test_ru_unchanged_for_any_n(monkeypatch):
    ru_good = js("Умножение выполнено с ошибкой в разряде единиц.",
                 ["Запиши множители столбиком", "Умножь единицы отдельно"], "Сколько нулей в произведении?")
    base_be = Seq(ru_good)
    base = make(base_be, 1, monkeypatch).answer(RU)
    for n in (2, 3, 5):
        be = Seq(ru_good, "мусор", "мусор")
        t = make(be, n, monkeypatch)
        out, raw = t.answer(RU)
        assert be.calls == base_be.calls == 1
        assert (out.to_dict(), raw) == (base[0].to_dict(), base[1])
        assert t.last_stats is None or "kk_candidates" not in t.last_stats


def test_time_budget_limits_candidates(monkeypatch):
    clock = Clock()
    be = Seq(BAD, GOOD, GOOD, GOOD, clock=clock, cost=6.0)
    t = make(be, 5, monkeypatch, TUTOR_TIME_BUDGET=20)
    t.clock = clock
    t.answer(KK)
    assert be.calls == 2  # после двух генераций по 6 с на третью остаётся меньше 1,2 × 6 + 1 с


def test_no_extra_candidate_when_first_eats_budget(monkeypatch):
    clock = Clock()
    be = Seq(GOOD, GOOD, clock=clock, cost=15.0)
    t = make(be, 3, monkeypatch, TUTOR_TIME_BUDGET=20)
    t.clock = clock
    out, _ = t.answer(KK)
    assert be.calls == 1 and out.diagnosis == json.loads(GOOD)["diagnosis"]


def test_extra_candidate_gets_remaining_time(monkeypatch):
    clock = Clock()

    class Timed(Seq):
        def generate(self, row, fewshot, timeout=None, temperature=None):
            self.timeouts = getattr(self, "timeouts", []) + [timeout]
            return super().generate(row, fewshot, timeout=timeout, temperature=temperature)

    be = Timed(GOOD, GOOD, clock=clock, cost=4.0)
    t = make(be, 2, monkeypatch, TUTOR_TIME_BUDGET=20)
    t.clock = clock
    t.answer(KK)
    assert be.timeouts[1] == pytest.approx(16.0)


def test_no_leak_from_any_candidate(monkeypatch):
    be = Seq(LEAKY, LEAKY, GOOD)
    out, _ = make(be, 3, monkeypatch).answer(KK)
    for text in (out.diagnosis, *out.hint_steps):
        assert not leaks_answer(text, KK["correct_answer"], KK["task"])
    assert not leaks_answer(out.check_question, KK["correct_answer"], KK["task"], question=True)
    # даже если все кандидаты с утечкой
    out, _ = make(Seq(LEAKY, LEAKY), 2, monkeypatch).answer(KK)
    for text in (out.diagnosis, *out.hint_steps):
        assert not leaks_answer(text, KK["correct_answer"], KK["task"])


def test_deterministic_backend_not_multiplied(monkeypatch):
    t = make(Seq(GOOD), 3, monkeypatch)
    t.backend.deterministic = True

    class NoTemp:
        deterministic = True
        calls = 0

        def generate(self, row, fewshot):
            NoTemp.calls += 1
            return GOOD

    t.backend = NoTemp()
    t.answer(KK)
    assert NoTemp.calls == 1
