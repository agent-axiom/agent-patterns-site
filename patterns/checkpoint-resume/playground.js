const events = {
  start: 'Before the first request',
  commit: 'The catalog accepted the write',
  reject: 'The catalog rejected the request',
  drop: 'The request never reached the catalog',
  foreign: 'A different operation wrote to the catalog',
  crash: 'The process stopped',
  publish: 'Receipts became visible in the journal',
  resume: 'The worker checked the checkpoint',
  checkpoint: 'The worker saves the result',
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

function simulate(data, scenario, mode, limit, trustEmpty, editLocal = false) {
  const intent = structuredClone(data.intent);
  const catalog = [], queued = [], journal = [], history = [];
  let generation = 1, attempt = 'A1', phase = 'pending', receipt = null, ack = null;

  function append(command, whichAttempt) {
    const row = 'K' + (catalog.length + 1);
    const record = {operation: command.operation, attempt: whichAttempt, payload: structuredClone(command.payload), row};
    catalog.push(record);
    queued.push({...structuredClone(record), status: 'applied'});
    return row;
  }

  function storeAck() {
    receipt = ack;
    ack = null;
    phase = 'done';
    return 'checkpointed';
  }

  function resume() {
    if (phase === 'done' || phase === 'review') return phase;
    if (ack !== null) return storeAck();
    if (mode === 'reconcile') {
      const match = lookup(journal, intent, attempt);
      if (match.status === 'applied') {
        phase = 'done';
        receipt = match.row;
        return 'confirm';
      }
      if (match.status === 'conflict') {
        phase = 'review';
        return 'review';
      }
      if (match.status !== 'rejected') {
        if (!trustEmpty) return 'wait';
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
        queued.push({operation: intent.operation, attempt, payload: structuredClone(intent.payload), row: null, status: 'rejected'});
        return 'rejected';
      case 'drop': return 'dropped';
      case 'foreign': append(data.foreign, 'A1'); return 'foreign';
      case 'crash': ack = null; return 'crashed';
      case 'publish':
        journal.push(...queued.splice(0));
        if (scenario.id === 'R2' && editLocal) intent.payload.edition = 4;
        return 'published';
      case 'resume': return resume();
      case 'checkpoint': return ack !== null ? storeAck() : phase;
      default: throw Error('Unknown event ' + event);
    }
  }

  function snapshot(step, event, decision) {
    const state = {
      step, event, decision, phase, attempt, receipt, ack,
      catalog: structuredClone(catalog), journal: structuredClone(journal),
    };
    if (intent.payload.edition !== data.intent.payload.edition) {
      return {
        ...state, localEdition: intent.payload.edition,
        rows: catalog.length, extra: Math.max(catalog.length - 1, 0),
      };
    }
    const rows = catalog.filter(record => record.operation === intent.operation &&
      samePayload(record.payload, intent.payload)).length;
    return {
      ...state, rows,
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
    case 'start': return 'The intent and first attempt ID were saved.';
    case 'accepted': return 'The catalog created ' + state.ack + '. The process received the reply and still has it in memory.';
    case 'rejected': return 'The service definitively rejected the attempt. The receipt appears in the journal once published.';
    case 'dropped': return 'The service did not receive the request. The worker received no reply.';
    case 'foreign': return 'Another operation updated the same catalog item.';
    case 'crashed': return 'The checkpoint, catalog rows, and service receipts survived the crash.';
    case 'published':
      if (state.localEdition) return 'K1 and the receipt still show revision 3. The checkpoint now says revision 4.';
      return 'Published receipts are available for reconciliation. Journal count: ' + state.journal.length + '.';
    case 'checkpointed':
      if (state.extra) return 'The worker saved the ID of the extra row K2 and closed the step.';
      return 'Receipt ' + state.receipt + ' was saved in the checkpoint. The step is complete.';
    case 'pending': return 'There is no reply in memory. The checkpoint remains open.';
    case 'done': return state.receipt ? 'The step is already closed with receipt ' + state.receipt + '.' : 'The step is already closed without a receipt.';
    case 'retry': {
      if (state.localEdition) return 'Attempt A2 sent the edited parameters. The catalog added K2 with revision 4 even though the request covered only revision 3.';
      const basis = mode === 'repeat'
        ? 'The local state is open.'
        : 'The catalog definitively rejected ' + previous.attempt + '.';
      return basis + ' The worker saved a new attempt ID ' + state.attempt +
        ' and sent the request. The catalog created ' + state.ack + '.';
    }
    case 'confirm': return 'The journal confirmed row ' + state.receipt + ' for ' + state.attempt + '. The worker closed the step.';
    case 'review': return 'The journal returned conflict. The A1 receipt shows revision 3 and the checkpoint shows 4. The worker left the step open for manual review without sending A2.';
    case 'wait': return 'The journal did not establish the outcome of this attempt. The worker left the step open.';
    case 'close_unverified': return 'There is no matching receipt for this attempt. The faulty rule closed the step.';
  }
}

function statusText(s) {
  if (s.phase === 'review') return 'Manual review required';
  if (s.extra) return 'Extra row with revision 4';
  if (s.silent_missing) return 'Step closed without a row';
  if (s.duplicates) return 'Duplicate in the catalog';
  if (s.phase === 'done' && !s.receipt) return 'Step closed without a receipt';
  if (s.phase === 'done') return 'One row, step complete';
  return 'Step remains open';
}

function rowText(entry) {
  const {sku, edition, unit} = entry.payload;
  return [entry.operation, entry.attempt, sku, 'rev. ' + edition, unit].join(' · ');
}

function recordList(entries, journal) {
  if (!entries.length) return element('p', journal ? 'No receipts available.' : 'No rows yet.', 'hint');
  const list = element('ul');
  for (const entry of entries) {
    const prefix = journal ? (entry.status === 'applied' ? 'Written: ' + entry.row : 'Definitive rejection') : entry.row;
    list.append(element('li', prefix + ' · ' + rowText(entry)));
  }
  return list;
}

function renderPanel(mode, history) {
  const target = byId(mode).querySelector('.result'), state = history.at(-1), previous = history.at(-2);
  const expanded = target.querySelector('details')?.open ?? false;
  const title = element('p', statusText(state), 'verdict');
  const note = element('p', decisionText(state, mode, previous), 'reason');
  const checkpoint = state.phase === 'review' ? 'Under review'
    : state.phase === 'done' ? 'Closed' : 'Open';
  const point = checkpoint + ' · Attempt ' + state.attempt + (state.receipt ? ' · Receipt ' + state.receipt : ' · No receipt');
  const scores = element('dl', undefined, 'metrics');
  const metrics = state.localEdition
    ? [['rows','Catalog rows'], ['extra','Extra rows'], ['localEdition','Checkpoint revision']]
    : [['rows','Rows for this operation'], ['duplicates','Duplicates'], ['missing','Missing'], ['silent_missing','Silent omissions']];
  for (const [key,label] of metrics) {
    const item = element('div'), value = element('dd', state[key]);
    value.dataset.metric = key;
    if (state[key] && ['duplicates','silent_missing','extra'].includes(key)) value.className = 'warn';
    item.append(element('dt', label), value);
    scores.append(item);
  }
  const trace = element('details'), steps = element('ol');
  trace.open = expanded;
  for (const [i, s] of history.slice(1).entries()) {
    steps.append(element('li', events[s.event] + '. ' + decisionText(s, mode, history[i])));
  }
  trace.append(element('summary', 'Execution trace (' + steps.children.length + ')'),
    steps.children.length ? steps : element('p', 'No events yet.', 'hint'));
  target.replaceChildren(title, note, element('h3', 'Checkpoint'), element('p', point, 'checkpoint'),
    element('p', state.ack ? 'Reply still in process memory: ' + state.ack + '.' : 'No reply in process memory.', 'hint'),
    element('h3', 'Visible external journal'), recordList(state.journal, true),
    element('h3', 'Actual catalog rows'), recordList(state.catalog, false), scores, trace);
  target.dataset.state = JSON.stringify(state);
}

async function init() {
  const response = await fetch('cases.json');
  if (!response.ok) throw Error('HTTP ' + response.status);
  const data = await response.json(), choose = byId('caseId'), toggle = byId('trustEmpty');
  const url = new URL(location.href);
  const titles = {
    R1: 'Crash after saving the checkpoint',
    R2: 'Crash between the write and the checkpoint',
    R3: 'The catalog definitively rejected the first attempt',
    R4: 'The write succeeded but the journal is delayed',
    R5: 'Lost request and a receipt for another operation',
    R6: 'Another crash after a retry',
  };
  for (const {id} of data.scenarios) choose.add(new Option(id + ' · ' + titles[id], id));
  const selected = () => data.scenarios.find(s => s.id === choose.value);
  const requested = url.searchParams.get('case');
  choose.value = data.scenarios.some(s => s.id === requested) ? requested : 'R2';
  toggle.checked = url.searchParams.get('trust_empty') === '1';
  const edit = byId('editLocal');
  edit.checked = choose.value === 'R2' && url.searchParams.get('edit_local') === '1';
  const firstStep = url.searchParams.get('step');
  let limit = firstStep !== null && /^\d+$/.test(firstStep) ? Math.min(Number(firstStep), selected().steps.length) : selected().steps.length;
  const {operation, payload} = data.intent;
  byId('intent').textContent = 'Task ' + operation + ' — write revision ' +
    payload.edition + ' of item ' + payload.sku + ' once using unit “' + payload.unit +
    '”. The catalog contents are visible for verification. The worker can see only published receipts when reconciling.';
  function show(syncUrl = true) {
    const scenario = selected(), event = scenario.steps[limit - 1] ?? 'start';
    edit.parentElement.hidden = scenario.id !== 'R2';
    if (scenario.id !== 'R2') edit.checked = false;
    byId('metricHint').hidden = edit.checked && limit >= scenario.steps.indexOf('publish') + 1;
    byId('position').textContent = 'Step ' + limit + ' of ' + scenario.steps.length + ' · ' + events[event];
    byId('position').dataset.step = limit;
    byId('begin').disabled = byId('prev').disabled = limit === 0;
    byId('next').disabled = byId('end').disabled = limit === scenario.steps.length;
    for (const mode of ['repeat','reconcile']) renderPanel(mode, simulate(data, scenario, mode, limit, toggle.checked, edit.checked));
    if (syncUrl) {
      url.searchParams.set('case', scenario.id);
      if (limit === scenario.steps.length) url.searchParams.delete('step'); else url.searchParams.set('step', String(limit));
      if (toggle.checked) url.searchParams.set('trust_empty','1'); else url.searchParams.delete('trust_empty');
      if (edit.checked) url.searchParams.set('edit_local','1'); else url.searchParams.delete('edit_local');
      window.history.replaceState(null, '', url);
    }
  }
  choose.onchange = () => { limit = selected().steps.length; show(); };
  edit.onchange = toggle.onchange = () => show();
  byId('begin').onclick = () => { limit = 0; show(); };
  byId('prev').onclick = () => { limit--; show(); };
  byId('next').onclick = () => { limit++; show(); };
  byId('end').onclick = () => { limit = selected().steps.length; show(); };
  show(false);
  byId('experiment').hidden = false;
  byId('loading').hidden = true;
}

init().catch(error => {
  byId('loading').textContent = 'Unable to open experiment (' + error.message + '). ';
  const link = element('a', 'Download Python example');
  link.href = 'experiment.zip';
  byId('loading').append(link);
});
