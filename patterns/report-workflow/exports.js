// Show the same catalogue snapshot in both arrival orders.
export function setupExports(runs, url, node, reportText) {
  const t = (ru, en) => document.documentElement.lang === 'ru' ? ru : en;
  const scenario = document.getElementById('exportCase');
  const order = document.getElementById('exportOrder');
  const controls = [['links', scenario], ['order', order]];

  function panel(row) {
    const card = node('section', undefined, 'panel');
    card.dataset.mode = row.mode;
    const title = row.mode === 'last' ? t('Взять последнюю', 'Take the last arrival')
      : t('Проверить, что заменено', 'Check supersession');
    const entry = row.registry[row.registry.length - 1];
    const result = row.choice ? t('Выбрана ', 'Selected ') + row.choice + ' · ' + entry.report.total
      : t('Остановка до сверки', 'Paused for reconciliation');
    const verdict = row.correct ? t('Решение верно', 'Correct decision') : t('Ошибка', 'Incorrect decision');
    card.append(node('h3', title), node('p', result, 'verdict ' + (row.correct ? 'good' : 'bad')),
      node('p', verdict + ' · ' + row.spent + ' / 10'));
    if (!row.choice) {
      card.append(node('p', t('Передать на сверку обе выгрузки. Нового согласования нет.',
        'Refer both exports for reconciliation. No new approval.')));
    }
    const link = entry.replaces ? t(' заменяет ', ' replaces ') + entry.replaces : t(' без изменений', ' unchanged');
    card.append(node('h4', entry.id + link + ' · ' + entry.approval.id), node('p', reportText(entry.report), 'hint'));
    return card;
  }

  function render(sync) {
    const rows = runs[scenario.value + '/' + order.value];
    const {lines, parents} = rows[0];
    document.getElementById('exportInputs').textContent = [...order.value].map((id, i) =>
      (i + 1) + '. ' + id + ' · ' + lines[id].value + t(' доставок · заменяет ', ' deliveries · supersedes ') + parents[id]
    ).join('\n');
    document.getElementById('exportResults').replaceChildren(...rows.map(panel));
    if (sync) {
      for (const [key, control] of controls) url.searchParams.set(key, control.value);
      url.hash = 'exports';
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
