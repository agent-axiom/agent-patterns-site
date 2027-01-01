// The browser displays exact Python results, including decisions that exceed the cap.
(() => {
  const $ = id => document.getElementById(id);
  const ru = document.documentElement.lang === "ru";
  const t = (r, e) => ru ? r : e;
  const data = window.PENALTIES;
  if (!data?.cases?.length || !data?.runs?.length) {
    $("missing").hidden = false;
    return;
  }
  const rules = ["A", "V", "J", "K"];
  const caps = [...document.querySelectorAll('input[name="cap"]')];
  const buttons = [...document.querySelectorAll("[data-rule]")];
  const sources = {
    first: t("Первый", "First"), second: t("Второй", "Second"),
    third: t("Третий", "Third"), counter: t("Счётчик", "Counter")
  };
  const scripts = {
    D1: [
      t("В фильме L у счётчика нет данных. В S первый ответ расходится со вторым.",
        "The counter has no data for L. In S the first two answers disagree."),
      t("Сначала решите, что хуже для студии — одна ошибка в S или отсрочка в L. Какие правила пройдут по лимиту?",
        "Which hurts the studio more, one mistake in S or a deferral in L? Which rules meet the cap?")
    ],
    D2: [
      t("Два эпизода одного фильма Y. В первом три разных ответа. Сравните отказ от выбора с ошибкой.",
        "Two episodes of film Y. In the first the three answers differ. Compare deferring with making a mistake."),
      t("Как поступит V при трёх разных ответах? Во сколько обойдётся ошибка в первом эпизоде?",
        "What does V do with three different answers? How much would a mistake on the first episode cost?")
    ],
    D3: [
      t("Здесь изменился ровно один ответ из D1. В S второй исполнитель тоже выбрал кадр 3.",
        "Only one answer changed from D1. In S the second reviewer now also chose frame 3."),
      t("Придётся ли J вызывать счётчик? Изменится ли победитель, если J пройдёт по лимиту?",
        "Will J need to call the counter? If J qualifies, will the winner change?")
    ]
  };
  let rule, run, sample;
  function node(tag, text, cls) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  }
  function grid(id, caption, headers, rows) {
    const table = node("table");
    table.append(node("caption", caption));
    const top = table.createTHead().insertRow();
    for (const title of headers) {
      const th = node("th", title);
      th.scope = "col";
      top.append(th);
    }
    const body = table.createTBody();
    for (const {cells, cls} of rows) {
      const tr = body.insertRow();
      if (cls) tr.className = cls;
      cells.forEach((value, col) => {
        const cell = node(col ? "td" : "th");
        if (!col) cell.scope = "row";
        cell.dataset.label = headers[col];
        cell.append(value);
        tr.append(cell);
      });
    }
    $(id).replaceChildren(table);
  }
  function details() {
    const score = run.scores[rule];
    buttons.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.rule === rule)));
    const costs = score.trace.map(e => e.cost).join(", ");
    const ok = score.allowed;
    const verdict = ok ? t("проходит", "eligible") : t("превышает лимит", "over budget");
    $("verdict").textContent = t(
      rule + " " + verdict + ". Расход по эпизодам — " + costs + ". С лимитом " + run.budget + " сравниваем максимум " + score.peak + ".",
      rule + " is " + verdict + ". Episode costs are " + costs + ". Compare the maximum " + score.peak + " with the cap of " + run.budget + "."
    );
    const traces = score.trace.map((item, i) => {
      const card = node("div", undefined, "card");
      const label = item.film + " · " + t("эпизод ", "episode ") + (i + 1);
      card.append(node("h3", label));
      const steps = node("ol");
      for (const source of item.actions) {
        const col = ["first", "second", "third", "counter"].indexOf(source) + 3;
        const value = sample.rows[i][col] ?? t("нет данных", "no data");
        const step = node("li");
        step.append(node("span", sources[source] + " → " + value),
                    node("b", "+" + (source === "counter" ? 2 : 1)));
        steps.append(step);
      }
      const result = item.answer === null ? t("Отсрочка", "Deferred")
        : t("Кадр ", "Frame ") + item.answer + (item.penalty ? t(" · ошибка", " · incorrect") : t(" · верно", " · correct"));
      const within = item.cost <= run.budget;
      const bill = t("Расход ", "Cost ") + item.cost + (within ? " ≤ " : " > ") + run.budget;
      card.append(steps, node("p", bill, within ? "pass" : "over"), node("strong", result),
        node("p", t("Штраф с весом", "Weighted penalty") + "  " + item.weight + " × " + item.penalty + " = " + item.weight * item.penalty));
      return card;
    });
    $("trace").replaceChildren(...traces);
    const averages = Object.entries(score.films).map(([film, [sum, weight]]) => film + " = " + sum + "/" + weight);
    const weighted = field => score.trace.map(item => item.weight + " × " + item[field]).join(" + ");
    $("formula").replaceChildren(
      node("p", t("Сумма штрафов", "Total penalty") + " = " + weighted("penalty") + " = " + score.total),
      node("p", t("Средние по фильмам", "Film means") + "   " + averages.join(" · ")),
      node("p", t("Худшее среднее", "Worst mean") + " = " + score.worst),
      node("p", t("Расход с весами", "Weighted spend") + " = " + weighted("cost") + " = " + score.spend)
    );
  }
  function results() {
    const {total, worst} = run.winners;
    const tiles = ["total", "worst"].map(key => {
      const tile = node("div", undefined, "tile");
      const name = run.winners[key];
      const score = run.scores[name];
      const label = key === "total" ? t("Сумма штрафов", "Total penalty") : t("Худшее среднее", "Worst film mean");
      tile.append(node("span", label), node("b", name), node("strong", score[key]));
      tile.dataset.winner = name;
      return tile;
    });
    $("winners").replaceChildren(...tiles);
    let why;
    if (run.budget === 1) {
      why = t("По лимиту проходит только A. Смена критерия не расширяет выбор.",
              "Only A fits. Changing the objective cannot bring the other rules into budget.");
    } else if (run.case === "D2" && run.budget === 2) {
      why = t("Проходят A и K. Оба правила ошибаются в первом эпизоде. Во втором только K выбирает верный кадр. Сумма штрафов у K равна 12, у A — 18.",
              "A and K qualify. Both miss the first episode. Only K gets the second right. K scores 12 penalty points against 18 for A.");
    } else if (run.case === "D2") {
      why = t("Правило V откладывает первый эпизод и верно решает второй. У одного фильма два эпизода. Сумма штрафов равна 2 × 2 + 1 × 0 = 4, среднее равно 4 / (2 + 1) = 4/3.",
              "V defers the first episode and gets the second right. There is just one film. Its total penalty is 2 × 2 + 1 × 0 = 4 and its mean is 4 / (2 + 1) = 4/3.");
    } else if (total !== worst) {
      why = t("У A одна ошибка в S стоит 6. У K отсрочка в L стоит 18. Но внутри L это 18 / 9 = 2 балла на эпизод. У A в S получается 6 / 1 = 6.",
              "A makes one mistake in S for 6 points. K defers in L for 18. Within L that is 18 / 9 = 2 points per episode. A scores 6 / 1 = 6 in S.");
    } else {
      why = run.budget === 3
        ? t("Три ответа укладываются в лимит. В S двое выбирают верный кадр 2. Правило V обошлось без ошибок и отсрочек.",
            "Three answers now fit the cap. Two reviewers choose the correct frame 2 in S. V avoids both errors and deferrals.")
        : t("У V и J нет штрафов. Сравните расход с весами. У J он равен 9 × 2 + 1 × 4 = 22, у V — 30.",
            "V and J incur no penalty. Weighted spend breaks the tie. J costs 9 × 2 + 1 × 4 = 22 and V costs 30.");
    }
    if (run.case === "D3" && run.budget >= 2) {
      why += t(" Теперь J проходит по лимиту. Два одинаковых неверных ответа дают тот же штраф, что у A, за двойную цену.",
               " J now fits the cap. Two matching wrong answers give J the same penalty as A at twice the cost.");
    }
    $("explain").textContent = why;
    grid("scores", t("Сравнение четырёх правил", "All four rules"), [
      t("Правило", "Rule"), t("Расход по эпизодам", "Episode costs"), t("Допуск", "Eligible"),
      t("Сумма штрафов", "Total penalty"), t("Худшее среднее", "Worst mean"), t("Расход с весами", "Weighted spend")
    ], rules.map(name => {
      const s = run.scores[name];
      return {cells: [name, s.trace.map(item => item.cost).join(", "),
        node("strong", s.allowed ? t("Да", "Yes") : t("Нет", "No"), s.allowed ? "pass" : "over"),
        s.total, s.worst, s.spend], cls: s.allowed ? "" : "excluded"};
    }));
    details();
  }
  function refresh(reset) {
    sample = data.cases.find(x => x.id === $("case").value);
    if (reset) {
      caps.find(x => Number(x.value) === sample.budget).checked = true;
      rule = sample.id === "D2" ? "V" : "J";
    }
    const cap = Number(caps.find(x => x.checked).value);
    run = data.runs.find(x => x.case === sample.id && x.budget === cap);
    $("intro").textContent = scripts[sample.id][0];
    $("question").textContent = scripts[sample.id][1];
    grid("input", t("Данные для проверки", "Test data"), [
      t("Фильм", "Film"), t("Вес", "Weight"), t("Ответы", "Answers"),
      t("Счётчик", "Counter"), t("Эталон", "Reference")
    ], sample.rows.map(([film, w, ref, a, b, c, k], i) => ({
      cells: [film + " · " + (i + 1), w, [a, b, c].join(", "), k ?? t("Нет данных", "No data"), ref]
    })));
    $("command").textContent = "python3 penalties.py --lang " + document.documentElement.lang +
      " --case " + sample.id + " --budget " + cap;
    if (!$("results").hidden) results();
  }
  $("case").addEventListener("change", () => refresh(true));
  caps.forEach(item => item.addEventListener("change", () => refresh(false)));
  buttons.forEach(b => b.addEventListener("click", () => {
    rule = b.dataset.rule;
    details();
  }));
  $("show").addEventListener("click", () => {
    const show = $("results").hidden;
    if (show) results();
    $("results").hidden = !show;
    $("show").setAttribute("aria-expanded", String(show));
    $("show").textContent = show ? t("Скрыть расчёт", "Hide results") : t("Сравнить правила", "Compare rules");
    if (show) $("show").scrollIntoView({block: "start"});
  });
  refresh(true);
  $("lab").hidden = false;
})();
