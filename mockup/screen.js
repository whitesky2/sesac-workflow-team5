const courses = JSON.parse(document.getElementById("course-data").textContent);
const el = id => document.getElementById(id);
const byId = id => courses.find(c => c.id === Number(id));
const baseDate = JSON.parse(document.getElementById("today-data").textContent)
  || new Date(Date.now()+9*3600000).toISOString().slice(0,10);
const money = n => n.toLocaleString("ko-KR") + "원";
const source = c => '<span class="ref">[문단 ' + c.paragraph + ']</span>';
const escapeText = value => String(value).replace(/[&<>"']/g, ch =>
  ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
const official = '<a href="https://www.gwangjin.go.kr/" target="_blank" rel="noopener">광진구청 공식 안내 열기 ↗</a>';
const fileTool = "파일 데이터 읽어오는 도구";
const icons = {
  home:'<path d="m3 10 9-7 9 7v10h-6v-7H9v7H3z"/>',
  book:'<path d="M3 5c4-1 6 0 9 2 3-2 6-3 9-2v13c-4-1-7 0-9 2-3-2-6-3-9-2zM12 7v13"/>',
  chat:'<path d="M4 4h16v12H9l-5 4z"/><path d="M8 8h8m-8 4h5"/>',
  bookmark:'<path d="M6 3h12v18l-6-4-6 4z"/>', plus:'<path d="M12 5v14M5 12h14"/>',
  pin:'<path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 1 1 14 0z"/><circle cx="12" cy="10" r="2"/>',
  menu:'<path d="M4 6h16M4 12h16M4 18h16"/>', send:'<path d="M12 19V5m-6 6 6-6 6 6"/>',
  moon:'<path d="M19.5 15.5A8 8 0 0 1 9 4a8.5 8.5 0 1 0 10.5 11.5z"/>',
  price:'<path d="M3 4h8l10 10-7 7L3 10z"/><circle cx="7.5" cy="8" r="1"/>',
  left:'<path d="m15 18-6-6 6-6"/>',right:'<path d="m9 18 6-6-6-6"/>',
  clock:'<circle cx="12" cy="12" r="8"/><path d="M12 8v4.5l3 2"/>',
  calendar:'<rect x="3.5" y="5" width="17" height="15" rx="2"/><path d="M8 3v4m8-4v4M3.5 10h17"/>',
  external:'<path d="M13 5h6v6m0-6-9 9"/><path d="M10 5H5v14h14v-5"/>',
  bell:'<path d="M18 9a6 6 0 1 0-12 0c0 5-2 6-2 6h16s-2-1-2-6"/><path d="M10.5 20a2 2 0 0 0 3 0"/>'
};
function icon(name) {
  return '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'+icons[name]+'</svg>';
}
document.querySelectorAll("[data-icon]").forEach(n => n.innerHTML = icon(n.dataset.icon));
function askButton(text, face = text) {
  return '<button data-ask="'+escapeText(text)+'">'+face+'</button>';
}
function coursePose(course) {
  if (!course) return "wave";
  if (/탁구/.test(course.name)) return "ping";
  if (/요가|필라테스|단전|국선/.test(course.name)) return "yoga";
  if (/댄스|줌바|에어로빅|노래|악기|가요|합창/.test(course.name) || course.category === "노래/악기") return "dance";
  if (["어학", "외국어", "서예/미술"].includes(course.category)) return "reading";
  return course.category === "운동" ? "fitness" : "wave";
}
function clay(pose) {
  return '<span aria-hidden="true" class="clay '+pose+'"></span>';
}
const greeting = "<p>어떤 수업을 듣고 싶으세요?</p>";
const outside = "강좌 목록 문서에서 확인할 수 있는 정보를 찾지 못했어요. 강좌의 자격증 취득 여부와 상세 내용은 해당 기관의 공식 강좌 안내 페이지에서 확인해 주세요. 날씨는 기상청 등 공식 날씨 서비스에서 확인해 주세요.";
const saved = new Set(), registeredAlerts = new Set(), pendingAlerts = new Map(), chats = [];
let notificationStatusLoading = document.body.hasAttribute("data-log-turns");
const [baseYear, baseMonth] = baseDate.split("-").map(Number);
let calendarMonth = new Date(baseYear, baseMonth - 1, 1);
let selectedDate = baseDate;
let chat;
let schedulePage = 0;
let selectedSchedulePeriod = null;
let coursePage = 0;
const schedulesPerPage = 3;
const scheduleLetters = "ABC";

let sendEntryToServer;
let writingHistory = false;
const pendingEntries = [];
const failedHistoryEntries = [];

// 이 앱에서 연 대화별로 보관한다. 방문자 공통 식별자는 만들지 않는다.
const historyPrefix = "sesac.course-chat.v1:";
const knownTurns = new Map();
let browserStorageAvailable = true;
const savedKey = "sesac.saved-courses.v1";
let statusTimer;

function showStatus(message) {
  const inDialog = el("content-dialog").open;
  const status = el(inDialog ? "content-status" : "action-status");
  status.textContent = message;
  status.hidden = false;
  clearTimeout(statusTimer);
  statusTimer = setTimeout(() => {status.textContent = ""; status.hidden = true;}, 4500);
}

function restoreSaved() {
  try {
    const ids = JSON.parse(localStorage.getItem(savedKey) || "[]");
    if (Array.isArray(ids)) ids.forEach(id => {if (byId(id)) saved.add(Number(id));});
  } catch { /* 저장소를 사용할 수 없으면 현재 화면에서만 유지한다. */ }
}

function syncCourseControls() {
  el("saved-count").textContent = saved.size;
  document.querySelectorAll("[data-save]").forEach(button => {
    const on = saved.has(Number(button.dataset.save));
    button.setAttribute("aria-pressed", String(on));
    if (button.classList.contains("ccard-mark")) button.classList.toggle("on", on);
    else button.textContent = on ? "관심 해제" : "관심 강좌 저장";
  });
  document.querySelectorAll("[data-alert]").forEach(button => {
    const id = Number(button.dataset.alert);
    const pending = pendingAlerts.has(id);
    const registered = pending ? pendingAlerts.get(id) : registeredAlerts.has(id);
    button.disabled = notificationStatusLoading;
    button.setAttribute("aria-pressed", String(registered));
    button.setAttribute("aria-busy", String(pending));
    button.innerHTML = icon("bell") + (registered ? "알림 취소" : "알림 추가");
  });
}

function applicationLink(course) {
  if (!course.application_url) return "";
  return '<a class="ccard-apply" href="'+escapeText(course.application_url)+
    '" target="_blank" rel="noopener noreferrer">'+icon("external")+escapeText(course.application_label)+'</a>';
}

function notificationButton(course) {
  return '<button class="ccard-alert" data-alert="'+course.id+'">'+icon("bell")+'알림 추가</button>';
}

function toggleSaved(id) {
  if (!byId(id)) return;
  const removed = saved.delete(id);
  if (!removed) saved.add(id);
  try {localStorage.setItem(savedKey, JSON.stringify([...saved]));}
  catch {showStatus("브라우저에 관심 강좌를 저장할 수 없어요."); syncCourseControls(); return;}
  syncCourseControls();
  showStatus(removed ? "관심 강좌에서 해제했어요." : "관심 강좌에 저장했어요.");
}

function showSearchResults(ids, notice, tools = []) {
  const list = ids.map(byId).filter(Boolean);
  const section = el("search-results");
  section.hidden = false;
  section.innerHTML = '<h3>검색 강좌 · '+list.length+'개</h3>'+
    (list.length ? courseRows(list) : '<p>검색 자료에서 강좌를 찾지 못했어요.</p>')+
    '<details class="trace"><summary>검색 과정</summary><p>사용한 기능 · '+
    tools.map(escapeText).join(" → ")+'</p></details>';
  el("search-status").textContent = notice || "유사 강좌 검색을 마쳤어요.";
  syncCourseControls();
}

el("course-search-form").onsubmit = e => {
  e.preventDefault();
  const query = el("course-query").value.trim();
  if (!query) return;
  if (!sendEntryToServer) {
    el("search-status").textContent = "검색 연결을 준비하고 있어요. 잠시 후 다시 시도해 주세요.";
    return;
  }
  el("course-search-form").querySelector("button").disabled = true;
  el("search-status").textContent = "강좌를 검색하고 있어요.";
  el("search-results").hidden = true;
  pendingEntries.push({operation:"search_courses", query});
  flushEntries();
};

function showContent(title, html, mode) {
  if (el("modal").open) el("modal").close();
  const dialog = el("content-dialog");
  dialog.dataset.mode = mode;
  el("content-title").textContent = title;
  el("content-body").innerHTML = html;
  el("content-status").textContent = "";
  if (!dialog.open) dialog.showModal();
  syncCourseControls();
}

function openCourseDetail(course) {
  if (!course) return;
  const inChat = !el("chat-view").hidden;
  if (inChat && chat.lastCourseIds.includes(course.id)) chat.selectedCourseId = course.id;
  const details = attributes(course).map(([key,value]) =>
    '<dt>'+escapeText(key)+'</dt><dd>'+escapeText(value)+'</dd>').join("");
  const actions = '<div class="dialog-actions">'+
    '<button data-save="'+course.id+'">관심 강좌 저장</button>'+
    applicationLink(course)+notificationButton(course)+'</div>';
  showContent(course.name, source(course)+'<dl>'+details+'</dl><p>'+official+'</p>'+actions, "detail");
  if (inChat && chat.selectedCourseId === course.id) showStatus("다음 질문의 대상으로 선택했어요.");
}

function openCourseList(title, list) {
  showContent(title, list.length ? courseRows(list) : '<p>해당 강좌가 없어요.</p>', "list");
}

function cacheEntry(entry, synced) {
  try {
    localStorage.setItem(historyPrefix + (entry.turnId || entry.conversationId + ":delete"),
      JSON.stringify({entry, synced}));
  } catch {
    browserStorageAvailable = false;
  }
}

function appendStoredTurn(entry) {
  const previous = knownTurns.get(entry.turnId);
  if (previous && previous.number === entry.number) return;
  knownTurns.set(entry.turnId, entry);
  let item = chats.find(c => c.id === entry.conversationId);
  if (!item) {
    item = newChat(entry.conversationId);
    chats.unshift(item);
  }
  item.turnNumber = Math.max(item.turnNumber, entry.number);
  const turns = [...knownTurns.values()].filter(t => t.conversationId === item.id)
    .sort((a,b) => a.number-b.number);
  item.messages = turns.flatMap(t => t.messages).map(m =>
    m.role === "user" ? {role:"user",text:m.text} : botMessage(m.text, m.presentation)
  );
  const context = item.messages.findLast(m => m.presentation?.context)?.presentation.context;
  if (context) {
    item.lastCourseIds = context.last_course_ids || [];
    item.selectedCourseId = context.selected_course_id ?? null;
    item.notificationPending = context.notification_pending === true;
    item.notificationCandidateIds = context.notification_candidate_ids || [];
  }
  item.title = item.messages.find(m => m.role === "user")?.text || "강좌 상담";
}

function restoreBrowserHistory() {
  try {
    const records = [];
    for (let i=0; i<localStorage.length; i++) {
      const key = localStorage.key(i);
      if (!key?.startsWith(historyPrefix)) continue;
      const record = JSON.parse(localStorage.getItem(key));
      if (record?.entry) records.push(record);
    }
    const deleted = new Set(records.filter(r => r.entry.operation === "delete").map(r=>r.entry.conversationId));
    records.sort((a,b) => (a.entry.createdAt || 0) - (b.entry.createdAt || 0) || a.entry.number-b.entry.number);
    for (const {entry,synced} of records) {
      if (entry.operation === "save" && deleted.has(entry.conversationId)) {
        knownTurns.set(entry.turnId, entry);
        continue;
      }
      if (entry.operation === "save") appendStoredTurn(entry);
      else if (entry.operation !== "delete") continue;
      if (!synced) pendingEntries.push(entry);
    }
  } catch {
    browserStorageAvailable = false;
  }
}

function connectHistory(sendEntry, historyEnabled) {
  sendEntryToServer = sendEntry;
  if (!historyEnabled) return;
  const keys = [...new Set([...knownTurns.values(), ...pendingEntries].map(entry => entry.conversationId))];
  pendingEntries.unshift({operation:"restore", keys}, {operation:"notification_status"});
  pendingEntries.push({operation:"check_notifications"});
  flushEntries();
  window.setInterval(() => {
    pendingEntries.push({operation:"check_notifications"});
    flushEntries();
  }, 30000);
}

async function flushEntries() {
  if (!sendEntryToServer || writingHistory || !pendingEntries.length) return;
  writingHistory = true;
  el("history-retry").hidden = true;

  try {
    while (pendingEntries.length) {
      const entry = pendingEntries[0];
      const labels = {
        save:"대화를 저장하고 있어요.",
        delete:"대화를 삭제하고 있어요.",
        restore:"지난 채팅을 불러오고 있어요.",
        register_notification:"신청 시작 알림을 등록하고 있어요.",
        cancel_notification:"신청 알림을 취소하고 있어요.",
        notification_status:"",
        search_courses:"강좌를 검색하고 있어요.",
        chat:"강좌 상담 답변을 준비하고 있어요.",
        check_notifications:""
      };
      el("history-status").textContent = labels[entry.operation] || "";
      try {
        const wireEntry = entry.operation === "chat"
          ? {operation:"chat", query:entry.query, context:entry.context} : entry;
        const response = await sendEntryToServer(wireEntry);
        if (entry.operation === "restore") {
          const rows = response.turns;
          const found = new Set(rows.map(row => row.conversationId));
          for (const id of entry.keys) {
            if (!found.has(id) && !pendingEntries.some(e => e.conversationId === id)) removeChat(id);
          }
          for (const row of rows) {
            if (pendingEntries.some(e=>e.operation==="delete" && e.conversationId===row.conversationId)) continue;
            const turn = {...knownTurns.get(row.turnId), ...row, operation:"save"};
            appendStoredTurn(turn);
            cacheEntry(turn, true);
          }
          render();
        } else if (entry.operation === "search_courses") {
          showSearchResults(response.course_ids || [], response.search_notice, response.search_tools);
        } else if (entry.operation === "chat") {
          finishChat(entry, response);
        } else if (entry.operation === "notification_status") {
          registeredAlerts.clear();
          for (const id of response.registered_ids || []) if (byId(id)) registeredAlerts.add(id);
          notificationStatusLoading = false;
          syncCourseControls();
        } else if (entry.operation === "register_notification" || entry.operation === "cancel_notification") {
          if (entry.operation === "register_notification") registeredAlerts.add(entry.course_id);
          else registeredAlerts.delete(entry.course_id);
          const desired = pendingAlerts.get(entry.course_id);
          if (desired !== registeredAlerts.has(entry.course_id)) {
            pendingEntries.push({operation:desired ? "register_notification" : "cancel_notification", course_id:entry.course_id});
          } else {
            pendingAlerts.delete(entry.course_id);
            if (response.toast) showStatus(response.toast);
          }
          syncCourseControls();
        } else if (entry.operation === "delete") {
          removeChat(entry.conversationId);
        } else if (entry.operation === "save" && pendingEntries.includes(entry)) {
          cacheEntry(entry, true);
        }
      } catch (error) {
        if (entry.operation === "search_courses") {
          el("search-status").textContent = error.message;
          el("search-results").hidden = true;
        } else if (entry.operation === "notification_status") {
          notificationStatusLoading = false;
          syncCourseControls();
          showStatus(error.message);
        } else if (entry.operation === "register_notification" || entry.operation === "cancel_notification") {
          pendingAlerts.delete(entry.course_id);
          syncCourseControls();
          showStatus(error.message);
        } else if (entry.operation === "chat") {
          finishChat(entry, {answer:error.message});
        } else if (pendingEntries.includes(entry)) {
          if (entry.operation !== "check_notifications") failedHistoryEntries.push(entry);
          el("history-status").textContent = error.message;
        }
      }
      if (entry.operation === "search_courses") el("course-search-form").querySelector("button").disabled = false;
      const index = pendingEntries.indexOf(entry);
      if (index >= 0) pendingEntries.splice(index,1);
    }
    if (failedHistoryEntries.length) {
      el("history-status").textContent = "일부 대화 기록을 동기화하지 못했어요.";
      el("history-retry").hidden = false;
    } else {
      el("history-status").textContent = browserStorageAvailable ? "" : "브라우저가 지난 채팅을 기억할 수 없어요.";
    }
  } catch (error) {
    el("history-status").textContent = error.message;
    el("history-retry").hidden = false;
  } finally {
    writingHistory = false;
  }
}

function recordTurn(firstMessage, target = chat) {
  const messages = target.messages.slice(firstMessage).map(message =>
    message.role === "user"
      ? {role:"user", text:message.text}
      : {role:"assistant", text:message.text || "", ...(message.presentation ? {presentation:message.presentation} : {})}
  );
  const entry = {
    operation:"save", conversationId:target.id, createdAt:Date.now(),
    turnId:firstMessage === 0 ? target.id : crypto.randomUUID(),
    number:++target.turnNumber,
    messages
  };
  knownTurns.set(entry.turnId, entry);
  cacheEntry(entry, false);
  if (document.body.hasAttribute("data-log-turns")) {
    pendingEntries.push(entry);
    flushEntries();
  } else if (!browserStorageAvailable) {
    el("history-status").textContent = "브라우저가 지난 채팅을 기억할 수 없어요.";
  }
}

function confirmRemoval(item) {
  if (!item || item.deleting) return;
  const dialog = el("delete-dialog");
  dialog.dataset.chatId = item.id;
  dialog.returnValue = "cancel";
  el("delete-description").textContent = "‘" + item.title + "’의 질문과 답변을 모두 삭제합니다.";
  dialog.showModal();
}

function requestCourseNotification(courseId) {
  if (!document.body.hasAttribute("data-log-turns")) {
    showStatus("신청 알림에 필요한 DB가 연결되지 않았어요.");
    return;
  }
  const id = Number(courseId);
  if (!byId(id) || notificationStatusLoading) return;
  if (pendingAlerts.has(id)) {
    pendingAlerts.set(id, !pendingAlerts.get(id));
    syncCourseControls();
    return;
  }
  const desired = !registeredAlerts.has(id);
  const operation = desired ? "register_notification" : "cancel_notification";
  pendingAlerts.set(id, desired);
  syncCourseControls();
  pendingEntries.push({operation,course_id:id});
  flushEntries();
}

function removeChat(id) {
  for (const [turnId,entry] of knownTurns) {
    if (entry.conversationId !== id) continue;
    knownTurns.delete(turnId);
    try {localStorage.removeItem(historyPrefix+turnId);} catch {browserStorageAvailable=false;}
  }
  try {localStorage.removeItem(historyPrefix+id+":delete");} catch {browserStorageAvailable=false;}
  const index = chats.findIndex(item => item.id === id);
  if (index < 0) return;
  const [removed] = chats.splice(index, 1);
  if (removed === chat) {
    chat = chats[0];
    if (!chat) {startChat(); return;}
  }
  render();
}

el("delete-dialog").addEventListener("close", e => {
  const dialog = e.target;
  if (dialog.returnValue !== "delete") return;
  const id = dialog.dataset.chatId;
  const item = chats.find(c => c.id === id);
  if (!item || item.deleting) return;
  if (!document.body.hasAttribute("data-log-turns")) {removeChat(id); return;}
  item.deleting = true;
  // 이미 전송한 저장은 끝날 때까지 기다리고, 아직 보내지 않은 문답은 삭제로 대체한다.
  for (let i = pendingEntries.length - 1; i >= 0; i--) {
    if (pendingEntries[i].conversationId === id) pendingEntries.splice(i, 1);
  }
  const deletion = {operation:"delete", conversationId:id};
  cacheEntry(deletion, false);
  pendingEntries.unshift(deletion);
  flushEntries();
});

function openOn(date) {
  return courses.filter(c => {
    if (selectedSchedulePeriod && c.enrol !== selectedSchedulePeriod) return false;
    const [start, end] = c.enrol.split("~");
    return start <= date && date <= end;
  });
}
function formatPeriod(period) {
  const [start, end] = period.split("~");
  const sameYear = start.slice(0, 4) === end.slice(0, 4);
  const display = value => (sameYear ? value.slice(5) : value).replaceAll("-", ".");
  return display(start) + " – " + display(end);
}

function setCalendarMonth(year, month) {
  const nextMonth = new Date(year,month,1);
  if (nextMonth.getTime() === calendarMonth.getTime()) return;
  calendarMonth = nextMonth;
  schedulePage = 0;
  selectedSchedulePeriod = null;
  coursePage = 0;
}

function drawCalendar() {
  const year = calendarMonth.getFullYear(), month = calendarMonth.getMonth();
  el("month-label").textContent = year+"년 "+(month+1)+"월";
  const prefix = year+"-"+String(month+1).padStart(2,"0")+"-";
  const first = new Date(year,month,1).getDay();
  const days = new Date(year,month+1,0).getDate();
  const dateOf = day => prefix+String(day).padStart(2,"0");
  const monthCourses = courses.filter(course => {
    const [start,end] = course.enrol.split("~");
    return start <= dateOf(days) && end >= dateOf(1);
  }).sort((a,b)=>a.enrol.split("~")[1].localeCompare(b.enrol.split("~")[1]) || a.id-b.id);
  // 접수 기간이 같은 강좌는 한 줄로 묶습니다.
  const groups = [], byPeriod = new Map();
  for(const course of monthCourses) {
    let group = byPeriod.get(course.enrol);
    if(!group) {byPeriod.set(course.enrol, group={enrol:course.enrol, courses:[]}); groups.push(group);}
    group.courses.push(course);
  }
  // 강좌가 많이 묶인 기간을 먼저 보여 줍니다.
  groups.sort((a,b)=>b.courses.length-a.courses.length || a.enrol.localeCompare(b.enrol));
  // 전체 일정의 막대는 접수 기간별 강좌 목록이나 단일 강좌 상세를 엽니다.
  const groupTarget = group => group.courses.length===1
    ? 'data-detail="'+group.courses[0].id+'"'
    : 'data-period="'+escapeText(group.enrol)+'"';
  const groupName = group => group.courses.length===1
    ? group.courses[0].name
    : group.courses[0].name+" 외 "+(group.courses.length-1)+"개";
  const groupPages = Math.ceil(groups.length/schedulesPerPage);
  schedulePage = Math.max(0,Math.min(schedulePage,groupPages-1));
  const groupOffset = schedulePage*schedulesPerPage;
  const visibleGroups = groups.slice(groupOffset,groupOffset+schedulesPerPage);
  const selectedGroupIndex = visibleGroups.findIndex(group => group.enrol === selectedSchedulePeriod);
  const selectedGroup = visibleGroups[selectedGroupIndex];
  const groupLabel = selectedGroup ? scheduleLetters[selectedGroupIndex]+" 그룹" : "";
  const courseCount = selectedGroup?.courses.length ?? 0;
  const coursePages = Math.ceil(courseCount/schedulesPerPage);
  coursePage = Math.max(0,Math.min(coursePage,coursePages-1));
  const courseOffset = coursePage*schedulesPerPage;
  const visibleCourses = selectedGroup?.courses.slice(courseOffset,courseOffset+schedulesPerPage) ?? [];

  el("schedule-key").innerHTML = visibleGroups.map((group, index) =>
    '<button type="button" class="key-item lane-'+index+'" data-schedule-period="'+escapeText(group.enrol)+
    '" aria-controls="calendar day-summary" aria-pressed="'+(index===selectedGroupIndex)+'">'+
    '<span class="lane-letter">'+scheduleLetters[index]+'</span><span><strong>접수 '+
    escapeText(formatPeriod(group.enrol))+'</strong><small>강좌 '+group.courses.length+'개</small></span></button>'
  ).join("");
  el("schedule-filter").hidden = !selectedGroup;
  el("schedule-scope").textContent = selectedGroup ? groupLabel+"만 표시" : "";

  const entries = selectedGroup
    ? visibleCourses.map(course => ({
      period: course.enrol, groupIndex: selectedGroupIndex, name: course.name,
      target: 'data-detail="'+course.id+'"', title: course.name+" · "+course.area+" · 접수 "+formatPeriod(course.enrol)
    }))
    : visibleGroups.map((group, groupIndex) => {
      const names = group.courses.slice(0,schedulesPerPage).map(course=>course.name).join(", ");
      const more = group.courses.length>schedulesPerPage ? " 등" : "";
      return {
        period: group.enrol, groupIndex, name: groupName(group), target: groupTarget(group),
        title: "접수 "+formatPeriod(group.enrol)+" · 강좌 "+group.courses.length+"개: "+names+more
      };
    });
  const html = ["일","월","화","수","목","금","토"].map(d=>'<span class="week-label">'+d+'</span>');
  for(let weekStart=1-first; weekStart<=days; weekStart+=7) {
    const week = [];
    for(let col=0;col<7;col++) {
      const day = weekStart+col;
      const position = 'style="grid-column:'+(col+1)+'"';
      if(day<1 || day>days) {
        week.push('<span class="pad-day" '+position+'></span>');
      } else {
        const date = dateOf(day);
        week.push('<button class="month-day" '+position+' data-date="'+date+'" aria-label="'+date+'" aria-pressed="'+(date===selectedDate)+'"><span class="day-number">'+day+'</span></button>');
      }
    }
    entries.forEach(({period, groupIndex, name, target, title},lane)=>{
      const [start,end] = period.split("~");
      const left = [start,dateOf(Math.max(1,weekStart))].sort().pop();
      const right = [end,dateOf(Math.min(days,weekStart+6))].sort()[0];
      if(left>right) return;
      const startCol = Number(left.slice(-2))-weekStart+1;
      const endCol = Number(right.slice(-2))-weekStart+2;
      const label = '<b>'+scheduleLetters[groupIndex]+'</b><span>'+escapeText(name)+'</span>';
      const accessibleTitle = escapeText(title);
      const shape = (left===start?' begins':'')+(right===end?' ends':'');
      const courseClass = selectedGroup ? ' course-range' : '';
      week.push('<button class="range-bar lane-'+groupIndex+courseClass+shape+'" style="grid-column:'+startCol+'/'+endCol+';grid-row:'+(lane+2)+'" '+target+' aria-label="'+accessibleTitle+'" title="'+accessibleTitle+'">'+label+'</button>');
    });
    html.push('<div class="range-week">'+week.join("")+'</div>');
  }
  el("calendar").innerHTML=html.join("");
  el("schedule-count").textContent = selectedGroup
    ? groupLabel+" 강좌 "+(courseOffset+1)+"–"+(courseOffset+visibleCourses.length)+" / "+courseCount
    : groups.length
      ? "접수 기간 "+(groupOffset+1)+"–"+(groupOffset+visibleGroups.length)+" / "+groups.length+" · 강좌 "+monthCourses.length+"개"
      : "이번 달 자료에 접수 일정이 없어요.";
  el("schedule-hint").textContent = selectedGroup
    ? groupLabel+" 안에서 강좌를 "+schedulesPerPage+"개씩 넘겨요."
    : groups.length ? "접수 기간을 "+schedulesPerPage+"개씩 넘겨요." : "";
  const activePage = selectedGroup ? coursePage : schedulePage;
  const pageCount = selectedGroup ? coursePages : groupPages;
  el("schedule-prev").disabled = activePage===0;
  el("schedule-next").disabled = activePage+1>=pageCount;
  const matches=openOn(selectedDate);
  const dayCards = selectedGroup && matches.length ? visibleCourses : matches.slice(0,schedulesPerPage);
  const [,m,d]=selectedDate.split("-").map(Number);
  const dayLabel = groupLabel ? groupLabel+" · " : "";
  el("day-summary").innerHTML='<div class="day-head"><h3>'+dayLabel+m+'월 '+d+'일 접수 강좌 · '+matches.length+'개</h3>'+
    (matches.length?'<button id="ask-day">'+(selectedGroup?'그룹 강좌 전체 보기':'전체 강좌 보기')+' ›</button>':'')+'</div>'+
    (dayCards.length?'<div class="day-courses">'+dayCards.map(c=>'<button class="course" data-detail="'+c.id+'"><strong>'+escapeText(c.name)+'</strong><small>'+escapeText(c.area)+' · '+money(c.fee)+' · '+escapeText(c.enrol)+'</small></button>').join("")+'</div>':'<p class="day-empty">자료에서 이 날짜에 접수하는 강좌를 찾지 못했어요.</p>');
}
function showPage(home) {
  el("home-view").hidden=!home;
  el("chat-view").hidden=home;
  el("chat-composer").hidden=home;
  el("page-title").textContent=home?"동네한수":"동네한수 상담";
  el("page-icon").innerHTML=icon(home?"home":"chat");
  el("home-nav").setAttribute("aria-current",home?"page":"false");
  if(home) el("history").querySelectorAll("[aria-current]").forEach(entry=>entry.removeAttribute("aria-current"));
  setMenu(false);
}
function trace(steps, tools = []) {
  return '<details class="trace"><summary>답변 근거와 처리 과정</summary><p>지난 노드 · '+
    [...steps, "화면 표시"].map(escapeText).join(" → ")+'</p><p>호출한 도구 · '+
    (tools.map(escapeText).join(", ")||"없음")+'</p></details>';
}
function botMessage(text, presentation) {
  if (!presentation) return {role:"bot", text, html:"<p>"+escapeText(text)+"</p>"};
  const list = (presentation.course_ids || []).map(byId).filter(Boolean);
  const danceResults = list.length > 1 && list.every(course => /스포츠댄스/.test(course.name));
  const summary = danceResults
    ? '<section class="answer-summary"><h3>평일 오전 스포츠댄스 '+list.length+'개 반을 찾았어요.</h3>'+
      '<p>수업 시간과 난이도를 비교해 원하는 반을 골라 보세요.</p>'+
      '<div class="answer-common"><span><b>장소</b> '+escapeText(list[0].area+' · '+list[0].room)+'</span>'+
      '<span><b>요일</b> '+escapeText(list[0].hours.split(/\s+\d{1,2}:\d{2}/)[0])+'</span>'+
      '<span><b>수강료</b> '+money(list[0].fee)+'</span></div>'+
      (list.some(course => /12:30/.test(course.hours))
        ? '<p class="answer-fit"><b>오전 시간 확인</b> 고급반은 12:30에 끝나요.</p>' : '')+
      '</section>'
    : '';
  const reasons = (danceResults ? [] : presentation.recommendations || []).map(item => {
    const course = byId(item.course_id);
    return course ? '<li><b>'+escapeText(course.name)+'</b> · '+escapeText(item.reason)+' '+source(course)+'</li>' : '';
  }).join("");
  const links = (danceResults ? [] : presentation.links || []).filter(link => /^https?:\/\//i.test(link.url))
    .map(link => '<p><a href="'+escapeText(link.url)+'" target="_blank" rel="noopener noreferrer">'+escapeText(link.label)+'</a></p>').join("");
  const html = (summary || '<p class="answer-text">'+escapeText(text)+'</p>')+
    (list.length ? courseRows(list, 0, true, false, true) : '')+
    (reasons ? '<ul>'+reasons+'</ul>' : '')+links+
    trace(presentation.visited_nodes || [], presentation.called_tools || []);
  return {role:"bot", text, presentation, html, pose:coursePose(list[0])};
}
function finishChat(entry, response) {
  const target = entry.target;
  target.busy = false;
  if (target.deleting || !chats.includes(target)) return;
  const presentation = response.context ? {
    course_ids:response.course_ids || [], recommendations:response.recommendations || [],
    links:response.links || [],
    visited_nodes:response.visited_nodes || [], called_tools:response.called_tools || [],
    context:response.context
  } : null;
  target.messages.push(botMessage(response.answer || "답변을 만들지 못했어요.", presentation));
  if (presentation) {
    target.lastCourseIds = presentation.context.last_course_ids || [];
    target.selectedCourseId = presentation.context.selected_course_id ?? null;
    target.notificationPending = presentation.context.notification_pending === true;
    target.notificationCandidateIds = presentation.context.notification_candidate_ids || [];
  }
  if (chat === target) render();
  recordTurn(entry.firstMessage, target);
}
function reply(content, steps, tools, course) {
  chat.messages.push({role:"bot",pose:coursePose(course),html:content+trace(steps,tools)});
}
function messageHtml(m) {
  if(m.role==="user") return '<article class="msg user" aria-label="내 질문"><p class="bubble">'+escapeText(m.text)+'</p></article>';
  return '<article class="msg"><div class="speaker">'+clay(m.pose || "wave")+'동네한수</div><div class="reply">'+m.html+'</div></article>';
}
function loadingMessage() {
  return '<article class="msg loading-message" role="status" aria-live="polite" aria-busy="true">'+
    '<div class="speaker">'+clay("dance")+'동네한수</div><div class="reply answer-loading">'+
    '<strong>추천할 강좌를 찾고 있어요</strong><p>시간과 난이도를 비교하고 있습니다.</p>'+
    '<div class="loading-cards" aria-hidden="true"><div class="loading-card"><i></i><b></b><em></em><em></em></div>'+
    '<div class="loading-card"><i></i><b></b><em></em><em></em></div></div>'+
    '<p class="loading-tip">평일 오전 수업을 먼저 확인하고 있어요. 잠시만 기다려 주세요.</p></div></article>';
}
function render() {
  const thread = el("thread");
  const empty = chat.messages.length===0;
  // 새 대화에서는 예시 질문을 입력창에 흐리게 띄워 줍니다.
  el("question").placeholder = "메시지를 입력하세요";
  thread.innerHTML = (empty ? el("welcome").innerHTML : chat.messages.map(messageHtml).join("")+(chat.busy?loadingMessage():""));
  if (empty) {
    const hasOpen = courses.some(c => {
      const [start,end] = c.enrol.split("~");
      return start <= baseDate && baseDate <= end;
    });
    thread.querySelector(".welcome-courses h3").textContent = hasOpen
      ? "지금 접수 중인 강좌 종류" : "자료에 수록된 강좌 종류";
    thread.querySelector("#welcome-courses").innerHTML = courseRows(welcomeCourses(6), 0, false, true, false);
  }
  el("history").innerHTML = chats.map((c,i)=>!c.messages.length ? "" : '<div class="history-row"><button class="history-entry" data-chat="'+i+'" aria-current="'+(c===chat)+'">'+icon("chat")+'<span>'+escapeText(c.title)+'</span></button><button class="history-delete" data-delete-chat="'+i+'" aria-label="'+escapeText(c.title)+' 대화 삭제">삭제</button></div>').join("") || '<p class="history-empty">질문하면 이곳에 대화가 쌓여요.</p>';
  // 이전 답변의 상대 번호는 새 검색 결과를 가리키지 않도록 합니다.
  const replies = thread.querySelectorAll(".msg");
  replies.forEach((item, index) => {
    if(index < replies.length-1) item.querySelectorAll("[data-ask]").forEach(button => button.hidden = true);
  });
  thread.querySelectorAll("[data-save]").forEach(button => {
    const on = saved.has(Number(button.dataset.save));
    // 카드의 북마크는 글자 대신 아이콘이라 눌린 상태만 바꿉니다.
    if(button.classList.contains("ccard-mark")) {
      button.classList.toggle("on", on);
      button.setAttribute("aria-pressed", String(on));
      return;
    }
    button.textContent = on ? "관심 해제" : "관심 강좌 저장";
  });
  el("saved-count").textContent = saved.size;
  el("form").querySelector("button").disabled = Boolean(chat.busy);
  syncCourseControls();
  const view = thread.parentElement;
  view.scrollTop = empty ? 0 : view.scrollHeight;
}
function newChat(id) {
  return {id,turnNumber:0,title:"강좌 상담",region:"",age:null,deferred:null,messages:[],pool:[],shown:[],selected:null,pending:"",
    lastCourseIds:[],selectedCourseId:null,notificationPending:false,notificationCandidateIds:[],busy:false};
}
function startChat() {
  if(!chat || chat.messages.length) {
    chat=newChat(crypto.randomUUID());
    chats.unshift(chat);
  }
  el("question").value=""; showPage(false); render();
}
function setMenu(open) {
  el("shell").classList.toggle("nav-open",open);
  document.querySelector(".mobile-menu").setAttribute("aria-expanded",String(open));
}
function attributes(c) {
  return [["장소",c.area+" "+c.room],["요일·시간",c.hours],["수강료",money(c.fee)],["접수 기간",c.enrol],["교육 기간",c.term],["수준",c.name.match(/초급|기초|중급|고급/)?.[0]||"확인 필요"]];
}
// 강좌 이름에서 급수와 차수를 떼어 "어떤 종류인지"만 남깁니다.
function courseKind(name) {
  return name
    .replace(/\d+년\s*\d분기\s*/, "")
    .replace(/\(.*?\)/g, "")
    .replace(/[A-Za-z\d]/g, "")
    .replace(/초급|중급|고급|기초|주간|야간|부/g, "")
    .replace(/교실|수업|회화/g, "")
    .replace(/\s+/g, "") || name;
}
// 새 대화 화면에 보여 줄 강좌. 오늘 접수 중인 것 가운데 종류가 겹치지 않게,
// 활동 분야(운동·어학)를 번갈아 골라 어떤 수업이 있는지 두루 보이게 합니다.
function welcomeCourses(limit=6) {
  const open=courses.filter(c=>{const [start,end]=c.enrol.split("~");return start<=baseDate&&baseDate<=end;});
  const pool=open.length?open:courses;
  const byCategory=new Map();
  const kinds=new Set();
  for(const course of pool) {
    const kind=course.category+"/"+courseKind(course.name);
    if(kinds.has(kind)) continue;
    kinds.add(kind);
    if(!byCategory.has(course.category)) byCategory.set(course.category,[]);
    byCategory.get(course.category).push(course);
  }
  const queues=[...byCategory.values()];
  const picked=[];
  while(picked.length<limit && queues.some(queue=>queue.length)) {
    for(const queue of queues) {
      if(!queue.length || picked.length===limit) continue;
      picked.push(queue.shift());
    }
  }
  return picked;
}
function courseRows(list, offset=0, numbered=true, compact=false, allowAlerts=true) {
  // 강좌 목록은 조건과 알림 버튼을 담은 가로 배열 카드로 보여 줍니다.
  // compact 는 어떤 종류가 있는지만 훑는 자리(새 대화 화면)에서 씁니다.
  const cards = list.map((c,i)=>{
    const number=offset+i+1;
    const name=escapeText(c.name);
    const period=c.enrol.split("~");
    // 같은 해면 끝 날짜의 연도를 줄여 한 줄에 들어가게 합니다.
    const until=period[0].slice(0,4)===period[1].slice(0,4)?period[1].slice(5):period[1];
    const head=compact
      ? '<span class="ccard-kind '+(c.category==="어학"?"kind-lang":"kind-sport")+'">'+escapeText(c.category)+'</span>'
      : '<div class="ccard-head">'+
          '<span class="ccard-kind '+(c.category==="어학"?"kind-lang":"kind-sport")+'">'+escapeText(c.category)+'</span>'+
          '<button class="ccard-mark'+(saved.has(c.id)?" on":"")+'" data-save="'+c.id+'" aria-pressed="'+saved.has(c.id)+'" aria-label="'+name+' 관심 강좌">'+icon("bookmark")+'</button>'+
        '</div>';
    const title='<button class="ccard-title" data-detail="'+c.id+'"><strong>'+(numbered?number+". ":"")+name+'</strong> '+source(c)+'</button>';
    if(compact) return '<article class="ccard compact"><div class="ccard-body">'+head+title+
      (allowAlerts ? '<button class="ccard-alert" data-alert="'+c.id+'">모집 시작 알림</button>' : '')+'</div></article>';
    return '<article class="ccard">'+
      '<div class="ccard-body">'+
        head+
        title+
        '<ul class="ccard-facts">'+
          '<li>'+icon("pin")+'<span>'+escapeText(c.area+" "+c.room)+'</span></li>'+
          '<li>'+icon("clock")+'<span>'+escapeText(c.hours)+'</span></li>'+
          '<li>'+icon("price")+'<span>'+money(c.fee)+'</span></li>'+
        '</ul>'+
        '<div class="ccard-enrol">'+icon("calendar")+'<span>접수 '+escapeText(period[0])+' ~ '+escapeText(until)+'</span></div>'+
        '<div class="ccard-actions">'+applicationLink(c)+(allowAlerts ? notificationButton(c) : '')+'</div>'+
      '</div>'+
    '</article>';
  }).join("");
  return '<div class="ccard-grid'+(compact?" compact":"")+'">'+cards+'</div>';
}
function listActions() {
  const controls=[];
  if(chat.shown.length>1) controls.push(askButton("1번과 2번 비교해줘"));
  if(chat.shown.length) controls.push(askButton("모집 알림 등록해줘","모집 알림 확인"));
  if(chat.shown.length<chat.pool.length) controls.push(askButton("다음 강좌 보여줘","다음 강좌 보기"));
  return '<div class="quick">'+controls.join("")+'</div>';
}
function showDetails(c, mode, fromSearch=false) {
  chat.selected=c; chat.pending="";
  const path=fromSearch?["강좌 검색"]:["이전 대화 확인"];
  const name=escapeText(c.name);
  let content='<p><b>'+name+'</b> '+source(c)+'</p>';
  if(mode==="alert") {
    content+='<p>접수 기간은 '+c.enrol+'입니다. 자료에 모집 시작 시각과 개별 신청 주소가 없어 모집 알림 등록을 보류했어요. 다음 모집 일정은 기관에서 확인해 주세요.</p>'+official;
    reply(content,[...path,"알림 대상 판단","관심 강좌 알림 등록","답변 생성"],[fileTool],c);return;
  }
  if(mode==="enrol") {
    const days=Math.round((Date.parse(c.enrol.split("~")[1])-Date.parse(baseDate))/86400000);
    const deadline=days>0?'마감까지 '+days+'일 남았어요':days===0?'오늘 마감해요':'마감 후 '+(-days)+'일 지났어요';
    content+='<p>접수 기간은 <b>'+c.enrol+'</b>입니다. 시안 기준일(2026. 12. 23.) 기준으로 '+deadline+'. [도구]</p><p>자료에 개별 신청 주소가 없어 광진구청 안내로 연결해요.</p>'+official;
  } else {
    content+='<dl>'+attributes(c).map(([k,v])=>'<dt>'+k+'</dt><dd>'+escapeText(v)+'</dd>').join("")+'</dl>';
  }
  if(chat.age!==null) content+='<p>이 강좌의 수강 대상 연령은 자료에 없어 '+chat.age+'세 신청 가능 여부는 기관 안내에서 확인해 주세요.</p>';
  content+='<div class="quick"><button data-save="'+c.id+'">'+(saved.has(c.id)?"관심 해제":"관심 강좌 저장")+'</button><button data-alert="'+c.id+'">모집 알림 확인</button></div>';
  reply(content,[...path,...(mode==="enrol"?["모집·신청 안내"]:[]),"근거 확인","답변 생성"],mode==="enrol"?[fileTool,"날짜 계산 도구"]:[fileTool],c);
}
function compare(list) {
  chat.pending="";
  if(list.length<2) {
    reply("<p>비교할 강좌가 두 개 이상 필요해요. 동네나 활동을 바꿔 검색해 주세요.</p>",["이전 대화 확인","조건 비교·추천","답변 생성"]);return;
  }
  const header=list.map(c=>'<th>'+escapeText(c.name)+' '+source(c)+'</th>').join("");
  const rows=attributes(list[0]).map(([key],i)=>'<tr><th>'+key+'</th>'+list.map(c=>'<td>'+escapeText(attributes(c)[i][1])+'</td>').join("")+'</tr>').join("");
  reply('<p>강좌별 수강 조건을 비교했어요.</p><div class="tabscroll"><table><thead><tr><th>조건</th>'+header+'</tr></thead><tbody>'+rows+'</tbody></table></div>',["이전 대화 확인","조건 비교·추천","근거 확인","답변 생성"],[fileTool],list[0]);
}
function askChoice(mode) {
  chat.pending=mode;
  const text=mode==="alert"?"어느 강좌의 모집 알림을 확인할까요?":"어느 강좌를 확인할까요?";
  reply('<p>'+text+' 강좌 이름이나 번호를 알려주세요.</p>'+courseRows(chat.shown),["이전 대화 확인",...(mode==="alert"?["알림 대상 판단"]:[]),"강좌 선택 요청","답변 생성"]);
}
function numbers(q) {
  const aliases={"첫":1,"한":1,"두":2,"세":3,"네":4,"다섯":5,"여섯":6};
  return [...q.matchAll(/(\d+)\s*번(?:째)?|(첫|한|두|세|네|다섯|여섯)\s*번째/g)].map(m=>Number(m[1]||aliases[m[2]]));
}
const areas=[...new Set(courses.map(c=>c.area))];
const districts = "종로구 중구 용산구 성동구 광진구 동대문구 중랑구 성북구 강북구 도봉구 노원구 은평구 서대문구 마포구 양천구 강서구 구로구 금천구 영등포구 동작구 관악구 서초구 강남구 송파구 강동구".split(" ");
const coveredDistricts = new Set(courses.map(c=>c.district));
function requestedRegion(text) {
  const compact=text.replace(/\s+/g,"");
  const district=districts.find(d=>compact.includes(d));
  const area=areas.find(a=>compact.includes(a)) || areas.map(a=>a.replace(/\d+/g,"")).find(a=>compact.includes(a));
  if(district) return area && coveredDistricts.has(district) ? area : district;
  if(area) return area;
  if(/서울(?:시)?전체|구전체|지역전체/.test(compact) || /^서울(?:특별시|시)?$/.test(compact)) return "서울 전체";
  return "";
}
const activity=["필라테스","영어회화","일본어회화","영어","일본어","탁구","요가","줌바","라인댄스","댄스","근력","에어로빅","단전도","국선도","체조","노래"];
function findCourses(q, relative, day = baseDate) {
  const explicitArea=requestedRegion(q);
  const area=explicitArea || chat.region;
  const matchesRegion=c=>area==="서울 전체" || c.district===area || c.area===area || c.area.replace(/\d+/g,"")===area;
  const subject=activity.find(s=>q.includes(s));
  const named=courses.filter(c=>q.includes(c.name)).sort((a,b)=>b.name.length-a.name.length)[0];
  const level=q.match(/초급|기초|중급|고급/)?.[0];
  const wrongArea=[...q.matchAll(/[가-힣]+구(?=에서|의|에|\s|$)/g)].some(m=>!["광진구","탁구"].includes(m[0]));
  const weekday=q.match(/([월화수목금토일])요일/)?.[1];
  const bound=q.match(/(\d+(?:\.\d+)?)\s*(만)?\s*원\s*(이하|미만|이상)/);
  const budget=bound?Number(bound[1])*(bound[2]?10000:1):0;
  const unavailable=/수영|테니스|축구|농구|배드민턴|독일어|스페인어|중국어|프랑스어/.exec(q)?.[0];
  if(unavailable && !courses.some(c=>c.name.includes(unavailable))) return [];
  const domain=explicitArea||subject||named||level||weekday||bound||/전체|운동|어학|외국어|모든 강좌|광진구|오전|오후|저녁|평일|주말|야간|접수 중|모집 중|\d{1,2}월\s*\d{1,2}일/.test(q);
  if((wrongArea&&!explicitArea)||(!domain&&!relative)) return [];
  return (relative?chat.pool:courses).filter(c=>{
    const hours=[...c.hours.matchAll(/(\d{2}):\d{2}\s*~/g)].map(m=>Number(m[1]));
    const [start,end]=c.enrol.split("~");
    return matchesRegion(c)&&(!subject||c.name.includes(subject))&&(!named||c.name.includes(named.name))&&
      (!level||c.name.includes(level))&&(!weekday||c.hours.includes(weekday))&&
      (!/운동/.test(q)||c.category==="운동")&&(!/어학|외국어/.test(q)||c.category==="어학")&&
      (!/저녁|야간|퇴근/.test(q)||hours.some(h=>h>=18))&&(!/오전|아침/.test(q)||hours.some(h=>h<12))&&
      (!/오후/.test(q)||hours.some(h=>h>=12&&h<18))&&(!/평일/.test(q)||/[월화수목금]/.test(c.hours))&&
      (!/주말/.test(q)||/[토일]/.test(c.hours))&&(!/무료/.test(q)||c.fee===0)&&
      (!bound||(bound[3]==="미만"?c.fee<budget:bound[3]==="이상"?c.fee>=budget:c.fee<=budget))&&
      (!/접수 중|모집 중/.test(q)||(start<=day&&day<=end))&&(!/모집 예정|접수 예정/.test(q)||start>baseDate);
  });
}
function search(q, mode, relative=false) {
  const onDate=q.match(/(?:(\d{4})년\s*)?(\d{1,2})월\s*(\d{1,2})일/);
  if(onDate) {
    const year=Number(onDate[1] || calendarMonth.getFullYear());
    setCalendarMonth(year,Number(onDate[2])-1);
    selectedDate=year+"-"+onDate[2].padStart(2,"0")+"-"+onDate[3].padStart(2,"0");
  }
  const found=findCourses(q,relative,onDate ? selectedDate : baseDate);
  const listed=onDate ? found.filter(c=>{
    const [start,end]=c.enrol.split("~");
    return start<=selectedDate && selectedDate<=end;
  }) : found;
  const recommend=/추천|저렴|싼|낮은/.test(q);
  if(recommend) listed.sort((a,b)=>a.fee-b.fee||a.id-b.id);
  chat.pool=listed; chat.shown=listed.slice(0,3);chat.selected=null;chat.pending="";
  drawCalendar();
  if(!listed.length) {
    const region=requestedRegion(q)||chat.region;
    const unavailable=districts.includes(region) && !coveredDistricts.has(region);
    const message=unavailable
      ? region+' 강좌 자료는 아직 수록되지 않았어요. 현재 수록된 지역은 '+[...coveredDistricts].join(", ")+'입니다. '+region+'청의 공식 강좌 안내에서 일정을 확인해 주세요.'
      : '현재 수록된 자료에서 조건에 맞는 강좌를 찾지 못했어요. 지역이나 활동을 바꿔 물어보세요.';
    reply('<p>'+message+'</p>',["강좌 검색","근거 확인","문서 밖 질문 안내"],[fileTool]);return;
  }
  if(mode && listed.length===1) {showDetails(listed[0],mode,true);return;}
  const first=listed[0];
  let text=listed.length+'개 강좌를 찾았어요.';
  if(listed.length>3) text+=' 먼저 세 개를 보여드릴게요.';
  if(onDate) text=Number(onDate[2])+'월 '+Number(onDate[3])+'일 접수 중인 강좌 '+listed.length+'개를 찾았어요.';
  if(recommend) text+=' 수강료가 가장 낮은 강좌는 '+escapeText(first.area)+'의 <b>'+escapeText(first.name)+'</b>로, '+money(first.fee)+'입니다. '+source(first);
  if(mode) {chat.pending=mode;text+=' 어느 강좌인지 번호를 알려주세요.';}
  reply('<p>'+text+'</p>'+courseRows(chat.shown)+listActions(),["강좌 검색",...(recommend?["조건 비교·추천"]:[]),"근거 확인",...(mode?["강좌 선택 요청"]:[]),"답변 생성"],[fileTool],first);
}
function respond(q) {
  if(/날씨|기온|자격증/.test(q)) {chat.pending="";reply('<p>'+outside+'</p>',["문서 밖 질문 안내"]);return;}
  if(/취소/.test(q)) {chat.pending="";reply("<p>선택을 취소했어요. 다른 강좌를 물어보세요.</p>",["이전 대화 확인","답변 생성"]);return;}
  if(/다음 강좌|더 보여/.test(q)&&chat.pool.length) {
    const offset=chat.shown.length, next=chat.pool.slice(offset,offset+3);
    chat.shown.push(...next);
    reply(next.length?'<p>이어서 볼 강좌예요.</p>'+courseRows(next,offset)+listActions():'<p>검색된 강좌를 모두 보여드렸어요.</p>',["이전 대화 확인","답변 생성"]);return;
  }
  const ordinals=numbers(q);
  if(/^\s*\d+\s*$/.test(q)) ordinals.push(Number(q));
  const mode=/알림/.test(q)?"alert":/접수|신청|모집|마감/.test(q)?"enrol":"";
  if(ordinals.length) {
    const list=[...new Set(ordinals)].map(i=>chat.shown[i-1]);
    if(list.some(c=>!c)) {reply("<p>마지막으로 보여드린 목록에서 해당 번호를 찾지 못했어요. 강좌 이름이나 목록의 번호를 알려주세요.</p>",["이전 대화 확인","강좌 선택 요청","답변 생성"]);return;}
    if(/비교/.test(q)) {compare(list);return;}
    if(list.length===1) {showDetails(list[0],mode||chat.pending||"detail");return;}
    askChoice(mode||chat.pending||"detail");return;
  }
  const named=chat.shown.filter(c=>q.includes(c.name));
  const newSubject=requestedRegion(q)||activity.some(a=>q.includes(a))||areas.some(a=>q.includes(a))||courses.some(c=>q.includes(c.name));
  const relative=/이 중|이중|그중|그 중|결과 중/.test(q);
  if(/비교/.test(q)&&chat.shown.length&&(!newSubject||named.length>1)) {compare(named.length>1?named:chat.shown);return;}
  if(named.length===1&&(mode||chat.pending)&&!/(찾아|검색)/.test(q)) {showDetails(named[0],mode||chat.pending);return;}
  if(!newSubject&&!relative&&(mode||/이 강좌|그 강좌|상세|얼마/.test(q))&&!/예정|모집 중|접수 중/.test(q)) {
    const target=chat.selected||(chat.shown.length===1?chat.shown[0]:null);
    if(target) showDetails(target,mode||"detail"); else askChoice(mode||"detail");
    return;
  }
  const selectionMode=chat.pending && newSubject && !/찾아|추천|검색|알려|다른/.test(q)?chat.pending:"";
  search(q,mode||selectionMode,relative);
}
function profileReady() {
  return Boolean(chat.region) && chat.age !== null;
}
function profileQuestion() {
  // 예시 문구는 입력창에 흐리게 띄우므로 버튼으로 또 보여 주지 않습니다.
  if(!chat.region && chat.age===null) return '<p>지역, 나이, 듣고 싶은 수업을 알려주세요.</p>';
  if(!chat.region) return "<p>서울의 어느 구에서 찾아볼까요? 모든 구를 보려면 ‘서울 전체’라고 입력해 주세요.</p>";
  return "<p>수강할 분은 몇 살인가요? ‘28세’처럼 숫자로 알려주세요.</p>";
}
function collectProfile(text, action) {
  // 달력에서 넘어온 강좌명과 날짜는 사용자의 지역·나이 응답과 구분합니다.
  if(action) {
    chat.deferred={text,action};
  } else {
    const age=text.match(/(?<![\d.\-])(\d{1,3})\s*(?:세|살)/) || text.trim().match(/^(\d{1,3})$/);
    if(age) chat.age=Number(age[1]);
    const region=requestedRegion(text);
    if(region) chat.region=region;
    if(activity.some(a=>text.includes(a)) || /강좌.*(?:찾아|추천)/.test(text)) {
      chat.deferred={text,action:null};
    }
  }
  if(!profileReady()) {
    chat.messages.push({role:"bot",html:profileQuestion()});
    return;
  }
  const deferred=chat.deferred;
  chat.deferred=null;
  const summary='<p><b>'+escapeText(chat.region)+' · '+chat.age+'세</b>로 기억할게요.</p>';
  if(!deferred) chat.messages.push({role:"bot",html:summary+greeting});
  if(deferred) {
    chat.title=deferred.text;
    if(deferred.action) deferred.action(); else respond(deferred.text);
  } else {
    chat.title=chat.region+" 강좌 상담";
  }
}
function turn(text) {
  if(!text.trim() || chat.deleting || chat.busy) return;
  const firstMessage = chat.messages.length;
  if (!firstMessage) chat.title = text;
  chat.messages.push({role:"user",text});
  chat.busy = true;
  showPage(false);
  el("question").value="";render();
  if (!sendEntryToServer) {
    finishChat({target:chat, firstMessage}, {answer:"상담 연결을 준비하고 있어요. 다시 보내 주세요."});
    return;
  }
  const context = {last_course_ids:chat.lastCourseIds, selected_course_id:chat.selectedCourseId,
    notification_pending:chat.notificationPending, notification_candidate_ids:chat.notificationCandidateIds};
  if (firstMessage === 0) {
    const byConversation = new Map();
    for (const entry of knownTurns.values()) {
      if (entry.conversationId === chat.id) continue;
      const previous = byConversation.get(entry.conversationId);
      if (!previous || (entry.createdAt || 0) > (previous.createdAt || 0)) byConversation.set(entry.conversationId, entry);
    }
    context.recent_conversations = [...byConversation.values()]
      .sort((a,b)=>(b.createdAt || 0)-(a.createdAt || 0))
      .slice(0,3)
      .map(latest => {
        const turns = [...knownTurns.values()].filter(entry => entry.conversationId === latest.conversationId)
          .sort((a,b)=>a.number-b.number);
        const messages = turns.flatMap(entry => entry.messages || []).map(message => ({
          role:message.role === "assistant" ? "assistant" : "user", text:String(message.text || "")
        }));
        const courseIds = [...new Set([...turns].reverse().flatMap(entry => (entry.messages || [])
          .flatMap(message => message.presentation?.course_ids || [])))];
        return {messages, course_ids:courseIds};
      });
  }
  pendingEntries.push({operation:"chat", query:text, target:chat, firstMessage, context});
  flushEntries();
}
function showSaved() {
  el("saved-list").innerHTML=[...saved].map(id=>{
    const c=byId(id);
    return '<div class="saved-row"><button class="course" data-detail="'+id+'">'+escapeText(c.name)+' · '+c.area+'</button><button class="action" data-remove="'+id+'">해제</button></div>';
  }).join("")||"<p>강좌 상세 답변에서 ‘관심 강좌 저장’을 눌러 보세요.</p>";
  if(!el("modal").open) el("modal").showModal();
}
el("form").onsubmit=e=>{e.preventDefault();turn(el("question").value.trim());};
document.addEventListener("click",e=>{
  const b=e.target.closest("button");if(!b) return;
  if (b.id === "history-retry") {
    pendingEntries.unshift(...failedHistoryEntries.splice(0));
    flushEntries(); return;
  }
  if (b.hasAttribute("data-delete-chat")) {confirmRemoval(chats[Number(b.dataset.deleteChat)]); return;}
  if(b.dataset.ask) turn(b.dataset.ask);
  else if(b.dataset.detail) {
    openCourseDetail(byId(b.dataset.detail));
  } else if(b.dataset.alert) {
    requestCourseNotification(b.dataset.alert);
  } else if(b.dataset.save) {
    toggleSaved(Number(b.dataset.save));
  } else if(b.dataset.period) {
    openCourseList("접수 "+formatPeriod(b.dataset.period), courses.filter(c=>c.enrol===b.dataset.period));
  } else if(b.dataset.remove) {toggleSaved(Number(b.dataset.remove));showSaved();}
  else if(b.id==="new") startChat();
  else if(b.id==="home-nav") showPage(true);
  else if(b.id==="prev-month"||b.id==="next-month") {
    setCalendarMonth(calendarMonth.getFullYear(),calendarMonth.getMonth()+(b.id==="prev-month"?-1:1));
    selectedDate=calendarMonth.getFullYear()+"-"+String(calendarMonth.getMonth()+1).padStart(2,"0")+"-01";
    drawCalendar();
  }
  else if(b.dataset.schedulePeriod || b.id==="schedule-clear") {
    const period = b.dataset.schedulePeriod || selectedSchedulePeriod;
    selectedSchedulePeriod = selectedSchedulePeriod===period ? null : period;
    coursePage = 0;
    drawCalendar();
    el("schedule-key").querySelector('[data-schedule-period="'+CSS.escape(period)+'"]')?.focus({preventScroll:true});
  }
  else if(b.id==="schedule-prev" || b.id==="schedule-next") {
    const direction = b.id==="schedule-prev" ? -1 : 1;
    if (selectedSchedulePeriod) coursePage += direction;
    else schedulePage += direction;
    drawCalendar();
    if (b.disabled) el(direction<0 ? "schedule-next" : "schedule-prev").focus({preventScroll:true});
  }
  else if(b.dataset.date) {
    selectedDate=b.dataset.date;
    drawCalendar();
    el("calendar").querySelector('[data-date="'+selectedDate+'"]').focus({preventScroll:true});
  }
  else if(b.id==="ask-day") {
    openCourseList(selectedDate+" 접수 강좌", openOn(selectedDate));
  }
  else if(b.id==="saved") {setMenu(false);showSaved();}
  else if(b.hasAttribute("data-chat")) {chat=chats[Number(b.dataset.chat)];el("question").value="";showPage(false);render();}
  else if(b.matches(".mobile-menu,.shade")) setMenu(!el("shell").classList.contains("nav-open"));
  else if(b.matches(".close")) b.closest("dialog").close();
});
document.addEventListener("keydown",e=>{if(e.key==="Escape") setMenu(false);});
restoreBrowserHistory();
restoreSaved();
el("source-date").textContent = "광진구 강좌 자료 · 오늘 "+baseDate.replaceAll("-", ". ");
startChat();
drawCalendar();
showPage(true);
syncCourseControls();
