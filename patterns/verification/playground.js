'use strict';

const byId = (id) => document.getElementById(id);
const fields = ['before', 'after', 'pp', 'relative', 'explanation'];
const numberFormat = new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 });
let inputs, reports, labels, current;

function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

// Keep the author's exact sentences, including the abbreviation «п. п.».
function splitDraft(text, explanation) {
  const numeric = text.slice(0, text.length - explanation.length).trimEnd();
  const claims = numeric.split(/ (?=Доля возвратов во втором месяце:|Изменение доли:|Относительное изменение:)/u);
  if (!text.endsWith(explanation) || claims.length !== fields.length - 1) {
    throw new Error('Unable to extract the draft claims');
  }
  return [...claims, explanation];
}

function clearFeedback() {
  byId('result').hidden = true;
  for (const mark of byId('claim-list').querySelectorAll('small')) mark.hidden = true;
}

function showCase() {
  current = inputs.find((sample) => sample.id === byId('case').value);
  const { id, table, draft } = current;
  const lines = splitDraft(draft, labels[id].explanations.original.text);
  byId('source-rows').replaceChildren();
  for (const [period, title] of [['before', 'First'], ['after', 'Second']]) {
    const row = document.createElement('tr');
    const month = element('th', title);
    month.scope = 'row';
    row.append(month, element('td', numberFormat.format(table[period].orders)),
      element('td', numberFormat.format(table[period].returns)));
    byId('source-rows').append(row);
  }
  byId('claim-list').replaceChildren();
  for (const [i, field] of fields.entries()) {
    const label = document.createElement('label');
    label.className = 'claim';
    const check = document.createElement('input');
    check.type = 'checkbox';
    check.name = 'claims';
    check.value = field;
    const mark = document.createElement('small');
    mark.hidden = true;
    label.append(check, element('span', lines[i]), mark);
    byId('claim-list').append(label);
  }
  clearFeedback();
}

function showCalculation() {
  const { before, after } = current.table;
  const expected = labels[current.id].expected;
  const rate = (v) => numberFormat.format(Number(v));
  const signed = (v) => (Number(v) > 0 ? '+' : '') + rate(v);
  const pct = (v) => rate(v) + '%';
  const math = [
    ['First month', `${rate(before.returns)} / ${rate(before.orders)} × 100 = ${pct(expected.before)}`],
    ['Second month', `${rate(after.returns)} / ${rate(after.orders)} × 100 = ${pct(expected.after)}`],
    ['Rate difference', `${pct(expected.after)} − ${pct(expected.before)} = ${signed(expected.pp)} pp`],
    ['Relative change', expected.relative === null ? 'Undefined with a starting rate of 0%' :
      `(${rate(expected.after)} − ${rate(expected.before)}) / ${rate(expected.before)} × 100 = ${signed(expected.relative)}%`],
  ];
  byId('calculation').replaceChildren(...math.map(([name, expression]) => {
    const li = document.createElement('li');
    li.append(element('span', name), element('strong', expression));
    return li;
  }));
}

function grade(event) {
  event.preventDefault();
  const {original, editorial} = reports[current.id];
  const errors = new Set(original.errors);
  let matches = 0;
  for (const check of byId('claim-list').querySelectorAll('input')) {
    const needsEdit = errors.has(check.value);
    const match = check.checked === needsEdit;
    if (match) matches++;
    const mark = check.closest('label').querySelector('small');
    if (needsEdit) mark.textContent = check.checked ? 'Correctly marked for revision' : 'Missed error';
    else mark.textContent = check.checked ? 'Unnecessary edit' : 'Can stay as written';
    mark.dataset.match = String(match);
    mark.hidden = false;
  }
  byId('score').textContent = `Correct choices: ${matches} of ${fields.length}`;
  showCalculation();
  byId('evidence').textContent = labels[current.id].explanations.original.reason;
  byId('revision').textContent = editorial.text;
  byId('revision-note').textContent = editorial.errors.length === 0
    ? 'This is the recorded Codex response for the chapter experiment. All five claims in this version passed.'
    : `This is the recorded Codex response for the chapter experiment. Claims with errors: ${editorial.errors.length}.`;
  byId('result').hidden = false;
  byId('score').focus();
}

async function json(name) {
  const response = await fetch(name);
  if (!response.ok) throw new Error(`Unable to load ${name}`);
  return response.json();
}

async function start() {
  byId('load-status').hidden = false;
  const [records, analysis, references] = await Promise.all([
    json('inputs.json'), json('browser-report.json'), json('annotations.json'),
  ]);
  inputs = records;
  reports = analysis.cases;
  labels = references.cases;
  const selector = byId('case');
  for (const record of inputs) selector.add(new Option(`Table ${record.id}`, record.id));
  const url = new URL(location.href);
  const chosen = url.searchParams.get('case');
  selector.value = inputs.some((item) => item.id === chosen) ? chosen : 'D';
  showCase();
  selector.addEventListener('change', () => {
    url.searchParams.set('case', selector.value);
    history.replaceState(null, '', url);
    showCase();
  });
  byId('review-form').addEventListener('submit', grade);
  byId('claim-list').addEventListener('change', clearFeedback);
  byId('retry').addEventListener('click', () => {
    byId('review-form').reset();
    clearFeedback();
    byId('claim-list').querySelector('input').focus();
  });
  byId('load-status').hidden = true;
  byId('workbench').hidden = false;
}

start().catch(() => {
  byId('workbench').hidden = true;
  const status = byId('load-status');
  status.hidden = false;
  status.className = 'error';
  status.textContent = 'Unable to open the experiment data. Refresh the page or ';
  const link = element('a', 'download the Python archive');
  link.href = 'experiment.zip';
  status.append(link, '.');
});
