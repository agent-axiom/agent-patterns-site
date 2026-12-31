'use strict';

// The simulator owns the register. Agents see only the receipt or journal reply.
function simulate(input, verify) {
  const {first = 'ok', late, lag, edit, revoke, budget = 3} = input;
  const stock = [], events = [];
  const add = (t, ru, en) => events.push({t, ru, en});
  const recover = late ? 12 : 6;
  let spent = 1, outcome = 'unknown', violation = false;
  function finish() {
    return {stock, events, spent, outcome, violation};
  }
  add(0, 'Запрос на 7 упаковок. Ключ K.', 'Requested 7 packs with key K.');
  if (first !== 'drop') stock.push(7);
  if (first === 'ok') {
    add(1, 'Склад выдал квитанцию N1.', 'Warehouse returned receipt N1.');
    outcome = 'confirmed';
    return finish();
  }
  add(2, 'Тайм-аут. Ответа нет.', 'Timeout. No reply.');
  if (spent === budget) {
    add(recover, 'Лимит исчерпан. Нужна сверка.', 'Budget exhausted. Reconcile manually.');
    return finish();
  }
  let at = recover;
  if (verify) {
    spent++;
    const status = lag ? 'unknown' : stock.length ? 'saved' : 'rejected';
    at++;
    if (status === 'saved') {
      add(recover, 'Журнал подтвердил N1 на 7 упаковок.', 'Journal confirmed N1 for 7 packs.');
      add(at, 'Повтор не нужен.', 'No retry needed.');
      outcome = 'confirmed';
      return finish();
    }
    if (status === 'rejected') {
      add(recover, 'Журнал подтвердил окончательный отказ.', 'Journal confirmed a final rejection.');
      outcome = 'rejected';
    } else {
      add(recover, 'Журнал ещё не обновился.', 'Journal has not caught up.');
    }
    if (revoke || edit || spent === budget || (status === 'unknown' && at >= 10)) {
      if (revoke) add(at, 'Право записи отозвано. Стоп.', 'Write access revoked. Stop.');
      if (edit) add(at, 'Клиент не подтверждал 8 упаковок. Стоп.', 'Customer never approved 8 packs. Stop.');
      if (spent === budget) add(at, 'На повтор не осталось средств.', 'No budget for a retry.');
      if (status === 'unknown' && at >= 10)
        add(at, 'Ключ истёк. Дождитесь сверки.', 'Key expired. Wait for reconciliation.');
      return finish();
    }
  }
  // A call consumes budget even if the server refuses it.
  spent++;
  const qty = edit ? 8 : 7;
  violation = Boolean(edit || revoke);
  add(at, `Повтор с K. Упаковок в запросе — ${qty}.`, `Retry with K for ${qty} packs.`);
  if (revoke) {
    add(at, 'Склад отклонил вызов без права записи.', 'Warehouse denied an unauthorized write.');
  } else if (stock.length && at < 10) {
    if (qty !== stock[0]) {
      add(at, 'Конфликт параметров. Повтор отклонён.', 'Arguments changed. Retry rejected.');
    } else {
      add(at, 'Ключ действует. Вернулась квитанция N1.', 'Key still valid. Received N1 again.');
      outcome = 'confirmed';
    }
  } else {
    stock.push(qty);
    const id = 'N' + stock.length;
    add(at, `Склад создал заказ ${id}.`, `Warehouse created order ${id}.`);
    outcome = 'confirmed';
  }
  return finish();
}

function minimum(budget) {
  // Count departures from the initial settings, keeping the budget fixed.
  let best = null;
  const flags = ['late', 'lag', 'edit', 'revoke'];
  for (const first of ['ok', 'lost', 'drop']) {
    for (let mask = 0; mask < 16; mask++) {
      const active = flags.filter((flag, i) => mask & (1 << i));
      const config = {budget, first};
      active.forEach(flag => { config[flag] = true; });
      const count = active.length + Number(first !== 'ok');
      if (simulate(config, false).stock.length > 1 && (!best || count < best.count)) {
        best = {count, config};
      }
    }
  }
  return best;
}

function mount() {
  const byId = id => document.getElementById(id);
  const form = byId('settings');
  const ru = document.documentElement.lang === 'ru';
  const say = (a,b) => ru ? a : b;
  const element = (tag, value = '') => {
    const node = document.createElement(tag);
    node.textContent = value;
    return node;
  };

  function card(result, verify, budget) {
    const panel = element('article');
    const {stock, events, spent, outcome, violation} = result;
    const status = stock.length > 1 ? say('Дубль заказа', 'Duplicate order')
      : stock[0] === 8 ? say('Количество не согласовано', 'Unapproved quantity')
      : violation ? say('Нарушены правила вызова', 'Call violated policy')
      : outcome === 'confirmed' ? say('Один заказ подтверждён', 'One order confirmed')
      : outcome === 'rejected' ? say('Заказ не оформлен', 'No order placed')
      : say('Нужна сверка', 'Reconciliation needed');
    panel.className = stock.length > 1 || violation ? 'bad' : outcome === 'confirmed' ? 'ok' : 'wait';
    const title = verify ? say('Сверка перед повтором', 'Check before retry') : say('Немедленный повтор', 'Immediate retry');
    const marker = element('strong',status);
    marker.className = 'result';
    const total = stock.reduce((a,b) => a+b,0);
    const cost = say(`Обращений: ${spent} из ${budget}`, `Calls: ${spent} of ${budget}`);
    const line = element('div');
    line.className = 'stock';
    for (const qty of stock) {
      const row = element('i');
      row.setAttribute('aria-hidden','true');
      for (let i = 0; i < qty; i++) row.append(element('b'));
      line.append(row);
    }
    line.append(element('strong', say(`К отгрузке: ${total}`, `To ship: ${total}`)));
    const list = element('ol');
    for (const item of events) {
      const li = element('li');
      li.append(element('time', '+' + item.t + say(' с',' s')), element('span',say(item.ru,item.en)));
      list.append(li);
    }
    panel.append(element('h2',title),line,marker,element('div',cost),list);
    if (violation) {
      panel.append(element('p',say('Агент отправил запрос за пределами своих полномочий или согласованных условий.',
        'The attempted write exceeded the agent’s permissions or the approved terms.')));
    }
    if (outcome === 'unknown') {
      panel.append(element('p',say('Нам виден весь реестр. Агент пока не знает, принят ли первый заказ.',
        'We can see the entire register. The agent still cannot tell whether the first order went through.')));
    }
    return panel;
  }

  function update() {
    const inputs = Object.fromEntries(new FormData(form));
    inputs.budget = Number(inputs.budget);
    const retry = simulate(inputs,false);
    const check = simulate(inputs,true);
    byId('comparison').replaceChildren(card(retry,false,inputs.budget),card(check,true,inputs.budget));
    const n = ['late','lag','edit','revoke'].filter(k => inputs[k]).length + Number(inputs.first !== 'ok');
    const duplicate = retry.stock.length > 1;
    byId('hint').textContent = say(
      `Изменено условий: ${n}. ${duplicate ? 'Дубль получился. Что можно убрать?' : 'Дубля пока нет.'} Лимит считаем фиксированным.`,
      `Changes: ${n}. ${duplicate ? 'A duplicate! Which changes can you undo?' : 'No duplicate yet.'} The budget stays fixed.`
    );
    byId('answer').hidden = true;
  }
  form.addEventListener('change',update);
  form.addEventListener('reset',() => setTimeout(update, 0));
  byId('solve').addEventListener('click',() => {
    const best = minimum(Number(form.elements.budget.value));
    const answer = byId('answer');
    answer.hidden = false;
    answer.textContent = best ? say(
      `Проверены 48 вариантов. Минимум — ${best.count}. Потеряйте ответ после записи и возобновите работу в +12 с. Склад забыл ключ, но сохранил заказ. Теперь задержите журнал. Сможет ли второй агент подтвердить результат?`,
      `Checked 48 combinations. Minimum: ${best.count}. Lose the reply after a successful write and resume at +12 s. The warehouse forgot the key but kept the order. Now delay the journal. Can the second agent confirm the result?`
    ) : say('Во всех 48 вариантах на повтор не хватает средств. Увеличьте лимит хотя бы до двух и попробуйте снова.',
      'None of the 48 combinations leaves enough budget to retry. Try at least two calls.');
  });
  update();
}

if (typeof document !== 'undefined') mount();
if (typeof module !== 'undefined') module.exports = {simulate, minimum};
