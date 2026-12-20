const ru = document.documentElement.lang === "ru";
const t = (r, e) => ru ? r : e;
const get = id => document.getElementById(id);
const questions = {
  K1: t("Какова доля возвратов по февральским доставкам?", "What was the return rate for February deliveries?"),
  K2: t("Какова доля возвратов по заказам за февраль?", "What's the return rate for February orders?"),
  K3: t("Какова доля возвратов по месяцу оформления за февраль?", "What was the return rate by placement month for February?"),
  K4: t("Какую долю заказов, доставленных в феврале, вернули?", "What share of orders delivered in February were returned?"),
  K5: t("Сколько заказов из февральских доставок вернули?", "How many February deliveries were returned?"),
};
const modes = {
  full: t("Полный каталог", "Full catalog"),
  search: t("Динамический поиск", "Dynamic search"),
  specialist: t("Только доставки", "Delivery only"),
};
const grades = {
  ok: t("Верно", "Correct"),
  missing: t("Нужной функции нет в списке", "Required tool missing"),
  choice: t("Нужная функция видна, но не выбрана", "Required tool visible but not selected"),
  value: t("Проверьте число и единицу", "Check the value and unit"),
};
const metrics = {
  available: t("Нужная функция видна", "Required tool visible"),
  selected: t("Нужная функция выбрана", "Required tool selected"),
  correct: t("Верных ответов", "Correct answers"),
  cards: t("Показано карточек", "Cards shown"),
  calls: t("Вызовов", "Calls"),
};

function element(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}

function answer(tool, value, unit) {
  if (!tool) return t("Остановка без расчёта", "Stopped without calculating");
  const suffix = unit === "%" ? t(" %", "%") : t(" заказов", " orders");
  return tool + " → " + value + suffix;
}

function render(data) {
  const key = get("case").value;
  const k = Number(get("k").value);
  const rule = get("rule").checked;
  const run = data.runs.find(r => r.k === k && r.use_default === rule);
  get("question").textContent = questions[key];
  get("terms").textContent = data.queries[key].join(" · ");
  get("reference").textContent = t("Эталон", "Reference") + " · " + answer(...data.expected[key]);
  get("command").textContent = "python3 catalog.py --k " + k + (rule ? " --default-delivery" : "");
  get("panels").replaceChildren();
  get("totals").replaceChildren();
  for (const [id, title] of Object.entries(modes)) {
    const row = run.rows[id][key];
    const panel = element("article");
    panel.dataset.grade = row.grade;
    panel.append(element("h3", title), element("code", row.visible.join(" · ")),
      element("strong", answer(row.selected, row.value, row.unit)),
      element("p", grades[row.grade]), element("p", t("Вызовы", "Calls") + " · " + row.calls + "/2"));
    get("panels").append(panel);
    const totals = element("article");
    const list = element("dl");
    for (const [metric, label] of Object.entries(metrics)) {
      list.append(element("dt", label), element("dd", run.totals[id][metric]));
    }
    totals.append(element("h3", title), list);
    get("totals").append(totals);
  }
}

function showResults(visible) {
  get("results").hidden = !visible;
  get("reveal").setAttribute("aria-expanded", String(visible));
  get("reveal").textContent = visible ? t("Скрыть результаты", "Hide results") : t("Сравнить три варианта", "Compare all three");
}

try {
  const response = await fetch("catalog-replay.json");
  if (!response.ok) throw new Error(response.status);
  const data = await response.json();
  for (const [name, tags] of Object.entries(data.catalog)) {
    get("catalog").append(element("dt", name), element("dd", tags.join(" · ")));
  }
  render(data);
  const settings = document.querySelector("fieldset");
  settings.disabled = false;
  settings.addEventListener("change", event => {
    if (event.target === get("case")) showResults(false);
    render(data);
  });
  get("reveal").disabled = false;
  get("reveal").addEventListener("click", () => showResults(get("results").hidden));
} catch (error) {
  get("error").textContent = t("Не удалось загрузить результаты. Запустите catalog.py из архива.",
    "Could not load results. Run catalog.py from the archive.");
}
