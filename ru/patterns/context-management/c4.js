// Reuse the playground reader with a character cap and no extra reads.
const ru = document.documentElement.lang === "ru";
const t = (r, e) => ru ? r : e;

export function c4History(history, position) {
  if (position !== "17") return history;
  const earlier = history.filter(m => m.id !== "R12");
  const after = earlier.findIndex(m => m.id === "E07") + 1;
  earlier.splice(after, 0, history.find(m => m.id === "R12"));
  return earlier;
}

export function renderC4(container, current, scenario, read, ref, actions, position) {
  const sku = "К-42";
  const expected = scenario.expected;
  const blocks = [];
  const variants = position
    ? [["32", t("32 · В конце", "32 · At the end")], ["17", t("17 · Сразу за E07", "17 · Right after E07")]]
    : [256, 264].map(n => [n, n + t(" символов", " characters")]);
  for (const [value, label] of variants) {
    const limit = position ? current : value;
    const block = document.createElement("section");
    block.className = "cap";
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    if (position) button.dataset.position = value;
    else button.dataset.limit = value;
    button.setAttribute("aria-pressed", String((position || current) === value));
    block.append(button);
    for (const mode of ["summary", "select"]) {
      const result = read(mode, limit, position ? value : null);
      const action = result.decisions[sku], basis = result.basis[sku];
      const actionOK = action === expected.decisions[sku];
      const basisOK = basis === expected.basis[sku];
      const line = document.createElement("p");
      line.dataset.mode = mode;
      line.dataset.action = action;
      line.dataset.basis = basis;
      line.dataset.actionOk = actionOK;
      line.dataset.basisOk = basisOK;
      line.dataset.used = result.chars;
      const heading = document.createElement("strong");
      heading.textContent = mode === "summary" ? t("Сводка", "Summary") : t("Фрагменты", "Excerpts");
      line.append(heading, " · " + result.chars + "/" + limit + " · " + actions[action]);
      if (basis) line.append(ref(scenario.id, basis));
      const note = document.createElement("span");
      note.className = "note" + (actionOK && basisOK ? "" : " problem");
      const evidence = basisOK ? t("Последнее основание", "Latest evidence")
        : basis ? t("Устаревшее основание", "Outdated evidence") : t("Нет основания", "No evidence");
      note.textContent = (actionOK ? t("Действие верно", "Correct action") : t("Ошибка действия", "Wrong action"))
        + " · " + evidence;
      line.append(note);
      if (position) {
        const ids = document.createElement("span");
        ids.className = "note";
        ids.textContent = result.initial.map(m => m.id).join(" → ") || "—";
        line.append(ids);
      }
      block.append(line);
    }
    blocks.push(block);
  }
  container.replaceChildren(...blocks);
}
