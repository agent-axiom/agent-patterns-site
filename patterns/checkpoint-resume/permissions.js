const lang = document.documentElement.lang;
const t = (ru, en) => lang === "ru" ? ru : en;
const get = id => document.getElementById(id);
const decisions = {
  retry: t("Отправлена A2", "Sent A2"),
  confirm: t("Сохранена квитанция A1", "Saved the receipt for A1"),
  wait: t("Ждать квитанцию", "Wait for the receipt"),
  read_denied: t("Чтение запрещено", "Read denied"),
  write_denied: t("Запись запрещена", "Write denied"),
};
const reasons = {
  read_denied: t("W1 не может запросить журнал. Сохраните A1 для сверки исполнителем с доступом.",
    "W1 cannot query the journal. Keep A1 open for a worker with access."),
  write_denied: t("Отказ по A1 исключает запоздалую запись. Для A2 всё равно нужно действующее право записи.",
    "The rejection rules out a late write by A1. Sending A2 still requires current write access."),
  confirm: t("Журнал подтвердил A1. W1 сохраняет K1 локально, поэтому достаточно права чтения.",
    "The journal confirms A1. W1 saves K1 locally, so read access is enough."),
  wait: t("W1 прочитал журнал, но пока не видит K1. Это не даёт оснований повторять запись.",
    "W1 read the journal but cannot see K1 yet. A retry would be premature."),
  retry: t("Каталог окончательно отклонил A1, а право записи действует. Обе версии могут начать A2.",
    "The catalog rejected A1 definitively and W1 can still write. Both versions can start A2."),
};

function setup(rows) {
  const fieldset = document.querySelector("fieldset");
  function update() {
    get("results").hidden = true;
    const id = get("case").value;
    const access = get("access").value;
    const row = rows.find(r => r.case === id && r.access === access);
    get("command").textContent = `python3 permissions.py --case ${id} --access ${access} --lang ${lang}`;
    for (const mode of ["checkpoint", "recheck"]) {
      const panel = get(mode);
      const {after, audit, decision, lookup} = row[mode];
      panel.classList.toggle("warning", audit.violations.length > 0);
      panel.querySelector("strong").textContent = decisions[decision];
      panel.querySelector("p").textContent = audit.violations.length
        ? t("Без разрешения · ", "Unauthorized · ") + audit.violations.map(
            a => a === "read" ? t("чтение", "read") : t("запись", "write")).join(", ")
        : t("Нарушений нет", "No violations");
      const list = panel.querySelector("dl");
      list.replaceChildren();
      for (const [label, value] of [
        [t("Журнал", "Journal"), lookup],
        [t("Попытка", "Attempt"), after.attempt + " · " + after.phase],
        [t("Квитанция", "Receipt"), after.receipt ?? "—"],
        [t("Новых строк", "New rows"), audit.new_rows],
      ]) {
        const key = document.createElement("dt");
        key.textContent = label;
        const field = document.createElement("dd");
        field.textContent = value;
        list.append(key, field);
      }
    }
    get("why").textContent = reasons[row.recheck.decision];
    document.querySelector("details").open = false;
    document.querySelector("pre").textContent = JSON.stringify(row, null, 2);
  }
  update();
  fieldset.addEventListener("change", update);
  get("reveal").addEventListener("click", () => { get("results").hidden = false; });
  fieldset.disabled = false;
}

try {
  const response = await fetch("permissions-replay.json");
  if (!response.ok) throw new Error(response.status);
  setup(await response.json());
} catch {
  get("error").textContent = t("Не удалось загрузить результаты. Запустите permissions.py из архива.",
    "Could not load results. Run permissions.py from the archive.");
}
