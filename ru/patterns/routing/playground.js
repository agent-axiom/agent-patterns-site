(() => {
  'use strict';

  const byId = id => document.getElementById(id);
  const modes = new Map([
    ['full', 'Вся база'],
    ['first_rule', 'Первое совпадение'],
    ['ambiguity_fallback', 'Все словари'],
  ]);
  const groups = new Map([
    ['negation', 'Отрицания'],
    ['synonym', 'Синонимы и переформулировки'],
    ['two_topics', 'Две задачи в одном сообщении'],
  ]);
  const routeReasons = {
    first_match: 'Сработал первый подходящий словарь.',
    single: 'Совпал один словарь.',
    unknown: 'Совпадений со словарями нет, поэтому поиск вернулся ко всей базе.',
    ambiguous: 'Подошли несколько разделов, поэтому поиск вернулся ко всей базе.',
    full: 'Вся база передана в поиск.',
  };
  const select = byId('case-select');
  const radioButtons = [...document.querySelectorAll('input[name="mode"]')];
  const articles = new Map();
  const collections = new Map();
  let dataset;

  function articleTitle(id) {
    return id ? articles.get(id).title : 'Ничего не найдено';
  }

  function showTrace(id, label, content) {
    const heading = document.createElement('strong');
    heading.textContent = label + ' ';
    byId(id).replaceChildren(heading, content);
  }

  function rulesTrace(item, result) {
    if (!result.rules_checked) return 'Словари разделов пропущены.';
    const checks = dataset.routes.slice(0, result.rules_checked).map((rule, index) => {
      const name = collections.get(rule.collection_id).title;
      const matches = item.rule_matches[index];
      return matches.length
        ? `«${name}» — ${matches.map(word => `«${word}»`).join(', ')}`
        : `«${name}» — нет совпадений`;
    });
    const stopped = result.rules_checked < dataset.routes.length ? ' Остальные словари не проверялись.' : '';
    return checks.join(' • ') + '.' + stopped;
  }

  function scopeTrace(result) {
    if (!result.route) return `${routeReasons[result.route_reason]} Статей для сравнения — ${result.articles_scored}.`;
    const name = collections.get(result.route).title;
    return `${routeReasons[result.route_reason]} Поиск ограничен разделом «${name}». Статей для сравнения — ${result.articles_scored} из ${articles.size}.`;
  }

  function appendRow(tbody, values, rowHeader) {
    const row = tbody.insertRow();
    for (const [index, value] of values.entries()) {
      const cell = document.createElement(index === rowHeader ? 'th' : 'td');
      if (index === rowHeader) cell.scope = 'row';
      cell.textContent = value;
      row.append(cell);
    }
    return row;
  }

  function render() {
    const item = dataset.cases.find(entry => entry.id === select.value);
    const mode = radioButtons.find(button => button.checked).value;
    const result = item.results[mode];
    const expected = articles.get(item.expected_article_id);
    const ranked = item.ranking.filter(entry => !result.route || articles.get(entry.id).collection === result.route);
    byId('query').textContent = `«${item.query}»`;
    showTrace('rules-trace', 'Проверка словарей.', rulesTrace(item, result));
    showTrace('scope-trace', 'Набор статей.', scopeTrace(result));
    const winner = ranked.find(entry => entry.id === result.article_id);
    const choice = winner
      ? `Выбрана статья «${articleTitle(result.article_id)}». Совпавшие слова — ${winner.words.map(word => `«${word}»`).join(', ')}.`
      : 'Ни у одной из оценённых статей нет общих слов с запросом. Поиск вернул пустой ответ.';
    showTrace('search-trace', 'Поиск по тексту.', choice);
    const outcome = byId('outcome');
    if (result.matches_expected) {
      outcome.textContent = `Совпало с разметкой. Для следующего шага нужна статья «${expected.title}».`;
    } else if (!result.expected_in_candidates) {
      const section = collections.get(expected.collection).title;
      outcome.textContent = `Статья «${expected.title}» потерялась при выборе раздела. Она осталась в разделе «${section}», и поиск не сравнивал её с запросом.`;
    } else {
      outcome.textContent = `Нужная статья «${expected.title}» попала в набор. Ошибка возникла при сравнении текстов.`;
    }
    outcome.dataset.outcome = result.matches_expected ? 'correct' : 'miss';

    const candidates = byId('candidate-rows');
    candidates.replaceChildren();
    ranked.forEach((entry, index) => {
      const title = articleTitle(entry.id);
      const name = entry.id === item.expected_article_id ? `${title} (по разметке)` : title;
      const score = entry.words.length ? `${entry.words.length} · ${entry.words.join(', ')}` : '0';
      const row = appendRow(candidates, [index + 1, name, score], 1);
      if (entry.id === result.article_id) row.dataset.winner = '';
    });
    const comparison = byId('comparison-rows');
    comparison.replaceChildren();
    for (const [key, name] of modes) {
      const entry = item.results[key];
      const row = appendRow(comparison, [name, articleTitle(entry.article_id), entry.articles_scored, entry.rules_checked], 0);
      if (key === mode) row.dataset.active = '';
    }
    const url = new URL(location.href);
    url.searchParams.set('case', item.id);
    url.searchParams.set('mode', mode);
    history.replaceState(null, '', url);
  }

  function configure(data) {
    dataset = data;
    for (const group of data.collections) {
      collections.set(group.id, group);
      for (const article of group.articles) articles.set(article.id, {...article, collection: group.id});
    }
    select.replaceChildren();
    for (const [id, label] of groups) {
      const options = document.createElement('optgroup');
      options.label = label;
      const cases = data.cases.filter(entry => entry.group === id);
      cases.forEach((item, index) => {
        const title = articleTitle(item.expected_article_id);
        options.append(new Option(`${label} · ${index + 1}. ${title}`, item.id));
      });
      select.append(options);
    }
    const params = new URLSearchParams(location.search);
    const requested = params.get('case');
    select.value = data.cases.some(item => item.id === requested) ? requested : 'negation-2';
    const mode = modes.has(params.get('mode')) ? params.get('mode') : 'first_rule';
    radioButtons.find(button => button.value === mode).checked = true;
    render();
  }

  async function load() {
    byId('load-error').hidden = true;
    byId('loading').hidden = false;
    try {
      const response = await fetch('browser-cases.json');
      if (!response.ok) throw new Error('HTTP ' + response.status);
      configure(await response.json());
      byId('experiment').hidden = false;
    } catch (error) {
      console.error(error);
      byId('load-error').hidden = false;
    } finally {
      byId('loading').hidden = true;
    }
  }

  select.addEventListener('change', render);
  radioButtons.forEach(button => button.addEventListener('change', render));
  byId('retry').addEventListener('click', load);
  load();
})();
