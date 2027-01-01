// The complete index and all its links are present before JavaScript runs.
(() => {
  const box = document.getElementById("term-search");
  const count = document.getElementById("term-count");
  const ru = document.documentElement.lang === "ru";
  const normalize = value => value.toLowerCase().replace(/ё/g, "е")
    .replace(/[^a-zа-я0-9]+/g, " ").trim();

  const terms = Array.from(document.querySelectorAll("#term-list .term-entry"), entry => ({
    entry,
    chapters: entry.dataset.chapters.split(" "),
    pages: entry.dataset.pages.split(" "),
    labels: normalize(entry.querySelector("h2").textContent + " " + entry.dataset.aliases),
  }));

  function filter() {
    const query = normalize(box.value);
    const chapter = query.match(/^(?:(?:глава|гл|chapter|ch) )?(\d+)$/);
    const page = query.match(/^(?:с|стр|страница|p|page) (\d+)$/);
    const words = query.split(" ");
    let hits = 0;
    for (const {entry, chapters, pages, labels} of terms) {
      const match = chapter ? chapters.includes(chapter[1])
        : page ? pages.includes(page[1])
        : words.every(word => labels.includes(word));
      entry.hidden = !match;
      if (match) hits++;
    }
    count.textContent = hits
      ? (ru ? 'Найдено ' : 'Showing ') + hits + (ru ? ' из ' : ' of ') + terms.length
      : (ru ? 'Совпадений нет. Попробуйте другое название.' : 'No matches. Try another name.');
  }

  function search(text) {
    box.value = text;
    filter();
    box.focus();
  }

  function revealTarget() {
    const target = document.getElementById(location.hash.slice(1));
    if (target?.classList.contains("term-entry") && target.hidden) {
      box.value = "";
      filter();
      target.scrollIntoView();
    }
  }

  document.querySelectorAll(".term-shortcuts button").forEach(button => {
    button.addEventListener("click", () => search(button.textContent));
  });
  document.getElementById("term-clear").addEventListener("click", () => search(""));
  box.addEventListener("input", filter);
  window.addEventListener("hashchange", revealTarget);
  window.addEventListener("pageshow", () => { filter(); revealTarget(); });
  document.querySelector(".term-tools").hidden = false;
  filter();
  revealTarget();
})();
