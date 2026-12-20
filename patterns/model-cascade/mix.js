const get = id => document.getElementById(id);
const form = document.querySelector("form");
const ru = document.documentElement.lang === "ru";
const t = (r, e) => ru ? r : e;
const out = get("out");
const names = t(["Компактная", "Дорогая", "Каскад"], ["Compact", "Expensive", "Cascade"]);
const labels = {
  accepted: t("принят первый ответ", "accepted first reply"),
  confirmed: t("подтверждено", "confirmed"),
  fixed: t("исправлено", "fixed"),
  spoiled: t("внесена ошибка", "spoiled"),
  budget_fallback: t("нет бюджета на повтор", "retry over budget"),
};
let data, mask;
function add(parent, tag, text = "") {
  const element = document.createElement(tag);
  element.textContent = text;
  parent.append(element);
  return element;
}

function select(mask) {
  data.pairs.forEach((p, i) => { get(p.id).checked = mask[i] === "1"; });
  update();
}

function update() {
  out.replaceChildren();
  get("guess").value = "";
  mask = data.pairs.map(p => {
    const boxed = get(p.id).checked;
    get(p.id).nextElementSibling.textContent = p.id + " · " +
      (boxed ? p.boxes + " × " + p.size : p.packs) + t(" уп.", " packs");
    return boxed ? "1" : "0";
  }).join("");
  get("mask").textContent = "--mask " + mask;
}

function show(mode, s, parent) {
  const card = add(parent, "section");
  card.dataset.mode = mode;
  add(card, "h2", names[["compact", "large", "cascade"].indexOf(mode)]);
  const rate = s.correct ? (s.cost / s.correct).toFixed(2) : "—";
  add(card, "b", ru ? rate.replace(".", ",") : rate);
  add(card, "small", t("за верный разбор", "per correct parse"));
  const list = add(card, "dl");
  for (const [label, value] of [
    [t("Верно", "Correct"), s.correct],
    [t("Ошибки", "Errors"), s.wrong + s.invalid],
    [t("Пропуски", "Withheld"), s.withheld],
    [t("Переходы", "Escalations"), s.escalations],
    [t("Расход", "Spend"), s.cost],
  ]) {
    add(list, "dt", label);
    add(list, "dd", value);
  }
}

form.addEventListener("submit", event => {
  event.preventDefault();
  const budget = Number(get("budget").value);
  const run = data.runs.find(r => r.budget === budget && r.mask === mask);
  out.replaceChildren();
  const s = run.summary.cascade;
  const ok = Number(get("guess").value) === s.correct;
  add(out, "p", (ok ? t("Верно. ", "Correct. ") : t("Проверьте прогноз. ", "Check your prediction. ")) +
    t("У каскада верных команд ", "Correct cascade commands ") + s.correct + "/6.");
  const cards = add(out, "div");
  cards.className = "cards";
  for (const mode of ["compact", "large", "cascade"]) show(mode, run.summary[mode], cards);
  if (!s.correct) add(out, "p", t("Нет верных команд. Делить расход на ноль нельзя.",
    "No correct commands. Cost per correct parse is undefined."));
  add(out, "h2", t("Что получил склад от каскада", "Cascade results by request"));
  const log = add(out, "ul");
  run.effects.forEach((effect, i) => {
    const p = data.pairs[i];
    const [first, second] = mask[i] === "1" ? p.boxed : p.plain;
    const final = effect === "budget_fallback" ? "—" : effect === "accepted" ? first : second;
    const row = add(log, "li");
    add(row, "strong", p.id + " · " + first + " → " + final);
    add(row, "span", t("Нужно ", "Target ") + p.packs + " · " + labels[effect]);
  });
  cards.scrollIntoView({block: "nearest"});
});

try {
  const response = await fetch("mix-replay.json");
  if (!response.ok) throw Error(response.status);
  data = await response.json();
  for (const p of data.pairs) {
    const label = add(get("pairs"), "label");
    const input = add(label, "input");
    input.type = "checkbox";
    input.id = p.id;
    add(label, "span");
  }
  form.addEventListener("change", e => {
    if (e.target.id === "guess") out.replaceChildren();
    else update();
  });
  for (const b of form.querySelectorAll("[data-mask]")) {
    b.addEventListener("click", () => select(b.dataset.mask));
  }
  select("100000");
  form.querySelector("fieldset").disabled = false;
} catch {
  add(out, "p", t("Не удалось открыть данные. Скачайте архив главы.",
                  "Could not load results. Download the chapter archive."));
}
