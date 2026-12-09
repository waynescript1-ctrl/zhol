/* «Похожая задача» / «Ұқсас есеп»: после верного ответа — следующая задача той же темы
   (если такой нет — того же предмета) из того же списка, что и в выпадающем меню (/demo/samples),
   которая ещё не решена в этом занятии. Сначала — на языке решённой задачи.
   Верных ответов здесь нет и не нужно: список задач приходит с сервера без них. */
(function () {
  "use strict";
  const norm = (s) => String(s || "").trim().toLowerCase();

  /* x — решённая задача занятия, tasks — все задачи занятия, samples — список задач.
     Возвращает задачу из списка или null (тогда кнопку не показываем). */
  function pick(x, tasks, samples) {
    if (!x || !Array.isArray(samples)) return null;
    const solved = new Set(tasks.filter((y) => /^solved/.test(y.status || "") && y.sampleId).map((y) => y.sampleId));
    const free = samples.filter((s) => s.id !== x.sampleId && !solved.has(s.id) && s.subject === x.subject);
    if (!free.length) return null;
    const topic = norm(x.topic);
    const rank = (s) => (topic && norm(s.topic) === topic ? 0 : 2) + (s.language === x.language ? 0 : 1);
    // тема важнее языка: «та же тема на другом языке» раньше «тот же предмет на том же языке»
    return free.slice().sort((a, b) => rank(a) - rank(b))[0];
  }

  window.JolSimilar = { pick };
})();
