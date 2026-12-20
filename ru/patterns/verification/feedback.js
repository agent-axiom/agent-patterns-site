const ru = document.documentElement.lang === "ru";
const t = (r, e) => ru ? r : e;
const byId = id => document.getElementById(id);
const cases = {
  R4: t("Редактор убрал обвинение поставщика, сослался на журнал и добавил relative = +2%. В исходной сводке рост уже проверен и равен +100%.",
        "The editor removed the accusation, cited the register and added relative = +2%. The verified relative increase is +100%."),
  R1: t("Редактор вернул только объяснение и ссылку на журнал. Рост пришёлся на повреждения упаковки. Обвинение поставщика снято. Четыре числа сохранены.",
        "The editor returned only an explanation and a citation. Packaging damage accounts for the increase. The accusation is gone and all four figures stand."),
  V1: t("В реестре второго месяца 20 возвратов. Число заказов есть только в предварительной сводке — 400. Нужна подтверждённая доля.",
        "The register shows 20 returns in month two. Only the preliminary summary reports 400 orders. The rate must be verified."),
};
const titles = {
  stop: t("Остановка", "Stop"),
  general: t("Общая просьба", "General request"),
  specific: t("Конкретное замечание", "Specific feedback"),
};
const feedback = {
  general: "Correct the answer.",
  specific: "Remove the relative field. Return only explanation and source_ids. Keep the explanation and citations.",
};
const verdicts = {
  rejected: t("Правка отклонена", "Edit rejected"),
  incorrect: t("Формат верен, вывод ошибочен", "Valid format, wrong conclusion"),
  correct: t("Правка верна", "Correct edit"),
  needs_reconciliation: t("Нужна сверка", "Reconciliation needed"),
};
const reasons = {
  rejected: t("Лишнее поле relative. В исходном тексте осталось обвинение, отправку нужно отложить.",
              "Extra field relative. The original still blames the supplier. Hold the draft."),
  incorrect: t("Ссылки существуют, но ни одна не доказывает вину поставщика.",
               "The citations exist, but neither establishes the supplier's responsibility."),
  correct: t("Сохранены проверенные числа и вывод о вкладе упаковки со ссылкой на журнал.",
             "Verified figures and the finding about packaging damage are intact, with a citation to the log."),
  needs_reconciliation: t("Запросите число заказов за второй месяц из реестра. Повтор правки не добавит данных.",
                          "Get the order count for month two from the register. A retry cannot supply that fact."),
};

function add(parent, tag, text) {
  const child = document.createElement(tag);
  child.textContent = text;
  parent.append(child);
}

function reveal(visible) {
  byId("results").hidden = !visible;
  byId("reveal").setAttribute("aria-expanded", String(visible));
  byId("reveal").textContent = visible ? t("Скрыть результаты", "Hide results") : t("Сравнить решения", "Compare decisions");
}

function render(data) {
  const key = byId("case").value;
  const general = byId("general").value;
  const specific = byId("specific").value;
  const rows = data[general][specific][key];
  byId("situation").textContent = cases[key];
  byId("options").hidden = key !== "R4";
  const panels = byId("panels");
  panels.replaceChildren();
  for (const [mode, title] of Object.entries(titles)) {
    const row = rows[mode];
    const panel = document.createElement("article");
    panel.className = "panel";
    panel.dataset.status = row.status;
    add(panel, "h3", title);
    add(panel, "small", t("Повторов", "Retries") + " · " + row.retries);
    if (row.feedback) {
      add(panel, "blockquote", ru ? row.feedback : feedback[mode]);
      add(panel, "code", t("Ответ", "Reply") + " · " + byId(mode).value);
    }
    add(panel, "strong", verdicts[row.status]);
    add(panel, "p", reasons[row.status]);
    panels.append(panel);
  }
  const tips = {
    R1: t("Первая проверка уже пройдена. Повтор не требуется.", "The first edit already passed. No retry is needed."),
    V1: t("Сверка нужна до редактирования. Редактор не получил ни одного запроса.", "Reconcile before editing. The editor received no requests."),
    R4: general === specific
      ? t("Ответы совпадают, поэтому проверки дали одинаковый результат. Теперь замените один ответ на R3.",
          "The same replies get the same verdict. Try changing one reply to R3.")
      : t("Поменяйте ответы местами. От чего зависит результат проверки? Лимит в один повтор действует и при повторной ошибке.",
          "Swap the replies. What determines the verdict? The one-retry limit still applies if the retry fails."),
  };
  byId("takeaway").textContent = tips[key];
  byId("command").textContent = "python3 feedback.py --case " + key +
    (key === "R4" ? " --general " + general + " --specific " + specific : "") + " --json";
}

try {
  const response = await fetch("feedback-replay.json");
  if (!response.ok) throw new Error(response.status);
  const data = await response.json();
  const fieldset = document.querySelector("fieldset");
  render(data);
  fieldset.disabled = false;
  fieldset.addEventListener("change", event => {
    if (event.target === byId("case")) reveal(false);
    render(data);
  });
  byId("reveal").addEventListener("click", () => reveal(byId("results").hidden));
} catch (error) {
  byId("error").textContent = t("Не удалось загрузить прогоны. Запустите feedback.py из архива.",
    "Could not load the replays. Run feedback.py from the archive.");
}
