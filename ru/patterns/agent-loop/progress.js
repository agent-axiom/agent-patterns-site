"use strict";
const el = id => document.getElementById(id);
const t = (ru, en) => document.documentElement.lang === "ru" ? ru : en;
const address = step => step.name + " " + step.version;

function describe(step) {
  const r = step.record;
  return address(step) + (r.type === "table" ? " · " + r.table_id : " → " + r.next + " " + r.next_version);
}
function add(parent, tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}
function init(rows) {
  const cases = el("caseId"), budget = el("budget"), threshold = el("patience"), guess = el("guess");
  const params = new URLSearchParams(location.search);
  let row;
  function reset() {
    row = rows.find(r => r.case === cases.value && r.budget === Number(budget.value)
      && r.patience === Number(threshold.value));
    for (const id of ["results", "verdict", "difference"]) el(id).replaceChildren();
    guess.value = "";
    el("schedule").textContent = row.limit.trace.slice(0, 4)
      .map((step, i) => (i + 1) + ". " + describe(step)).join("\n");
  }
  for (const [select, key, fallback] of [[cases, "case", "T25"], [budget, "budget", "8"], [threshold, "patience", "2"]]) {
    for (const value of new Set(rows.map(row => row[key]))) select.add(new Option(value, value));
    const requested = params.get(key);
    select.value = [...select.options].some(o => o.value === requested) ? requested : fallback;
    select.onchange = reset;
  }
  el("lab").querySelector("form").onsubmit = event => {
    event.preventDefault();
    el("verdict").textContent = guess.value === row.progress.reason
      ? t("Прогноз совпал.", "Your prediction matches.")
      : t("Получился другой исход. Сверьте последние шаги.", "Different outcome. Check the final steps.");
    const gap = row.limit.calls - row.progress.calls;
    el("difference").textContent = gap === 0 ? t("Оба прошли один и тот же путь.", "Both followed the same route.")
      : t("Разница в числе чтений — ", "Difference in reads — ") + gap
        + (row.limit.target ? t(". Из-за ранней остановки помощник пропустил действующую карточку.", ". Stopping early missed the active entry.")
          : t(". В пределах лимита таблица не найдена.", ". No table found within the budget."));
    const results = el("results");
    results.replaceChildren();
    for (const key of ["limit", "progress"]) {
      const run = row[key];
      const panel = add(results, "section", "");
      panel.dataset.outcome = run.reason;
      add(panel, "h2", key === "limit" ? t("Лимит чтений", "Read limit") : t("Лимит и порог", "Limit and threshold"));
      const label = [...guess.options].find(o => o.value === run.reason).text;
      add(panel, "strong", label + " · " + run.reason);
      add(panel, "p", t("Чтений ", "Reads ") + run.calls + "/" + row.budget);
      add(panel, "p", run.target ? address(run.target) + " · " + run.target.table_id
        : t("Остановка перед ", "Stopped before ") + address(run.pending));
      const steps = add(panel, "ol", "");
      for (const step of run.trace) {
        const li = add(steps, "li", describe(step));
        const streak = step.streak === undefined ? "" : t(" · подряд ", " · streak ") + step.streak;
        add(li, "small", step.record.id + streak);
      }
    }
  };
  reset();
  el("error").hidden = true;
  el("lab").hidden = false;
}
fetch("progress-replay.json").then(r => {
  if (!r.ok) throw new Error(r.status);
  return r.json();
}).then(init).catch(() => {
  el("error").textContent = t("Не удалось загрузить прогоны. Скачайте пример Python.",
    "Could not load the runs. Download the Python example.");
});
