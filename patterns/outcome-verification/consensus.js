const lang = document.documentElement.lang;
const t = (ru, en) => lang === "ru" ? ru : en;
const get = id => document.getElementById(id);
const verdict = {
  correct: t("Верно", "Correct"),
  wrong: t("Ошибка", "Incorrect"),
  stopped: t("Остановка", "Stopped"),
};

function compare(row) {
  for (const [id, strategy] of Object.entries(row.strategies)) {
    const card = get(id);
    card.dataset.status = strategy.status;
    card.querySelector(".qty").textContent = strategy.qty ?? "—";
    card.querySelector(".verdict").textContent = verdict[strategy.status];
    card.querySelector("small").textContent = t(
      `Генераций — ${strategy.generations}. Чтений накладной — ${strategy.reads}.`,
      `Generations — ${strategy.generations}. Dispatch note reads — ${strategy.reads}.`,
    );
  }
  const body = get("triples");
  body.replaceChildren();
  for (const trio of row.triples) {
    const tr = body.insertRow();
    const label = document.createElement("th");
    label.scope = "row";
    label.textContent = trio.attempts.join(", ");
    tr.append(label);
    tr.insertCell().textContent = trio.quantities.join(", ");
    tr.insertCell().textContent = (trio.vote ?? "—") +
      (trio.unanimous ? t(" единогласно", " unanimous") : "");
    if (trio.attempts.join() === row.attempts.join()) tr.setAttribute("aria-current", "true");
  }
  get("report").textContent = JSON.stringify(row, null, 2);
}

function setup(rows, note) {
  const selector = get("attempts");
  const missing = get("missing");
  const params = new URLSearchParams(location.search);
  const preset = params.get("attempts");
  if (rows.some(row => row.attempts.join() === preset)) selector.value = preset;
  missing.checked = params.get("missing-shipped") === "1";
  const choices = [...document.querySelectorAll("[data-choice]")];
  const fieldset = document.querySelector("fieldset");
  let row;

  function reset() {
    row = rows.find(r => r.attempts.join() === selector.value && r.missing_shipped === missing.checked);
    get("results").hidden = true;
    document.querySelector("details").open = false;
    choices.forEach(button => button.removeAttribute("aria-pressed"));
    for (const key of ["boxes", "shipped", "per_box", "samples_per_box"]) {
      get(key).textContent = key === "shipped" && row.missing_shipped
        ? t("Нет данных", "Unknown") : note[key];
    }
    const votes = get("votes");
    votes.replaceChildren();
    row.attempts.forEach((id, i) => {
      const item = document.createElement("li");
      const packs = document.createElement("strong");
      packs.textContent = row.quantities[i];
      item.append(t("Попытка ", "Attempt ") + id, packs);
      votes.append(item);
    });
    get("command").textContent = `python3 consensus.py --attempts ${selector.value}` +
      (missing.checked ? " --missing-shipped" : "") + (lang === "en" ? " --lang en" : "");
  }

  function grade(answer) {
    const qty = row.strategies.recount.qty;
    const correct = answer === (qty === null ? "stopped" : String(qty));
    choices.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.choice === answer)));
    get("feedback").textContent = correct
      ? t("Верно. Сравните три решения", "Correct. Compare the three approaches")
      : t("Проверьте расчёт", "Check your calculation");
    get("proof").textContent = row.missing_shipped ? t(
      "Запросите число отгруженных коробов. Без него неизвестно, из скольких коробов брать образцы.",
      "Ask how many cartons have shipped. Without that count, you cannot tell how many cartons to sample.",
    ) : t(
      `Осталось ${note.boxes - note.shipped} короба. После отбора образцов в каждом по ${note.per_box - note.samples_per_box} упаковок. `,
      `${note.boxes - note.shipped} cartons remain. Each holds ${note.per_box - note.samples_per_box} packs after sampling. `,
    ) + `(${note.boxes} − ${note.shipped}) × (${note.per_box} − ${note.samples_per_box}) = ${qty}.`;
    compare(row);
    get("lesson").textContent = t(
      `Эталон для оценки — ${row.expected} упаковок. В тройке 1, 2, 4 все ответы совпали, и все три ошибочны. В таблице одни и те же попытки входят в несколько троек. По ним нельзя оценить частоту таких ошибок на других заказах.`,
      `The reference quantity is ${row.expected} packs. Attempts 1, 2 and 4 agree, yet all three are wrong. These trios reuse the same attempts, so they cannot tell us how often this happens on other orders.`,
    );
    get("results").hidden = false;
    get("feedback").focus();
  }

  reset();
  fieldset.addEventListener("change", reset);
  choices.forEach(button => button.addEventListener("click", () => grade(button.dataset.choice)));
  fieldset.disabled = false;
}

async function load(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(response.status);
  return response.json();
}

try {
  setup(...await Promise.all([load("consensus-replay.json"), load("consensus.json")]));
} catch {
  get("error").textContent = t("Не удалось загрузить данные. Запустите consensus.py из архива.",
    "Could not load the data. Run consensus.py from the archive.");
}
