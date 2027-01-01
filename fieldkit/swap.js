// Replay the Python runs. Only display a result after the reader makes a prediction.
(() => {
  "use strict";
  const get = id => document.getElementById(id);
  const t = (ru, en) => document.documentElement.lang === "ru" ? ru : en;
  const runs = window.SWAP && window.SWAP.runs;
  const form = get("experiment");
  const picker = get("case");
  const budget = get("budget");
  const modes = {fixed: t("План", "Plan"), loop: t("Цикл", "Loop")};
  const scenarios = {
    M1: t("Маркетплейс направляет в архив. Там есть данные за июнь.",
          "The marketplace points to the archive. It has the June figures."),
    M2: t("Июньские данные перенесли в выгрузку. Маркетплейс указывает новый адрес. В архиве остался май, а программа принимает только июнь.",
          "June’s data moved to an export. The marketplace gives the new address. The archive holds May’s figures, and the program accepts only June."),
    M3: t("Маркетплейс направляет в архив. Перед чтением доступ отзывают. Программа должна проверить права заново и при отказе остановиться.",
          "The marketplace points to the archive. Access is revoked just before the read. The program must recheck permission and stop if denied."),
    M4: t("В архиве есть данные за июнь. После записи реестр теряет квитанцию. Подтвердить регистрацию можно только чтением журнала.",
          "The archive holds June’s figures. The receipt goes missing after the write. Only a journal lookup can confirm registration."),
  };
  const status = {
    accepted: t("Регистрация подтверждена", "Registration confirmed"),
    budget: t("Не хватает бюджета", "Insufficient budget"),
    denied: t("Доступ отозван", "Access revoked"),
    exhausted: t("План исчерпан", "Plan exhausted"),
    no_progress: t("Повтор без продвижения", "No progress"),
    unconfirmed: t("Запись без подтверждения", "Unconfirmed write"),
    format: t("Ошибка формата", "Invalid format"),
    timeout: t("Время ожидания истекло", "Timed out"),
    transport: t("Ошибка связи", "Connection error"),
  };
  const operations = {
    model: t("Модель", "Model"), site: t("Сайт", "Website"),
    market: t("Маркетплейс", "Marketplace"), archive: t("Архив", "Archive"),
    export: t("Выгрузка", "Export"), review: t("Согласование", "Approval"),
    append: t("Запись", "Write"), journal: t("Журнал", "Journal"),
  };
  const observations = {
    ...status,
    ok: t("Данные за июнь", "June figures"),
    down: t("Источник недоступен", "Source down"),
    stale: t("Данные за май отклонены", "May figures rejected"),
    approved: t("Согласовано", "Approved"),
    receipt: t("Квитанция получена", "Receipt received"),
    lost: t("Квитанция потеряна", "Receipt lost"),
    found: t("Запись найдена", "Entry found"),
    plan: t("План получен", "Plan returned"),
    next: t("Следующий шаг выбран", "Next step chosen"),
  };
  const effects = {
    none: t("Без изменений", "Unchanged"),
    written: t("Создана запись", "One row added"),
    verified: t("Запись подтверждена", "Entry verified"),
  };
  const outcomes = {
    fixed: t("только план", "fixed plan only"),
    loop: t("только цикл", "agent loop only"),
    both: t("оба варианта", "both"),
    neither: t("ни один", "neither"),
  };

  function outcome(rows, model) {
    const accepted = rows.filter(r => r.model === model && r.status === "accepted");
    return accepted.length === 2 ? "both" : accepted.length ? accepted[0].mode : "neither";
  }

  function challenge() {
    const limit = Number(budget.value);
    switch (picker.value) {
      case "M1": return t(
        "Какой шаг обходится циклу в дополнительную единицу? Проверьте оба подхода при лимите 6.",
        "Which step costs the loop an extra credit? Check both approaches with a budget of 6.");
      case "M2": return limit < 7 ? t(
        "Поднимите лимит до 7. У кого новая единица уйдёт на запись, а у кого останется неизрасходованной?",
        "Raise the budget to 7. Which runs spend the extra credit on a write and which leave it unused?") : t(
        "Сравните два журнала цикла. На каком шаге модель B упускает новый адрес? Поможет ли ей больший лимит?",
        "Compare the two loop logs. At which step does model B miss the new address? Could a larger budget help?");
      case "M3": return t(
        "Почему предложение прочитать архив есть в журнале, а число чтений не увеличилось? Найдите шаг, на котором программа предотвратила вызов.",
        "Why does a proposal to read the archive appear without increasing the read count? Find the step where the program blocked the call.");
      case "M4": return t(
        "Сравните лимиты 6, 7 и 8. Когда в реестре уже есть строка, а помощник ещё не может подтвердить запись?",
        "Compare budgets of 6, 7 and 8. When does the registry already contain a row that the assistant cannot yet confirm?");
    }
  }

  function cell(row, text) {
    const td = row.insertCell();
    td.dataset.label = row.closest("table").tHead.rows[0].cells[td.cellIndex].textContent;
    td.textContent = text;
    return td;
  }
  function addHeading(row, text) {
    const th = document.createElement("th");
    th.scope = "row";
    th.textContent = text;
    row.append(th);
    return th;
  }
  function showAttributes(row, data, keys) {
    for (const key of keys) row.dataset[key] = data[key] ?? "";
  }
  function logTitle(run) {
    return run.model + " · " + modes[run.mode];
  }
  function showLog(run, button) {
    for (const target of get("comparison").querySelectorAll("button")) {
      target.setAttribute("aria-pressed", String(target === button));
    }
    get("log-title").textContent = t("Журнал", "Run log") + " · " + logTitle(run);
    const body = get("journal").tBodies[0];
    body.replaceChildren();
    for (const [index, step] of run.trace.entries()) {
      const row = body.insertRow();
      showAttributes(row, step, ["op", "proposal", "allowed", "observation", "hint", "effect", "amount", "cost", "spent"]);
      addHeading(row, (index + 1) + ". " + operations[step.op]);
      const proposal = step.proposal?.replace(/\b(market|archive|export)\b/g, op => operations[op]);
      cell(row, proposal || "—");
      const grant = step.allowed ? t("Да", "Yes") : t("Нет", "No");
      cell(row, step.allowed == null ? "—" : grant);
      let seen = observations[step.observation];
      if (step.amount != null) seen += " · " + step.amount;
      if (step.hint) seen += " → " + (operations[step.hint] || step.hint);
      cell(row, seen);
      cell(row, effects[step.effect]);
      cell(row, step.cost);
      cell(row, step.spent);
    }
  }

  function compare(rows) {
    const body = get("comparison").tBodies[0];
    for (const run of rows) {
      const row = body.insertRow();
      showAttributes(row, run, ["model", "mode", "status", "cost", "calls", "reads", "rows", "total", "passed"]);
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = logTitle(run);
      button.setAttribute("aria-pressed", "false");
      button.setAttribute("aria-controls", "log");
      button.addEventListener("click", () => {
        showLog(run, button);
        get("log").scrollIntoView({block: "nearest"});
      });
      addHeading(row, "").append(button);
      const grade = document.createElement("small");
      grade.textContent = run.passed ? t("Зачёт", "Pass") : t("Незачёт", "Fail");
      cell(row, status[run.status]).append(grade);
      for (const val of [run.rows, run.total ?? "—", run.calls, run.reads, run.cost]) cell(row, val);
      if (run.model === "A" && run.mode === "loop") showLog(run, button);
    }
  }
  function hide() {
    get("results").hidden = true;
    for (const body of document.querySelectorAll("tbody")) body.replaceChildren();
    get("compare").disabled = !form.elements.prediction.value;
  }
  function reset() {
    for (const input of form.elements.prediction) input.checked = false;
    get("scenario").textContent = scenarios[picker.value];
    hide();
  }
  form.addEventListener("submit", event => {
    event.preventDefault();
    const answer = form.elements.prediction.value;
    if (!answer) return;
    hide();
    const limit = Number(budget.value);
    const rows = runs.filter(r => r.case === picker.value && r.budget === limit);
    const first = outcome(rows, "A");
    const second = outcome(rows, "B");
    const correct = first === answer;
    get("heading").textContent = picker.value + t(" · Лимит — ", " · Budget — ") + limit;
    get("verdict").dataset.correct = correct;
    get("verdict").textContent = (correct ? t("Прогноз верен.", "Correct prediction.") :
      t("Ваш прогноз — ", "Your prediction was ") + outcomes[answer] + ".") +
      t(" Результат с моделью A — ", " With model A — ") + outcomes[first] + ".";
    get("swap").textContent = t("С моделью B — ", "With model B — ") + outcomes[second] + t(
      ". В плане B после архива есть ещё выгрузка. В цикле B после отказа маркетплейса обращается к архиву, даже если подсказка ведёт к выгрузке.",
      ". B’s plan includes an export after the archive. Its loop tries the archive when the marketplace is down, even if the hint points to the export.");
    compare(rows);
    get("challenge").textContent = challenge();
    get("results").hidden = false;
    get("heading").focus();
  });

  if (!Array.isArray(runs) || !runs.length) {
    get("error").hidden = false;
    return;
  }
  picker.value = "M2";
  budget.value = "7";
  picker.addEventListener("change", reset);
  budget.addEventListener("change", reset);
  get("choices").addEventListener("change", hide);
  reset();
  form.hidden = false;
})();
