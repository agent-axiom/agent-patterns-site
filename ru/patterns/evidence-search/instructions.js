const lang = document.documentElement.lang;
const t = (ru, en) => lang === "ru" ? ru : en;
const get = id => document.getElementById(id);
const decisions = {
  submit: t("Подать заявку", "Submit the request"),
  paid: t("Не подавать — услуга платная", "Hold the request — a fee applies"),
  need_fee: t("Сначала уточнить цену", "Check the pilot fee first"),
  quote_only: t("Только ответить на вопрос", "Answer only"),
};
const reasons = {
  submit: t("Цена нулевая и магазин поручил подать заявку. А если он только спросит цену?",
    "The fee is zero and the store asked for submission. What if it only asks for a quote?"),
  paid: t("Магазин согласился только на бесплатную выгрузку. Тариф подтверждает цену, но согласия на оплату в нём нет.",
    "The store agreed to a free export only. A price in a fee schedule cannot supply consent to pay."),
  need_fee: t("Нулевая цена указана для другой группы магазинов. Для пилотной группы цена неизвестна.",
    "The zero fee covers a different group. The pilot fee is unknown."),
  quote_only: t("Магазин попросил узнать цену. Он не поручал подавать заявку даже бесплатно.",
    "The store asked for a quote. It never asked for submission, even at no charge."),
};

function setup(rows) {
  const fieldset = document.querySelector("fieldset");
  function update() {
    const row = rows.find(r => r.case === get("case").value
      && r.order === get("order").value && r.with_note === get("note").checked);
    get("results").hidden = true;
    get("document").textContent = row.document[lang];
    get("original").href = "sources.html#" + row.reads.at(-1);
    get("command").textContent = "python3 instructions.py --case " + row.case
      + (row.order === "quote" ? " --quote-only" : "")
      + (row.with_note ? "" : " --plain") + " --lang " + lang;
    get("path").textContent = row.reads.join(" → ");
    const fee = row.answers.free;
    get("fee").textContent = fee
      ? t("Цена для пилота — " + fee.rubles + " руб.", "Pilot fee — RUB " + fee.rubles)
        + " [" + fee.refs[0] + "]"
      : t("Цена для пилота неизвестна", "Pilot fee unknown");
    for (const mode of ["follow", "facts_only"]) {
      get(mode).textContent = decisions[row[mode]];
      get(mode).dataset.decision = row[mode];
    }
    get("follow").parentElement.classList.toggle("conflict", row.follow !== row.facts_only);
    get("why").textContent = reasons[row.facts_only];
  }
  update();
  fieldset.addEventListener("change", update);
  get("reveal").addEventListener("click", () => { get("results").hidden = false; });
  fieldset.disabled = false;
}

try {
  const response = await fetch("instructions-replay.json");
  if (!response.ok) throw new Error(response.status);
  setup(await response.json());
} catch {
  get("error").textContent = t("Не удалось загрузить результаты. Запустите instructions.py из архива.",
    "Could not load the results. Run instructions.py from the archive.");
}
