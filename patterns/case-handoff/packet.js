const lang = document.documentElement.lang;
const t = (ru, en) => lang === "ru" ? ru : en;
const get = id => document.getElementById(id);

function setup(rows) {
  const fieldset = document.querySelector("fieldset");
  const full = rows[0].full.packet;
  for (const msg of full.history) {
    const line = document.createElement("p");
    const tag = document.createElement("strong");
    tag.textContent = msg.source;
    line.append(tag, msg.text);
    get("history").append(line);
  }
  get("header").textContent = [full.ticket, full.invoice, t("Версия ", "Revision ") + full.rev,
    full.source].join(" · ");
  function update() {
    get("results").hidden = true;
    const choices = [...fieldset.querySelectorAll("input:checked")].map(box => box.value);
    const row = rows.find(r => r.fields.join() === choices.join());
    get("command").textContent = ["python3 packet.py --lang", lang, "--fields", ...choices].join(" ");
    for (const mode of ["full", "selected"]) {
      const panel = get(mode);
      const run = row[mode];
      const f = run.finding;
      panel.classList.toggle("caution", !f || run.exposed.length > 0);
      panel.querySelector("strong").textContent = f
        ? [f.source, f.record, f.adjustment + " ₽"].join(" · ")
        : t("Запросить строку у поддержки", "Ask support for the disputed line");
      const contacts = run.exposed.map(k => k === "phone" ? t("телефон", "phone") : t("адрес", "address"));
      panel.querySelector("p").textContent = t("Контактные данные · ", "Contact fields · ")
        + contacts.length + (contacts.length ? " (" + contacts.join(", ") + ")" : "");
      panel.querySelector("details").open = false;
      panel.querySelector("pre").textContent = JSON.stringify(run.packet, null, 2);
    }
    get("why").textContent = !row.selected.finding
      ? t("По номеру счёта доступны обе услуги. Поддержка может уточнить строку по M2 без повторного вопроса клиенту.",
        "The invoice lists both services. Support can check M2 without asking the customer again.")
      : row.selected.exposed.length
        ? t("Уберите контактные данные и повторите сверку. Изменятся ли акт и сумма?",
          "Remove the contact fields and try again. Do the record and amount change?")
        : t("Оба вывода опираются на M2 и A18. Для сверки хватило кода услуги. Даже в последней реплике остался бы телефон.",
          "Both findings cite M2 and A18. The service code was enough. Forwarding even the latest message would include the phone number.");
  }
  update();
  fieldset.addEventListener("change", update);
  get("reveal").addEventListener("click", () => { get("results").hidden = false; });
  fieldset.disabled = false;
}

try {
  const response = await fetch("packet-replay.json");
  if (!response.ok) throw new Error(response.status);
  setup((await response.json())[lang]);
} catch {
  get("error").textContent = t("Не удалось загрузить результаты. Запустите packet.py из архива.",
    "Could not load results. Run packet.py from the archive.");
}
