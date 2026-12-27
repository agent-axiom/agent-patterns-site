"use strict";
const el = id => document.getElementById(id);
const t = (ru, en) => document.documentElement.lang === "ru" ? ru : en;
const variants = {
  "original": t("Без изменений", "Original"),
  "no-table-id": t("Без table_id", "Missing table_id"),
  "no-version": t("Без to_version", "Missing to_version"),
  "other-source": t("Из v0, без table_id", "From v0, missing table_id"),
};

function add(parent, tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}

function showInputs(trace) {
  const events = el("events");
  events.replaceChildren();
  let page = 0;
  for (const step of trace) {
    if (step.tool !== "journal") continue;
    page++;
    for (const entry of step.page ? step.page.events : step.events) {
      const card = add(events, "article", "");
      const heading = add(card, "div", "");
      heading.className = "heading";
      add(heading, "h3", entry.id);
      const batch = step.page ? t("Страница ", "Page ") + page : t("Один ответ", "Single batch");
      add(heading, "span", batch + " · seq " + entry.seq);
      const fields = add(card, "dl", "");
      for (const key of ["from_version", "to_version", "table_id", "supersedes"]) {
        add(fields, "dt", key);
        add(fields, "dd", entry[key] || t("нет", "absent"));
      }
    }
  }
}

function explain(row) {
  if (row.case === "T21") return t(
    "Журнал закончился на M-41. Замены нет. В карточке C-20 и в M-41 указан один и тот же table_id.",
    "The journal ends at M-41. There is no replacement. Entry C-20 confirms the table ID in M-41.");
  if (row.event === "other-source") return t(
    "M-43 описывает переход из v0. Мы начали с v1, поэтому M-41 по-прежнему действует. Карточка C-20 подтверждает table_id из M-41.",
    "M-43 describes a move from v0. We started at v1, so M-41 still applies. Entry C-20 confirms its table ID.");
  if (row.event === "original") return t(
    "M-43 явно отменяет M-41 для v1. В карточке C-30 тот же идентификатор таблицы, что и в M-43.",
    "M-43 explicitly supersedes M-41 for v1. Entry C-30 lists the same table ID as M-43.");
  const missing = row.event === "no-version"
    ? t("Без to_version неизвестно, какой снимок открыть.", "Without to_version, we don't know which snapshot to open.")
    : t("Без table_id нельзя сверить идентификатор таблицы с каталогом.", "Without table_id, we have no ID to check against the catalog.");
  return t("M-43 отменяет M-41 для v1. ", "M-43 supersedes M-41 for v1. ") + missing
    + t(" Вернуться к M-41 уже нельзя.", "A missing field does not reinstate M-41.");
}

function describe(step) {
  if (step.tool === "catalog") {
    const record = step.record;
    const detail = record.type === "table" ? " · " + record.table_id
      : " → " + record.next + t(" без версии", " without a version");
    return record.id + " · " + step.name + " " + step.version + detail;
  }
  const events = step.page ? step.page.events : step.events;
  const cursor = step.page ? " · next_cursor = " + step.page.next_cursor : "";
  let decision = step.selected ? t(" · выбор ", " · selected ") + step.selected : "";
  if (step.invalid_event) {
    decision = " · " + step.invalid_event.id + t(" без ", " missing ") + step.invalid_event.field;
  }
  return t("Журнал · ", "Journal · ") + events.map(event => event.id).join(", ") + cursor + decision;
}

function reveal(row, guess) {
  const run = row.result;
  const answer = run.confirmed ? run.target.version : "stop";
  el("verdict").textContent = guess === answer
    ? t("Прогноз совпал.", "Your prediction matches.")
    : t("Прогноз не совпал.", "The result differs from your prediction.");
  const outcome = run.confirmed
    ? t("Подтверждена ", "Confirmed ") + run.target.version + " · " + run.target.table_id
    : t("Остановка без подтверждения", "Stopped without confirmation");
  el("outcome").textContent = outcome + " · " + run.reason;
  el("explanation").textContent = explain(row);
  el("reads").textContent = run.calls + "/" + el("budget").textContent;
  el("trace").replaceChildren();
  for (const step of run.trace) add(el("trace"), "li", describe(step));
  el("policy").textContent = row.case === "T17" ? "T17 supersession" : row.case + " complete";
  el("command").textContent = row.command;
  el("results").dataset.reason = run.reason;
  el("results").hidden = false;
  el("outcome").focus();
}

function init(rows) {
  const params = new URLSearchParams(location.search);
  const cases = el("caseId"), variant = el("event");
  const buttons = el("guess").querySelectorAll("button");
  cases.value = rows.some(row => row.case === params.get("case")) ? params.get("case") : "T17";
  let preferred = params.get("event") || "no-table-id";
  let row;

  function selectCase() {
    const options = rows.filter(item => item.case === cases.value);
    variant.disabled = options.length === 1;
    variant.replaceChildren();
    for (const item of options) {
      const label = variant.disabled ? t("Нет в журнале", "Absent from journal") : variants[item.event];
      variant.add(new Option(label, item.event));
    }
    variant.value = (options.find(item => item.event === preferred) || options[0]).event;
    el("budget").textContent = cases.value === "T17" ? "3" : "4";
    reset();
  }

  function reset() {
    row = rows.find(item => item.case === cases.value && item.event === variant.value);
    el("results").hidden = true;
    for (const id of ["verdict", "outcome", "explanation", "reads", "trace", "policy", "command"]) {
      el(id).replaceChildren();
    }
    for (const button of buttons) button.setAttribute("aria-pressed", "false");
    showInputs(row.result.trace);
  }

  cases.onchange = selectCase;
  variant.onchange = () => {
    preferred = variant.value;
    reset();
  };
  for (const button of buttons) {
    button.onclick = () => {
      for (const choice of buttons) choice.setAttribute("aria-pressed", String(choice === button));
      reveal(row, button.value);
    };
  }
  selectCase();
  el("error").hidden = true;
  el("lab").hidden = false;
}

fetch("migration-replay.json").then(response => {
  if (!response.ok) throw new Error(response.status);
  return response.json();
}).then(init).catch(() => {
  el("error").textContent = t("Не удалось загрузить прогоны. Скачайте пример Python.",
    "Could not load the runs. Download the Python example.");
});
