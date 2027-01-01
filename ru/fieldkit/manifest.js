// The decisions come from manifest.py. The page only compares them with the reader's prediction.
(() => {
  const $ = id => document.getElementById(id);
  const lang = document.documentElement.lang;
  const t = (ru, en) => lang === "ru" ? ru : en;
  const bundle = window.MANIFEST;
  if (!bundle || !bundle.cases || bundle.cases.length !== 5) {
    $("missing").hidden = false;
    return;
  }
  const [base, ...rest] = bundle.cases;
  const changes = {
    E2: t("Поменять номера X и Y в описи", "Swap X and Y’s IDs on the manifest"),
    E3: t("Повторить строку X в описи", "Repeat the X row on the manifest"),
    E4: t("В старой строке заменить X на Z", "Change X to Z in the old row"),
    E5: t("Взять реестр, где T уже есть", "Start with T already in the registry")
  };
  const bugs = {
    pairs: t("Сверяет файлы и номера по отдельности.", "Checks the file names and IDs separately."),
    copies: t("Убирает повторы из описи перед сверкой.", "Drops duplicate manifest rows before checking."),
    history: t("Не сверяет содержимое старых строк.", "Skips checking the contents of old rows."),
    prior: t("Не проверяет, было ли уже поручение T.", "Never checks whether job T already existed.")
  };
  const reasons = {
    E2: t("Номер 3 ведёт к Y, хотя в описи он стоит у X.", "ID 3 points to Y, but the manifest assigns it to X."),
    E3: t("Пара X → 2 записана дважды.", "The manifest contains X → 2 twice."),
    E4: t("У поручения A под номером 1 теперь другой файл.", "Row 1 for job A now names a different file."),
    E5: t("Строка 1 относилась к T ещё до передачи. Это не первое поступление.", "Row 1 already belonged to T before the transfer. This is not a first submission.")
  };
  const keys = Object.keys(bugs);
  let selected;
  function node(tag, text) {
    const el = document.createElement(tag);
    el.textContent = text;
    return el;
  }
  function snapshots(target, data, highlight) {
    const registry = t(["№", "Поручение", "Файл"], ["ID", "Job", "File"]);
    const groups = [
      ["before", t("Реестр до", "Before"), registry],
      ["after", t("Реестр после", "After"), registry],
      ["slip", t("Опись", "Manifest"), t(["Файл", "№"], ["File", "ID"])]
    ];
    target.replaceChildren();
    for (const [key, title, columns] of groups) {
      const table = document.createElement("table");
      table.append(node("caption", data.id + " · " + title));
      const head = table.createTHead().insertRow();
      for (const label of columns) head.append(node("th", label));
      const body = table.createTBody();
      const remaining = base[key].map(row => JSON.stringify(row));
      for (const row of data[key]) {
        const tr = body.insertRow();
        const pos = remaining.indexOf(JSON.stringify(row));
        if (highlight && pos < 0) tr.classList.add("changed");
        if (pos >= 0) remaining.splice(pos, 1);
        for (const value of row) tr.append(node("td", value));
      }
      target.append(table);
    }
  }
  function resetFeedback() {
    $("feedback").replaceChildren();
    $("reveal").hidden = $("results").hidden = true;
    $("reveal").setAttribute("aria-expanded", "false");
  }
  function pick(item) {
    selected = item;
    resetFeedback();
    for (const btn of $("picks").children) btn.setAttribute("aria-pressed", String(btn.dataset.pick === item.id));
    for (const input of document.querySelectorAll('[name="miss"]')) input.checked = false;
    snapshots($("changed"), item, true);
    $("command").textContent = "python3 manifest.py --lang " + lang + " --pick " + item.id;
    $("pair").hidden = false;
  }
  function check() {
    const detected = selected.missed_by;
    const correct = keys.every(k => $(k).checked === !detected.includes(k));
    const others = rest.filter(row => row.missed_by.every(k => !detected.includes(k)));
    const title = t("Верный прогноз.", "Correct prediction.");
    const feedback = $("feedback");
    feedback.dataset.correct = String(correct);
    feedback.replaceChildren(node("h3", correct ? title : t("Сверьте прогноз.", "Check your prediction.")));
    const names = others.map(row => row.id).join(", ");
    const id = selected.id;
    feedback.append(node("p", t(
      "E1 даёт зачёт. В " + id + " ожидается отказ. " + reasons[id],
      "E1 passes. " + id + " should fail. " + reasons[id])));
    feedback.append(node("p", t(
      "Пара E1 и " + id + " выявляет одну ошибку. Вот как работает программа, которая ошибочно принимает " + id + ".",
      "E1 and " + id + " expose one checker. It wrongly accepts " + id + ".") + " " + bugs[detected[0]]));
    const list = document.createElement("ul");
    for (const k of keys.filter(k => !detected.includes(k))) list.append(node("li", bugs[k]));
    feedback.append(node("strong", t("Пройдут оба теста", "These checkers pass both tests")), list,
      node("p", t("Чтобы обнаружить оставшиеся ошибки, добавьте тесты ", "To expose the remaining bugs, add ") + names + "."));
    $("reveal").hidden = false;
    feedback.scrollIntoView({block: "nearest"});
  }
  snapshots($("base"), base, false);
  for (const item of rest) {
    const button = node("button", item.id + " · " + changes[item.id]);
    button.dataset.pick = item.id;
    button.type = "button";
    button.setAttribute("aria-pressed", "false");
    button.addEventListener("click", () => pick(item));
    $("picks").append(button);
    const tr = $("matrix").tBodies[0].insertRow();
    const label = node("th", item.id);
    label.scope = "row";
    tr.append(label, node("td", reasons[item.id]), node("td", bugs[item.missed_by[0]]));
  }
  for (const key of keys) {
    const label = document.createElement("label");
    const box = document.createElement("input");
    Object.assign(box, {type:"checkbox", name:"miss", id:key, value:key});
    box.addEventListener("change", resetFeedback);
    label.append(box, bugs[key]);
    $("choices").append(label);
  }
  $("check").addEventListener("click", check);
  $("reveal").addEventListener("click", () => {
    $("results").hidden = false;
    $("reveal").setAttribute("aria-expanded", "true");
    $("results").focus();
  });
  $("reordered").textContent = bundle.reordered ?
    t("Контрольный тест проходит. Переставьте строки E1 целиком. Пары X → 2 и Y → 3 сохранятся. Проверка должна принять результат.",
      "The control passes. Reorder whole rows in E1. The pairs X → 2 and Y → 3 remain intact, so the checker should accept the transfer.") :
    t("Контрольный тест не прошёл.", "The control failed.");
  $("exercise").hidden = false;
})();
