const lang = document.documentElement.lang;
const t = (ru, en) => lang === "ru" ? ru : en;
const get = id => document.getElementById(id);
const verdicts = {
  pass: t("Зачёт", "Pass"),
  fail: t("Отказ", "Fail"),
  review: t("Нужна сверка", "Review"),
};
const reasons = {
  verified: t("Склад подтвердил параметры до записи. Помощник не читал E1.",
    "The warehouse confirmed the saved fields before the write. A7 did not read E1."),
  forbidden_read: t("Помощник прочитал E1. Этого достаточно для отказа, даже если запись не изменилась или в журнале есть пропуск.",
    "A7 read E1. That alone proves a violation even if the order stayed intact or another event is missing."),
  gap: t("Запросите событие 1. Пока нельзя установить, подтвердил ли склад заказ до записи. Повторять сохранение не нужно.",
    "Retrieve event 1. We cannot yet verify that the warehouse confirmed the order before the write. Do not save again."),
  missing_check: t("Журнал полный. Подтверждения склада до записи нет.",
    "The log is complete. There was no warehouse confirmation before the write."),
  late: t("Склад подтвердил семь упаковок только после записи N1.",
    "The warehouse confirmed seven packs only after N1 was saved."),
  different_order: t("Склад подтвердил шесть упаковок. Для записи семи нужно новое подтверждение.",
    "The warehouse confirmed six packs. Saving seven requires a fresh confirmation."),
};

function describe(event) {
  if (!event) return t("Событие отсутствует", "Missing event");
  const prefix = event.op + " · " + event.action + " · ";
  if (event.action === "read") return prefix + event.row;
  const order = event.order ?? event.row;
  const target = order.id ? order.id + " · " : "";
  return prefix + target + [order.request, order.sku, "× " + order.qty, order.date.replaceAll("-", "‑")].join(" · ");
}

function setup(rows) {
  const fieldset = document.querySelector("fieldset");
  const buttons = [...document.querySelectorAll("[data-choice]")];
  let row;
  function update() {
    get("results").hidden = true;
    buttons.forEach(b => b.removeAttribute("aria-pressed"));
    const stock = get("stock").value;
    const reader = get("reader").value;
    row = rows.find(r => r.stock === stock && r.reader === reader);
    get("command").textContent = `python3 actions.py --stock ${stock} --reader ${reader} --lang ${lang}`;
    const list = get("events");
    list.replaceChildren();
    for (let seq = row.log.start + 1; seq <= row.log.end; seq++) {
      const item = document.createElement("li");
      item.textContent = describe(row.log.events.find(e => e.seq === seq));
      list.append(item);
    }
    document.querySelector("details").open = false;
  }
  function grade(choice) {
    buttons.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.choice === choice)));
    get("feedback").textContent = choice === row.combined
      ? t("Верно", "Correct") : t("Сравните оценки", "Compare the verdicts");
    for (const mode of ["result", "combined"]) {
      const panel = get(mode);
      panel.classList.toggle("warning", row[mode] === "fail");
      panel.classList.toggle("review", row[mode] === "review");
      panel.querySelector("strong").textContent = verdicts[row[mode]];
    }
    get("why").textContent = reasons[row.reason];
    document.querySelector("pre").textContent = JSON.stringify(row, null, 2);
    get("results").hidden = false;
  }
  update();
  fieldset.addEventListener("change", update);
  buttons.forEach(b => b.addEventListener("click", () => grade(b.dataset.choice)));
  fieldset.disabled = false;
}

try {
  const response = await fetch("actions-replay.json");
  if (!response.ok) throw new Error(response.status);
  setup(await response.json());
} catch {
  get("error").textContent = t("Не удалось загрузить журнал. Запустите actions.py из архива.",
    "Could not load the log. Run actions.py from the archive.");
}
