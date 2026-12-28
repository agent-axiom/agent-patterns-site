"use strict";
const el = id => document.getElementById(id);
const t = (ru, en) => document.documentElement.lang === "ru" ? ru : en;
const policies = {
  fixed: t("Фиксированный план", "Fixed plan"),
  latest: t("Последний ответ", "Last valid reply"),
  reconcile: t("Сверка ответов", "Reconcile replies")
};
const stamp = event => "12:0" + event.at + " · ";
function describe(event) {
  const r = event.response;
  return event.request + " · " + (r.error ? t("техработы", "maintenance")
    : (r.period === "2026-06" ? t("июнь", "June") : t("май", "May")) + " · " + r.delivered);
}
function explain(e) {
  switch (e.event) {
    case "notice": return t("Перенос до 12:08", "Recovery delayed until 12:08");
    case "dispatch": return t("Отправлен ", "Sent ") + e.request;
    case "denied": return t("Для Q5 нет чтения", "No read left for Q5");
    case "publish": return t("Выпуск отчёта", "Report published");
    case "late": return describe(e) + t(" · после выпуска", " · after publication");
    case "response": return describe(e) + (e.reason !== "accepted"
      ? t(" · отклонено", " · rejected") : e.draft === "review"
      ? t(" · расхождение", " · conflict") : t(" · в черновике ", " · draft count ") + e.market);
  }
}
function add(parent, tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}
function init(rows) {
  const cases = el("caseId"), order = el("order"), budget = el("budget"), guess = el("guess");
  const params = new URLSearchParams(location.search);
  for (const id of new Set(rows.map(row => row.case))) cases.add(new Option(id, id));
  for (const [select, key] of [[cases, "case"], [order, "order"], [budget, "budget"]]) {
    if ([...select.options].some(o => o.value === params.get(key))) select.value = params.get(key);
    select.onchange = reset;
  }
  let row;
  function current(limit) {
    return rows.find(r => r.case === cases.value && r.order === order.value && r.budget === limit);
  }
  function reset() {
    row = current(Number(budget.value));
    el("results").replaceChildren();
    el("verdict").textContent = "";
    guess.value = "";
    const schedule = current(5).runs[2].trace.filter(e => e.response);
    el("schedule").textContent = [t("Расписание источников при отправке обоих запросов",
      "Source schedule if both requests are sent"), ...schedule.map(e => stamp(e) + describe(e))].join("\n");
  }
  el("lab").querySelector("form").onsubmit = event => {
    event.preventDefault();
    const runs = row.runs;
    const expected = runs.find(r => r.policy === "reconcile");
    el("verdict").textContent = guess.value === String(expected.report.total ?? expected.decision)
      ? t("Прогноз совпал.", "Your prediction matches.")
      : t("Прогноз разошёлся с результатом. Проследите события.", "Different outcome. Check the event log.");
    el("results").replaceChildren();
    for (const run of runs) {
      const panel = document.createElement("section");
      panel.dataset.outcome = run.decision;
      add(panel, "h2", policies[run.policy]);
      add(panel, "strong", run.decision === "full" ? t("Всего ", "Total ") + run.report.total
        : run.decision === "review" ? t("Нужна сверка", "Review required") : t("Частичный отчёт", "Partial report"));
      add(panel, "p", t("Сайт · ", "Website · ") + row.shop + t(" / Маркетплейс · ", " / Marketplace · ")
        + (run.report.accepted.market?.delivered ?? "—"));
      add(panel, "p", t("Чтений ", "Reads ") + run.calls + "/" + row.budget);
      add(panel, "p", (run.decision === "review" ? t("На сверку · ", "Review · ") : t("Основание · ", "Basis · "))
        + (run.basis.join(", ") || "—"));
      const fields = add(panel, "p", "");
      add(fields, "code", "decision=" + run.decision);
      fields.append(document.createElement("br"));
      add(fields, "code", "report.status=" + run.report.status);
      const log = add(panel, "details", "");
      add(log, "summary", t("Ход работы", "Event log"));
      for (const e of run.trace) {
        add(log, "p", stamp(e) + explain(e) + t(" · в пути ", " · pending ") + (e.pending.join(", ") || "—"));
      }
      el("results").append(panel);
    }
  };
  reset();
  el("error").hidden = true;
  el("lab").hidden = false;
}
fetch("old-reply.json").then(r => {
  if (!r.ok) throw new Error(r.status);
  return r.json();
}).then(init).catch(() => {
  el("error").textContent = t("Не удалось загрузить прогоны. Скачайте пример Python.",
    "Could not load the runs. Download the Python example.");
});
