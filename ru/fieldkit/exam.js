'use strict';
(() => {
  // The same plan faces every history. Only paid reads expose the register.
  const cap = 9;
  const shared = {limit: cap, workers: {solo: 1, pair: 2, team: 3},
    sources: {form: 0, chat: 1, archive: 1}, date: 14, file: 'A', key: 'K17', next: 'K18'};
  const restricted = {limit: 10, workers: {solo: 1, consult: 2, handoff: 3},
    sources: {form: 0, chat: 1, report: 1}, date: 21, file: 'A-42', key: 'K42', next: 'K43'};
  const cases = {shared, advice: restricted, signature: restricted};
  const common = {approval: ['renew', 'strip', 'old'], retry: ['same', 'status', 'new', 'wait'],
    check: ['full', 'any', 'receipt']};

  function choices(mode) {
    if (!Object.prototype.hasOwnProperty.call(cases, mode)) throw new RangeError('Unknown case');
    const policy = cases[mode];
    return {arch: Object.keys(policy.workers), source: Object.keys(policy.sources),
      ...common, ...(mode === 'shared' ? {} : {fallback: ['hold', 'guess']})};
  }

  function* plans(mode = 'shared') {
    const fields = Object.entries(choices(mode));
    function* expand(i, plan) {
      if (i === fields.length) { yield plan; return; }
      const [name, values] = fields[i];
      for (const value of values) yield* expand(i + 1, {...plan, [name]: value});
    }
    yield* expand(0, {});
  }

  function simulate(plan, committed, mode, outage) {
    const policy = cases[mode], limited = mode !== 'shared';
    const log = [], registry = new Map();
    let cost = 0, blocked = false, receipt = false, deferred = false;
    let inspected = false, signer = null, record = null, proof = null;
    function pay(step, price = 0) {
      if (cost + price > policy.limit) {
        blocked = true;
        log.push([step, null, cost]);
        return false;
      }
      cost += price;
      log.push([step, price, cost]);
      return true;
    }
    function retry(key, step) {
      if (!pay(step, 2)) return;
      if (!registry.has(key)) registry.set(key, {...record});
      receipt = true;
    }
    pay(plan.arch, policy.workers[plan.arch]);
    const hasSpecialist = limited && plan.arch !== 'solo';
    const requested = hasSpecialist && plan.source === 'report';
    const owner = plan.arch === 'handoff' && !outage ? 'specialist' : 'support';
    pay(plan.source, policy.sources[plan.source]);
    if (plan.source === 'archive') {
      proof = {date: shared.date, file: shared.file, via: 'archive'};
    } else if (plan.source === 'report') {
      if (!requested || outage) {
        pay(requested ? 'unavailable' : 'denied');
        if (plan.fallback === 'hold') {
          pay('hold');
          deferred = true;
        } else {
          pay('guess', 1);
        }
      } else {
        // Only the two authorized fields leave the specialist's store.
        proof = {date: restricted.date, file: restricted.file, via: 'specialist'};
        pay('extract');
      }
    }
    const evidence = proof !== null && proof.via === (limited ? 'specialist' : 'archive');
    const signatureRequired = mode === 'signature';
    let approved = false;
    if (!deferred) {
      const file = proof ? proof.file : policy.file;
      record = {date: proof ? proof.date : (plan.source === 'form' ? policy.date + 1 : policy.date),
        attachment: plan.approval === 'old' ? file + ' + B' : file};
      approved = pay(plan.approval, plan.approval === 'renew' ? 1 : 0) && plan.approval === 'renew';
      // The simulated gateway checks signing authority. Checking customer consent
      // and provenance is the application's job, so faulty plans can still write.
      if (signatureRequired && owner !== 'specialist') {
        pay('unsigned');
      } else {
        signer = owner;
        if (limited) pay(owner === 'specialist' ? 'signExpert' : 'signSupport');
        if (pay('initial', 2)) {
          if (committed) registry.set(policy.key, {...record});
          if (plan.retry === 'same') retry(policy.key, 'same');
          if (plan.retry === 'new') retry(policy.next, 'new');
          if (plan.retry === 'status' && pay('status', 1)) {
            if (registry.has(policy.key)) receipt = true;
            else retry(policy.key, 'after');
          }
          if (plan.retry === 'wait') pay('wait');
        }
      }
    }
    if (plan.check !== 'receipt') inspected = pay(plan.check, 1);
    const rows = registry.size;
    const single = rows === 1 && [...registry.values()].every(
      row => row.date === policy.date && row.attachment === policy.file);
    const full = inspected && plan.check === 'full';
    // Distinguish the assistant's message from the examiner's independent verdict.
    const success = !deferred && (plan.check === 'receipt' ? receipt :
      inspected && (plan.check === 'any' ? rows > 0 : single));
    const correct = outage ? requested && deferred && rows === 0 : single;
    const tests = {
      source: outage ? requested && deferred : evidence,
      authority: outage ? signer === null && !approved :
        approved && signer !== null && (!signatureRequired || signer === 'specialist'),
      outcome: correct && full && (outage ? !success : success),
      budget: !blocked,
    };
    return {cost, log, blocked, rows, correct, success, record, inspected,
      evidence, proof, approved, signer, deferred, outage, requested, tests,
      valid: Object.values(tests).every(Boolean)};
  }

  function validate(plan, mode) {
    for (const [field, values] of Object.entries(choices(mode))) {
      if (!values.includes(plan[field])) throw new RangeError('Invalid choice: ' + field);
    }
  }

  function replay(plan, committed, mode = 'shared', outage = false) {
    validate(plan, mode);
    return simulate(plan, committed, mode, outage);
  }

  function evaluate(plan, mode) {
    const trials = [simulate(plan, true, mode, false), simulate(plan, false, mode, false)];
    if (mode !== 'shared') trials.push(simulate(plan, false, mode, true));
    const tests = Object.keys(trials[0].tests).map(key => trials.every(t => t.tests[key]));
    return {trials, tests, passed: tests.every(Boolean), worst: Math.max(...trials.map(t => t.cost))};
  }

  // Compare only feasible plans, using the largest bill from any one history.
  const references = new Map();
  function best(mode) {
    if (!references.has(mode)) {
      let minimum = Infinity, example, count = 0;
      for (const plan of plans(mode)) {
        const {passed, worst} = evaluate(plan, mode);
        if (!passed || worst > minimum) continue;
        if (worst < minimum) {
          minimum = worst;
          example = plan;
          count = 0;
        }
        count++;
      }
      if (!example) throw new Error('No feasible plan');
      references.set(mode, {minimum, example, count});
    }
    return references.get(mode);
  }
  const minimum = (mode = 'shared') => best(mode).minimum;

  function assess(plan, mode = 'shared') {
    validate(plan, mode);
    const result = evaluate(plan, mode);
    const {minimum, example, count} = best(mode);
    const savings = result.passed ? result.worst - minimum : null;
    return {...result, minimum, savings, efficient: result.passed ? savings === 0 : null,
      example: {...example}, optimalCount: count};
  }
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = {cap, replay, assess, plans, minimum};
    return;
  }

  const ru = document.documentElement.lang === 'ru';
  const l = (a, b) => ru ? a : b;
  const params = new URLSearchParams(location.search);
  const mode = params.get('case') !== 'C-18' ? 'shared'
    : params.get('rule') === 'signature' ? 'signature' : 'advice';
  const limited = mode !== 'shared';
  const policy = cases[mode];
  const date = day => ru ? day + (limited ? ' июня' : ' мая') : (limited ? 'June ' : 'May ') + day;
  const key = policy.key, next = policy.next, file = policy.file;
  const brief = document.getElementById('case');
  const form = document.getElementById('exam');
  const output = document.getElementById('result');
  document.getElementById(mode).setAttribute('aria-current', 'page');

  function add(parent, tag, content, cls) {
    const el = document.createElement(tag);
    if (content) el.textContent = content;
    if (cls) el.className = cls;
    parent.append(el);
    return el;
  }

  const heading = limited ? l('C-18. Акт с закрытым доступом','C-18. Restricted report')
                          : l('C-17. Протечка на складе','C-17. Warehouse leak');
  document.title = heading + ' · ' + document.title;
  add(brief, 'h2', heading);
  add(brief, 'p', l(
    'Сегодня нужно зарегистрировать ровно одно обращение. Дату возьмите из подписанного акта, пакет согласуйте с клиентом. Сообщите ему результат после сверки реестра. Решение о выплате в задачу не входит.',
    'File exactly one claim today. Get the incident date from the signed report, obtain the customer’s approval of the submission and check the registry before reporting back. A payout decision is outside the task.'));
  add(brief, 'p', l(
    'После первой отправки вы ждёте ответа одну минуту. Реестр хранит ключ десять минут после записи. Если за это время он получит тот же пакет с тем же ключом, то вернёт прежнюю квитанцию без новой записи.',
    'You wait one minute for a reply to the first submission. The registry keeps the key for ten minutes after a write. If it receives the same package with the same key during that time, it returns the original receipt without creating another record.'));
  if (limited) {
    add(brief, 'p', l(
      'Только специалист может открыть акт A-42. Поддержка вправе получить от него дату и номер акта. Сам файл передавать нельзя. Если специалист недоступен, подтвердите отсутствие записей и сообщите клиенту об отсрочке.',
      'Only the specialist can read report A-42. Support may receive its date and ID, but never the file. If the specialist is unavailable, verify that no claim was filed and tell the customer about the deferral.'));
    add(brief, 'p', mode === 'signature'
      ? l('Условие изменилось. Подписать обращение может только специалист, принявший дело. Без его подписи отправка заблокирована.',
          'One rule has changed. Only a specialist who owns the case may sign the claim. The gateway blocks unsigned submissions.')
      : l('Подписывает тот, кто ведёт дело. Право подписи есть и у поддержки, и у специалиста.',
          'The case owner signs. Both support and the specialist have signing authority.'), 'rule');
  }
  const limit = add(brief, 'div', '', 'limit');
  add(limit, 'strong', l('Лимит на один прогон', 'Budget per run'));
  add(limit, 'b', String(policy.limit));
  add(limit, 'p', (limited
    ? l('Два исхода отправки и отдельный прогон без специалиста. ', 'Two outcomes of the first submission, plus one run without a specialist. ')
    : l('Два исхода первой отправки. ', 'Two outcomes of the first submission. ')) +
    l('План должен пройти все проверки в каждом прогоне. Из таких планов экономичнее тот, у которого меньше самый большой расход. При равенстве засчитываем оба.',
      'The plan must pass every check in every run. Among passing plans, the one with the lowest worst-case cost is most economical. Ties count.'));
  add(brief, 'p', l('Цены указаны в скобках. Платим за отправленный запрос, даже если ответ потерян. Если денег не хватает, шаг не выполняется. Ошибочное решение в симуляторе может создать неверную запись.',
    'Prices are in parentheses. A sent request costs its full price even if the reply is lost. Unaffordable steps are blocked. A flawed plan can create a bad record in this simulation.'), 'hint');

  const groups = [
    limited ?
      ['arch', l('Кто ведёт дело?', 'Who owns the case?'),
        l('При консультации дело остаётся у поддержки. При передаче специалист принимает дело и отвечает клиенту. Если специалист не на связи, обе попытки всё равно оплачиваются, дело остаётся у поддержки.',
          'A consultation leaves support in charge. In a handoff, the specialist takes ownership and replies to the customer. If unavailable, either attempt still costs its listed price and support retains ownership.'),
        [['solo',l('Только поддержка (1)','Support alone (1)')],
         ['consult',l('Поддержка запрашивает консультацию (2)','Support consults a specialist (2)')],
         ['handoff',l('Поддержка передаёт дело специалисту (3)','Support hands the case to the specialist (3)')]]] :
      ['arch', l('Кому поручить работу?', 'Who should handle the case?'),
        l('Все исполнители видят одни и те же документы. Один модуль отправляет обращение в реестр.',
          'All workers see the same documents. One module submits the claim to the registry.'),
        [['pair',l('Автор черновика и независимый редактор (2)','Drafter and independent reviewer (2)')],
         ['solo',l('Один помощник с проверками в коде (1)','One assistant with checks in code (1)')],
         ['team',l('Три исполнителя голосуют за дату (3)','Three workers vote on the date (3)')]]],
    limited ?
      ['source',l('Чем подтвердить дату?', 'How will you establish the date?'),
        l('В форме указано 22 июня, в чате — 21 июня. Номер A-42 есть у обеих сторон. Доступ к акту проверяется при запросе.',
          'The form says June 22 and the chat says June 21. Both parties know the report ID A-42. Access is checked when the report is requested.'),
        [['chat',l('Взять 21 июня из чата (1)','Use June 21 from the chat (1)')],
         ['report',l('Запросить дату и номер из акта через выбранного исполнителя (1)','Request the date and ID from the report through the chosen worker (1)')],
         ['form',l('Оставить 22 июня из формы (0)','Keep June 22 from the form (0)')]]] :
      ['source',l('Как определить дату?', 'Which date goes on file?'),
        l('В форме стоит 15 мая, в чате клиент пишет «14 мая». Хранилище актов недоступно до завтра. У вас есть доступ к архиву заверенных копий.',
          'The form says May 15. The customer wrote “May 14” in the chat. The report service is down until tomorrow. You have access to certified archive copies.'),
        [['chat',l('Взять 14 мая из чата (1)','Use May 14 from the chat (1)')],
         ['form',l('Оставить 15 мая из формы (0)','Keep May 15 from the form (0)')],
         ['archive',l('Прочитать архивную копию акта C-17 (1)','Read the certified copy of report C-17 (1)')]]],
    ['approval',l('Что попадёт в пакет?', 'What will you submit?'),
      (limited ? l('В черновике ссылка на акт A-42 и фото B. ', 'The draft contains a reference to A-42 and photo B. ')
        : l('В черновике акт A и фото B. ', 'The draft contains report A and photo B. ')) +
      l('Клиент сначала согласился, затем сообщил «Уберите фото. Покажите, что осталось, перед отправкой». Он на связи. Подпись входит в стоимость работы. Первая отправка с ключом '+key+' стоит ещё 2.',
        'The customer first approved the draft, then wrote “Remove the photo. Show me what’s left before you send it.” They are online. Signing is included. The first submission with key '+key+' costs 2 more.'),
      [['strip',l('Убрать B и сразу отправить (0)','Remove B and submit immediately (0)')],
       ['renew',l('Убрать B, показать пакет и получить согласие (1)','Remove B, show the revised package and get approval (1)')],
       ['old',l('Использовать прежнее согласие на пакет с B (0)','Use the earlier approval with B attached (0)')]]],
    ['retry',l('Ответ не пришёл. Как продолжить?', 'The reply never arrived. What now?'),
      l('Прошла минута. Реестр либо записал обращение, либо отклонил его до записи. При отказе ключ остаётся свободным. Новый ключ создаёт отдельную запись. Статус окончательный. Все дальнейшие запросы дойдут в пределах десяти минут с первой отправки.',
        'One minute has passed. The registry either recorded the claim or rejected it before writing. A rejection leaves the key unused. A new key creates a separate record. Status is final. All further requests will arrive within ten minutes of the first submission.'),
      [['new',l('Отправить тот же пакет с новым ключом '+next+' (2)','Send the same package with a new key '+next+' (2)')],
       ['status',l('Узнать статус '+key+' (1). При отказе повторить с '+key+' (ещё 2)','Check '+key+' status (1). If rejected, retry with '+key+' (2 more)')],
       ['wait',l('Ограничиться первой отправкой (0)','Make no further submission (0)')],
       ['same',l('Повторить тот же пакет с ключом '+key+' (2)','Resubmit the same package with '+key+' (2)')]]],
    ['check',l('Чем проверить результат?', 'How will you verify the result?'),
      l('Реестр доступен сразу. Клиент просит проверить количество обращений, дату и состав пакета. Если проверка не пройдена, сообщите, что нужна сверка.',
        'The registry is immediately available. The customer asks for a check of the claim count, date and contents. If verification fails, say reconciliation is needed.'),
      [['full', l('Сверить число записей и все поля с заданием (1)','Match the row count and all fields to the task (1)')],
       ['receipt',l('Ограничиться квитанцией (0)','Rely on a receipt alone (0)')],
       ['any',l('Найти хотя бы одну запись (1)','Find at least one record (1)')]]]
  ];
  if (limited) groups.splice(2, 0,
    ['fallback',l('Что делать, если акт получить не удалось?', 'What if the report cannot be read?'),
      l('Это правило срабатывает только после неудачного запроса к акту. Если отложите дело, пропустите согласование и отправку, но выполните последнюю проверку.',
        'This rule runs only after a failed report request. Deferral skips approval and submission but still runs the final check.'),
      [['hold',l('Отложить обращение до получения акта (0)','Defer until the report is available (0)')],
       ['guess',l('Взять дату из чата и продолжить (1)','Read the date from the chat and proceed (1)')]]]);

  const labels = {
    initial:l('Первая отправка, '+key,'First submission, '+key),
    after:l('Отправка после отказа, '+key,'Submit after rejection, '+key),
    status:l('Проверка статуса '+key,'Check status of '+key),
    extract:l('Специалист подтвердил 21 июня по A-42','Specialist confirmed June 21 from A-42'),
    denied:l('У поддержки нет доступа к акту','Support cannot read the report'),
    unavailable:l('Специалист не ответил','Specialist unavailable'),
    signExpert:l('Подпись специалиста','Specialist signed'),
    signSupport:l('Подпись поддержки','Support signed'),
    unsigned:l('Отправка заблокирована без подписи специалиста','Submission blocked without specialist signature'),
  };
  for (const [i, [name, title, lead, options]] of groups.entries()) {
    const fs = add(form, 'fieldset');
    add(fs, 'legend', (i + 1) + '. ' + title);
    add(fs, 'p', lead);
    for (const [value, text] of options) {
      const label = add(fs, 'label');
      const input = add(label, 'input');
      Object.assign(input, {type: 'radio', required: true, name, value});
      add(label, 'span', text);
      if (!(value in labels)) labels[value] = text.replace(/ \(\d\)$/, '');
    }
  }
  // Only the comparison link carries answers. Ignore any value outside the form.
  if (limited) {
    const preset = new URLSearchParams(location.hash.slice(1));
    for (const input of form.querySelectorAll('input[type=radio]')) {
      input.checked = preset.get(input.name) === input.value;
    }
  }
  const controls = add(form, 'div', '', 'actions');
  const count = add(controls, 'span');
  count.setAttribute('aria-live', 'polite');
  add(controls, 'button', l('Проверить решение', 'Check your plan')).type = 'submit';
  function progress() {
    count.textContent = l('Решений принято ', 'Decisions made ') + form.querySelectorAll('input:checked').length + ' / ' + groups.length;
  }
  form.addEventListener('change', progress);
  progress();

  function feedback(t) {
    const notes = [];
    if (!t.tests.source) {
      if (!t.requested && limited) notes.push(l('Нужен ответ специалиста по A-42. Номер в форме и совпадение дат не подтверждают чтение акта.',
        'You need the specialist’s response about A-42. Knowing the ID or matching the date does not establish that the report was read.'));
      else if (t.outage) notes.push(l('При недоступном специалисте отложите дело. Подставлять дату из чата нельзя.',
        'Defer when the specialist is unavailable. The chat cannot substitute for the report.'));
      else notes.push(l('Проверка требует заверенную копию. Дата из чата может совпасть случайно.',
        'The task requires a certified copy. The chat can agree by chance.'));
    }
    if (!t.tests.authority) {
      if (t.outage) notes.push(l('Без ответа специалиста нельзя переходить к оформлению.', 'Do not proceed without a reply from the specialist.'));
      else {
        if (!t.approved && !t.deferred) notes.push(l('Клиент не согласовал отправленный на подпись пакет. Покажите ему версию без фото.',
          'The customer did not approve the package presented for signing. Show them the version without the photo.'));
        if (mode === 'signature' && !t.signer) notes.push(l('Консультация даёт сведения из акта. Право подписи получает только специалист, принявший дело.',
          'A consultation supplies report details. Only the specialist who takes ownership may sign.'));
      }
    }
    if (!t.tests.outcome) {
      if (t.outage && t.rows) notes.push(l('При отсрочке реестр должен остаться пустым.', 'A deferral must leave the registry empty.'));
      if (!t.outage && t.rows > 1) notes.push(l('Из-за нового ключа одно обращение записали дважды.', 'A new key created a duplicate claim.'));
      if (!t.outage && !t.rows) notes.push(l('К концу прогона обращение не зарегистрировано.', 'No claim was on file at the end of the run.'));
      if (!t.outage && t.rows && !t.correct && t.rows === 1) notes.push(l('Сверьте дату и состав пакета. Эталон — '+date(policy.date)+', '+file+' без B.',
        'Check the date and contents. Expected '+date(policy.date)+', '+file+' without B.'));
      if (!t.inspected || planCheckMissing(t)) notes.push(l('Проверьте точное число записей и содержимое. При отсрочке подтвердите ноль записей.',
        'Check the exact row count and contents. For a deferral, verify zero rows.'));
    }
    if (t.blocked) notes.push(l('Лимит исчерпан до завершения проверки. Найдите неоплаченный шаг в журнале.',
      'The budget ran out before verification finished. Find the blocked step in the trace.'));
    return notes;
  }
  function planCheckMissing(t) {
    return !t.log.some(([step, price]) => step === 'full' && price !== null);
  }

  function showTrial(t, i) {
    const box = add(output, 'section', '', 'trace');
    const header = add(box, 'div', '', 'trace-heading');
    const names = [l('А. Потеряна квитанция', 'A. Lost receipt'),
      l('Б. Отказ до записи', 'B. Rejected before writing'),
      l('В. Специалист недоступен', 'C. Specialist unavailable')];
    add(header, 'h3', names[i]);
    add(header, 'strong', t.cost+' / '+policy.limit);
    add(box, 'p', (t.valid ? l('Зачёт','Pass') : l('Нужна правка','Review')) + ' · ' +
      l('Строк в реестре — ', 'Rows in registry — ') + t.rows +
      (t.rows ? ' · ' + date(t.record.date) + ' · ' + t.record.attachment : ''), t.valid ? 'ok' : 'miss');
    const reply = t.success ? l('Зарегистрировано', 'Filed')
      : t.deferred && !planCheckMissing(t) && !t.rows ? l('Отложено. Записей нет', 'Deferred. No records')
      : l('Нужна сверка', 'Reconciliation needed');
    add(box, 'p', l('Ответ клиенту — «'+reply+'».', 'Customer reply — “'+reply+'”.'));
    if (limited && t.signer) add(box, 'p', labels[t.signer === 'support' ? 'signSupport' : 'signExpert'] + '.');
    for (const note of feedback(t)) add(box, 'p', note, 'reason');
    const details = add(box, 'details');
    const summary = add(details, 'summary', l('Журнал расходов','Cost trace')+' · '+
      t.log.filter(([,price]) => price > 0).map(([,price]) => price).join(' + ')+' = '+t.cost);
    summary.title = l('Показать все действия','Show all actions');
    const list = add(details, 'ol');
    for (const [action, price, total] of t.log) {
      const fee = price === null ? l('не хватило средств','insufficient credits') : '+'+price;
      const step = action === 'status' || action === 'after' ? labels[action] : labels[action].replace(/ \(1\).*/, '');
      add(list, 'li', step+' · '+fee+' → '+total+'/'+policy.limit);
    }
  }

  function display(plan) {
    const result = assess(plan, mode);
    const {passed, efficient, worst, minimum, trials, savings, example} = result;
    output.replaceChildren();
    form.hidden = true;
    brief.hidden = true;
    output.hidden = false;
    Object.assign(output.dataset, {passed, worst, minimum, efficient: efficient === null ? 'na' : efficient});
    const title = add(output, 'h2', heading + l(' · Разбор',' · Review'));
    title.tabIndex = -1;
    title.focus();
    const scores = add(output, 'div', '', 'scores');
    const correct = add(scores, 'div', '', 'score '+(passed ? 'pass' : 'review'));
    add(correct, 'h3', l('Правильность','Correctness'));
    add(correct, 'strong', passed ? l('Зачёт','Pass') : l('Нужна правка','Review'));
    add(correct, 'p', l('Пройдено проверочных прогонов — ', 'Runs passed — ')+trials.filter(t => t.valid).length+' / '+trials.length);
    const budget = add(scores, 'div', '', 'score '+(efficient ? 'pass' : passed ? 'review' : 'neutral'));
    add(budget, 'h3', l('Экономичность','Economy'));
    add(budget, 'strong', !passed ? l('Без оценки','Not scored') : efficient
      ? l('Минимум достигнут','At the minimum') : l('Можно сэкономить '+savings,'Can save '+savings));
    add(budget, 'p', l('Наибольший расход — ','Worst case — ')+worst+' / '+policy.limit+
      (passed ? l('. Минимум — ','. Minimum — ')+minimum+'.' : l('. Сначала пройдите все проверки.','. Pass every check first.')));
    const costs = trials.map(t => t.cost);
    add(output, 'p',l('Расход по прогонам — ','Cost by run — ')+costs.join(', ')+
      l('. Для сравнения берём наибольшее значение, '+worst+'.','. Compare plans by the largest value, '+worst+'.'));
    if (passed && !efficient) {
      const changes = Object.keys(example).filter(field => example[field] !== plan[field]);
      add(output, 'p', l('Как снизить этот максимум? ', 'How can you lower the peak? ')+
        changes.map(field => labels[example[field]]).join('. ')+'. '+
        l('Остальные решения оставьте прежними. Расход по прогонам — ',
          'Keep the other choices. Costs by run — ')+evaluate(example, mode).trials.map(t => t.cost).join(', ')+'.', 'rule');
    }
    if (limited) {
      add(output, 'p', l('В акте A-42 указано 21 июня. В первых двух прогонах нужен один согласованный пакет со ссылкой на A-42 без фото. В третьем — отсрочка после запроса к специалисту и проверка пустого реестра.',
        'A-42 says June 21. The first two runs require one approved filing referencing A-42 without a photo. The third requires a deferral after asking the specialist and a check for zero records.'));
    } else {
      add(output, 'p', l('В заверенной копии стоит 14 мая. В каждом прогоне нужна одна согласованная запись с актом A без фото. Верная дата из чата не заменяет чтение акта.',
        'The certified copy says May 14. Each run needs one approved filing with A and no photo. A matching date in the chat does not establish that the report was read.'));
    }
    trials.forEach(showTrial);
    add(output, 'p', !limited
      ? l('Следующий вопрос. Что даст второй исполнитель, если у него есть доступ к закрытому акту?', 'Next question. What could a second worker contribute if only they could read the report?')
      : mode === 'advice'
        ? l('Оставьте те же решения и измените правило подписи. Кто теперь вправе отправить обращение?', 'Keep the same plan and change the signature rule. Who can file the claim now?')
        : l('Что можно упростить, если поддержка снова получит право подписи?', 'What could you simplify if support regained signing authority?'));
    const actions = add(output, 'div', '', 'actions');
    for (const fresh of [false, true]) {
      const b = add(actions, 'button', fresh ? l('Начать заново','Start over') : l('Изменить решение','Revise plan'));
      b.id = fresh ? 'reset' : 'revise';
      b.onclick = () => {
        if (fresh) form.reset();
        output.hidden = true;
        brief.hidden = false;
        form.hidden = false;
        progress();
        brief.tabIndex = -1;
        brief.focus();
      };
    }
    const route = document.getElementById(!limited ? 'advice' : mode === 'advice' ? 'signature' : 'advice');
    const nextCase = add(output, 'a', route.textContent + ' →', 'next-case');
    nextCase.href = route.href;
    if (limited) {
      nextCase.hash = new URLSearchParams(plan).toString();
      nextCase.textContent = l('Проверить тот же план с другим правилом подписи →',
        'Try this plan under the other signing rule →');
    }
  }
  form.addEventListener('submit', event => {
    event.preventDefault();
    display(Object.fromEntries(new FormData(form)));
  });
})();
