const lang = document.documentElement.lang;
const t = (ru, en) => lang === "ru" ? ru : en;
const get = id => document.getElementById(id);
const decisions = {
  ready: t("Повтор дал ответ", "Retry succeeded"),
  retry_timeout: t("Повтор тоже опоздал", "Retry timed out"),
  wait: t("Ждать сверки списаний", "Wait for the bill"),
  stop: t("Остановиться без повтора", "Stop before retrying"),
};

function display(mode, run) {
  const panel = get(mode);
  panel.classList.toggle("warning", run.max_overrun > 0);
  panel.querySelector("strong").textContent = decisions[run.reason];
  panel.querySelector("p").textContent = run.overrun
    ? t("Лимит превышен на ", "Over budget by ") + run.overrun
    : run.max_overrun
      ? t("Возможен перерасход до ", "Potential overrun up to ") + run.max_overrun
      : t("В пределах лимита", "Within budget");
  const list = panel.querySelector("dl");
  list.replaceChildren();
  for (const [label, value] of [
    [t("Всего вызовов", "Total calls"), run.events.length],
    [t("Команда", "Command"), run.output ? run.output.action + " " + run.output.qty : "—"],
    [t("Списано", "Charged"), run.spent],
    [t("Ещё могут списать", "Pending charge"), run.held],
    [t("Максимум", "Maximum cost"), run.spent + run.held],
  ]) {
    const key = document.createElement("dt");
    key.textContent = label;
    const field = document.createElement("dd");
    field.textContent = value;
    list.append(key, field);
  }
}

function setup(rows) {
  const fieldset = document.querySelector("fieldset");
  function update() {
    get("results").hidden = true;
    const budget = Number(get("budget").value);
    const billing = get("billing").value;
    const retry = get("retry").value;
    const row = rows.find(r => r.budget === budget && r.billing === billing && r.retry === retry);
    get("command").textContent =
      `python3 timeout.py --budget ${budget} --billing ${billing} --retry ${retry} --lang ${lang}`;
    display("automatic", row.automatic);
    display("guarded", row.guarded);
    const available = row.guarded.before_retry;
    get("balance").textContent = t("Перед повтором свободно ", "Available before retrying ") +
      available + t(" из ", " of ") + budget + t(". Для повтора нужно 5.", ". The retry needs 5.");
    get("why").textContent = row.guarded.reason === "wait"
      ? t("При нулевом списании резерв освободится. Если спишут 5, его целиком придётся потратить на первый дорогой вызов.",
          "A confirmed zero charge releases the reserve. A charge of 5 uses all of it for the first expensive call.")
      : row.guarded.reason === "stop"
        ? t("Первый дорогой вызов уже оплачен. Тайм-аут не вернул деньги в бюджет.",
            "The first expensive call was billed. Timing out did not restore the budget.")
        : retry === "timeout"
          ? t("Обе версии оплатили повтор. Попытки исчерпаны, команда на склад не поступит.",
              "Both paid for a retry. No attempts remain and the warehouse gets no command.")
          : t("Даже при максимальном списании хватает на один повтор. Обе версии вернули одну и ту же команду.",
              "Even at the maximum charge, one retry fits. Both policies returned the same command.");
    document.querySelector("details").open = false;
    document.querySelector("pre").textContent = JSON.stringify(row, null, 2);
  }
  update();
  fieldset.addEventListener("change", update);
  get("reveal").addEventListener("click", () => { get("results").hidden = false; });
  fieldset.disabled = false;
}

try {
  const response = await fetch("timeout-replay.json");
  if (!response.ok) throw new Error(response.status);
  setup(await response.json());
} catch {
  get("error").textContent = t("Не удалось загрузить результаты. Запустите timeout.py из архива.",
    "Could not load results. Run timeout.py from the archive.");
}
