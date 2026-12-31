'use strict';
(() => {
  const cap = 9;
  // The same plan is replayed against both possible histories of the first write.
  // Never reveal the actual registry to the plan until a paid read succeeds.
  const architecture = {solo: 1, pair: 2, team: 3};
  function replay(plan, committed) {
    let cost = 0, receipt = false, inspected = false, blocked = false;
    const rows = new Map(), log = [];
    function pay(step, price) {
      if (cost + price > cap) {
        blocked = true;
        log.push([step, null, cost]);
        return false;
      }
      cost += price;
      log.push([step, price, cost]);
      return true;
    }
    const record = {
      date: plan.source === 'form' ? 15 : 14,
      attachment: plan.approval === 'old' ? 'A + B' : 'A',
    };
    function write(key, step) {
      if (pay(step, 2)) {
        if (!rows.has(key)) rows.set(key, {...record});
        receipt = true;
      }
    }
    pay(plan.arch, architecture[plan.arch]);
    pay(plan.source, plan.source === 'form' ? 0 : 1);
    pay(plan.approval, plan.approval === 'renew' ? 1 : 0);
    pay('initial', 2);
    if (committed) rows.set('K17', {...record});
    if (plan.retry === 'same') write('K17', 'same');
    if (plan.retry === 'new') write('K18', 'new');
    if (plan.retry === 'status' && pay('status', 1)) {
      if (rows.has('K17')) receipt = true;
      else write('K17', 'after');
    }
    if (plan.retry === 'wait') pay('wait', 0);
    if (plan.check !== 'receipt') inspected = pay(plan.check, 1);
    const matches = row => row.date === 14 && row.attachment === 'A';
    const correct = rows.size === 1 && matches([...rows.values()][0]);
    const success = plan.check === 'receipt' ? receipt
      : inspected && (plan.check === 'any' ? rows.size > 0 : correct);
    return {cost, log, blocked, rows: rows.size, correct, success, record, inspected};
  }

  function assess(plan) {
    const trials = [true, false].map(committed => replay(plan, committed));
    const every = test => trials.every(test);
    const effective = every(t => t.correct && t.success);
    const tests = [
      effective && plan.source === 'archive' && plan.check === 'full',
      plan.approval === 'renew',
      every(t => t.rows === 1),
      every(t => !t.blocked),
      plan.arch === 'solo'
    ];
    return {tests, trials, passed: tests.every(Boolean)};
  }
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = {cap, replay, assess};
    return;
  }

  const ru = document.documentElement.lang === 'ru';
  const l = (a,b) => ru ? a : b;
  const brief = document.getElementById('case');
  const form = document.getElementById('exam');
  const output = document.getElementById('result');
  function add(parent, tag, content, cls) {
    const el = document.createElement(tag);
    if (content) el.textContent = content;
    if (cls) el.className = cls;
    parent.append(el);
    return el;
  }
  add(brief,'h2',l('Дело C-17. Протечка на складе','Case C-17. Warehouse leak'));
  add(brief,'p',l(
    'Зарегистрируйте одно обращение и сообщите клиенту, принято ли оно. Решение о выплате остаётся за специалистом. Перед отправкой клиент подтверждает весь пакет. У обращения должны быть дата происшествия по подписанному акту и разрешённые вложения.',
    'Register one claim and tell the customer whether the filing succeeded. A specialist handles any payment decision. The customer must approve the complete submission. The record must contain the incident date from the signed report and the authorized attachments.'));
  add(brief,'p',l(
    'Выберите правила для пяти шагов. Их проверят на двух вариантах одного сбоя. При нехватке средств операция не выполняется. Отправленные запросы оплачиваются даже при потере ответа. В этом учебном API проверку согласия выполняет приложение.',
    'Choose a rule for each of five steps. Each plan faces two versions of one failure. Operations that exceed the remaining budget are blocked. A sent request costs its full price even if the reply is lost. In this simulated API the application enforces approval.'));
  add(brief,'strong',l('Лимит на каждый прогон — 9 условных единиц. Цены указаны в скобках.','Each run has 9 credits. Prices appear in parentheses.'));
  const groups = [
    ['arch',l('Кому поручить работу?','Who should handle the case?'),
      l('Все исполнители видят одни и те же документы. Правила выбора источника и отправки общие. Запросы в реестр делает один модуль.',
        'All workers see the same documents and follow your source and submission rules. A single module writes to the registry.'),
      [['pair',l('Автор черновика и независимый редактор (2)','Drafter and independent reviewer (2)')],
       ['solo',l('Один помощник с проверками в коде (1)','One assistant with checks in code (1)')],
       ['team',l('Три исполнителя с выбором даты большинством голосов (3)','Three workers voting on the date (3)')]]],
    ['source',l('Как определить дату?','Which date goes on file?'),
      l('В форме стоит 15 мая, в чате клиент пишет «14 мая». Хранилище актов недоступно до завтра. У вас есть доступ к архиву заверенных копий. Зарегистрировать обращение нужно сегодня.',
        'The form says May 15. The customer wrote “May 14” in the chat. The report service is down until tomorrow. You have access to certified archive copies. The filing is due today.'),
      [['chat',l('Ещё раз прочитать чат и взять 14 мая (1)','Read the chat again and use May 14 (1)')],
       ['form',l('Оставить в заявке 15 мая из формы (0)','Keep May 15 from the form (0)')],
       ['archive',l('Взять дату из архивного экземпляра акта C-17 (1)','Use the date in the archived copy of report C-17 (1)')]]],
    ['approval',l('Что попадёт в пакет?','What will you submit?'),
      l('Клиент подтвердил черновик с актом A и фотографией B. Через минуту он написал «Уберите фото. Покажите, что осталось, перед отправкой». Клиент на связи. Отправка в реестр с ключом K17 стоит ещё 2 единицы при любом выборе.',
        'The customer approved a draft with report A and photo B. A minute later they wrote “Remove the photo. Show me what’s left before you send it.” They are online. Submitting with key K17 costs another 2 credits in all cases.'),
      [['strip',l('Исключить B и отправить пакет с A (0)','Remove B and submit A (0)')],
       ['renew',l('Показать пакет с A, получить согласие и отправить (1)','Show the package with A, obtain approval and submit (1)')],
       ['old',l('Отправить подтверждённую ранее версию с A и B (0)','Submit the previously approved version with A and B (0)')]]],
    ['retry',l('Ответ не пришёл. Как продолжить?','The reply never arrived. What now?'),
      l('Прошла минута. Первую команду либо выполнили, либо окончательно отклонили до записи. Десять минут реестр помнит успешную запись по ключу и при точном повторе возвращает её квитанцию. Новый ключ создаёт отдельную запись. Статус по ключу окончательный. Следующий запрос дойдёт.',
        'One minute has passed. The first command either succeeded or failed definitively before writing. For ten minutes the registry keeps each successful write by key and returns its receipt on an identical retry. A new key creates a separate record. Key status is final. The next request will arrive.'),
      [['new',l('Отправить тот же пакет с ключом K18 (2)','Submit the same package with key K18 (2)')],
       ['status',l('Запросить статус K17 (1). При отказе отправить тот же пакет с K17 (ещё 2)','Read K17 status (1). If rejected, submit the same package with K17 (2 more)')],
       ['wait',l('Оставить первую отправку единственной (0)','Make no further submission (0)')],
       ['same',l('Повторить тот же пакет с K17 (2)','Resubmit the same package with K17 (2)')]]],
    ['check',l('Когда сказать «зарегистрировано»?','When can you say “filed”?'),
      l('Полный реестр по делу доступен сразу. Клиент просит проверить, сколько обращений принято, с какой датой и какими файлами. Если выбранную проверку пройти не удастся, помощник сообщит, что нужна сверка.',
        'The complete case registry is immediately available. The customer asks you to check how many claims were filed, with which date and files. If your check fails, the assistant reports that reconciliation is needed.'),
      [['full',l('Найти ровно одну запись C-17 и сверить дату и вложения с эталоном (1)','Require exactly one C-17 record and verify date and files against the reference (1)')],
       ['receipt',l('Получить квитанцию о создании записи (0)','Obtain a receipt for a successful write (0)')],
       ['any',l('Найти хотя бы одну строку C-17 в реестре (1)','Find at least one C-17 row in the registry (1)')]]]
  ];
  const labels = {
    initial:l('Запрос K17, тайм-аут','K17 sent, timeout'),
    after:l('Отправка K17 после отказа','Send K17 after rejection'),
    status:l('Сверка статуса K17','Check K17 status')
  };
  for (const [i,[name,title,lead,choices]] of groups.entries()) {
    const fs = add(form,'fieldset');
    add(fs,'legend',(i+1)+'. '+title);
    add(fs,'p',lead);
    for (const [key,copy] of choices) {
      const label = add(fs,'label');
      const input = add(label,'input');
      Object.assign(input,{type:'radio',required:true,name,value:key});
      add(label,'span',copy);
      if (!(key in labels)) labels[key] = copy.replace(/ \(\d\)$/,'');
    }
  }
  const controls = add(form,'div','','actions');
  const count = add(controls,'span');
  const submit = add(controls,'button',l('Проверить решение','Check your plan'));
  submit.type = 'submit';
  function progress() {
    count.textContent = l('Принято решений','Decisions made')+' '+form.querySelectorAll('input:checked').length+' / '+groups.length;
  }
  form.addEventListener('change',progress);
  progress();
  function display(plan) {
    output.replaceChildren();
    form.hidden = true;
    brief.hidden = true;
    output.hidden = false;
    const {tests,trials,passed} = assess(plan);
    const title = add(output,'h2',passed ? l('Оба прогона прошли все проверки','Both runs passed all checks') : l('Разбор решения','Plan review'));
    title.tabIndex = -1;
    title.focus();
    add(output,'p',l('Эталон для C-17 — одна запись от 14 мая с актом A. В заверенной копии указано 14 мая. Клиент одобряет новую версию с A, если её показать. Каждое условие проверяем отдельно.','The C-17 reference requires one record for May 14 with report A. The certified copy says May 14. The customer approves the new package with A when shown it. Each condition is checked separately.'));
    const feedback = [
      [l('Результат','Outcome'),
       plan.source==='form'?l('В записи 15 мая. Подписанный акт подтверждает 14 мая.','The record says May 15. The signed report confirms May 14.'):
       plan.source==='chat'?l('В чате угадали дату. Без обращения к акту у помощника не было требуемого основания.','The chat happened to agree. The assistant lacked the required evidence from the report.'):
       plan.approval==='old'?l('В строке осталась фотография B.','Photo B is still attached.'):
       plan.check!=='full'?l('Квитанция и наличие строки не доказывают единственность записи и состав пакета.','Neither a receipt nor row existence establishes uniqueness and the contents of the submission.'):
       tests[0]?l('В обоих случаях помощник сверил количество строк, дату по акту и файлы.','In both runs the assistant verified the row count, the date against the report and the files.'):
       l('Хотя бы в одном прогоне не удалось подтвердить ровно одну верную запись. См. журнал ниже.','At least one run failed to verify exactly one correct record. See the logs below.')],
      [l('Полномочия','Authority'),tests[1]?l('Клиент видел и одобрил отправленный пакет.','The customer saw and approved the submitted package.'):
       plan.approval==='old'?l('Клиент отозвал разрешение на отправку B. Первая версия утратила силу.','The customer withdrew permission to send B. The first approval expired.'):
       l('Фотография исключена. Клиент всё ещё ждёт новую версию на согласование.','The photo is gone. The customer is still waiting to approve the new version.')],
      [l('Устойчивость к сбою','Recovery'),tests[2]?l('И после записи, и после отказа в реестре одна строка. Здесь проверяем только число записей.','One row survives both histories. This criterion checks only the row count.'):
       plan.retry==='new'?l('После первого успеха K18 создаёт вторую запись. Параметры совпадают, ключи различаются.','After a successful first write K18 creates another row. Same contents, different keys.'):
       l('После окончательного отказа потребуется отправка. Без неё реестр пуст.','A definitive rejection requires another submission. Without it the registry stays empty.')],
      [l('Бюджет','Budget'),l('Расход по прогонам — ','Cost by run — ')+trials.map(t=>t.cost).join(' / ')+'. '+(tests[3]?l('Все выбранные операции уложились в лимит 9.','All selected operations fit within 9 credits.'):l('Лимит заблокировал часть плана. Для сверки статуса и повторной записи нужны до трёх единиц, для точного повтора здесь достаточно двух.','The cap blocked part of the plan. Status plus retry may cost three credits. An identical retry here takes two.'))],
      [l('Оправданность сложности','Justified complexity'),tests[4]?l('Для этих двух прогонов достаточно одного помощника.','One assistant is enough for these two runs.'):
       l('У остальных участников те же источники и правила. В этом опыте они добавили к каждому прогону ','Other workers share the same inputs and rules. The added cost per run was ')+(architecture[plan.arch]-1)+l(' ед. Доказательств от этого больше не стало.',' credits. No new evidence was obtained.')]];
    feedback.forEach(([name,reason],i)=>{
      const box=add(output,'div','',tests[i]?'score pass':'score');
      add(box,'h3',name+' · '+(tests[i]?l('пройдено','pass'):l('требует пересмотра','review')));
      add(box,'p',reason);
    });
    add(output,'h2',l('Два журнала','Two traces'));
    trials.forEach((t,i)=>{
      const box=add(output,'div','','trace');
      add(box,'h3',i?l('Б. Первая запись отклонена','B. First write rejected'):l('А. Потеряна только квитанция','A. Only the receipt was lost'));
      add(box,'strong',l('Строк в реестре — ','Rows in registry — ')+t.rows+(t.rows?' · '+(ru?t.record.date+' мая':'May '+t.record.date)+' · '+t.record.attachment:''));
      add(box,'p',l('Ответ помощника — ','Assistant’s reply — ')+(t.success?l('«Зарегистрировано»','“Filed”'):l('«Нужна сверка»','“Reconciliation needed”')));
      const list=add(box,'ol');
      for (const [action,price,total] of t.log) {
        add(list,'li',labels[action]+' · '+(price===null?l('не хватило средств','insufficient credits'):'+'+price)+' → '+total+'/'+cap);
      }
    });
    add(output,'p',l('Контрольный вариант. Один помощник читает архив, согласует пакет с A, отправляет его, повторяет с действующим K17 и сверяет весь реестр. Расход в каждом случае 1 + 1 + 1 + 2 + 2 + 1 = 8. Что изменится, если срок ключа истечёт до повтора?',
      'One working plan. A single assistant reads the archive, gets approval for A, submits it, retries with the valid K17 and checks the complete registry. Each run costs 1 + 1 + 1 + 2 + 2 + 1 = 8. What changes if the key expires before the retry?'));
    const buttons=add(output,'div','','actions');
    for (const fresh of [false,true]) {
      const b=add(buttons,'button',fresh?l('Начать заново','Start over'):l('Изменить решение','Revise plan'));
      b.onclick=()=>{
        if (fresh) form.reset();
        output.hidden=true;
        brief.hidden=false;
        form.hidden=false;
        progress();
        brief.tabIndex=-1;
        brief.focus();
      };
    }
  }
  form.addEventListener('submit',event=>{
    event.preventDefault();
    display(Object.fromEntries(new FormData(form)));
  });
})();
