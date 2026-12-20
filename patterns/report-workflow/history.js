// The Python replay supplies both the register and the audit results.
export function setupCorrection(runs, url, node, reportText) {
  const t = (ru, en) => document.documentElement.lang === 'ru' ? ru : en;
  const source = document.getElementById('correctionSource');
  const decision = document.getElementById('correctionDecision');
  const controls = [['export', source], ['review', decision]];

  function panel(run) {
    const card = node('section', undefined, 'panel');
    card.dataset.mode = run.mode;
    const title = run.mode === 'overwrite' ? t('Перезаписать R1', 'Overwrite R1')
      : t('Выпустить новую версию', 'Issue a new version');
    const audit = run.original_intact ? t('По R1 доступен оригинал', 'R1 opens the original')
      : t('По R1 оригинал недоступен', 'R1 no longer opens the original');
    card.append(node('h3', title), node('p', audit, 'verdict ' + (run.original_intact ? 'good' : 'bad')));
    const status = run.correction_applied ? t('Поправка внесена', 'Correction applied')
      : t('Поправка отклонена', 'Correction rejected');
    card.append(node('p', status + ' · ' + run.spent + ' / 9'));
    const list = node('ol', undefined, 'ledger');
    for (const row of run.registry) {
      const entry = node('li');
      const role = row.id === run.current ? t('Действует', 'Current') : t('Архив', 'Superseded');
      const link = row.replaces ? t(' заменяет ', ' replaces ') + row.replaces : '';
      entry.append(node('strong', role + ' · ' + row.id + link),
        node('p', row.approval.id + ' · ' + t('Руководитель ', 'Supervisor ') + row.approval.supervisor),
        node('p', reportText(row.report), 'hint'));
      list.append(entry);
    }
    card.append(list);
    return card;
  }

  function render(sync) {
    const runsForCase = runs[source.value + '/' + decision.value];
    document.getElementById('correctionResults').replaceChildren(...runsForCase.map(panel));
    if (sync) {
      for (const [key, control] of controls) url.searchParams.set(key, control.value);
      url.hash = 'correction';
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
