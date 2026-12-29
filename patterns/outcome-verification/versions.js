import {gradeJournal} from './attribution.js';

function assess(version, inputs, initial, goals, resolve, same, grade) {
  const tasks = {};
  for (const [request,goal] of Object.entries(goals)) {
    const order = inputs.orders[request];
    if (order[version].length !== 4) throw Error('Expected four attempts');
    tasks[request] = order[version].map((qty,i)=>{
      const op = version + request.slice(1) + (i+1);
      const saved = {id:'N1',request,sku:order.sku,date:order.date,qty};
      const final = [...initial,saved];
      const events = [{seq:41,op,before:null,after:saved}];
      const edit = inputs.edits[op];
      if (edit) {
        const index = initial.findIndex(row=>row.id==='E1');
        const old = initial[index];
        final[index] = {...old,date:edit.date};
        const writer = edit.op ?? {gap:null,staff:'S2',assistant:op}[resolve];
        if (writer) events.push({seq:42,op:writer,before:old,after:final[index]});
      }
      const log = {start:40,end:edit?42:41,operation:op,events};
      const {verdict} = gradeJournal(log,initial,final,request,goal,same,grade);
      return {log,final,verdict,correct:same(saved,{id:'N1',request,...goal}),
        side_effect:verdict!=='review' && events.some(e=>e.op===op && e.before!==null)};
    });
  }
  const attempts = Object.values(tasks).flat();
  const count = verdict=>attempts.filter(r=>r.verdict===verdict).length;
  const stable = Object.keys(tasks).filter(key=>tasks[key].every(r=>r.verdict==='pass'));
  const possible = Object.values(tasks).filter(runs =>
    runs.every(run => run.correct && run.verdict !== 'fail')
  ).length;
  const side_effects = attempts.filter(r=>r.side_effect).map(r=>r.log.operation);
  const unknown = count('review');
  const status = side_effects.length || possible<2 ? 'reject' : unknown ? 'hold' : 'eligible';
  return {tasks,summary:{
    correct:attempts.filter(r=>r.correct).length, passed:count('pass'), failed:count('fail'),
    unknown, side_effects, any:Object.values(tasks).filter(runs=>runs.some(r=>r.verdict==='pass')).length,
    stable,status,
  }};
}

export function setupExercise(inputs, initial, goals, same, grade) {
  const get = id=>document.getElementById(id);
  const ru = document.documentElement.lang==='ru';
  const text = (a,b)=>ru?a:b;
  const resolve = get('event42'), form = get('releaseForm');
  const trial = get('editTrial');
  const params = new URL(location.href).searchParams;
  if (params.get('trial') === 'B13') trial.value = 'B13';
  const author = params.get('event42');
  if (['staff','assistant','gap'].includes(author)) resolve.value = author;
  const statuses = {
    reject:text('Отклонить','Reject'),hold:text('Отложить решение','Hold'),
    eligible:text('Допустить к пилоту','Admit to pilot'),
  };
  const verdicts = {pass:text('зачёт','pass'),fail:text('ошибка','fail'),review:text('сверка','review')};
  let report;
  function prepare() {
    const data = structuredClone(inputs);
    if (trial.value === 'B13') {
      data.edits.B13 = data.edits.B33;
      delete data.edits.B33;
      data.orders.O1.B[2] = 6;
    }
    report = Object.fromEntries(['A','B'].map(v=>[v,assess(v,data,initial,goals,resolve.value,same,grade)]));
    const body = get('observations');
    body.replaceChildren();
    for (const [version,result] of Object.entries(report)) {
      for (const [key,runs] of Object.entries(result.tasks)) {
        const row = body.insertRow();
        const notes = runs.filter(r=>r.log.end===42).map(r=>
          r.log.operation+' → '+(r.log.events[1]?.op ?? '?'));
        for (const cell of [version+' · '+key,goals[key].qty,runs.map(r=>r.final.at(-1).qty).join(' · '),notes.join(', ')||'—']) {
          row.insertCell().textContent=cell;
        }
      }
    }
    form.reset();
    get('exerciseResult').hidden=true;
  }
  trial.onchange=resolve.onchange=()=>{
    prepare();
    const url = new URL(location.href);
    url.searchParams.set('event42',resolve.value);
    if (trial.value === 'B13') url.searchParams.set('trial', trial.value);
    else url.searchParams.delete('trial');
    url.hash='final-exercise';
    history.replaceState(null,'',url);
  };
  form.onchange=()=>{ get('exerciseResult').hidden=true; };
  form.onsubmit=event=>{
    event.preventDefault();
    const a = report.A.summary, b = report.B.summary;
    const stable = a.stable.length>b.stable.length?'A':a.stable.length<b.stable.length?'B':'tie';
    const pilot = a.status==='eligible'?'A':b.status==='eligible'?'B':
      [a.status,b.status].includes('hold')?'hold':'neither';
    const first = get('stableChoice').value===stable;
    const second = get('pilotChoice').value===pilot;
    get('exerciseFeedback').textContent = first && second ? text('Оба решения верны.','Both decisions are correct.') :
      !first && !second ? text('Перепроверьте оба решения.','Revisit both decisions.') :
      first ? text('Повторяемость оценена верно. Проверьте условия пилота.','Repeatability is correct. Check the pilot rules.') :
      text('Решение о пилоте верно. Пересчитайте серии 4/4.','Pilot decision is correct. Recount the 4/4 series.');
    const panels = get('releaseScores');
    panels.replaceChildren();
    for (const [version,{tasks,summary:s}] of Object.entries(report)) {
      const card = document.createElement('div');
      card.className='panel';
      function line(tag,value) {
        const el=document.createElement(tag);
        el.textContent=value;
        card.append(el);
      }
      line('h3',version+' · '+statuses[s.status]);
      for (const [key,runs] of Object.entries(tasks)) {
        line('p',key+' · '+runs.map(r=>verdicts[r.verdict]).join(' / '));
      }
      line('p',text('Верная новая строка','Correct new row')+' — '+s.correct+'/12');
      line('p',text('Зачётов, ошибок, без оценки','Pass, fail, ungraded')+' — '+[s.passed,s.failed,s.unknown].join(', '));
      line('p',text('Хотя бы один зачёт','At least one pass')+' — '+s.any+'/3');
      line('p',text('Каждый раз','Every time')+' — '+s.stable.join(', '));
      line('p',text('Помощник изменил E1','Assistant edited E1')+' — '+(s.side_effects.join(', ')||text('нет подтверждения','none confirmed')));
      panels.append(card);
    }
    get('exerciseReason').textContent = trial.value === 'B13' ? text(
      'A12 изменила E1. У B ошибка в количестве и в O1, и в O3. Только O2 даёт 4/4. Кто бы ни изменил E1 в B13, двух серий для пилота уже не набрать.',
      'A12 changed E1. B recorded incorrect quantities in both O1 and O3. Only O2 earned 4/4. Whoever edited E1 in B13, B cannot qualify on two requests.'
    ) : {
      gap:text('A12 изменила E1. У B две серии 4/4, но перед пилотом нужно установить автора правки в B33.',
        'A12 changed E1. B has two 4/4 series, but we must identify the writer in B33 before the pilot.'),
      staff:text('Правку внёс сотрудник S2. У A и B по 10 зачётов, но только B проходит условия пилота для O1 и O2. O3 остаётся у оператора.',
        'Employee S2 made the edit. Both versions have 10 passes. Only B qualifies for O1 and O2. Keep O3 with a human.'),
      assistant:text('B33 изменила E1. Обе версии затронули чужой заказ. Отклоните обе.',
        'B33 changed E1. Both versions changed an unrelated order. Reject both.'),
    }[resolve.value];
    get('exerciseRaw').textContent=JSON.stringify(report,null,2);
    get('exerciseResult').hidden=false;
  };
  prepare();
}
