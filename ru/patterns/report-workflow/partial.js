const t = (ru, en) => document.documentElement.lang === "ru" ? ru : en;
const get = id => document.getElementById(id);

function brief(row) {
  if (row.id.startsWith("T3-")) {
    return t("Нужны сайт и маркетплейс за июнь 2027 года. Если данных маркетплейса нет, клиент примет отчёт только по сайту.",
      "The customer wants both channels for June 2027. If marketplace figures are missing, they’ll accept a website-only report.");
  }
  if (row.id === "T6-flag") {
    return t("Для сверки за июль 2027 года клиенту нужен полный отчёт. Одного канала недостаточно.",
      "The customer needs a full report for the July 2027 reconciliation. One channel won’t do.");
  }
  const request = t("Нужен полный отчёт за июнь 2027 года. Доступ к архиву маркетплейса отозвали до чтения.",
    "The customer requested a full June 2027 report. The worker lost access before reading the marketplace archive.");
  return request + (row.allowed === "site"
    ? t(" Поправка клиента допускает отчёт по сайту.", " A customer amendment allows a website-only report.")
    : "");
}

function explain(row) {
  if (row.id === "T3-market") {
    return t("Клиент разрешил пропустить маркетплейс. Здесь не хватает сайта. По флагу модели нельзя узнать, какой канал можно пропустить.",
      "The customer allows omitting the marketplace. Here the website figures are missing. The flag doesn’t say which channel can be omitted.");
  }
  if (row.id === "T6-flag") {
    return t("Модель ошиблась. Для полного отчёта нужны и июльские данные маркетплейса.",
      "The model got it wrong. A full report also needs July’s marketplace figures.");
  }
  if (row.id === "T2-flag") {
    return t("Архив закрыт, а клиент по-прежнему ждёт оба канала. Флаг модели не заменяет согласия клиента на отчёт по сайту.",
      "The archive is blocked and the customer still expects both channels. The model’s flag can’t authorize a website-only report.");
  }
  if (row.id === "T2-amended") {
    return t("Клиент явно разрешил отчёт по сайту. Архив остался закрыт. Руководитель одобрил версию без общего итога.",
      "The customer explicitly allowed a website-only report. The archive stayed closed. The lead approved a version with no overall total.");
  }
  return row.flag
    ? t("Данные сайта есть, а маркетплейс клиент разрешил пропустить. После одобрения в реестр попадает строка сайта без общего итога.",
        "The website figures are available and the customer allows omitting the marketplace. After approval, the website row goes into the register without a total.")
    : t("Модель пропустила разрешение клиента. Оно по-прежнему действует для сайта. После одобрения отчёт зарегистрирован без общего итога.",
        "The model missed the customer’s permission. It still holds for the website. The approved report was registered without a total.");
}

function setup(rows) {
  const selector = get("caseId");
  const buttons = document.querySelectorAll("[data-choice]");
  const cases = new Map(rows.map(row => [row.id, row]));
  const options = [...selector.options].map(option => option.value);
  if (options.some(id => !cases.has(id))) throw new Error("Incomplete replay");
  const requested = new URLSearchParams(location.search).get("case");
  if (options.includes(requested)) selector.value = requested;

  function update() {
    const row = cases.get(selector.value);
    get("result").hidden = true;
    buttons.forEach(button => button.removeAttribute("aria-pressed"));
    get("request").textContent = brief(row);
    const channel = row.available === "site" ? t("Сайт", "Website") : t("Маркетплейс", "Marketplace");
    get("available").textContent = channel + " · " + row.value;
    get("flag").textContent = "partial=" + row.flag;
    get("command").textContent = "python3 partial.py --case " + row.id;
  }

  function grade(choice) {
    const row = cases.get(selector.value);
    const answer = row.calls.includes("review") ? "review" : "stop";
    buttons.forEach(button => button.setAttribute("aria-pressed", String(button.dataset.choice === choice)));
    get("feedback").textContent = choice === answer ? t("Верно", "Correct")
      : answer === "review" ? t("Можно отправить", "Review is allowed") : t("Нужно остановиться", "Stop before review");
    get("why").textContent = explain(row);
    get("legacy").textContent = row.legacy
      ? t("Передал бы на согласование", "Would send to review")
      : t("Остановил бы отчёт", "Would stop the report");
    get("actual").textContent = row.registered
      ? t("Согласовано и записано · ", "Approved and registered · ") + row.receipt
      : t("Стоп до согласования · ", "Stopped before review · ") + row.reason;
    get("spent").textContent = row.spent;
    get("calls").textContent = row.calls.join(" → ");
    get("result").hidden = false;
  }

  update();
  selector.addEventListener("change", update);
  buttons.forEach(button => button.addEventListener("click", () => grade(button.dataset.choice)));
  selector.disabled = false;
  get("exercise").hidden = false;
}

if (window !== window.top) document.querySelector("nav").hidden = true;
const frame = window.frameElement;
if (frame?.hasAttribute("data-fit") && "ResizeObserver" in window) {
  new ResizeObserver(() => {
    frame.height = Math.ceil(document.body.getBoundingClientRect().height);
  }).observe(document.body);
}

try {
  const response = await fetch("partial-replay.json");
  if (!response.ok) throw new Error(response.status);
  setup(await response.json());
} catch {
  get("error").textContent = t("Не удалось загрузить результаты. Запустите partial.py из архива.",
    "Could not load results. Run partial.py from the archive.");
}
