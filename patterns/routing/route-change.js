"use strict";

const el = id => document.getElementById(id);
const ru = document.documentElement.lang === "ru";
const t = (russian, english) => ru ? russian : english;
const queries = {
  P1: "How do I pay my invoice? How do I set up a webhook?",
  P2: "Login works. How do I pay my invoice? How do I set up a webhook?",
  P3: "I forgot my password. And where can I get an API token?",
  P4: "How do I set a new password? Which format is available for data export?",
  P5: "How do I download the billing documents? Which format is available for data export?",
  P6: "I already entered my email on the sign-in page. How do I pay my invoice and set up a webhook?",
};
const names = {
  access: t("Доступ", "Access"),
  billing: t("Оплата", "Billing"),
  integration: t("Интеграции", "Integrations"),
};

function append(parent, tag, value) {
  const node = document.createElement(tag);
  node.textContent = value;
  parent.append(node);
  return node;
}

function drawCase(target, item, mode) {
  const list = target.querySelector("dl");
  const result = item.results[mode];
  list.replaceChildren();
  function field(id, label, value) {
    append(list, "dt", label);
    const cell = append(list, "dd", "");
    cell.dataset.field = id;
    if (Array.isArray(value) && value.length) {
      for (const article of value) append(cell, "code", article);
    } else cell.textContent = Array.isArray(value) ? "—" : value;
  }
  const sections = ids => ids.map(id => names[id]).join(", ");
  field("covered", t("Покрыто задач", "Tasks covered"), result.covered.length + "/" + item.tasks.length);
  field("articles_scored", t("Оценок статей", "Articles scored"), result.articles_scored);
  if (mode !== "all") {
    field("matched_sections", t("Словари", "Matched rules"),
      sections(item.matched_sections) || t("Нет совпадений", "None"));
  }
  field("sections", t("Где искали", "Searched"), sections(result.sections));
  field("returned", t("В выдаче", "Returned"), result.returned);
  field("excluded", t("Отсечены маршрутом", "Excluded by routing"), result.excluded);
  field("below_cutoff", t("Не прошли отбор", "Below cutoff"), result.below_cutoff);
}

function explain(id, mode) {
  if (mode === "all") {
    return t("Поиск по всей справке не зависит от словаря. В обоих прогонах доступны все девять статей.",
      "Searching the full help center ignores the routing dictionary. All nine articles are available in both runs.");
  }
  if (id === "P5") {
    return t("Раньше ни одно правило не срабатывало, и поиск охватывал всю справку. Теперь совпал один словарь. Статья о закрывающих документах осталась в разделе «Оплата» за пределами поиска.",
      "No rule matched before, so search fell back to the full help center. Now one rule matches. The billing documents guide sits outside the search in Billing.");
  }
  if (id === "P4") {
    return mode === "two"
      ? t("Второе совпадение добавило «Интеграции». Статья об экспорте попала в выдачу вместе с инструкцией по смене пароля.",
          "The second match adds Integrations. The export guide now appears alongside the password reset instructions.")
      : t("Первым срабатывает словарь «Доступа». При лимите в один раздел до «Интеграций» поиск не доходит.",
          "Access matches first. The one-section limit keeps Integrations out of the search.");
  }
  if (id === "P3" && mode === "two") {
    return t("Оба раздела и раньше попадали в поиск. Статья о ключе API проигрывает при равенстве баллов и не входит в первые два результата.",
      "Both sections were already searched. The API key guide loses a tie and misses the top two.");
  }
  return t("В запросе нет слова «выгрузка». Набор разделов и выдача остались прежними.",
    "The query has no export keyword. The search scope and the returned articles stay the same.");
}

function drawTotals(before, after) {
  const count = before.cases.length;
  const tasks = before.cases.reduce((sum, item) => sum + item.tasks.length, 0);
  for (const option of el("mode").options) {
    const row = append(el("totals"), "tr", "");
    row.dataset.mode = option.value;
    append(row, "th", option.text).scope = "row";
    for (const [key, suffix] of [["complete", "/" + count], ["covered", "/" + tasks], ["articles_scored", ""]]) {
      const cell = append(row, "td", "");
      append(cell, "span", before.totals[option.value][key] + suffix);
      cell.append(" → ");
      append(cell, "span", after.totals[option.value][key] + suffix);
    }
  }
}

function init({before, after}) {
  const query = el("caseId"), mode = el("mode");
  const params = new URLSearchParams(location.search);
  for (const {id} of before.cases) query.add(new Option(id, id));
  query.value = before.cases.some(item => item.id === params.get("case")) ? params.get("case") : "P5";
  if ([...mode.options].some(option => option.value === params.get("mode"))) mode.value = params.get("mode");
  drawTotals(before, after);

  function render() {
    const id = query.value, scope = mode.value;
    const original = before.cases.find(item => item.id === id);
    const changed = after.cases.find(item => item.id === id);
    el("query").textContent = id + " · " + (ru ? original.query : queries[id]);
    if (!ru) el("original").textContent = original.query;
    drawCase(el("before"), original, scope);
    drawCase(el("after"), changed, scope);
    const delta = changed.results[scope].covered.length - original.results[scope].covered.length;
    el("effect").dataset.effect = delta < 0 ? "loss" : delta > 0 ? "gain" : "same";
    el("effect").textContent = explain(id, scope);
    for (const row of el("totals").rows) row.toggleAttribute("data-active", row.dataset.mode === scope);
  }
  render();
  query.onchange = mode.onchange = render;
  el("loading").hidden = true;
  el("lab").hidden = false;
}

fetch("route-change.json").then(response => {
  if (!response.ok) throw Error(response.status);
  return response.json();
}).then(init).catch(() => {
  el("loading").textContent = t("Не удалось загрузить результаты. Скачайте пример на Python.",
    "Could not load the results. Download the Python example.");
});
