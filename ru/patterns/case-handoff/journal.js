const get = id => document.getElementById(id);
const ru = document.documentElement.lang === "ru";
const t = (r, e) => ru ? r : e;
const scenario = get("scenario");
const current = get("current");
let data, pos = 0, revealed = false;

function add(parent, tag, text, cls = "") {
  const node = document.createElement(tag);
  node.className = cls;
  node.textContent = text;
  parent.append(node);
  return node;
}

function describe(r) {
  const x = r.observation;
  const events = {
    timeout: t("Минута прошла. По T1 нет подтверждения.", "A minute has passed. No acknowledgement for T1."),
    read: t("В реестре указано, что A принял T1.", "The registry shows A accepted T1."),
    inspect: t("По акту " + x + " был один подъём. В счёте два.",
               x + " confirms one trip upstairs. The invoice lists two."),
    M3: t("Клиент назвал номер накладной ", "The customer supplied waybill number ") + x + ".",
    M4: t("Клиент приложил снимок ", "The customer attached photo ") + x + ".",
    returned: t("Поддержка приняла обращение с заключением, номером и ссылкой на F52.",
                "Support accepted the return with the finding, number and link to F52."),
    denied: t("Хранилище отказало в доступе к F52.", "Storage denied access to F52."),
    granted: t("Поддержке разрешили открыть F52 по ОБ-73.", "Support may now open F52 for ОБ-73."),
    restricted: t("Правила запрещают поддержке просмотр F52.", "Policy bars support from viewing F52."),
    complete: t("Страница видна целиком, включая подпись.", "The entire page is visible, including the signature."),
    cropped: t("Нижний край с подписью обрезан.", "The bottom edge with the signature is missing."),
    storageTimeout: t("Хранилище не ответило вовремя.", "Storage timed out."),
  };
  return events[r.event] ?? events[x === "timeout" ? "storageTimeout" : x];
}

const actions = {
  read_owner: t("Сверить T1 с реестром до назначения B.", "Read T1 before assigning B."),
  inspect: t("Сверить начисление по M2 с актом подъёма.", "Check M2 against the service record."),
  collect: t("Собрать недостающие документы для корректировки.", "Collect the remaining evidence for the adjustment."),
  return: t("Передать поддержке заключение и сведения из M3 и M4.", "Return the finding and evidence from M3 and M4 to support."),
  open: t("Открыть снимок от имени поддержки.", "Open the photo as support."),
  check_access: t("Попросить специалиста проверить права. Снимок пока не виден.", "Ask a specialist to check access. The photo is still unread."),
  reopen: t("Открыть F52 ещё раз и проверить подпись.", "Reopen F52 and check the signature."),
  ready: t("Пакет готов. Можно оформить заявку.", "Packet ready. Support can file the request."),
  ask_full_page: t("Попросить клиента снять всю страницу с подписью.", "Ask the customer for a new photo of the entire signed page."),
  policy_review: t("Выяснить, кто вправе оформить заявку. Не просить копию в обход запрета.", "Check who may file the request. Do not ask for a copy to bypass the restriction."),
  pending: t("Продолжить проверку внутри службы. Причина сбоя пока неизвестна.", "Continue the internal review. The cause is still unknown."),
};

function render() {
  const rows = data[scenario.value];
  const row = rows[pos];
  get("previous").disabled = pos === 0;
  get("start").disabled = pos === 0 && !revealed;
  get("next").disabled = !revealed || pos === rows.length - 1;
  get("reveal").disabled = revealed;
  current.replaceChildren();
  add(current, "small", t("Шаг ", "Step ") + row.step + " · " + row.event + " / " + row.observation);
  add(current, "h2", describe(row));
  const e = row.evidence;
  const facts = [row.source, e.record, e.adjustment && e.adjustment + " ₽", e.waybill, e.file];
  add(current, "p", facts.filter(Boolean).join(" · "), "facts");
  if (revealed) {
    const owner = row.owner === "support" ? t("поддержка", "support") : row.owner;
    add(current, "strong", owner ? t("Владелец — ", "Owner · ") + owner :
      t("Поддержка пока не знает владельца", "Support does not yet know the owner"));
    add(current, "p", actions[row.action], "answer");
  } else {
    add(current, "p", t("Кто ведёт обращение? Какое действие обосновано сейчас?",
                        "Who owns the ticket? What can you do now?"));
  }
  const log = get("log");
  log.replaceChildren();
  for (const r of rows.slice(0, pos + 1)) {
    const li = add(log, "li", describe(r));
    if (r.step <= pos || revealed) add(li, "span", (r.owner || "?") + " → " + r.action);
  }
}

function go(index) {
  pos = index;
  revealed = false;
  render();
}

get("reveal").onclick = () => { revealed = true; render(); };
get("next").onclick = () => go(pos + 1);
get("previous").onclick = () => go(pos - 1);
get("start").onclick = () => go(0);
scenario.onchange = () => go(Math.min(pos, 6));
try {
  const response = await fetch("journal-replay.json");
  if (!response.ok) throw Error(response.status);
  data = await response.json();
  go(0);
  scenario.disabled = false;
} catch {
  add(current, "p", t("Журнал недоступен. Скачайте пример на Python.",
                      "Log unavailable. Download the Python example."));
}
