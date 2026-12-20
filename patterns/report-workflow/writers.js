// Render the two commit orders from writers.py.
export function setupWriters(runs, url, node, reportText) {
  const t = (ru, en) => document.documentElement.lang === 'ru' ? ru : en;
  const first = document.getElementById('writerFirst');
  const after = document.getElementById('writerAfter');
  const controls = [['first', first], ['after', after]];

  function panel(run) {
    const card = node('section', undefined, 'panel');
    card.dataset.mode = run.mode;
    const title = run.mode === 'guarded' ? t('Проверить исходную версию', 'Check the base version')
      : t('Регистрировать независимо', 'Register independently');
    const fork = run.heads.length > 1;
    const verdict = fork ? t('Две ветви', 'Two branches') : t('Действует', 'Current');
    const result = run.complete ? t('Внесены обе поправки', 'Both corrections applied')
      : fork ? t('Нет единого отчёта', 'No unique current report')
      : t('Внесена одна поправка', 'One correction applied');
    card.append(node('h3', title),
      node('p', verdict + ' · ' + run.heads.join(', '), 'verdict ' + (run.complete ? 'good' : 'bad')),
      node('p', result + ' · ' + run.spent + ' / 15'));
    const steps = node('ol');
    const start = run.trace.findIndex(event => event.op === 'append');
    for (const event of run.trace.slice(start)) {
      const step = node('li');
      step.value = event.spent;
      if (event.op === 'journal') step.textContent = t('Прочитать ', 'Read ') + event.detail;
      if (event.op === 'review') step.textContent = event.detail === 'refused'
        ? t('Руководитель отказал', 'Reviewer rejected') : t('Согласовать обе правки · ', 'Approve both changes · ') + event.detail;
      if (event.op === 'append') step.textContent = event.detail.replace('conflict', t('конфликт', 'conflict'));
      steps.append(step);
    }
    card.append(node('h4', t('Расходы после согласований AM и AS', 'Charges after approvals AM and AS')), steps);
    const list = node('ol', undefined, 'ledger');
    for (const row of run.registry.slice(1)) {
      const entry = node('li');
      const link = row.id + t(' заменяет ', ' replaces ') + row.replaces;
      entry.append(node('strong', link + ' · ' + row.approval.id), node('p', reportText(row.report), 'hint'));
      list.append(entry);
    }
    card.append(list);
    return card;
  }

  function render(sync) {
    const rows = runs[first.value + '/' + after.value];
    document.getElementById('writerResults').replaceChildren(...rows.map(panel));
    if (sync) {
      for (const [key, control] of controls) url.searchParams.set(key, control.value);
      url.hash = 'writers';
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
