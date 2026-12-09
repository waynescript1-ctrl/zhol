/* «Похожая задача» / «Ұқсас есеп»: после верного ответа — следующая задача той же темы
   из того же списка, что и в выпадающем меню (/demo/samples), которая ещё не решена в этом занятии.
   Сначала — на языке решённой задачи, потом — та же тема на другом языке. Задачу другой темы
   «похожей» не называем: если темы нет — кнопку не показываем.
   Верных ответов здесь нет и не нужно: список задач приходит с сервера без них. */
(function () {
  "use strict";
  const norm = (s) => String(s || "").trim().toLowerCase();

  /* x — решённая задача занятия, tasks — все задачи занятия, samples — список задач.
     Возвращает задачу из списка или null (тогда кнопку не показываем). */
  function pick(x, tasks, samples) {
    if (!x || !Array.isArray(samples)) return null;
    const solved = new Set(tasks.filter((y) => /^solved/.test(y.status || "") && y.sampleId).map((y) => y.sampleId));
    const topic = norm(x.topic);
    if (!topic) return null;
    const free = samples.filter((s) => s.id !== x.sampleId && !solved.has(s.id)
      && s.subject === x.subject && norm(s.topic) === topic);
    // тот же язык раньше другого языка
    return free.find((s) => s.language === x.language) || free[0] || null;
  }

  window.JolSimilar = { pick };
})();
