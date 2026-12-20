"use strict";
const el = id => document.getElementById(id);
const t = (ru, en) => document.documentElement.lang === "ru" ? ru : en;
const audience = {
  north: t("Север", "North"),
  pilot: t("Пилотная группа", "Pilot stores"),
  hold: t("Передать редактору", "Refer to editor")
};
const reasons = {
  last: t("Последняя из полученных поправок", "Last correction received"),
  priority: t("Высший ранг среди полученных поправок", "Highest rank among received corrections"),
  conflict: t("Равные ранги, разные группы", "Same rank, different groups"),
  unranked: t("У одного из источников нет ранга", "One source has no rank")
};
function add(parent, tag, text, style = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = style;
  parent.append(node);
}
function init(rows) {
  const cases = el("caseId"), order = el("order"), guess = el("guess");
  const params = new URLSearchParams(location.search);
  for (const [select, key] of [[cases, "case"], [order, "order"]]) {
    const options = new Set(rows.map(row => row[key]));
    for (const value of options) select.add(new Option(value.replaceAll("-", " → ").toUpperCase(), value));
    if (options.has(params.get(key))) select.value = params.get(key);
  }
  let row;
  function reset() {
    row = rows.find(r => r.case === cases.value && r.order === order.value);
    for (const id of ["logs", "results", "verdict", "reference"]) el(id).replaceChildren();
    guess.value = "";
    row.trace.forEach(({source, forwarded}, i) => {
      const id = forwarded[0];
      const lines = [(i + 1) + " · " + source.toUpperCase()];
      if (source === "api") {
        lines.push(id + " · " + t("Все магазины", "All stores"));
      } else {
        lines.push(id ? id + " → API-41" : t("Поправок не передано", "No corrections forwarded"));
        if (id) lines.push(audience[row.received[id]]);
        lines.push(t("Ранг журнала ", "Log rank ") + (row.ranks[source] ?? "—"));
      }
      add(el("logs"), "li", lines.join("\n"));
    });
  }
  cases.onchange = order.onchange = reset;
  el("swap").onclick = () => {
    order.value = order.value.replace(/web|ops/g, s => s === "web" ? "ops" : "web");
    reset();
  };
  el("lab").querySelector("form").onsubmit = event => {
    event.preventDefault();
    el("verdict").textContent = guess.value === row.rank.audience
      ? t("Вы верно предсказали решение сборщика.", "You predicted the assembler's decision correctly.")
      : t("Прогноз расходится с решением сборщика.", "The assembler chose a different outcome.");
    const results = el("results");
    results.replaceChildren();
    for (const key of ["last", "rank"]) {
      const out = row[key];
      const panel = document.createElement("section");
      add(panel, "h2", key === "last" ? t("По поступлению", "Arrival order") : t("По приоритету", "Explicit priority"));
      add(panel, "strong", audience[out.audience]);
      add(panel, "p", reasons[out.reason]);
      add(panel, "p", (out.review.length ? t("На сверку · ", "Review · ") : t("Ссылки · ", "Sources · "))
        + [...out.evidence, ...out.review].join(", "));
      add(panel, "p", out.ok ? t("Проверка пройдена", "Full match") : out.value_ok
        ? t("Не хватает ссылки", "Missing citation") : t("Ошибка решения", "Wrong decision"), out.ok ? "good" : "bad");
      results.append(panel);
    }
    const [result, evidence, review] = row.expected;
    el("reference").textContent = t("Эталон по полным журналам · ", "Reference from complete logs · ")
      + audience[result] + " · " + [...evidence, ...review].join(", ");
  };
  reset();
  el("error").hidden = true;
  el("lab").hidden = false;
}
fetch("priority-replay.json").then(r => {
  if (!r.ok) throw new Error(r.status);
  return r.json();
}).then(init).catch(() => {
  el("error").textContent = t("Не удалось загрузить прогоны. Скачайте пример Python.", "Could not load the runs. Download the Python example.");
});
