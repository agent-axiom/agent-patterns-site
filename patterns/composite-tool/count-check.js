"use strict";

const el = id => document.getElementById(id);
const t = (ru, en) => document.documentElement.lang === "ru" ? ru : en;

function rate(row) {
  if (!row) return t("Нет общей доли", "No overall rate");
  const value = row.value.toLocaleString(document.documentElement.lang);
  return row.numerator + " / " + row.denominator + " → " + value + t(" %", "%");
}

function lesson(id) {
  const notes = {
    missing: t("В 4 / 80 учтён только сайт. Запросите строку маркетплейса. Пока она не пришла, число доставок неизвестно.",
      "The 4 / 80 covers only the website. Request the marketplace row. Until it arrives, the delivery count is unknown."),
    zero: t("Маркетплейс подтвердил, что доставок не было. Строка 0 / 0 добавляет два нуля к счётчикам сайта. В F4 оба канала сообщили 0 / 0. Там данных хватает, но общий знаменатель равен нулю и доля не определена.",
      "The marketplace confirmed zero deliveries. The 0 / 0 row adds zero to each website count. In F4 both channels reported 0 / 0. All rows were present, but the overall denominator was zero and the rate was undefined."),
    "one-without-delivery": t("В R4 есть возврат, хотя доставок не было. Доставки сайта скрывают это противоречие в общей сумме. Запросите исправленную строку маркетплейса.",
      "R4 reports a return with no deliveries. The website deliveries hide this contradiction in the total. Ask the marketplace for a corrected row."),
    excess: t("В R4 на 20 доставленных заказов приходится 21 заказ с возвратом. По v1 каждый заказ учитывают один раз. Запросите исправленную строку.",
      "R4 reports 21 orders with returns out of 20 deliveries. Under v1 each order counts once. Ask for a corrected row."),
    negative: t("Отрицательное число в R4 уменьшает итог сайта. Запросите у маркетплейса число заказов с возвратом за весь период.",
      "The negative count in R4 reduces the website total. Request the marketplace count of orders with returns for the full period."),
    boolean: t("Python при сложении принимает true из JSON за единицу. Запросите целое число заказов. По логическому признаку нельзя восстановить их количество.",
      "Python treats a JSON true as one in addition. Ask for an integer order count. A Boolean flag cannot tell you how many orders had returns."),
    fractional: t("В JSON записано 6.0. Python прочитал это значение как float. Контракт требует целый тип. Сравните со строкой 6 / 20 и попросите источник передать счётчик целым числом.",
      "Python reads the JSON value 6.0 as a float. The contract requires an integer. Compare this with the 6 / 20 row and ask the source to send an integer count."),
    valid: t("Оба канала прислали допустимые счётчики. Сложите заказы с возвратом по двум каналам и разделите на общее число доставленных заказов.",
      "Both channels supplied valid counts. Add the orders with returns across both channels and divide by the total number of delivered orders."),
  };
  return notes[id];
}

function init(cases) {
  const select = el("caseId");
  const query = new URLSearchParams(location.search).get("case");
  if ([...select.options].some(option => option.value === query)) select.value = query;
  const check = el("check");
  const result = el("result");
  function draw(reveal) {
    const id = select.value;
    const {r4, unchecked, status, error, overall} = cases[id];
    // JSON.parse reads both 6 and 6.0 as Number. Keep the original spelling in this case.
    el("r4").textContent = r4
      ? (id === "fractional" ? r4.returned.toFixed(1) : r4.returned) + " / " + r4.delivered
      : t("Нет строки", "No row");
    el("unchecked").textContent = rate(unchecked) +
      (r4 ? "" : t(" · только сайт", " · website only"));
    check.setAttribute("aria-expanded", String(reveal));
    check.textContent = reveal ? t("Скрыть проверку", "Hide check") : t("Проверить счётчики", "Check counts");
    result.hidden = el("lesson").hidden = !reveal;
    if (reveal) result.dataset.status = status;
    else delete result.dataset.status;
    el("overall").textContent = reveal ? rate(overall) : "";
    el("status").textContent = reveal ? status : "";
    el("error").hidden = !reveal || !error;
    el("error").textContent = reveal && error ? [error.receipt, error.field, error.reason].join(" · ") : "";
    el("lesson").textContent = reveal ? lesson(id) : "";
  }
  select.onchange = () => draw(false);
  check.onclick = () => draw(result.hidden);
  draw(false);
  el("loading").hidden = true;
  el("lab").hidden = false;
}

fetch("count-check.json").then(response => {
  if (!response.ok) throw Error(response.status);
  return response.json();
}).then(init).catch(() => {
  el("loading").textContent = t("Не удалось получить данные. Скачайте пример на Python.",
    "Could not load the data. Download the Python example.");
});
