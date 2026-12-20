const get = id => document.getElementById(id);
const ru = document.documentElement.lang === "ru";
const t = (r, e) => ru ? r : e;
const form = document.querySelector("form");
const out = get("out");
const day = iso => ru ? Number(iso.slice(-2)) + " октября" : "Oct " + Number(iso.slice(-2));
let cases, count = 0;

function add(parent, tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}

function showClicks() {
  get("confirm").disabled = !cases || count === 2;
  get("check").disabled = count !== 2;
  const ids = ["M16", "M17"].slice(0, count);
  get("clicks").textContent = t("Нажатий", "Clicks") + " · " + count + "/2 " + ids.join(", ");
}

function panel(grid, mode, row) {
  const section = document.createElement("section");
  section.dataset.mode = mode;
  grid.append(section);
  add(section, "h2", mode === "blind" ? t("Проверка при чтении", "Check on read")
    : t("Проверка и при записи", "Also check on write"));
  add(section, "b", day(row.booking.date) + " · v" + row.booking.version);
  for (const a of row.attempts) {
    add(section, "p", a.source + " · rows=" + a.rows + " · v" + a.version);
  }
  add(section, "strong", t("Переносов помощника", "Assistant moves") + " · " + row.moves.length);
  const list = add(section, "ol", "");
  for (const m of row.moves) {
    add(list, "li", m.proposal + " / " + m.source + " · " + day(m.old_date) + " → " + day(m.new_date));
  }
}

get("confirm").addEventListener("click", () => {
  if (count < 2) count++;
  showClicks();
});
form.addEventListener("reset", () => {
  count = 0;
  out.replaceChildren();
  showClicks();
});
form.addEventListener("change", event => {
  out.replaceChildren();
  if (event.target.id !== "guess") get("guess").value = "";
});
form.addEventListener("submit", event => {
  event.preventDefault();
  if (count !== 2) return;
  const run = cases.find(r => r.case === get("scenario").value &&
    r.reverse === (get("first").value === "M17"));
  out.replaceChildren();
  const ok = run.guarded.moves.length === Number(get("guess").value);
  add(out, "p", ok ? t("Прогноз совпал.", "Your prediction matches.")
    : t("Проверьте число записей в журнале.", "Check the number of entries in the log."));
  const grid = add(out, "div", "");
  grid.className = "grid";
  for (const mode of ["blind", "guarded"]) panel(grid, mode, run[mode]);
  add(out, "p", run.case === "B38"
    ? t("После первого переноса администратор вернул 12 октября. Версия 9 не подходит для P1.",
        "After the first move the administrator restored October 12. Version 9 no longer matches P1.")
    : run.case === "B36"
    ? t("Первый перенос изменил версию. Для второго нажатия исходной версии 7 уже нет.",
        "The first move changed the version. The second click can no longer act on version 7.")
    : t("Версию изменил администратор. В журнале помощника с проверкой при записи нет ни одного переноса.",
        "The administrator changed the version. With the write check, the assistant logged no moves."));
  out.scrollIntoView({block:"nearest"});
});

try {
  const response = await fetch("click-replay.json");
  if (!response.ok) throw Error(response.status);
  cases = await response.json();
  showClicks();
} catch {
  add(out, "p", t("Журнал недоступен. Скачайте архив и запустите double_click.py.",
                  "Log unavailable. Download the archive and run double_click.py."));
}
