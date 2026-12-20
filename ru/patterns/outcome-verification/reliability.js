import {checkOperation} from './attribution.js';

function decide(passed, unknown, minimum) {
  if (passed >= minimum) return 'yes';
  if (passed + unknown < minimum) return 'no';
  return 'pending';
}

function summarize(attempts, minimum) {
  const total = attempts.length;
  const passed = attempts.filter(a=>a.verdict==='pass').length;
  const unknown = attempts.filter(a=>a.verdict==='review').length;
  const checked = total - unknown;
  return {
    total, checked, passed, failed:checked-passed, unknown,
    coverage:checked/total, among_checked:checked ? passed/checked : null,
    lower:passed/total, upper:(passed+unknown)/total,
    minimum, decision:decide(passed,unknown,minimum),
    any:decide(passed,unknown,1), all:decide(passed,unknown,total),
  };
}

function replaySeries(data, goals, records, journal, resolve, runOne, same, grade) {
  const ticket = data.cases.find(t=>t.id==='O1');
  return records.O1.map((raw,i)=>{
    const attempt = i + 1;
    const final = runOne(data,ticket,goals.O1,raw,attempt).registry;
    const events = journal.events.map(event=>({...event}));
    const log = {...journal,operation:'A'+(attempt+5),events};
    events[0].op = log.operation;
    if (attempt===1) {
      events.pop();
      log.end = 41;
    } else {
      final.find(row=>row.id==='E1').date = '2027-03-22';
      if (attempt===4) events[1].op = 'B10';
    }
    const scenario = ['staff','staff','assistant',resolve][i];
    return {attempt,final,...checkOperation(log,scenario,data.initial,final,goals.O1,same,grade)};
  });
}

export function setupReliability(data, goals, records, journal, runOne, same, grade) {
  const get = id=>document.getElementById(id);
  const resolve = get('resolve'), minimum = get('minimum');
  const params = new URL(location.href).searchParams;
  for (const select of [resolve,minimum]) {
    const value = params.get(select.id);
    if ([...select.options].some(option=>option.value===value)) select.value=value;
  }
  const ru = document.documentElement.lang==='ru';
  const verdicts = ru ? {pass:'Зачёт',fail:'Ошибка',review:'Нужна сверка'} :
    {pass:'Pass',fail:'Fail',review:'Needs review'};
  const decisions = ru ? {yes:'Да',no:'Нет',pending:'Пока неизвестно'} :
    {yes:'Yes',no:'No',pending:'Undetermined'};
  const percent = new Intl.NumberFormat(ru?'ru-RU':'en-US',{style:'percent',maximumFractionDigits:1});
  const ratio = (a,b)=>b ? a+'/'+b+' · '+percent.format(a/b) : '—';
  function render() {
    const attempts = replaySeries(data,goals,records,journal,resolve.value,runOne,same,grade);
    const summary = summarize(attempts,Number(minimum.value));
    const {total,checked,passed,unknown,decision} = summary;
    const cards = attempts.map(({attempt,log,verdict})=>{
      const card = document.createElement('li');
      const title = document.createElement('strong');
      title.textContent='O1/'+attempt+' · '+verdicts[verdict];
      card.className = {pass:'good',fail:'bad',review:'review'}[verdict];
      const events = log.events.map(e=>e.seq+'='+e.op);
      if (log.events.at(-1)?.seq!==log.end) events.push(log.end+'=?');
      const row = document.createElement('div');
      row.textContent=events.join(' · ');
      card.append(title,row);
      return card;
    });
    get('replays').replaceChildren(...cards);
    get('coverageRate').textContent=ratio(checked,total);
    get('checkedRate').textContent=ratio(passed,checked);
    get('confirmedRate').textContent=ratio(passed,total);
    get('possibleRate').textContent=unknown ?
      percent.format(summary.lower)+'–'+percent.format(summary.upper) : percent.format(summary.lower);
    get('decision').textContent=decisions[decision];
    get('decision').className={yes:'good',no:'bad',pending:'review'}[decision];
    get('anyPass').textContent=decisions[summary.any];
    get('allPass').textContent=decisions[summary.all];
    get('seriesRaw').textContent=JSON.stringify({attempts,summary},null,2);
  }
  resolve.onchange=minimum.onchange=()=>{
    render();
    const url = new URL(location.href);
    url.searchParams.set('resolve',resolve.value);
    url.searchParams.set('minimum',minimum.value);
    url.hash='reliability';
    history.replaceState(null,'',url);
  };
  render();
}
