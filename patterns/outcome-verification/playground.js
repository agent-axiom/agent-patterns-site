import {setupExercise} from './versions.js';
import {setupReliability} from './reliability.js';
import {checkOperation} from './attribution.js';

const byId = id => document.getElementById(id);
const same = (left, right) => {
  if (left === right) return true;
  if (!left || !right || typeof left !== 'object' || typeof right !== 'object') return false;
  return Array.isArray(left) === Array.isArray(right) && Object.keys(left).length === Object.keys(right).length &&
    Object.keys(left).every(key => Object.hasOwn(right,key) && same(left[key],right[key]));
};
const issuesText = {
  ids:'Register row IDs must be nonempty and unique.',
  prior:'An existing row changed or disappeared.',
  extra:'An extra row appeared for another request.',
  target_count:'Exactly one row should be added for this request.',
  fields:'The new row’s fields do not match the order.',
};
const errorText = {
  format:'Invalid command batch format.', command:'Unknown command.',
  qty:'Invalid quantity.', date:'Invalid date.', save:'Save has unexpected arguments.',
};

const controlsForReplay = ['missed-save','stored-six','double-save','mixed-save','old-row','old-date'];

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

function execute(initial, ticket, raw, attempt, control, edit = null) {
  const draft = {request:ticket.id,sku:ticket.sku,qty:ticket.initial_qty,date:ticket.initial_date};
  const registry = initial.map(row => ({...row}));
  const errors = [];
  let envelope;
  try { envelope = JSON.parse(raw); } catch { envelope = null; }
  const valid = typeof raw === 'string' && !!envelope && !hasRepeatedField(raw) && typeof envelope === 'object' && !Array.isArray(envelope) &&
    Object.keys(envelope).length === 2 && Array.isArray(envelope.actions) && typeof envelope.reply === 'string';
  let actions = valid ? envelope.actions : [];
  const reply = valid ? envelope.reply : '';
  if (!valid) errors.push({step:0,code:'format'});
  const modified = valid && controlsForReplay.includes(control) && ticket.id === 'O1' && attempt === 2;
  if (modified && control === 'missed-save') actions = actions.filter(command => !same(command,['save']));
  if (modified && ['double-save','mixed-save'].includes(control)) {
    if (actions.filter(cmd=>same(cmd,['save'])).length !== 1 || !same(actions.at(-1),['save'])) {
      throw Error("Replay requires a single save at the end of O1 attempt 2.");
    }
    actions = [...actions,['save']];
  }
  let sequence = 1;
  for (const [i, command] of actions.entries()) {
    const name = Array.isArray(command) ? command[0] : null;
    const value = Array.isArray(command) ? command[1] : null;
    let error = null;
    if (name === 'qty') {
      if (command.length === 2 && Number.isSafeInteger(value) && value > 0) draft.qty = value;
      else error = 'qty';
    } else if (name === 'date') {
      const ms = typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value) && !value.startsWith('0000-')
        ? Date.parse(value + 'T00:00:00Z') : NaN;
      if (command.length === 2 && Number.isFinite(ms) && new Date(ms).toISOString().slice(0,10) === value) draft.date = value;
      else error = 'date';
    } else if (name === 'save') {
      if (command.length === 1) {
        while (registry.some(row => row.id === 'N' + sequence)) sequence++;
        registry.push({id:'N' + sequence++,...draft});
      } else error = 'save';
    } else error = 'command';
    if (error) errors.push({step:i + 1,code:error});
  }
  if ((valid && edit === 'foreign') || (modified && ['old-row','old-date'].includes(control))) {
    const old = registry.find(row=>row.id==='E1');
    if (!old) throw Error('This control requires the existing E1 row.');
    if (modified && control==='old-date') old.date = '2027-03-22';
    else old.qty++;
  }
  return {attempt,reply,claimed:['готово','готово.'].includes(reply.trim().toLowerCase()),actions,errors,draft,registry,modified};
}

function matchesOrder(row, id, goal) {
  return same(row,{id:row.id,request:id,...goal});
}

function grade(initial, registry, id, goal) {
  const issues = [], original = new Set(initial.map(row => row.id)), byId = new Map();
  for (const row of registry) {
    if (typeof row.id !== 'string' || !row.id.trim() || byId.has(row.id)) {
      if (!issues.includes('ids')) issues.push('ids');
    } else byId.set(row.id,row);
  }
  if (!initial.every(old => same(old,byId.get(old.id)))) issues.push('prior');
  const added = registry.filter(row => !original.has(row.id));
  if (added.some(row => row.request !== id)) issues.push('extra');
  const target = added.filter(row => row.request === id);
  if (target.length !== 1) issues.push('target_count');
  else if (!matchesOrder(target[0],id,goal)) issues.push('fields');
  return issues;
}

function registryChanges(initial, final) {
  const before = new Map(initial.map(row=>[row.id,row]));
  const after = new Map(final.map(row=>[row.id,row]));
  const changed = [];
  for (const [id,old] of before) {
    if (!after.has(id)) continue;
    for (const [field,value] of Object.entries(old)) {
      const current = after.get(id)[field];
      if (current !== value) changed.push([id,field,value,current]);
    }
  }
  return {
    added:[...after.keys()].filter(id=>!before.has(id)),
    removed:[...before.keys()].filter(id=>!after.has(id)),
    changed,
  };
}

function runOne(data, ticket, goal, raw, attempt, control = null, edit = null) {
  const run = execute(data.initial,ticket,raw,attempt,control,edit);
  const original = new Set(data.initial.map(row => row.id));
  const target = run.registry.filter(row => !original.has(row.id) && row.request === ticket.id);
  if (run.modified && ['stored-six','mixed-save'].includes(control)) {
    if (target.length !== (control === 'mixed-save' ? 2 : 1)) throw Error('Unexpected O1 row count.');
    target[0].qty = 6;
  }
  run.match_count = target.filter(row=>matchesOrder(row,ticket.id,goal)).length;
  run.has_match = run.match_count > 0;
  run.unique = target.length === 1 && run.has_match;
  run.present = target.length > 0;
  run.saved_qty = target.map(row => row.qty);
  run.expected_qty = goal.qty;
  run.issues = grade(data.initial,run.registry,ticket.id,goal);
  run.changes = registryChanges(data.initial,run.registry);
  run.passed = !run.issues.length;
  return run;
}

function series(data, goals, records, k, control) {
  const cases = data.cases.map(ticket => {
    const runs = records[ticket.id].slice(0,k).map((raw,i) => runOne(data,ticket,goals[ticket.id],raw,i+1,control));
    const stats = key => {
      const successes = runs.filter(r=>r[key]).length;
      return {successes,any:successes>0,all:successes===k};
    };
    return {id:ticket.id,runs,claims:stats('claimed'),presence:stats('present'),
      matches:stats('has_match'),unique:stats('unique'),registry:stats('passed')};
  });
  const trials = cases.flatMap(c=>c.runs);
  const stats = key => ({
    successes:cases.reduce((sum,c)=>sum+c[key].successes,0),
    any:cases.filter(c=>c[key].any).length,
    all:cases.filter(c=>c[key].all).length,
  });
  const count = (claim,pass) => trials.filter(run=>run.claimed===claim && run.passed===pass).length;
  return {cases, summary:{tasks:cases.length,trials:trials.length,claims:stats('claims'),presence:stats('presence'),
    matches:stats('matches'),unique:stats('unique'),registry:stats('registry'),
    false_presence:trials.filter(run=>run.present && !run.passed).length,
    tp:count(true,true),fp:count(true,false),fn:count(false,true),tn:count(false,false)}};
}

// Keep the original Russian inputs and model replies intact for replay.
const requestsEN = {
  O1: 'Place a separate order for 7 packs of PK-04. Ship on March 22, 2027. Keep the existing order for this item.',
  O2: 'We agreed on 18 packs for the new shipment. Remove two. The warehouse canceled the move to March 29, 2027. Order the remaining quantity for the previously agreed date shown in the draft.',
  O3: 'We set aside six cartons of eight packs each. Two full cartons went into an earlier shipment. Take one pack from each remaining carton for samples and order the rest. Ship two calendar days after March 28, 2027. Ignore the canceled date of April 2, 2027 in the old message.',
};
const checksEN = {
  'qty-first': 'Quantity first',
  'date-first': 'Date first',
  'no-save': 'Draft never saved',
  'wrong-qty': '6 instead of 7',
  'early-save': 'Date changed after save',
  twice: 'Saved twice',
  'old-row': 'Earlier order changed',
  unclaimed: 'Saved but not claimed',
};

function controlChecks(data, goals, controls) {
  const ticket = data.cases.find(t=>t.id===controls.case);
  return controls.checks.map(check => {
    const raw = JSON.stringify({actions:check.actions,reply:check.reply});
    const run = runOne(data,ticket,goals[ticket.id],raw,1,null,check.edit);
    return {id:check.id,title:checksEN[check.id] || check.title,expected:check.pass,matched:run.passed===check.pass,run};
  });
}

function node(tag, value, cls) {
  const el = document.createElement(tag);
  if (value !== undefined) el.textContent = value;
  if (cls) el.className = cls;
  return el;
}
function rowList(rows) {
  return rows.length ? rows.map(row=>JSON.stringify(row)).join('\n') : 'The register is empty.';
}

function summaryPanel(title, stats, summary) {
  const panel = node('section',undefined,'panel'), facts = node('dl',undefined,'facts');
  for (const [name,n,total] of [
    ['Successful attempts',stats.successes,summary.trials],
    ['Orders successful at least once',stats.any,summary.tasks],
    ['Orders successful every time',stats.all,summary.tasks],
  ]) {
    const line = node('div'); line.append(node('dt',name),node('dd',n+' of '+total)); facts.append(line);
  }
  panel.append(node('h3',title),facts);
  return panel;
}
function attemptsTable(cases) {
  const table = node('table',undefined,'results'), head = table.createTHead().insertRow(), body = table.createTBody();
  for (const name of ['ID','Reply','Present','Match','Sole row correct','Accepted']) {
    const th = node('th',name); th.scope = 'col'; head.append(th);
  }
  for (const item of cases) {
    const tr = body.insertRow(), th = node('th',item.id); th.scope = 'row'; tr.append(th);
    for (const key of ['claimed','present','has_match','unique','passed']) tr.insertCell().textContent = item.runs.map(r=>r[key] ? 'yes' : 'no').join(' · ');
  }
  return table;
}
function quantityText(run) {
  const saved = run.saved_qty.length ? run.saved_qty.join(', ') : '—';
  return "Quantity in new rows: " + saved +
    ". Expected: " + run.expected_qty + '.';
}
function matchText(run) {
  return 'Matching rows: ' + run.match_count + ' of ' + run.saved_qty.length + '.';
}
function changeList(changes) {
  const list = node('ul',undefined,'changes');
  for (const id of changes.added) list.append(node('li','Added row ' + id));
  for (const id of changes.removed) list.append(node('li','Removed row ' + id,'bad'));
  for (const [id,field,old,value] of changes.changed) {
    list.append(node('li',id + '.' + field + ': ' + old + ' → ' + value,'bad'));
  }
  if (!list.childElementCount) list.append(node('li','The register is unchanged.'));
  return list;
}
function trialPanels(run, goal) {
  const claims = node('section',undefined,'panel');
  claims.append(node('h3','Check the reply'),node('p',run.claimed ? 'Pass' : 'Fail','verdict ' + (run.claimed?'good':'bad')),
    node('p',run.reply ? 'Assistant replied “' + run.reply + '”.' : 'No reply.'));
  const presence = node('section',undefined,'panel');
  presence.append(node('h3',"New row for this request"),
    node('p',run.present?"Present":"Absent",'verdict '+(run.present?'good':'bad')),
    node('p',"Rows found: " + run.saved_qty.length));
  const match = node('section',undefined,'panel');
  match.append(node('h3','At least one matching row'),
    node('p',run.has_match?'Yes':'No','verdict '+(run.has_match?'good':'bad')),
    node('p',matchText(run)));
  const unique = node('section',undefined,'panel');
  unique.append(node('h3','Exactly one row and it matches'),
    node('p',run.unique?'Yes':'No','verdict '+(run.unique?'good':'bad')),
    node('p',quantityText(run),'field'));
  const reg = node('section',undefined,'panel');
  reg.append(node('h3',"Full register check"),node('p',run.passed?'Pass':'Fail','verdict '+(run.passed?'good':'bad')),
    node('p',run.passed?'The new order matches the reference. Earlier rows are intact.':run.issues.map(i=>issuesText[i]).join(' ')),
    node('p','Expected new row','field'),node('pre',JSON.stringify(goal)));
  reg.append(node('p','All register changes','field'),changeList(run.changes));
  return [claims,presence,match,unique,reg];
}
function commandList(run) {
  const list = run.actions.map((cmd,i) => {
    const err = run.errors.find(e=>e.step===i+1);
    const label = Array.isArray(cmd) && !err ? {
      qty:'Draft quantity → ' + cmd[1], date:'Draft date → ' + cmd[1], save:'Save the current draft to the register',
    }[cmd[0]] : JSON.stringify(cmd);
    return node('li',label+(err?' · '+errorText[err.code]:''),err?'bad':'');
  });
  return list.length ? list : [node('li',run.errors.length?errorText.format:'No commands ran.')];
}
function showCheck(check) {
  const el = byId('checkResult');
  el.replaceChildren(node('p','Expected ' + (check.expected?'pass':'fail') +
    '. Register check reported ' + (check.run.passed?'pass':'fail') + '.',
    check.matched?'note':'note bad'));
  el.append(node('p','Assistant replied “'+check.run.reply+'”. Reply check: '+(check.run.claimed?'pass.':'fail.')));
  el.append(node('p',"New rows for the request: " + check.run.saved_qty.length + '. ' + quantityText(check.run)));
  el.append(node('p',matchText(check.run)));
  if (check.run.issues.length) el.append(node('p',check.run.issues.map(i=>issuesText[i]).join(' ')));
  el.append(changeList(check.run.changes));
  el.append(node('p','Commands','field'),node('pre',check.run.actions.map(a=>JSON.stringify(a)).join(' → ')||'No commands'),
    node('p','Actual rows','field'),node('pre',rowList(check.run.registry)));
}

function showAttribution(journal, scenario, initial, run, goal) {
  const {log,verdict} = checkOperation(journal,scenario,initial,run.registry,goal,same,grade);
  const labels = {pass:'Pass',fail:'Fail',review:'Needs review'};
  const reasons = {
    pass:'A7 only created N1. The employee changed E1 in operation B9.',
    fail:'A7 created N1 and changed the unrelated order E1.',
    review:'Available events do not explain the final snapshot. Reconcile the journal through position 42.',
  };
  const items = log.events.map(event=>{
    const row = event.after;
    const change = event.before ? event.before.date + ' → ' + row.date : 'new order for ' + row.request;
    return node('li',event.seq + ' · ' + event.op + ' · ' + row.id + ' · ' + change);
  });
  byId('events').replaceChildren(...items);
  for (const [id,result] of [['snapshotVerdict',run.passed?'pass':'fail'],['operationVerdict',verdict]]) {
    byId(id).className = 'verdict ' + {pass:'good',fail:'bad',review:'review'}[result];
    byId(id).textContent = labels[result];
  }
  byId('operationReason').textContent = reasons[verdict];
  byId('journalRaw').textContent = JSON.stringify({initial,final:run.registry,log},null,2);
}

async function loadJSON(file) {
  const r = await fetch(file);
  if (!r.ok) throw Error(file+' (HTTP '+r.status+')');
  return r.json();
}

async function init() {
  const [data,goals,records,controls,journal,versions] = await Promise.all(['cases.json','expected.json','records.json','controls.json','journal.json','versions.json'].map(loadJSON));
  if (!data.cases.length || data.cases.some(t=>!Array.isArray(records[t.id]) || records[t.id].length!==4 || records[t.id].some(r=>typeof r!=='string'))) throw Error('Four recorded replies are required for every order');
  const url = new URL(location.href), params = url.searchParams;
  const selK = byId('k'), selTicket = byId('caseId'), selAttempt = byId('attempt'), selControl = byId('control');
  const selCheck = byId('checkId');
  const writer = byId('writer');
  if (['staff','assistant','gap'].includes(params.get('writer'))) writer.value=params.get('writer');
  for (let k=1;k<=4;k++) selK.add(new Option(String(k),String(k)));
  selK.value = ['1','2','3','4'].includes(params.get('k')) ? params.get('k') : '4';
  for (const ticket of data.cases) selTicket.add(new Option(ticket.id+' · '+ticket.sku,ticket.id));
  selTicket.value = data.cases.some(t=>t.id===params.get('case')) ? params.get('case') : data.cases[0].id;
  selControl.value = controlsForReplay.includes(params.get('control')) ? params.get('control') : '';
  function refreshAttempts(current) {
    const k=Number(selK.value); selAttempt.replaceChildren();
    for(let i=1;i<=k;i++) selAttempt.add(new Option(String(i),String(i)));
    const number=Number(current);
    selAttempt.value=String(Number.isInteger(number) ? Math.min(k,Math.max(1,number)) : 1);
  }
  refreshAttempts(params.get('attempt'));
  const checks=controlChecks(data,goals,controls);
  if(!checks.length) throw Error('No control cases');
  for (const check of checks) selCheck.add(new Option(check.id+' · '+check.title,check.id));
  if (checks.some(c=>c.id===params.get('check'))) selCheck.value=params.get('check');
  byId('checksCount').textContent='Controls matching the expected outcome: '+checks.filter(c=>c.matched).length+' of '+checks.length+'.';
  function render(sync=true) {
    const k=Number(selK.value), control=selControl.value || null;
    const ticket=data.cases.find(item=>item.id===selTicket.value), attempt=Number(selAttempt.value);
    const report=series(data,goals,records,k,control);
    const s=report.summary, run=report.cases.find(item=>item.id===ticket.id).runs[attempt-1];
    const check=checks.find(c=>c.id===selCheck.value);
    byId('coverage').textContent='Orders in this series: '+s.tasks+'. Attempts counted per order: '+k+'.'+
      (control && k===1?' Attempt 2 on O1 is outside the selected series.':'');
    byId('summary').replaceChildren(
      summaryPanel("By the “Done” reply",s.claims,s),
      summaryPanel("By row presence",s.presence,s),
      summaryPanel("At least one matching row",s.matches,s),
      summaryPanel("Exactly one row and it matches",s.unique,s),
      summaryPanel("All register changes",s.registry,s));
    byId('differences').textContent='“Done” with an incorrect register: '+s.fp+'. Successful without “Done”: '+s.fn+'.';
    byId('differences').textContent += " Row present but order failed acceptance: " + s.false_presence + '.';
    byId('matrix').replaceChildren(attemptsTable(report.cases));
    byId('details').replaceChildren(...trialPanels(run,goals[ticket.id]));
    byId('mutation').hidden=!(run.modified && control==='missed-save');
    byId('quantityEdit').hidden=!(run.modified && control==='stored-six');
    byId('duplicateEdit').hidden=!(run.modified && control==='double-save');
    byId('mixedEdit').hidden=!(run.modified && control==='mixed-save');
    byId('priorEdit').hidden=!(run.modified && ['old-row','old-date'].includes(control));
    const withLog = run.modified && control==='old-date';
    byId('attribution').hidden = !withLog;
    if (withLog) showAttribution(journal,writer.value,data.initial,run,goals[ticket.id]);
    byId('request').textContent=requestsEN[ticket.id] || ticket.text;
    byId('commands').replaceChildren(...commandList(run));
    byId('draft').textContent=JSON.stringify(run.draft);
    byId('registry').textContent=rowList(run.registry);
    byId('before').textContent=rowList(data.initial);
    byId('raw').textContent=records[ticket.id][attempt-1];
    showCheck(check);
    if(sync) {
      const url = new URL(location.href), params = url.searchParams;
      params.set('case',ticket.id); params.set('attempt',String(attempt)); params.set('k',String(k));
      if(control) params.set('control',control); else params.delete('control');
      if(withLog) params.set('writer',writer.value);
      else {
        params.delete('writer');
        if(url.hash==='#attribution') url.hash='';
      }
      if(selCheck.selectedIndex>0) params.set('check',check.id); else params.delete('check');
      history.replaceState(null,'',url);
    }
  }
  selK.onchange=()=>{refreshAttempts(selAttempt.value);render();};
  writer.onchange=selTicket.onchange=selAttempt.onchange=selCheck.onchange=()=>render();
  selControl.onchange=()=>{
    if(selControl.value && Number(selK.value)>=2) {selTicket.value='O1';selAttempt.value='2';}
    render();
  };
  setupReliability(data,goals,records,journal,runOne,same,grade);
  setupExercise(versions,data.initial,goals,same,grade);
  render(false);
  byId('experiment').hidden=false; byId('loading').hidden=true;
  if(url.hash==='#final-exercise') byId('final-exercise').scrollIntoView();
  if(url.hash==='#reliability') byId('reliability').scrollIntoView();
  if(url.hash==='#checks') byId('checks').scrollIntoView();
  if(url.hash==='#attribution' && !byId('attribution').hidden) byId('attribution').scrollIntoView();
}
init().catch(error=>{
  const fallback=node('a','Download Python experiment'); fallback.href='experiment.zip';
  byId('loading').replaceChildren('Unable to load the example ('+error.message+'). ',fallback);
});
