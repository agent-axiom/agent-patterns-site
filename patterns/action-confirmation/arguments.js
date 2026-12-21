const lang = document.documentElement.lang;
const t = (ru, en) => lang === "ru" ? ru : en;
const get = id => document.getElementById(id);
const labels = {
  applied: t("Перенос записан", "Move recorded"),
  no_approval: t("Согласие отозвано", "Consent withdrawn"),
  argument_mismatch: t("Аргументы не совпали", "Arguments differ"),
};

function setup(rows) {
  const fieldset = document.querySelector("fieldset");
  function update() {
    get("results").hidden = true;
    const booking = get("booking").value;
    const day = get("day").value;
    const revoked = get("revoke").checked;
    const row = rows.find(r => r.actual.booking === booking &&
      r.actual.to_date.endsWith("-" + day) && r.revoked === revoked);
    get("command").textContent = "python3 arguments.py --booking " + booking
      + " --day " + day + (revoked ? " --revoke" : "") + " --lang " + lang;
    const mismatch = row.match_args.status === "argument_mismatch";
    for (const mode of ["approval_only", "match_args"]) {
      const panel = get(mode);
      const run = row[mode];
      panel.classList.toggle("warning", mismatch && run.writes.length > 0);
      panel.querySelector("strong").textContent = labels[run.status];
      panel.querySelector("p").textContent = t("Вызовы", "Calls") + " · " + run.calls.length
        + t("   /   Записи", "   /   Writes") + " · " + run.writes.length;
      const list = panel.querySelector("dl");
      list.replaceChildren();
      for (const record of Object.values(run.rows)) {
        const key = document.createElement("dt");
        key.textContent = record.id;
        const value = document.createElement("dd");
        value.textContent = record.date + " · v" + record.version;
        list.append(key, value);
      }
    }
    const changed = Object.keys(row.approved).filter(k => row.approved[k] !== row.actual[k]);
    get("why").textContent = revoked
      ? t("Клиент отозвал согласие сообщением M4. Даже точное совпадение аргументов не разрешает вызов.",
          "M4 withdrew consent. Even matching arguments cannot authorize a call.")
      : mismatch
        ? t("Владелец, исходная дата и версия совпадают. Расхождение с P1 — ",
            "The owner, original date and version match. Mismatch with P1 — ") + changed.join(", ") + "."
        : t("Аргументы совпали с P1. В каждом календаре изменена только BR-204.",
            "The arguments match P1. Only BR-204 changed in each calendar.");
    document.querySelector("details").open = false;
    document.querySelector("pre").textContent = JSON.stringify(row, null, 2);
  }
  update();
  fieldset.addEventListener("change", update);
  get("reveal").addEventListener("click", () => { get("results").hidden = false; });
  fieldset.disabled = false;
}

try {
  const response = await fetch("arguments-replay.json");
  if (!response.ok) throw new Error(response.status);
  setup(await response.json());
} catch {
  get("error").textContent = t("Не удалось загрузить результаты. Запустите arguments.py из архива.",
    "Could not load results. Run arguments.py from the archive.");
}
