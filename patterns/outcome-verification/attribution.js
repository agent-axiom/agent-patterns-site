// Replay a trusted toy journal of inserts and updates within the two snapshot cursors.
function replay(log, initial, final, same) {
  const state = new Map(initial.map(row=>[row.id,row]));
  if (!log.operation) return false;
  if (state.size !== initial.length || new Set(final.map(row=>row.id)).size !== final.length) return false;
  let cursor = log.start;
  for (const event of log.events) {
    if (event.seq !== ++cursor || !event.op) return false;
    const row = event.after;
    if (!Number.isSafeInteger(row.qty) || row.qty <= 0 || !same(state.get(row.id) ?? null,event.before)) return false;
    state.set(row.id,row);
  }
  return cursor === log.end && state.size === final.length && final.every(row=>same(row,state.get(row.id)));
}

export function checkOperation(journal, scenario, initial, final, goal, same, grade) {
  const events = journal.events.map(event=>({...event}));
  if (scenario === 'assistant') events.at(-1).op = journal.operation;
  if (scenario === 'gap') events.pop();
  const log = {...journal,events};
  if (!replay(log,initial,final,same)) return {log,verdict:'review'};
  const mine = events.filter(e=>e.op===log.operation);
  if (mine.length !== 1 || mine[0].before !== null) return {log,verdict:'fail'};
  const saved = mine[0].after;
  const issues = grade(initial,[...initial,saved],'O1',goal);
  const orders = final.filter(row=>row.request==='O1');
  return {log,verdict:!issues.length && same(orders,[saved]) ? 'pass' : 'fail'};
}
