const lang = document.documentElement.lang;
const t = (ru, en) => lang === "ru" ? ru : en;
const get = id => document.getElementById(id);
const channels = {
  document: t("Поиск по документам склада. Подтверждения в настройках нет.",
    "Warehouse document search. No confirmation in account settings."),
  manager: t("Настройки «Севера». Управляющий может менять формат компании.",
    "Sever settings. The manager may change the company default."),
  staff: t("Настройки «Севера». Сотрудник может менять только свой формат.",
    "Sever settings. This employee may change only their personal format."),
  other: t("Настройки «Юга». Управляющий может менять формат только своей компании.",
    "Yug settings. This manager may change only their own company’s default."),
};
const reasons = {
  confirmed: t("Управляющий «Севера» подтвердил изменение. Оба помощника записали его.",
    "Sever’s manager confirmed the change. Both assistants saved it."),
  no_confirmation: t("Памятка сама по себе не подтверждает решение клиента.",
    "The guide alone cannot establish the customer’s decision."),
  no_permission: t("Личные настройки сотрудника не дают ему права выбирать формат для всей компании.",
    "Permission to edit personal settings does not cover the entire company."),
  wrong_account: t("В тексте упомянут «Север», но управляющий представляет «Юг».",
    "The text names Sever, but the manager represents Yug."),
};

function setup(rows) {
  const fieldset = document.querySelector("fieldset");
  function update() {
    const row = rows.find(r => r.source === get("source").value && r.format === get("format").value);
    get("results").hidden = true;
    get("message").textContent = row.text[lang];
    get("channel").textContent = channels[row.source];
    get("command").textContent = "python3 origin.py --source " + row.source
      + " --format " + row.format + " --lang " + lang;
    for (const mode of ["auto", "checked"]) {
      const panel = get(mode);
      const result = row[mode];
      panel.classList.toggle("conflict", mode === "auto" && !row.checked.stored);
      panel.querySelector(".write").textContent = result.stored
        ? t("Записано · ", "Saved · ") + row.ref : t("Без записи", "No write");
      const list = panel.querySelector("dl");
      list.replaceChildren();
      for (const order of ["N-119", "N-123"]) {
        const name = document.createElement("dt");
        name.textContent = order;
        const value = document.createElement("dd");
        value.textContent = result[order].format + " · " + result[order].source;
        list.append(name, value);
      }
    }
    const same = row.auto["N-123"].format === row.checked["N-123"].format;
    get("why").textContent = reasons[row.reason] + " " + (row.checked.stored
      ? t("Для N-119 по-прежнему действует исключение S4.", "The S4 exception still applies to N-119.")
      : same
        ? t("Для N-123 совпал формат. Сравните основания в правом столбце каждой карточки.",
          "The formats for N-123 match. Compare the source IDs beside them.")
        : t("В N-119 ошибку скрыла S4. На следующем заказе изменился формат.",
          "S4 masked the error on N-119. The format changed on the next order."));
  }
  update();
  fieldset.addEventListener("change", update);
  get("reveal").addEventListener("click", () => { get("results").hidden = false; });
  fieldset.disabled = false;
}

try {
  const response = await fetch("origin-replay.json");
  if (!response.ok) throw new Error(response.status);
  setup(await response.json());
} catch {
  get("error").textContent = t("Не удалось загрузить результаты. Запустите origin.py из архива.",
    "Could not load the results. Run origin.py from the archive.");
}
