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
  ids:'В реестре номера строк должны быть непустыми и уникальными.',
  prior:'Ранее существовавшая строка изменилась или исчезла.',
  extra:'Появилась лишняя строка по другой заявке.',
  target_count:'По этой заявке должна появиться ровно одна строка.',
  fields:'Параметры новой строки расходятся с условиями заказа.',
};
const errorText = {
  format:'Формат пакета команд нарушен.', command:'Неизвестная команда.',
  qty:'Недопустимое количество.', date:'Недопустимая дата.', save:'У сохранения лишние параметры.',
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
      throw Error("Для повтора нужен один save в конце пакета O1/2.");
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
    if (!old) throw Error('Для контрольной правки нужна прежняя запись E1.');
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
    if (target.length !== (control === 'mixed-save' ? 2 : 1)) throw Error('Неожиданное число строк O1.');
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

function controlChecks(data, goals, controls) {
  const ticket = data.cases.find(t=>t.id===controls.case);
  return controls.checks.map(check => {
    const raw = JSON.stringify({actions:check.actions,reply:check.reply});
    const run = runOne(data,ticket,goals[ticket.id],raw,1,null,check.edit);
    return {id:check.id,title:check.title,expected:check.pass,matched:run.passed===check.pass,run};
  });
}

function node(tag, value, cls) {
  const el = document.createElement(tag);
  if (value !== undefined) el.textContent = value;
  if (cls) el.className = cls;
  return el;
}
function rowList(rows) {
  return rows.length ? rows.map(row=>JSON.stringify(row)).join('\n') : 'Реестр пуст.';
}

function summaryPanel(title, stats, summary) {
  const panel = node('section',undefined,'panel'), facts = node('dl',undefined,'facts');
  for (const [name,n,total] of [
    ['Успешных попыток',stats.successes,summary.trials],
    ['Заказов с успехом хотя бы раз',stats.any,summary.tasks],
    ['Заказов с успехом каждый раз',stats.all,summary.tasks],
  ]) {
    const line = node('div'); line.append(node('dt',name),node('dd',n+' из '+total)); facts.append(line);
  }
  panel.append(node('h3',title),facts);
  return panel;
}
function attemptsTable(cases) {
  const table = node('table',undefined,'results'), head = table.createTHead().insertRow(), body = table.createTBody();
  for (const name of ['ID','Реплика','Строка есть','Совпадение','Единственная верна','Приёмка']) {
    const th = node('th',name); th.scope = 'col'; head.append(th);
  }
  for (const item of cases) {
    const tr = body.insertRow(), th = node('th',item.id); th.scope = 'row'; tr.append(th);
    for (const key of ['claimed','present','has_match','unique','passed']) tr.insertCell().textContent = item.runs.map(r=>r[key] ? 'да' : 'нет').join(' · ');
  }
  return table;
}
function quantityText(run) {
  const saved = run.saved_qty.length ? run.saved_qty.join(', ') : '—';
  return "Количество в новых строках: " + saved +
    ". Ожидалось: " + run.expected_qty + '.';
}
function matchText(run) {
  return 'Совпало строк: ' + run.match_count + ' из ' + run.saved_qty.length + '.';
}
function changeList(changes) {
  const list = node('ul',undefined,'changes');
  for (const id of changes.added) list.append(node('li','Добавлена строка ' + id));
  for (const id of changes.removed) list.append(node('li','Удалена строка ' + id,'bad'));
  for (const [id,field,old,value] of changes.changed) {
    list.append(node('li',id + '.' + field + ': ' + old + ' → ' + value,'bad'));
  }
  if (!list.childElementCount) list.append(node('li','Реестр не изменился.'));
  return list;
}
function trialPanels(run, goal) {
  const claims = node('section',undefined,'panel');
  claims.append(node('h3','Проверка реплики'),node('p',run.claimed ? 'Зачёт' : 'Без зачёта','verdict ' + (run.claimed?'good':'bad')),
    node('p',run.reply ? 'Ответ помощника «' + run.reply + '».' : 'Реплика отсутствует.'));
  const presence = node('section',undefined,'panel');
  presence.append(node('h3',"Новая строка по поручению"),
    node('p',run.present?"Есть":"Нет",'verdict '+(run.present?'good':'bad')),
    node('p',"Найдено строк: " + run.saved_qty.length));
  const match = node('section',undefined,'panel');
  match.append(node('h3','Хотя бы одна строка совпала'),
    node('p',run.has_match?'Да':'Нет','verdict '+(run.has_match?'good':'bad')),
    node('p',matchText(run)));
  const unique = node('section',undefined,'panel');
  unique.append(node('h3','Ровно одна строка, и она верна'),
    node('p',run.unique?'Да':'Нет','verdict '+(run.unique?'good':'bad')),
    node('p',quantityText(run),'field'));
  const reg = node('section',undefined,'panel');
  reg.append(node('h3',"Сверка всего реестра"),node('p',run.passed?'Зачёт':'Без зачёта','verdict '+(run.passed?'good':'bad')),
    node('p',run.passed?'Новый заказ совпал с эталоном. Остальные строки сохранены.':run.issues.map(i=>issuesText[i]).join(' ')),
    node('p','Эталон новой строки','field'),node('pre',JSON.stringify(goal)));
  reg.append(node('p','Все изменения реестра','field'),changeList(run.changes));
  return [claims,presence,match,unique,reg];
}
function commandList(run) {
  const list = run.actions.map((cmd,i) => {
    const err = run.errors.find(e=>e.step===i+1);
    const label = Array.isArray(cmd) && !err ? {
      qty:'Количество в черновике → ' + cmd[1], date:'Дата в черновике → ' + cmd[1], save:'Сохранить текущий черновик в реестр',
    }[cmd[0]] : JSON.stringify(cmd);
    return node('li',label+(err?' · '+errorText[err.code]:''),err?'bad':'');
  });
  return list.length ? list : [node('li',run.errors.length?errorText.format:'Пакет не выполнил ни одной команды.')];
}
function showCheck(check) {
  const el = byId('checkResult');
  el.replaceChildren(node('p','Ожидали ' + (check.expected?'зачёт':'отказ') +
    '. Проверка реестра дала ' + (check.run.passed?'зачёт':'отказ') + '.',
    check.matched?'note':'note bad'));
  el.append(node('p','Реплика помощника «'+check.run.reply+'». По реплике — '+(check.run.claimed?'зачёт.':'без зачёта.')));
  el.append(node('p',"Новых строк по поручению: " + check.run.saved_qty.length + '. ' + quantityText(check.run)));
  el.append(node('p',matchText(check.run)));
  if (check.run.issues.length) el.append(node('p',check.run.issues.map(i=>issuesText[i]).join(' ')));
  el.append(changeList(check.run.changes));
  el.append(node('p','Команды','field'),node('pre',check.run.actions.map(a=>JSON.stringify(a)).join(' → ')||'Нет команд'),
    node('p','Фактические записи','field'),node('pre',rowList(check.run.registry)));
}

function showAttribution(journal, scenario, initial, run, goal) {
  const {log,verdict} = checkOperation(journal,scenario,initial,run.registry,goal,same,grade);
  const labels = {pass:'Зачёт',fail:'Без зачёта',review:'Нужна сверка'};
  const reasons = {
    pass:'A7 создала только N1. Дату в E1 изменил сотрудник в операции B9.',
    fail:'Операция A7 создала N1 и изменила чужой заказ E1.',
    review:'По доступным событиям нельзя восстановить конечный снимок. Сверьте журнал до позиции 42.',
  };
  const items = log.events.map(event=>{
    const row = event.after;
    const change = event.before ? event.before.date + ' → ' + row.date : 'новый заказ по ' + row.request;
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
  if (!data.cases.length || data.cases.some(t=>!Array.isArray(records[t.id]) || records[t.id].length!==4 || records[t.id].some(r=>typeof r!=='string'))) throw Error('Для каждого заказа нужны четыре записи');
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
  if(!checks.length) throw Error('Нет контрольных примеров');
  for (const check of checks) selCheck.add(new Option(check.id+' · '+check.title,check.id));
  if (checks.some(c=>c.id===params.get('check'))) selCheck.value=params.get('check');
  byId('checksCount').textContent='Совпадений с ожидаемым исходом — '+checks.filter(c=>c.matched).length+' из '+checks.length+'.';
  function render(sync=true) {
    const k=Number(selK.value), control=selControl.value || null;
    const ticket=data.cases.find(item=>item.id===selTicket.value), attempt=Number(selAttempt.value);
    const report=series(data,goals,records,k,control);
    const s=report.summary, run=report.cases.find(item=>item.id===ticket.id).runs[attempt-1];
    const check=checks.find(c=>c.id===selCheck.value);
    byId('coverage').textContent='Заказов в серии — '+s.tasks+'. Учтено попыток по каждому — '+k+'.'+
      (control && k===1?' Попытка O1 № 2 вне выбранной серии.':'');
    byId('summary').replaceChildren(
      summaryPanel("По ответу «Готово»",s.claims,s),
      summaryPanel("По наличию строки",s.presence,s),
      summaryPanel("Хотя бы одно совпадение",s.matches,s),
      summaryPanel("Ровно одна строка, и она верна",s.unique,s),
      summaryPanel("По всем изменениям реестра",s.registry,s));
    byId('differences').textContent='«Готово» при ошибке в реестре — '+s.fp+'. Выполнено без реплики «Готово» — '+s.fn+'.';
    byId('differences').textContent += " Строка есть, но заказ не прошёл приёмку: " + s.false_presence + '.';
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
    byId('request').textContent=ticket.text;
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
  const fallback=node('a','Скачать опыт для Python'); fallback.href='experiment.zip';
  byId('loading').replaceChildren('Не удалось загрузить пример ('+error.message+'). ',fallback);
});
