const modes = {compact: 'Компактная модель', large: 'Дорогая модель', cascade: 'Каскад с проверкой'};
const statusText = {
  correct: 'Все поля совпали с эталоном',
  wrong: 'Разбор расходится с эталоном',
  invalid: 'Ответ не прошёл проверку формата',
  withheld: 'Итоговый разбор не выдан',
};
const errorsText = {
  duplicate: 'поле встречается в ответе несколько раз',
  json: 'ответ не читается как JSON', fields: 'набор полей отличается от ожидаемого',
  order: 'неверный номер заказа', action: 'неизвестное действие', qty: 'неподходящее количество',
  order_source: 'номер заказа не найден в обращении', qty_source: 'количество не найдено в обращении',
};
const reasonsText = {
  direct: 'Использован ответ единственного вызова.',
  accepted: 'Компактный ответ прошёл выбранную проверку.',
  fallback: 'Проверка отклонила компактный ответ. Дорогая модель разбирает исходное обращение.',
  budget_initial: 'Лимита недостаточно для первого вызова.',
  budget_fallback: 'Компактная модель оплачена. Остатка бюджета недостаточно для второго вызова.',
};
const modesList = Object.keys(modes);
const actionNames = ['add', 'remove', 'set', 'check'];
const byId = id => document.getElementById(id);

// JSON.parse validates the syntax but keeps only the last value for each key.
// Scan whole strings, comparing decoded keys within each object.
function hasRepeatedField(raw) {
  const objects = [];
  for (const [token] of raw.matchAll(/[{}]|"(?:[^"\\]|\\.)*"\s*:?/g)) {
    if (token === '{') objects.push(new Set());
    else if (token === '}') objects.pop();
    else if (token.endsWith(':')) {
      const key = JSON.parse(token.slice(0, -1));
      const fields = objects.at(-1);
      if (fields.has(key)) return true;
      fields.add(key);
    }
  }
  return false;
}

function inspectFields(raw) {
  let answer;
  try { answer = JSON.parse(raw); } catch { return {answer: null, errors: ['json']}; }
  if (hasRepeatedField(raw)) return {answer: null, errors: ['duplicate']};
  if (!answer || typeof answer !== 'object' || Array.isArray(answer) ||
      Object.keys(answer).length !== 3 || !['order','action','qty'].every(key => Object.hasOwn(answer, key))) return {answer: null, errors: ['fields']};
  const errors = [];
  if (typeof answer.order !== 'string' || !/^Z-[0-9]{4}$/.test(answer.order)) errors.push('order');
  if (!actionNames.includes(answer.action)) errors.push('action');
  if (answer.action === 'check' ? answer.qty !== null : !(Number.isSafeInteger(answer.qty) && answer.qty > 0)) errors.push('qty');
  return {answer: errors.length ? null : answer, errors};
}

function isMentioned(token, text) {
  // token has already passed the schema: one order number or one positive integer.
  return new RegExp('(?<![\\p{L}\\p{N}_])' + token + '(?![\\p{L}\\p{N}_])', 'u').test(text);
}

function checkGate(result, gate, text) {
  if (result.errors.length || gate === 'schema') return result.errors;
  const {order, qty} = result.answer;
  const errors = [];
  if (!isMentioned(order, text)) errors.push('order_source');
  if (qty !== null && !isMentioned(qty, text.replace(/Z-[0-9]{4}/g, ' '))) errors.push('qty_source');
  return errors;
}

function makeControl(data, choice) {
  if (!choice) return null;
  const raw = choice === 'duplicate-qty' ? data.duplicate_raw
    : JSON.stringify(choice === 'qty-type' ? data.typed_answer : data.answer);
  return {case: data.case, raw};
}

function rawRecord(records, model, ticketId, control) {
  if (model === 'compact' && control && control.case === ticketId) return control.raw;
  const raw = records[model][ticketId];
  if (typeof raw !== 'string') throw Error('Нет записи для ' + model + ' / ' + ticketId);
  return raw;
}

function processTicket(ticket, mode, gate, budget, tariffs, records, control) {
  const calls = [];
  let cost = 0, output = null, reason = 'budget_initial', gateErrors = [];
  function invoke(model) {
    calls.push(model);
    cost += tariffs[model];
    return inspectFields(rawRecord(records, model, ticket.id, control));
  }
  const firstModel = mode === 'cascade' ? 'compact' : mode;
  if (tariffs[firstModel] <= budget) {
    const first = invoke(firstModel);
    output = first.answer;
    reason = 'direct';
    if (mode === 'cascade') {
      gateErrors = checkGate(first, gate, ticket.text);
      if (!gateErrors.length) reason = 'accepted';
      else if (cost + tariffs.large <= budget) {
        output = invoke('large').answer;
        reason = 'fallback';
      } else {
        output = null;
        reason = 'budget_fallback';
      }
    }
  }
  return {id:ticket.id, calls, cost, output, reason, gate_errors:gateErrors};
}

function score(row, gold) {
  const answer = row.output;
  const correct = !!answer && answer.order === gold.order && answer.action === gold.action && answer.qty === gold.qty;
  let status = correct ? 'correct' : 'wrong';
  if (!answer) status = row.reason.startsWith('budget_') ? 'withheld' : 'invalid';
  return {...row, status, correct};
}

function summarize(rows) {
  const totals = {total:rows.length, correct:0, wrong:0, invalid:0, withheld:0,
    calls:0, large_calls:0, escalations:0, cost:0};
  for (const row of rows) {
    totals[row.status]++;
    totals.cost += row.cost;
    totals.calls += row.calls.length;
    totals.large_calls += row.calls.filter(model => model === 'large').length;
    if (row.reason === 'fallback') totals.escalations++;
  }
  totals.per_correct = totals.correct ? {cost:totals.cost, correct:totals.correct} : null;
  return totals;
}

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function panel(mode) {
  const section = element('section', undefined, 'panel');
  section.dataset.mode = mode;
  section.append(element('h3', modes[mode]));
  return section;
}

function addStat(list, label, value, key) {
  const group = element('div'), stat = element('dd', value);
  stat.dataset.stat = key;
  group.append(element('dt', label), stat);
  list.append(group);
}

const display = new Intl.NumberFormat('ru-RU', {maximumFractionDigits:2});
function summaryPanel(mode, s) {
  const node = panel(mode);
  const value = s.correct ? display.format(s.cost / s.correct) + ' ед.' : 'Не определена';
  node.append(element('p', value, 'price'), element('p', 'Стоимость одного верного разбора', 'hint'));
  const formula = s.correct ? s.cost + ' ÷ ' + s.correct : 'Затрачено ' + s.cost + ' ед., верных разборов нет';
  node.append(element('p', formula, 'formula'));
  const list = element('dl', undefined, 'facts');
  addStat(list, 'Верно разобрано', s.correct + ' из ' + s.total, 'correct');
  addStat(list, 'Разошлись с эталоном', s.wrong, 'wrong');
  addStat(list, 'Нарушен формат ответа', s.invalid, 'invalid');
  addStat(list, 'Без разбора из-за лимита', s.withheld, 'withheld');
  addStat(list, 'Компактных / дорогих вызовов', (s.calls - s.large_calls) + ' / ' + s.large_calls, 'calls');
  addStat(list, 'Всего списано, ед.', s.cost, 'cost');
  node.append(list);
  return node;
}

function tracePanel(row, mode, records, tariffs, control) {
  const node = panel(mode);
  node.append(element('p', statusText[row.status], 'result' + (row.correct ? '' : ' negative')),
    element('p', reasonsText[row.reason]));
  if (row.gate_errors.length) node.append(element('p', row.gate_errors.map(e => errorsText[e]).join(' · '), 'hint'));
  const calls = element('ol', undefined, 'trace');
  for (const model of row.calls) {
    const call = element('li');
    call.append(element('strong', modes[model] + ' · ' + tariffs[model] + ' ед.'));
    if (control?.case === row.id && model === 'compact') call.append(element('p', 'Контрольная подмена', 'hint'));
    call.append(element('pre', rawRecord(records, model, row.id, control)));
    calls.append(call);
  }
  if (row.calls.length) node.append(calls);
  node.append(element('p', 'Списано за это обращение — ' + row.cost + ' ед.', 'hint'));
  return node;
}

async function loadJSON(file) {
  const response = await fetch(file);
  if (!response.ok) throw Error(file + ' — HTTP ' + response.status);
  return response.json();
}

async function init() {
  const [data, records, expected, policy] = await Promise.all(['cases.json', 'records.json', 'expected.json', 'policy.json'].map(loadJSON));
  const split = byId('split'), gate = byId('gate'), budget = byId('budget');
  const selectCase = byId('caseId'), toggle = byId('control');
  const url = new URL(location.href), params = url.searchParams;
  const ticketFromLink = data.cases.find(item => item.id === params.get('case'));
  split.value = ticketFromLink?.split ?? (params.get('split') === 'dev' ? 'dev' : 'test');
  gate.value = ['schema','grounded'].includes(params.get('gate')) ? params.get('gate') : policy.gate;
  const budgets = [...new Set([0,...data.budgets])].sort((a,b) => a-b);
  for (const limit of budgets) budget.add(new Option(String(limit), String(limit)));
  budget.value = budgets.map(String).includes(params.get('budget')) ? params.get('budget') : '6';
  byId('pricing').textContent = 'Учебная цена вызова — ' + data.tariffs.compact + ' ед. для компактной модели и ' +
    data.tariffs.large + ' ед. для дорогой. Используются сохранённые ответы. На наборе настройки выбрано правило «' +
    [...gate.options].find(option => option.value === policy.gate).text + '».';
  function refreshCases(desired) {
    const cases = data.cases.filter(ticket => ticket.split === split.value);
    selectCase.replaceChildren(...cases.map(ticket => new Option(ticket.id, ticket.id)));
    selectCase.value = cases.some(ticket => ticket.id === desired) ? desired : cases[0].id;
    toggle.disabled = !cases.some(ticket => ticket.id === data.control.case);
    if (toggle.disabled) toggle.value = '';
  }
  refreshCases(ticketFromLink?.id);
  const requestedControl = params.get('control');
  if (!toggle.disabled) {
    if (['1','stale-qty'].includes(requestedControl)) toggle.value = 'stale-qty';
    if (['qty-type', 'duplicate-qty'].includes(requestedControl)) toggle.value = requestedControl;
  }

  function render(syncUrl = true) {
    const cases = data.cases.filter(ticket => ticket.split === split.value);
    const ticket = cases.find(item => item.id === selectCase.value);
    const control = makeControl(data.control, toggle.value);
    const runs = modesList.map(mode => {
      const rows = cases.map(item => score(processTicket(item,mode,gate.value,Number(budget.value),data.tariffs,records,control),expected[item.id]));
      return {mode, rows, summary:summarize(rows)};
    });
    byId('request').textContent = ticket.text;
    byId('gold').textContent = JSON.stringify(expected[ticket.id]);
    byId('summary').replaceChildren(...runs.map(run => summaryPanel(run.mode, run.summary)));
    byId('details').replaceChildren(...runs.map(run => tracePanel(run.rows.find(row => row.id === ticket.id), run.mode, records, data.tariffs, control)));
    if (syncUrl) {
      params.set('case', ticket.id);
      params.set('gate', gate.value);
      params.set('budget', budget.value);
      params.delete('split');
      if (toggle.value) params.set('control',toggle.value === 'stale-qty' ? '1' : toggle.value); else params.delete('control');
      window.history.replaceState(null, '', url);
    }
  }
  split.onchange = () => { refreshCases(); render(); };
  gate.onchange = budget.onchange = selectCase.onchange = () => render();
  toggle.onchange = () => { if (toggle.value) selectCase.value = data.control.case; render(); };
  render(false);
  byId('experiment').hidden = false;
  byId('loading').hidden = true;
}

init().catch(error => {
  const status = byId('loading'), link = element('a','Скачать пример для Python');
  link.href = 'experiment.zip';
  status.replaceChildren('Не удалось загрузить пример (' + error.message + '). ',link);
});
