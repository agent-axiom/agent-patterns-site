// Both editions replay the same Python runs. No budget or approval logic lives here.
export function setupRevision(runs, url, node, reportText, ops) {
  const t = (ru, en) => document.documentElement.lang === 'ru' ? ru : en;
  const byId = id => document.getElementById(id);
  const controls = [
    ['change', byId('amendment')],
    ['limit', byId('revisionBudget')],
    ['decision', byId('revisionDecision')]
  ];
  const titles = {
    restart: t('Заново прочитать оба канала', 'Read both channels again'),
    reuse: t('Сохранить подходящие строки', 'Reuse matching lines')
  };

  function panel(row, limit) {
    const card = node('section', undefined, 'panel');
    card.dataset.mode = row.mode;
    const result = row.accepted ? t('В реестре · ', 'Registered · ') + row.registry[0].id
      : t('Реестр пуст', 'Register empty');
    card.append(node('h3', titles[row.mode]), node('p', result, 'verdict ' + (row.accepted ? 'good' : 'bad')),
      node('p', t('Расход с начала работы · ', 'Total spend · ') + row.spent + ' / ' + limit));
    const ledger = node('ol', undefined, 'ledger');
    const start = row.trace.findIndex(event => event.op === 'amend');
    for (const event of row.trace.slice(start + 1)) {
      const item = node('li'), line = node('div');
      let label = ops[event.op];
      if (event.op === 'reuse') label = t('Сохранить строку сайта', 'Keep the website line');
      if (event.op === 'review') label = row.status === 'refused'
        ? t('Руководитель отказал', 'Reviewer rejected') : t('Руководитель одобрил', 'Reviewer approved');
      if (event.op === 'limit') label = t('Не хватает средств', 'Out of budget') + ' · ' + ops[event.blocked];
      line.append(node('span', label), node('span', '+' + event.cost + ' → ' + event.spent, 'money'));
      item.append(line);
      ledger.append(item);
    }
    card.append(ledger);
    if (row.report) card.append(node('p', reportText(row.report), 'hint'));
    return card;
  }

  function render(sync) {
    const values = controls.map(([, control]) => control.value);
    const rows = runs[values.join('/')];
    byId('original').textContent = t('До поправки · ', 'Before the change · ') + reportText(rows[0].original);
    byId('revisionResults').replaceChildren(...rows.map(row => panel(row, values[1])));
    if (sync) {
      for (const [key, control] of controls) url.searchParams.set(key, control.value);
      url.hash = 'revision';
      history.replaceState(null, '', url);
    }
  }
  for (const [key, control] of controls) {
    const value = url.searchParams.get(key);
    if ([...control.options].some(option => option.value === value)) control.value = value;
    control.onchange = () => render(true);
  }
  render(false);
}
