(() => {
  'use strict';

  const byId = id => document.getElementById(id);
  const modes = new Map([
    ['full', 'Full help center'],
    ['first_rule', 'First match'],
    ['ambiguity_fallback', 'All dictionaries'],
  ]);
  const groups = new Map([
    ['negation', 'Negation'],
    ['synonym', 'Synonyms and rephrasing'],
    ['two_topics', 'Two tasks in one request'],
  ]);
  const routeReasons = {
    first_match: 'The first matching dictionary selected the section.',
    single: 'One dictionary matched.',
    unknown: 'No dictionary matched, so search fell back to the full help center.',
    ambiguous: 'Several sections matched, so search fell back to the full help center.',
    full: 'Search received the whole help center.',
  };
  const select = byId('case-select');
  const radioButtons = [...document.querySelectorAll('input[name="mode"]')];
  const articles = new Map();
  const collections = new Map();
  let dataset;

  function articleTitle(id) {
    return id ? articles.get(id).title : 'No result';
  }

  function showTrace(id, label, content) {
    const heading = document.createElement('strong');
    heading.textContent = label + ' ';
    byId(id).replaceChildren(heading, content);
  }

  function rulesTrace(item, result) {
    if (!result.rules_checked) return 'Section dictionaries were skipped.';
    const checks = dataset.routes.slice(0, result.rules_checked).map((rule, index) => {
      const name = collections.get(rule.collection_id).title;
      const matches = item.rule_matches[index];
      return matches.length
        ? `«${name}» — ${matches.map(word => `«${word}»`).join(', ')}`
        : `«${name}» — no match`;
    });
    const stopped = result.rules_checked < dataset.routes.length ? ' The remaining dictionaries were skipped.' : '';
    return checks.join(' • ') + '.' + stopped;
  }

  function scopeTrace(result) {
    if (!result.route) return `${routeReasons[result.route_reason]} Articles scored: ${result.articles_scored}.`;
    const name = collections.get(result.route).title;
    return `${routeReasons[result.route_reason]} Search is limited to “${name}.” Articles scored: ${result.articles_scored} of ${articles.size}.`;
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
    showTrace('rules-trace', 'Dictionary checks.', rulesTrace(item, result));
    showTrace('scope-trace', 'Candidate articles.', scopeTrace(result));
    const winner = ranked.find(entry => entry.id === result.article_id);
    const choice = winner
      ? `Selected “${articleTitle(result.article_id)}.” Shared words: ${winner.words.map(word => `«${word}»`).join(', ')}.`
      : 'None of the scored articles shared a word with the query. No article was returned.';
    showTrace('search-trace', 'Text search.', choice);
    const outcome = byId('outcome');
    if (result.matches_expected) {
      outcome.textContent = `Matches the label. The next step calls for “${expected.title}.”`;
    } else if (!result.expected_in_candidates) {
      const section = collections.get(expected.collection).title;
      outcome.textContent = `Routing excluded “${expected.title}.” Search did not score the article because it belongs to “${section}.”`;
    } else {
      outcome.textContent = `“${expected.title}” was among the candidates. The miss occurred during ranking.`;
    }
    outcome.dataset.outcome = result.matches_expected ? 'correct' : 'miss';

    const candidates = byId('candidate-rows');
    candidates.replaceChildren();
    ranked.forEach((entry, index) => {
      const title = articleTitle(entry.id);
      const name = entry.id === item.expected_article_id ? `${title} (expected)` : title;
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
