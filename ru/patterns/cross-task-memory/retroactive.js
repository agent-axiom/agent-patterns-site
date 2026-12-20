const ru = document.documentElement.lang === "ru";
const t = (r, e) => ru ? r : e;
const get = id => document.getElementById(id);
const form = document.querySelector("form");
const sample = get("sample");
const out = get("out");
const names = { north: t("Север", "Sever"), south: t("Юг", "Yug") };
let run;

function showCase(row) {
  run = row;
  form.reset();
  out.replaceChildren();
  get("rows").replaceChildren(...row.journal.map(item => {
    const tr = document.createElement("tr");
    tr.dataset.id = item.id;
    for (const text of [item.id, names[item.client], item.order, item.file]) {
      tr.insertCell().textContent = text;
    }
    return tr;
  }));
}

function report(text, wrong = false) {
  const p = document.createElement("p");
  p.textContent = text;
  if (wrong) p.className = "problem";
  out.append(p);
}

function clearAnswer() {
  out.replaceChildren();
  for (const tr of get("rows").rows) tr.classList.remove("match");
}

form.addEventListener("change", clearAnswer);
form.addEventListener("submit", event => {
  event.preventDefault();
  clearAnswer();
  const log = run.dispatch;
  const receipt = log.status === "sent" ? log.matches[0] : null;
  const sent = receipt ? receipt.format : "unknown";
  const check = (id, value, text) => {
    const correct = get(id).value === value;
    report((correct ? "✓ " : t("Проверьте · ", "Review · ")) + text, !correct);
  };
  check("then", run.then.format, t("На 1 июня", "June 1") + " — " + run.then.format + " · " + run.then.source);
  check("now", run.now.format, t("После поправки", "After correction") + " — " + run.now.format + " · " + run.now.source);
  for (const tr of get("rows").rows) {
    tr.classList.toggle("match", log.matches.some(r => r.id === tr.dataset.id));
  }
  check("sent", sent, receipt
    ? t("Отправили ", "Sent ") + receipt.file + " · " + receipt.id
    : t("Файл неизвестен. D41 относится к другому клиенту, D43 — к другому заказу.",
        "File unknown. D41 is for another customer and D43 for another order."));
  report(t("Если просто добавить S5a, останется ", "Appending S5a alone leaves ")
    + run.naive.format + " · " + run.naive.source
    + t(". Сначала учтите замену S5, затем сравните даты.", ". Apply the replacement of S5 before testing effective dates."));
  out.scrollIntoView({ block: "nearest" });
});

try {
  const response = await fetch("dispatch-replay.json");
  if (!response.ok) throw Error(response.status);
  const cases = await response.json();
  const refresh = () => showCase(cases.find(row => row.case === sample.value));
  sample.addEventListener("change", refresh);
  refresh();
  sample.disabled = form.querySelector("button").disabled = false;
} catch {
  report(t("Не удалось открыть журнал. Скачайте архив и запустите retroactive.py.",
           "Could not load the log. Download the archive and run retroactive.py."), true);
}
