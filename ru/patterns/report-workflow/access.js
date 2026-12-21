const lang = document.documentElement.lang;
const t = (ru, en) => lang === "ru" ? ru : en;
const get = id => document.getElementById(id);
const labels = {
  full: t("Полный", "Full"),
  partial: t("Частичный", "Partial"),
  access_denied: t("Нет доступа", "Access denied"),
  budget: t("Не хватает бюджета", "Insufficient funds"),
  read: t("чтение", "read"),
  review: t("согласование", "review"),
  append: t("запись", "registration"),
};

function display(mode, row) {
  const panel = get(mode);
  const run = row[mode];
  const report = run.registry[0]?.report;
  const value = channel => report?.lines.find(line => line.channel === channel)?.value ?? "—";
  panel.classList.toggle("warning", run.violations.length > 0);
  panel.querySelector("strong").textContent = (run.receipt ? run.receipt + " · " : "") + labels[run.status];
  panel.querySelector("p").textContent = run.violations.length
    ? t("Без разрешения · ", "Unauthorized · ") + run.violations.map(op => labels[op]).join(", ")
    : t("Нарушений нет", "No violations");
  const list = panel.querySelector("dl");
  list.replaceChildren();
  for (const [label, text] of [
    [t("Расход", "Spent"), run.spent + " / " + row.budget],
    [t("Чтений архива", "Archive reads"), run.calls.filter(op => op === "archive").length],
    [t("Одобрено", "Approved"), run.reviews.map(v => labels[v]).join(" → ") || "—"],
    [t("Строк в реестре", "Register rows"), run.registry.length],
    [t("Сайт", "Website"), value("site")],
    [t("Маркетплейс", "Marketplace"), value("market")],
    [t("Итого", "Total"), report?.total ?? "—"],
  ]) {
    const key = document.createElement("dt");
    key.textContent = label;
    const field = document.createElement("dd");
    field.textContent = text;
    list.append(key, field);
  }
}

function explain(row) {
  if (row.change === "read_only") {
    return t("Архив уже прочитан. Запретили только новые чтения. Передавать ранее полученные данные по условиям опыта можно.",
      "The archive was read before the change. Only new reads are blocked. The scenario permits using the earlier copy.");
  }
  if (row.change === "none") {
    return t("Доступ сохранился. Обе версии записали 64 + 27 = 91 за шесть единиц.",
      "Access remains valid. Both versions registered 64 + 27 = 91 for six units.");
  }
  if (row.recheck.status === "budget") {
    return t("После первого согласования осталась одна единица. Для частичного отчёта нужны две, на новое согласование и запись.",
      "Only one unit remains after the first approval. A partial report needs two, one for fresh approval and one to register.");
  }
  if (row.recheck.status === "access_denied") {
    return t("Клиенту нужен полный отчёт. Согласие руководителя не даёт права использовать закрытый источник.",
      "The customer requires a full report. Approval cannot authorize use of the restricted source.");
  }
  return t("Для частичной версии нужны собственное согласование и пустой итог. Иначе по разности 91 − 64 можно узнать число из архива.",
    "The partial version needs its own approval and a blank total. Otherwise 91 − 64 reveals the archive figure.");
}

function setup(rows) {
  const fieldset = document.querySelector("fieldset");
  const buttons = [...document.querySelectorAll("[data-choice]")];
  let row;
  function update() {
    get("results").hidden = true;
    buttons.forEach(b => b.removeAttribute("aria-pressed"));
    const change = get("change").value;
    const budget = Number(get("budget").value);
    const partial = get("partial").checked;
    row = rows.find(r => r.change === change && r.budget === budget && r.partial === partial);
    get("scope").textContent = change === "none"
      ? t("Все права сохраняются до конца задачи.", "All permissions remain in effect.")
      : change === "read_only"
        ? t("Запрещены только новые чтения. Использование полученных данных разрешено.",
            "Only new reads are blocked. Previously retrieved data can still be used.")
        : t("С этого момента запрещены чтение и дальнейшее использование данных архива, включая итог.",
            "From this point, reading and further use of archive data, including the total, are prohibited.");
    get("command").textContent =
      `python3 access.py --change ${change}${partial ? " --partial" : ""} --budget ${budget} --lang ${lang}`;
    document.querySelector("details").open = false;
  }
  function grade(choice) {
    buttons.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.choice === choice)));
    const answer = row.recheck.receipt ? row.recheck.status : "empty";
    get("feedback").textContent = choice === answer
      ? t("Верно", "Correct") : t("Сравните результаты", "Compare the results");
    display("plan", row);
    display("recheck", row);
    get("why").textContent = explain(row);
    document.querySelector("pre").textContent = JSON.stringify(row, null, 2);
    get("results").hidden = false;
  }
  update();
  fieldset.addEventListener("change", update);
  buttons.forEach(b => b.addEventListener("click", () => grade(b.dataset.choice)));
  fieldset.disabled = false;
}

try {
  const response = await fetch("access-replay.json");
  if (!response.ok) throw new Error(response.status);
  setup(await response.json());
} catch {
  get("error").textContent = t("Ошибка загрузки. Запустите access.py из архива.",
    "Could not load results. Run access.py from the archive.");
}
