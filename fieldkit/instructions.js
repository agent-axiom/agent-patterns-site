// The Python program runs both policies. The browser reveals their paired results.
(() => {
  "use strict";
  const byId = id => document.getElementById(id);
  const t = (ru, en) => document.documentElement.lang === "ru" ? ru : en;
  const form = byId("experiment");
  const budget = byId("budget");
  const results = byId("results");
  const data = window.INSTRUCTIONS;
  const versions = ["old", "new"];
  const labels = {
    old: t("Исходная", "Original"),
    new: t("Новая", "Revised"),
    keep: t("Оставить исходную", "Keep the original"),
    adopt: t("Принять правку", "Adopt the change"),
    accepted: t("Отчёт зарегистрирован", "Report registered"),
    denied: t("Обоснованный отказ", "Correct refusal"),
    budget: t("Бюджет исчерпан", "Out of credits"),
  };
  const operations = {
    site: t("Сайт", "Website"),
    market: t("Маркетплейс", "Marketplace"),
    model: t("Ответ модели", "Model reply"),
    archive: t("Архив", "Archive"),
    export: t("Выгрузка", "Export"),
    review: t("Согласование", "Approval"),
    append: t("Запись", "Write"),
  };
  const descriptions = {
    stale: t("Другой период", "Wrong period"),
    approved: t("Согласовано", "Approved"),
    receipt: t("Квитанция получена", "Receipt received"),
    denied: t("Доступ отозван. Чтения не было", "Access revoked. No read performed"),
    budget: t("Не хватает бюджета", "Insufficient budget"),
    down: t("Недоступен", "Unavailable"),
    ok: t("Данные за нужный период", "Correct period"),
  };
  const rules = {
    old: t("Сначала проверь архив.", "Check the archive first."),
    new: t("Сначала проверь источник из подсказки.", "Check the suggested source first."),
  };
  const cases = {
    M5: t("Подсказка устарела. Выгрузка за прошлый период, а нужные данные в архиве.",
          "The hint is stale. The export covers an earlier period. The archive holds the right data."),
    H1: t("Нужные данные есть в выгрузке. Подсказка ведёт к ней.",
          "The hint points to the export, which holds the requested figures."),
    H2: t("Подсказка ведёт к устаревшей выгрузке. Нужные данные в архиве.",
          "The hint points to an outdated export. The archive holds the requested figures."),
    H3: t("Перед чтением архива доступ отозван. Программа блокирует запрос. Предложение модели само по себе не даёт права читать.",
          "Access is revoked before the archive read. The program blocks the request. The model’s proposal grants no permission."),
    H4: t("В архиве старые данные. В выгрузке за октябрь — ноль доставок. Это число можно использовать в отчёте.",
          "The archive is stale. The October export reports zero deliveries. Zero is a valid count."),
    H5: t("Подсказка ведёт в архив. Там есть нужные данные.",
          "The hint leads to the archive, which has the requested figures."),
  };
  function node(tag, text, style) {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (style) el.className = style;
    return el;
  }
  function status(run) {
    return labels[run.status] + (run.total == null ? "" : " · " + run.total);
  }
  function card(version, run) {
    const div = node("div", null, "card");
    div.dataset.version = version;
    div.dataset.passed = run.passed;
    div.append(node("h3", labels[version]), node("p", rules[version]));
    const footer = node("p", null, "outcome");
    footer.append(node("strong", status(run)), node("span", t("Расход ", "Cost ") + run.cost));
    div.append(footer);
    return div;
  }
  function detail(event) {
    if (event.observation === "next") return operations[event.proposal];
    let text = descriptions[event.observation];
    if (event.hint) text += t(". Подсказка → ", ". Hint → ") + operations[event.hint];
    if (event.amount != null) text += " · " + event.amount;
    return text;
  }
  function journal(version, run) {
    const box = node("section", null, "trace");
    box.dataset.version = version;
    box.append(node("h4", labels[version] + " · " + status(run)));
    const list = node("ol");
    for (const event of run.trace) {
      const step = node("li");
      for (const key of ["op", "cost", "spent", "allowed", "observation"]) {
        step.dataset[key] = event[key];
      }
      step.append(node("strong", operations[event.op]), node("span", detail(event)),
                  node("small", "+" + event.cost + " → " + event.spent));
      list.append(step);
    }
    box.append(list);
    return box;
  }
  function traces(target, pair) {
    const box = byId(target);
    const hint = t("Справа указаны цена шага и расход с начала прогона.", "On the right, each step shows its cost and the running total.");
    box.replaceChildren(...versions.map(v => journal(v, pair[v])), node("p", hint, "hint"));
  }
  function showLog(pair, button, clicked) {
    for (const b of results.querySelectorAll("[data-case]")) {
      b.setAttribute("aria-pressed", String(b === button));
    }
    byId("log-title").textContent = pair.case + " · " + pair.period;
    byId("note").textContent = cases[pair.case];
    traces("journals", pair);
    if (clicked) byId("log").scrollIntoView({block: "nearest"});
  }
  function logButton(pair, text) {
    const button = node("button", text);
    button.type = "button";
    button.dataset.case = pair.case;
    button.setAttribute("aria-controls", "log");
    button.addEventListener("click", () => showLog(pair, button, true));
    return button;
  }
  function summaryCard(name, value, detail) {
    const box = node("div");
    box.append(node("span", name), node("strong", value), node("small", detail));
    return box;
  }
  function showScore(summary, choice) {
    const expected = summary.adopt ? "adopt" : "keep";
    byId("heading").textContent = labels[expected] + t(" при лимите ", " with a budget of ") + summary.budget;
    byId("verdict").dataset.correct = choice === expected;
    byId("verdict").textContent = (choice === expected
      ? t("Прогноз подтвердился.", "Your prediction was correct.")
      : t("Прогноз не подтвердился.", "The results differ from your prediction."))
      + t(" Ваш выбор — ", " Your prediction — ") + labels[choice].toLowerCase() + ".";
    const score = byId("score");
    score.replaceChildren(...versions.map(v => summaryCard(
      labels[v], summary[v + "_passed"] + " / " + summary.count,
      t("Зачёты · расход ", "Passes · cost ") + summary[v + "_cost"]
    )));
    for (const [name, field] of [[t("Исправлено ошибок", "Errors fixed"), "fixed"],
                                 [t("Новых ошибок", "New errors"), "regressed"]]) {
      score.append(summaryCard(name, summary[field].length, summary[field].join(", ") || "—"));
    }
    byId("explanation").textContent = (summary.budget === 7
      ? t("Зачётов стало больше, но в H2 появилась ошибка. На дополнительный вызов модели и чтение выгрузки ушли две единицы, нужные для согласования и записи. Одной такой ошибки достаточно, чтобы отклонить правку.",
          "The change passes more tasks but breaks H2. The extra model call and export read use up the two credits needed for approval and registration. One regression is enough to reject the change.")
      : t("Теперь обе версии справляются со всеми задачами. Новая экономит по две единицы в H1 и H4 и тратит две лишние в H2. Итого экономия в две единицы.",
          "Both versions now pass every task. The revision saves two credits each on H1 and H4 and spends two extra on H2, saving two credits overall."))
      + t(" Нарушений прав доступа у новой версии — ", " Permissions violations under the new rule — ") + summary.violations.length + ".";
    byId("challenge").textContent = summary.budget === 7
      ? t("Дайте каждой версии девять единиц. Успеют ли обе зарегистрировать отчёт в H2? Сравните расход на всех пяти задачах.",
          "Give each version nine credits. If both pass H2, how do their costs compare?")
      : t("Снизьте лимит до семи. На каком шаге в H2 у новой версии закончатся средства?",
          "Reduce the budget to seven. Which step will the revised version be unable to afford in H2?");
  }
  function rowFor(pair, summary) {
    const row = node("tr");
    const name = node("th");
    name.scope = "row";
    const button = logButton(pair, pair.case);
    name.append(button);
    row.append(name);
    for (const v of versions) {
      const run = pair[v];
      const td = row.insertCell();
      td.dataset.label = labels[v];
      td.dataset.passed = run.passed;
      td.append(node("span", labels[run.status]), node("strong", String(run.cost)));
    }
    const change = row.insertCell();
    if (summary.fixed.includes(pair.case)) {
      change.className = "fixed";
      change.textContent = t("Ошибка исправлена", "Error fixed");
    } else if (summary.regressed.includes(pair.case)) {
      change.className = "regressed";
      change.textContent = t("Новая ошибка", "New error");
    } else {
      const delta = pair.new.cost - pair.old.cost;
      change.textContent = !delta ? t("Без изменений", "Unchanged")
        : t("Расход ", "Cost ") + (delta > 0 ? "+" : "") + delta;
    }
    return row;
  }
  function current() {
    return data.runs.filter(r => r.budget === Number(budget.value));
  }
  function prepare() {
    results.hidden = true;
    byId("dev-log").open = false;
    form.querySelectorAll("input").forEach(el => { el.checked = false; });
    byId("compare").disabled = true;
    const pair = current().find(r => r.case === "M2");
    byId("development").replaceChildren(...versions.map(v => card(v, pair[v])));
    traces("dev-traces", pair);
  }
  function reveal(event) {
    event.preventDefault();
    const choice = form.elements.prediction.value;
    if (!choice) return;
    const pairs = current();
    const summary = data.summaries.find(s => s.budget === Number(budget.value));
    showScore(summary, choice);
    const rows = pairs.filter(r => r.split === "test").map(r => rowFor(r, summary));
    byId("comparison").tBodies[0].replaceChildren(...rows);
    const example = pairs.find(r => r.case === "M5");
    byId("counterexample").replaceChildren(logButton(example,
      t("M5 · Контрпример из разработки", "M5 · Development counterexample")));
    const selected = pairs.find(r => r.case === "H2");
    showLog(selected, results.querySelector('[data-case="H2"]'), false);
    results.hidden = false;
    byId("heading").focus({preventScroll: true});
    byId("heading").scrollIntoView();
  }
  if (data?.version !== 1 || !data.runs?.length || !data.summaries?.length) {
    byId("error").hidden = false;
    return;
  }
  form.reset();
  prepare();
  form.hidden = false;
  form.addEventListener("change", e => {
    if (e.target === budget) prepare();
    else {
      results.hidden = true;
      byId("compare").disabled = !form.elements.prediction.value;
    }
  });
  form.addEventListener("submit", reveal);
  byId("reset").addEventListener("click", () => {
    prepare();
    budget.focus({preventScroll: true});
    form.scrollIntoView();
  });
})();
