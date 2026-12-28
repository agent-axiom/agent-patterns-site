export function ordering(a, b, fields) {
  for (const key of fields) {
    if (a[key] !== b[key]) return a[key] < b[key] ? -1 : 1;
  }
  return 0;
}
function visible(events, order, asOf) {
  return events.filter(e => e.client === order.client && e.recorded_at <= asOf)
    .sort((a,b) => ordering(a,b,['recorded_at','id']));
}

const get = id => document.getElementById(id);
const t = (ru, en) => document.documentElement.lang === 'ru' ? ru : en;
const present = value => typeof value === 'string' && value.trim() !== '';

function resolveOrder(data, probe) {
  if (!present(probe?.client) || !present(probe.order)) {
    return {error:t('В сценарии не указан клиент или номер заказа.',
      'The scenario is missing a customer ID or an order number.')};
  }
  if (!Array.isArray(data.orders) || !Array.isArray(data.clients)) {
    return {error:t('В учебных данных отсутствует список заказов или клиентов.',
      'The example data is missing the list of orders or customers.')};
  }
  const matches = data.orders.filter(o => o?.client === probe.client && o.id === probe.order);
  if (!matches.length) {
    return {error:t('У этого клиента нет заказа с таким номером.',
      'No order with that number was found for this customer.')};
  }
  if (matches.length > 1) {
    return {error:t('У этого клиента найдено несколько заказов с таким номером.',
      'More than one order has that number for this customer.')};
  }
  const [order] = matches;
  const clients = data.clients.filter(c => c?.id === order.client);
  if (clients.length !== 1 || !present(clients[0].name)) {
    return {error:t('Не удалось однозначно определить клиента заказа.',
      'The order could not be linked to a single customer.')};
  }
  if (!present(order.date) || !present(probe.as_of)) {
    return {error:t('Не указана дата заказа или дата ответа.',
      'The order date or the answer date is missing.')};
  }
  return {order, client:clients[0]};
}

export async function loadScenarios() {
  const backdated = new URLSearchParams(location.search).get('example') === 'backdated';
  const response = await fetch(backdated ? 'backdated.json' : 'data.json');
  if (!response.ok) throw Error('HTTP ' + response.status);
  if (backdated) {
    get('miswrite').closest('label').hidden = true;
    get('back').href = './#backdated';
  }
  return response.json();
}

export function bindScenarios(data, render) {
  const chooser = get('caseId');
  function select(probe, key) {
    const {order, client, error} = resolveOrder(data, probe);
    if (error) {
      chooser.value = probe?.id ?? '';
      get('comparison').hidden = true;
      get('ledger').open = false;
      for (const node of document.querySelectorAll('#facts, .result, #sources, #count, #update')) {
        node.replaceChildren();
      }
      get('error').textContent = error;
      get('error').hidden = false;
      return;
    }
    const originals = visible(data.events, order, probe.as_of);
    if (key && !originals.some(e => probe.id+'-'+e.id === key)) return;
    chooser.value = probe.id;
    get('error').hidden = true;
    get('error').textContent = '';
    get('comparison').hidden = false;
    render(probe, order, client, originals);
    if (key) {
      const row = get(key);
      get('ledger').open = true;
      row.focus({preventScroll:true});
      row.scrollIntoView({block:'start'});
    }
  }
  function refresh() {
    select(data.probes.find(p => p.id === chooser.value));
  }
  function openSource() {
    let key;
    try { key = decodeURIComponent(location.hash.slice(1)); } catch { return; }
    const probe = data.probes.find(p => key.startsWith(p.id+'-'));
    if (probe) select(probe, key);
  }

  chooser.addEventListener('change', () => {
    if (location.hash) history.replaceState(null, '', location.pathname+location.search);
    refresh();
  });
  get('miswrite').addEventListener('change', refresh);
  document.addEventListener('click', event => {
    if (event.target.closest('a.source')) get('ledger').open = true;
  });
  window.addEventListener('hashchange', openSource);
  get('experiment').hidden = false;
  // Resolve a deep link before reading the default scenario's messages.
  chooser.value = '';
  openSource();
  if (!chooser.value) {
    chooser.value = data.probes.some(p => p.id === 'B2') ? 'B2' : 'P5';
    refresh();
  }
  get('loading').hidden = true;
}
