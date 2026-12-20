// Reuse the playground reader with a character cap and no extra reads.
const ru = document.documentElement.lang === "ru";
const t = (r, e) => ru ? r : e;

export function renderC4(container, current, scenario, read, ref, actions) {
  const sku = "К-42";
  const expected = scenario.expected;
  const blocks = [];
  for (const limit of [256, 264]) {
    const block = document.createElement("section");
    block.className = "cap";
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = limit + t(" символов", " characters");
    button.dataset.limit = limit;
    button.setAttribute("aria-pressed", String(current === limit));
    block.append(button);
    for (const mode of ["summary", "select"]) {
      const result = read(mode, limit);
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
      note.textContent = (actionOK ? t("Действие верно", "Correct action") : t("Ошибка действия", "Wrong action"))
        + (basisOK ? t(" · последнее основание", " · latest evidence") : t(" · устаревшее основание", " · outdated evidence"));
      line.append(note);
      block.append(line);
    }
    blocks.push(block);
  }
  container.replaceChildren(...blocks);
}
