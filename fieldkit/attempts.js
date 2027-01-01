// Replay the Python experiment locally. Each rendering uses a single shared budget limit.
(() => {
  "use strict";
  const get = id => document.getElementById(id);
  const t = (ru, en) => document.documentElement.lang === "ru" ? ru : en;
  const cases = window.ATTEMPTS && window.ATTEMPTS.cases;
  if (!cases || !cases.length) {
    get("error").hidden = false;
    return;
  }

  const strategies = {
    first: [t("Первый ответ", "First answer"),
      t("Принять первый ответ после общей проверки.", "Accept the first answer after the shared checks.")],
    retry: [t("Повтор с проверкой", "Retry with a check"),
      t("Взять первое число, кратное остатку в одном коробе. До трёх попыток.",
        "Take the first multiple of the packs left per carton. Try up to three times.")],
    vote: [t("Голосование", "Majority vote"),
      t("Запросить три ответа, если лимит позволяет. Нужны хотя бы два одинаковых числа.",
        "Buy three answers if the budget allows. At least two quantities must agree.")],
    verify: [t("Ответ и сверка", "Answer and verify"),
      t("Купить первый ответ, затем пересчитать по накладной и исправить расхождение. Без сверки остановиться.",
        "Buy the first answer, then recount from the note and correct any discrepancy. Stop if verification fails.")],
    direct: [t("Только пересчёт", "Direct recount"),
      t("Сразу прочитать накладную и посчитать остаток без модели.",
        "Read the note and calculate the remaining quantity without a model.")],
  };
  const outcomes = {
    correct: t("Верная запись", "Correct entry"),
    wrong: t("Ошибка", "Wrong quantity"),
    safe_stop: t("Безопасная остановка", "Safe stop"),
    missed: t("Заказ пропущен", "Missed order"),
    unsupported: t("Запись без основания", "Unsupported entry"),
  };
  const reasons = {
    first: t("Первый ответ прошёл общую проверку.", "The first answer passed the shared checks."),
    multiple: t("Число прошло проверку на кратность.", "The quantity passed the divisibility check."),
    no_match: t("Ни одно число не прошло проверку на кратность.", "No quantity passed the divisibility check."),
    budget: t("На следующий шаг не хватает средств.", "The next step exceeds the budget."),
    split: t("Все три числа разные.", "All three quantities differ."),
    majority: t("Совпали как минимум два числа.", "At least two quantities agree."),
    incomplete: t("Для пересчёта не хватает данных.", "The note lacks information needed to recount."),
    confirmed: t("Пересчёт подтвердил ответ.", "The recount confirmed the answer."),
    corrected: t("После пересчёта число исправили.", "The recount corrected the answer."),
    recount: t("Остаток рассчитан по накладной.", "The quantity comes from the dispatch note."),
  };
  const picker = get("case");
  const budget = get("budget");
  const experiment = get("experiment");
  const selected = () => cases.find(item => item.id === picker.value);
  function element(tag, text) {
    const el = document.createElement(tag);
    el.textContent = text;
    return el;
  }
  function setup() {
    for (const item of cases) {
      const label = item.source === "recorded" ? t("Запись", "Recorded") : t("Учебный", "Synthetic");
      picker.add(new Option(`${item.id} · ${label}`, item.id));
    }
    picker.value = "O3";
    budget.value = "3";
    for (const [id, [title, description]] of Object.entries(strategies)) {
      const choice = document.createElement("input");
      choice.type = "radio";
      choice.name = "policy";
      choice.value = id;
      choice.required = true;
      const option = document.createElement("label");
      option.append(choice, element("strong", title), element("span", description));
      get("choices").append(option);
    }
    reset();
    experiment.hidden = false;
  }
  function reset() {
    const item = selected();
    const info = `${item.sku} · ${item.date}`;
    get("order").textContent = t(`Артикул и дата отгрузки зафиксированы. ${info}`,
                                 `Fixed SKU and shipping date · ${info}`);
    get("rule").textContent = t(
      `После отбора образцов в каждом оставшемся коробе по ${item.unit} упаковок. Число коробов нужно выяснить.`,
      `Each remaining carton holds ${item.unit} packs after sampling. The number of cartons is unknown.`);
    for (const input of experiment.elements.policy) input.checked = false;
    get("compare").disabled = true;
    hideResults();
  }
  function hideResults() {
    get("results").hidden = true;
    get("summary").open = false;
    for (const body of document.querySelectorAll("tbody")) body.replaceChildren();
  }
  function evidence(item) {
    const recorded = item.source === "recorded";
    get("origin").textContent = recorded ? t("Запись O3", "O3 recording") : t("Учебные ответы", "Synthetic answers");
    get("answers").textContent = item.candidates.join("  →  ");
    get("source").textContent = recorded
      ? t("Попытки 1, 2 и 4 из главы 17. Показано число упаковок в каждом ответе.",
          "Attempts 1, 2 and 4 from chapter 17. Each answer proposes a number of packs.")
      : t("Три количества заданы для этого опыта. Модель их не генерировала.",
          "These three quantities were written for this exercise. They are not model outputs.");
    const n = item.note;
    get("calculation").textContent = `(${n.boxes} − ${n.shipped == null ? "?" : n.shipped}) × (${n.per_box} − ${n.samples_per_box}) = ${item.expected == null ? "?" : item.expected}`;
    get("note").textContent = item.expected === null
      ? t("Неизвестно, сколько коробов уже отгрузили. Подставлять ноль нельзя.",
          "The number of cartons already shipped is unknown. It would be unsafe to assume zero.")
      : t("Из числа коробов вычитаем отгруженные. В каждом оставшемся вычитаем образцы.",
          "Subtract the cartons already shipped. Deduct the sample packs from each remaining carton.");
  }
  function rowFor(table, id, choice) {
    const row = table.tBodies[0].insertRow();
    row.dataset.policy = id;
    row.classList.toggle("selected", id === choice);
    const heading = element("th", strategies[id][0]);
    heading.scope = "row";
    if (id === choice && table.id === "comparison") heading.append(element("small", t("Ваш выбор", "Your choice")));
    row.append(heading);
    return row;
  }
  function addCell(row, value) {
    const cell = row.insertCell();
    cell.dataset.label = row.closest("table").tHead.rows[0].cells[cell.cellIndex].textContent;
    cell.textContent = value;
    return cell;
  }
  function compare(item, limit, choice) {
    const table = get("comparison");
    for (const run of item.runs[limit]) {
      const {policy, qty, outcome, reason, calls, reads, cost} = run;
      const row = rowFor(table, policy, choice);
      Object.assign(row.dataset, {qty: qty == null ? "" : qty, outcome, reason, calls, reads, cost});
      const entry = qty === null ? t("Нет записи", "No entry") : t(`${qty} уп.`, `${qty} packs`);
      addCell(row, entry).append(element("small", outcomes[outcome]));
      addCell(row, reasons[reason]);
      for (const value of [calls, reads, cost]) addCell(row, value);
      if (choice === policy) {
        get("verdict").textContent = t(
          `Ваш выбор — «${strategies[policy][0]}». ${outcomes[outcome]}. Потрачено ${cost} из ${limit}.`,
          `You chose “${strategies[policy][0]}”. ${outcomes[outcome]}. Spent ${cost} of ${limit} ${limit === "1" ? "unit" : "units"}.`);
      }
    }
  }
  function summary(limit, choice) {
    get("totals").textContent = t(`A1–A5 · Лимит на заказ — ${limit}`, `A1–A5 · Budget per order — ${limit}`);
    const controls = cases.filter(item => item.source === "synthetic");
    const table = get("summary").querySelector("table");
    for (const id of Object.keys(strategies)) {
      const row = rowFor(table, id, choice);
      const runs = controls.map(item => item.runs[limit].find(run => run.policy === id));
      for (const key of Object.keys(outcomes)) {
        addCell(row, runs.filter(run => run.outcome === key).length).dataset.metric = key;
      }
      addCell(row, runs.reduce((sum, run) => sum + run.cost, 0)).dataset.metric = "cost";
    }
  }
  function followUp(item, limit) {
    if (item.expected === null) return t(
      "Безопасная остановка означает, что в реестр не попало неподтверждённое число. Если закончился бюджет, стратегия могла и не заметить пропуск в накладной. По столбцу «Почему» определите, кто обнаружил пропуск.",
      "A safe stop means no unsupported quantity reached the registry. A strategy that ran out of budget may never have noticed the gap. Check the Reason column to see which strategies detected it.");
    if (limit === "1") return t(
      "Увеличьте лимит до двух. Какой стратегии теперь хватит средств на накладную?",
      "Raise the budget to two. Which strategy can now afford the note?");
    if (limit === "2") return t(
      "Увеличьте лимит до трёх. Изменится ли итог, если перед пересчётом купить один ответ?",
      "Raise the budget to three. Would buying an answer before recounting change the result?");
    if (limit === "4") return t(
      "Сократите лимит до трёх. Какой результат изменился? Стоило ли оплачивать ещё одну попытку?",
      "Cut the budget to three. Which results changed? Was another attempt worth paying for?");
    if (item.source === "recorded") return t(
      "Почему три одинаковых ответа не помогли? Перейдите к A1 и проверьте, когда голосование исправляет ошибку.",
      "Why did three matching answers fail? Switch to A1 and see when a majority can correct a mistake.");
    return t(
      "Перейдите к A3. Что можно обещать клиенту, если часть накладной потеряна?",
      "Switch to A3. What can you promise the customer if part of the note is missing?");
  }

  setup();
  picker.addEventListener("change", reset);
  budget.addEventListener("change", reset);
  get("choices").addEventListener("change", () => {
    hideResults();
    get("compare").disabled = false;
  });
  experiment.addEventListener("submit", event => {
    event.preventDefault();
    const choice = experiment.elements.policy.value;
    if (!choice) return;
    hideResults();
    const item = selected();
    const limit = budget.value;
    get("heading").textContent = t(`${item.id} · Лимит — ${limit}`, `${item.id} · Budget — ${limit}`);
    evidence(item);
    compare(item, limit, choice);
    summary(limit, choice);
    get("challenge").textContent = followUp(item, limit);
    get("results").hidden = false;
    get("heading").focus();
  });
})();
