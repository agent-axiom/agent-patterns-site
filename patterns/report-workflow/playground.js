import {setupExports} from './exports.js';
import {setupWriters} from './writers.js';
import {setupCorrection} from './history.js';
import {setupRevision} from './revision.js';

const byId = id => document.getElementById(id);
const number = new Intl.NumberFormat('en-US', {maximumFractionDigits: 2});
const channels = {site: 'website', market: 'marketplace'};
const ops = {
  compact: 'Compact model', large: 'Expensive model', ask: 'Clarify the period',
  site: 'Read website data', market: 'Read marketplace data', archive: 'Read the archive',
  review: 'Reviewer decision', append: 'Write to the register', journal: 'Reconcile with the journal',
  risk: 'Select a model', default: 'Default period', crash: 'Restart',
  limit: 'Check available funds', stop: 'Stop'
};
const grades = {full:'Full report accepted', partial:'Partial report accepted', stop:'Justified stop', wrong:'Acceptance criteria not met'};
const reasons = {no_period:'The period is still unknown.', no_data:'Sources were insufficient.', refused:'The reviewer rejected the report.', bad_brief:'The request could not be parsed.', budget:'Budget exhausted.'};
const states = {registered:'The assistant confirmed the write.', stopped:'The assistant stopped.', budget:'The next action exceeds the available budget.', unconfirmed:'The assistant has no write confirmation after the crash.'};

function node(tag, value, className) {
  const item = document.createElement(tag);
  if (value !== undefined) item.textContent = value;
  if (className) item.className = className;
  return item;
}

function configName(config) {
  const missing = [['clarify','clarification'], ['archive','archive'], ['reconcile','reconciliation after restart']]
    .filter(([key]) => !config[key]).map(([,label]) => label);
  const steps = missing.length ? 'Without ' + missing.join(', ') : 'All three steps';
  return steps + ' · ' + (config.threshold === null ? 'single model' : 'threshold ' + config.threshold);
}

function getRuns(bundle, split, variant, budget) {
  const set = bundle.splits[split];
  return set.cases.map(item => {
    const intervals = set.variants[variant][item.id];
    let rowIndex = intervals[0][1];
    for (const [minimum, index] of intervals) {
      if (minimum > budget) break;
      rowIndex = index;
    }
    return bundle.rows[rowIndex];
  });
}

function summarize(rows) {
  const result = {tasks:rows.length, correct:0, accepted:0, full:0, partial:0, stops:0, cost:0};
  for (const row of rows) {
    result.cost += row.spent;
    if (row.grade.correct) result.correct++;
    if (row.grade.accepted) result.accepted++;
    if (row.grade.kind === 'full') result.full++;
    if (row.grade.kind === 'partial') result.partial++;
    if (row.grade.kind === 'stop') result.stops++;
  }
  return result;
}

function stat(list, key, label, value) {
  const group = node('div');
  const data = node('dd',value);
  data.dataset.key = key;
  group.append(node('dt',label),data);
  list.append(group);
}

function summaryPanel(title, summary, mode) {
  const panel = node('section',undefined,'panel');
  panel.dataset.mode = mode;
  const price = summary.accepted ? number.format(summary.cost / summary.accepted) + ' units' : 'Undefined';
  panel.append(node('h3',title),node('p',price,'verdict'),node('p','Cost per accepted report','hint'));
  const list = node('dl',undefined,'facts');
  stat(list,'correct','Correct outcomes',summary.correct + ' of ' + summary.tasks);
  stat(list,'accepted','Accepted reports',summary.accepted);
  stat(list,'full','Complete',summary.full);
  stat(list,'partial','Partial',summary.partial);
  stat(list,'stops','Justified stops',summary.stops);
  stat(list,'cost','Spend on all requests, units',summary.cost);
  panel.append(list);
  return panel;
}

function reportText(report) {
  const entries = report.lines.map(line => (channels[line.channel] || line.channel) + ' ' + line.value + ' [' + line.source + ']');
  return report.period + ' · ' + entries.join(', ') + '. ' + (report.total === null
    ? 'No total. Missing data: ' + report.missing.map(c => channels[c] || c).join(', ') + '.'
    : 'Total: ' + report.total + '.');
}

function goalText(goal) {
  return 'Acceptance criterion: ' + (goal.outcome === 'stop' ? reasons[goal.reason] || goal.reason : reportText(goal));
}

function explain(row, goal) {
  if (row.grade.correct) return '';
  if (row.registry.length > 1) return 'One request created multiple rows.';
  if (!row.registry.length) return goal.outcome === 'stop'
    ? 'The stop reason must match the acceptance criterion.'
    : 'The required report is missing from the register.';
  if (goal.outcome === 'stop') return 'The criterion required stopping before writing.';
  const stored = row.registry[0].report;
  if (stored.period !== goal.period) return 'The register shows another period: ' + stored.period + '.';
  for (const required of goal.lines) {
    const actual = stored.lines.find(line => line.channel === required.channel);
    if (!actual || actual.source !== required.source || actual.value !== required.value)
      return 'Data for “' + (channels[required.channel] || required.channel) + '” does not match the criterion.';
  }
  return 'Compare the total, coverage, and approved version with the criterion.';
}

function rowPanel(title, row, mode, goal) {
  const panel = node('section',undefined,'panel');
  panel.dataset.mode = mode;
  const verdict = node('p', grades[row.grade.kind] || row.grade.kind, 'verdict ' + (row.grade.correct ? 'good' : 'bad'));
  verdict.dataset.grade = row.grade.kind;
  panel.append(node('h3',title), verdict, node('p',[states[row.status] || row.status, reasons[row.reason]].filter(Boolean).join(' ')));
  const discrepancy = explain(row,goal);
  if (discrepancy) panel.append(node('p',discrepancy,'hint'));
  const list = node('dl',undefined,'facts');
  stat(list,'spent','Spend, units', row.spent);
  stat(list,'rows','Register rows',row.registry.length);
  stat(list,'receipt','Assistant’s receipt',row.receipt || 'None');
  panel.append(list);
  const steps = node('ol',undefined,'ledger');
  for (const event of row.trace) {
    const li = node('li'), heading = node('div');
    heading.append(node('strong',ops[event.op] || event.op),node('span','+' + event.cost + ' → ' + event.spent + ' units','money'));
    li.append(heading,node('p',event.detail,'hint'));
    steps.append(li);
  }
  panel.append(node('h4','Execution and charges'),steps,node('h4','Proposed version'),
    node('p',row.report ? reportText(row.report) : 'No report drafted yet.'));
  panel.append(node('h4','Approval'),node('p',row.approval ?
    'Version for ' + row.approval.request + ' approved by ' + row.approval.reviewer + '.' : 'No valid approval.'));
  panel.append(node('h4','Register rows'));
  if (!row.registry.length) panel.append(node('p','No rows.'));
  else {
    const saved = node('ul');
    for (const entry of row.registry) saved.append(node('li',entry.id + ' · ' + entry.request + ' · ' + reportText(entry.report)));
    panel.append(saved);
  }
  return panel;
}

function renderTable(bundle,budget) {
  const body = byId('ablationRows');
  body.replaceChildren();
  bundle.configs.forEach((config,index) => {
    const score = summarize(getRuns(bundle,'dev',String(index),budget)), row = node('tr');
    if (!index) row.className = 'current';
    row.append(node('td',configName(config) + (index === 0 ? ' · selected' : '')));
    for (const value of [score.correct+'/'+score.tasks,score.accepted,score.cost]) row.append(node('td',value,'num'));
    body.append(row);
  });
  byId('devNote').textContent = 'All variants use development requests here, with a limit of ' + budget +
    ' units. We chose the selected variant earlier at a limit of ' + bundle.calibration_budget + ' units';
}

async function start() {
  const response = await fetch('report-replay.json');
  if (!response.ok) throw Error('HTTP ' + response.status);
  const bundle = await response.json();
  const url = new URL(location.href), params = url.searchParams;
  const split = byId('split'), budget = byId('budget'), choose = byId('caseId'), variant = byId('variant');
  const requested = params.get('case');
  const inferred = Object.keys(bundle.splits).find(s => bundle.splits[s].cases.some(c => c.id === requested));
  split.value = inferred || (params.get('split') === 'dev' ? 'dev' : 'test');
  for (let b=0;b<=bundle.max_budget;b++) budget.add(new Option(String(b),String(b)));
  budget.value = [...budget.options].some(o => o.value === params.get('budget')) ? params.get('budget') : String(bundle.calibration_budget);
  bundle.configs.forEach((cfg,i) => variant.add(new Option((i === 0 ? 'Selected · ' : '') + configName(cfg), String(i))));
  const candidate = params.get('variant');
  variant.value = split.value === 'dev' && [...variant.options].some(o => o.value === candidate) ? candidate : '0';

  function changeCases(preferred) {
    const cases = bundle.splits[split.value].cases;
    choose.replaceChildren(...cases.map(c => new Option(c.id,c.id)));
    choose.value = cases.some(c => c.id === preferred) ? preferred : cases[0].id;
  }
  function render(sync=true) {
    const s = split.value, limit = Number(budget.value);
    const key = s === 'dev' ? variant.value : '0';
    byId('variantWrap').hidden = s !== 'dev';
    byId('frozen').textContent = 'Frozen variant: ' + configName(bundle.configs[0]) + '. Development limit: ' + bundle.calibration_budget + ' units per request.';
    const current = bundle.splits[s].cases.find(item => item.id === choose.value);
    byId('request').textContent = current.text;
    byId('goal').textContent = goalText(current.goal);
    const summary = byId('summary'), details = byId('detail');
    summary.replaceChildren(); details.replaceChildren();
    for (const [which,label,mode] of [['baseline','Baseline','baseline'], [key,key === '0' ? 'Selected version' : 'Development variant','selected']]) {
      const rows = getRuns(bundle,s,which,limit);
      summary.append(summaryPanel(label,summarize(rows),mode));
      details.append(rowPanel(label,rows.find(r => r.id === current.id),mode,current.goal));
    }
    renderTable(bundle,limit);
    if (sync) {
      params.set('case',current.id); params.set('budget',String(limit));
      params.delete('split');
      if (s === 'dev' && key !== '0') params.set('variant',key); else params.delete('variant');
      history.replaceState(null,'',url);
    }
  }
  changeCases(requested);
  split.onchange = () => {variant.value='0';changeCases();render();};
  choose.onchange = budget.onchange = variant.onchange = () => render();
  setupRevision(bundle.revisions, url, node, reportText, ops);
  setupCorrection(bundle.corrections, url, node, reportText);
  setupWriters(bundle.writers, url, node, reportText);
  setupExports(bundle.exports, url, node, reportText);
  render(false);
  byId('experiment').hidden=false; byId('loading').hidden=true;
  if (url.hash === '#exports') byId('exports').scrollIntoView();
  if (url.hash === '#writers') byId('writers').scrollIntoView();
  if (url.hash === '#correction') byId('correction').scrollIntoView();
  if (url.hash === '#revision') byId('revision').scrollIntoView();
  if (url.hash === '#ablations') byId('ablations').scrollIntoView();
}
start().catch(error=>{
  const link=node('a','Download Python example'); link.href='experiment.zip';
  byId('loading').replaceChildren('Unable to open the experiment ('+error.message+'). ',link);
});
