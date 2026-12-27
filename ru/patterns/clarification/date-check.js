"use strict";

const el = id => document.getElementById(id);
const t = (ru, en) => document.documentElement.lang === "ru" ? ru : en;
const labels = {
  start: t("Начало", "Start"),
  end: t("Конец", "End"),
  orders: t("Заказов", "Orders"),
};

function showReport(item, branch, reveal) {
  const list = el(branch).querySelector("dl");
  const verdict = el(branch).querySelector("[data-field=matches_requested]");
  const report = item[branch];
  list.replaceChildren();
  verdict.hidden = !reveal;
  verdict.textContent = "";
  delete verdict.dataset.status;
  if (!report) {
    const missing = document.createElement("dt");
    missing.textContent = t("Отчёт не сформирован", "No report generated");
    list.append(missing);
    if (reveal) {
      verdict.dataset.status = item.closest_status;
      verdict.textContent = item.closest_status === "tie"
        ? t("Одинаковое пересечение · tie", "Equal overlap · tie")
        : t("Общих дней нет · no_overlap", "No days in common · no_overlap");
    }
    return;
  }

  for (const [field, label] of Object.entries(labels)) {
    const term = document.createElement("dt");
    const value = document.createElement("dd");
    term.textContent = label;
    value.dataset.field = field;
    value.textContent = report[field];
    if (reveal && field !== "orders" && report[field] !== item.requested[field]) {
      value.setAttribute("data-mismatch", "");
    }
    list.append(term, value);
  }
  if (reveal) {
    // Python supplies the verdict. Underlining only locates the differing endpoints.
    verdict.dataset.status = report.matches_requested;
    verdict.textContent = report.matches_requested
      ? t("Даты совпадают · true", "Dates match · true")
      : t("Даты расходятся · false", "Dates differ · false");
  }
}

function lesson(id, cases) {
  if (id === "same-total") {
    const before = cases.custom.exact;
    const after = cases[id].exact;
    return t(
      "В ветке exact начало сдвинулось с " + before.start + " на " + after.start +
        ". Число заказов до и после сдвига — " + before.orders + " и " + after.orders +
        ". В первый день заказов не было, поэтому по общему числу пропуск не заметить.",
      "In the exact branch, the start moved from " + before.start + " to " + after.start +
        ". The order count went from " + before.orders + " to " + after.orders +
        ". There were no orders on the first day, so the count hides the missing day."
    );
  }
  if (!cases[id].closest) {
    return t("Ветка closest не выбрала период. У неё нет отчёта для сверки. Даты в отчёте exact проверяются отдельно.",
      "The closest branch did not select a period. There is no report to check. The exact branch produced its own report, so we check it separately.");
  }
  if (id === "custom") {
    return t("Ветка closest взяла целую неделю, а exact использовала даты из ответа. Теперь выберите случай «Столько же заказов» и сравните начало отчёта exact.",
      "The closest branch took the whole week. The exact branch used the dates in the reply. Now select “Same order count” and compare the start of the exact report.");
  }
  return t("Обе ветки получили на входе нужный период. Поле matches_requested показывает, совпадают ли с запросом даты в готовом отчёте. Сверьте их с контрольной неделей.",
    "Both branches received the requested period. The matches_requested field tells you whether the dates in the finished report match the request. Compare them with the control week.");
}

function init(cases) {
  const select = el("caseId");
  const query = new URLSearchParams(location.search).get("case");
  if ([...select.options].some(option => option.value === query)) select.value = query;
  const button = el("check");
  const summary = el("lesson");
  function draw(reveal) {
    const item = cases[select.value];
    for (const date of el("requested").querySelectorAll("time")) {
      date.textContent = item.requested[date.dataset.field];
    }
    showReport(item, "closest", reveal);
    showReport(item, "exact", reveal);
    summary.hidden = !reveal;
    summary.textContent = reveal ? lesson(select.value, cases) : "";
    button.setAttribute("aria-expanded", String(reveal));
    button.textContent = reveal ? t("Скрыть сверку", "Hide check") : t("Сверить даты", "Check dates");
  }
  select.onchange = () => draw(false);
  button.onclick = () => draw(summary.hidden);
  draw(false);
  el("loading").hidden = true;
  el("lab").hidden = false;
}

fetch("date-check.json").then(response => {
  if (!response.ok) throw Error(response.status);
  return response.json();
}).then(init).catch(() => {
  el("loading").textContent = t("Не удалось получить отчёты. Скачайте пример на Python.",
    "Could not load reports. Download the Python example.");
});
