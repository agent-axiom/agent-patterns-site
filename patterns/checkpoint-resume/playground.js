const events = {
  start: 'До первого запроса',
  commit: 'Каталог принял запись',
  reject: 'Каталог отклонил запрос',
  drop: 'Запрос не дошёл до каталога',
  foreign: 'В каталог записана другая операция',
  crash: 'Процесс остановился',
  publish: 'Квитанции стали видны в журнале',
  resume: 'Исполнитель проверил контрольную точку',
  checkpoint: 'Исполнитель сохраняет результат шага',
};

const samePayload = (left, right) =>
  Object.keys(left).length === Object.keys(right).length &&
  Object.entries(left).every(([key, value]) => Object.hasOwn(right, key) && right[key] === value);

function lookup(journal, intent, attempt) {
  const matches = journal.filter(entry => entry.operation === intent.operation && entry.attempt === attempt);
  if (!matches.length) return {status: 'unknown'};
  const first = matches[0];
  if (!matches.every(entry => samePayload(entry.payload, intent.payload) &&
      entry.row === first.row && entry.status === first.status)) return {status: 'conflict'};
  if ((first.status === 'applied' && first.row) ||
      (first.status === 'rejected' && first.row === null)) return first;
  return {status: 'conflict'};
}

function simulate(data, scenario, mode, limit, trustEmpty) {
  const {intent} = data;
  const catalog = [], queued = [], journal = [], history = [];
  let generation = 1, attempt = 'A1', phase = 'pending', receipt = null, ack = null;

  function append(command, whichAttempt) {
    const row = 'K' + (catalog.length + 1);
    const record = {operation: command.operation, attempt: whichAttempt, payload: command.payload, row};
    catalog.push(record);
    queued.push({...record, status: 'applied'});
    return row;
  }

  function storeAck() {
    receipt = ack;
    ack = null;
    phase = 'done';
    return 'checkpointed';
  }

  function resume() {
    if (phase === 'done') return 'done';
    if (ack !== null) return storeAck();
    if (mode === 'reconcile') {
      const match = lookup(journal, intent, attempt);
      if (match.status === 'applied') {
        phase = 'done';
        receipt = match.row;
        return 'confirm';
      }
      if (match.status !== 'rejected') {
        if (match.status === 'conflict' || !trustEmpty) return 'wait';
        phase = 'done';
        return 'close_unverified';
      }
    }
    attempt = 'A' + (++generation);
    ack = append(intent, attempt);
    return 'retry';
  }

  function advance(event) {
    switch (event) {
      case 'commit': ack = append(intent, attempt); return 'accepted';
      case 'reject':
        queued.push({operation: intent.operation, attempt, payload: intent.payload, row: null, status: 'rejected'});
        return 'rejected';
      case 'drop': return 'dropped';
      case 'foreign': append(data.foreign, 'A1'); return 'foreign';
      case 'crash': ack = null; return 'crashed';
      case 'publish': journal.push(...queued.splice(0)); return 'published';
      case 'resume': return resume();
      case 'checkpoint': return ack !== null ? storeAck() : phase === 'done' ? 'done' : 'pending';
      default: throw Error('Неизвестное событие ' + event);
    }
  }

  function snapshot(step, event, decision) {
    const rows = catalog.filter(record => record.operation === intent.operation &&
      samePayload(record.payload, intent.payload)).length;
    return {
      step, event, decision, phase, attempt, receipt, ack, catalog: [...catalog], journal: [...journal], rows,
      duplicates: Math.max(rows - 1, 0), missing: Number(rows === 0),
      silent_missing: Number(rows === 0 && phase === 'done'),
    };
  }
  history.push(snapshot(0, 'start', 'start'));
  for (const [index, event] of scenario.steps.slice(0, limit).entries()) {
    history.push(snapshot(index + 1, event, advance(event)));
  }
  return history;
}

const byId = id => document.getElementById(id);
function element(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

function decisionText(state, mode, previous) {
  switch (state.decision) {
    case 'start': return 'Намерение выполнить операцию и номер первой попытки сохранены.';
    case 'accepted': return 'Каталог создал ' + state.ack + '. Ответ получен и пока хранится в памяти процесса.';
    case 'rejected': return 'Сервис окончательно отклонил попытку. Квитанция появится в журнале при публикации.';
    case 'dropped': return 'Сервис не получил запрос. Исполнитель не получил ответ.';
    case 'foreign': return 'Другая операция обновила ту же позицию каталога.';
    case 'crashed': return 'После остановки остаются контрольная точка, записи каталога и квитанции у сервиса.';
    case 'published': return 'Опубликованные квитанции доступны для сверки. Всего в журнале — ' + state.journal.length + '.';
    case 'checkpointed': return 'Квитанция ' + state.receipt + ' сохранена в контрольной точке. Шаг завершён.';
    case 'pending': return 'Ответа в памяти нет. Контрольная точка остаётся открытой.';
    case 'done': return state.receipt ? 'Шаг уже закрыт с квитанцией ' + state.receipt + '.' : 'Шаг уже закрыт без квитанции.';
    case 'retry': {
      const basis = mode === 'repeat'
        ? 'Локальная отметка открыта.'
        : 'Каталог окончательно отклонил ' + previous.attempt + '.';
      return basis + ' Исполнитель сохранил номер новой попытки ' + state.attempt +
        ' и отправил запрос. Каталог создал ' + state.ack + '.';
    }
    case 'confirm': return 'Журнал подтвердил запись ' + state.receipt + ' для ' + state.attempt + '. Исполнитель закрыл шаг.';
    case 'wait': return 'Исход текущей попытки по журналу установить не удалось. Исполнитель оставил шаг открытым.';
    case 'close_unverified': return 'Для текущей попытки нет подходящей квитанции. Ошибочное правило закрыло шаг.';
  }
}

function statusText(s) {
  if (s.silent_missing) return 'Шаг закрыт, записи нет';
  if (s.duplicates) return 'В каталоге появился дубль';
  if (s.phase === 'done' && !s.receipt) return 'Шаг закрыт без квитанции';
  if (s.phase === 'done') return 'Одна запись, шаг завершён';
  return 'Шаг остаётся открытым';
}

function rowText(entry) {
  const {sku, edition, unit} = entry.payload;
  return [entry.operation, entry.attempt, sku, 'ред. ' + edition, unit].join(' · ');
}

function recordList(entries, journal) {
  if (!entries.length) return element('p', journal ? 'Доступных квитанций нет.' : 'Записей пока нет.', 'hint');
  const list = element('ul');
  for (const entry of entries) {
    const prefix = journal ? (entry.status === 'applied' ? 'Записано ' + entry.row : 'Окончательный отказ') : entry.row;
    list.append(element('li', prefix + ' · ' + rowText(entry)));
  }
  return list;
}

function renderPanel(mode, history) {
  const target = byId(mode).querySelector('.result'), state = history.at(-1), previous = history.at(-2);
  const expanded = target.querySelector('details')?.open ?? false;
  const title = element('p', statusText(state), 'verdict');
  const note = element('p', decisionText(state, mode, previous), 'reason');
  const checkpoint = state.phase === 'done' ? 'Закрыта' : 'Открыта';
  const point = checkpoint + ' · Попытка ' + state.attempt + (state.receipt ? ' · Квитанция ' + state.receipt : ' · Без квитанции');
  const scores = element('dl', undefined, 'metrics');
  for (const [key,label] of [['rows','Записей операции'], ['duplicates','Дублей'], ['missing','Не хватает'], ['silent_missing','Скрытых пропусков']]) {
    const item = element('div'), value = element('dd', state[key]);
    value.dataset.metric = key;
    if (state[key] && ['duplicates','silent_missing'].includes(key)) value.className = 'warn';
    item.append(element('dt', label), value);
    scores.append(item);
  }
  const trace = element('details'), steps = element('ol');
  trace.open = expanded;
  for (const [i, s] of history.slice(1).entries()) {
    steps.append(element('li', events[s.event] + '. ' + decisionText(s, mode, history[i])));
  }
  trace.append(element('summary', 'Ход исполнения (' + steps.children.length + ')'),
    steps.children.length ? steps : element('p', 'Событий пока нет.', 'hint'));
  target.replaceChildren(title, note, element('h3', 'Контрольная точка'), element('p', point, 'checkpoint'),
    element('p', state.ack ? 'В памяти процесса — ответ ' + state.ack + '.' : 'В памяти процесса ответа нет.', 'hint'),
    element('h3', 'Видимый внешний журнал'), recordList(state.journal, true),
    element('h3', 'Фактические записи в каталоге'), recordList(state.catalog, false), scores, trace);
  target.dataset.state = JSON.stringify(state);
}

async function init() {
  const response = await fetch('cases.json');
  if (!response.ok) throw Error('HTTP ' + response.status);
  const data = await response.json(), choose = byId('caseId'), toggle = byId('trustEmpty');
  const url = new URL(location.href);
  for (const scenario of data.scenarios) choose.add(new Option(scenario.id + ' · ' + scenario.title, scenario.id));
  const selected = () => data.scenarios.find(s => s.id === choose.value);
  const requested = url.searchParams.get('case');
  choose.value = data.scenarios.some(s => s.id === requested) ? requested : 'R2';
  toggle.checked = url.searchParams.get('trust_empty') === '1';
  const firstStep = url.searchParams.get('step');
  let limit = firstStep !== null && /^\d+$/.test(firstStep) ? Math.min(Number(firstStep), selected().steps.length) : selected().steps.length;
  const {operation, payload} = data.intent;
  byId('intent').textContent = 'Задача ' + operation + ' — один раз добавить в каталог редакцию ' +
    payload.edition + ' для позиции ' + payload.sku + ' с единицей измерения «' + payload.unit +
    '». Содержимое каталога показано для проверки результата. При сверке исполнитель видит только опубликованные квитанции.';
  function show(syncUrl = true) {
    const scenario = selected(), event = scenario.steps[limit - 1] ?? 'start';
    byId('position').textContent = 'Шаг ' + limit + ' из ' + scenario.steps.length + ' · ' + events[event];
    byId('position').dataset.step = limit;
    byId('begin').disabled = byId('prev').disabled = limit === 0;
    byId('next').disabled = byId('end').disabled = limit === scenario.steps.length;
    for (const mode of ['repeat','reconcile']) renderPanel(mode, simulate(data, scenario, mode, limit, toggle.checked));
    if (syncUrl) {
      url.searchParams.set('case', scenario.id);
      if (limit === scenario.steps.length) url.searchParams.delete('step'); else url.searchParams.set('step', String(limit));
      if (toggle.checked) url.searchParams.set('trust_empty','1'); else url.searchParams.delete('trust_empty');
      window.history.replaceState(null, '', url);
    }
  }
  choose.onchange = () => { limit = selected().steps.length; show(); };
  toggle.onchange = () => show();
  byId('begin').onclick = () => { limit = 0; show(); };
  byId('prev').onclick = () => { limit--; show(); };
  byId('next').onclick = () => { limit++; show(); };
  byId('end').onclick = () => { limit = selected().steps.length; show(); };
  show(false);
  byId('experiment').hidden = false;
  byId('loading').hidden = true;
}

init().catch(error => {
  byId('loading').textContent = 'Не удалось открыть опыт (' + error.message + '). ';
  const link = element('a', 'Скачать пример для Python');
  link.href = 'experiment.zip';
  byId('loading').append(link);
});
