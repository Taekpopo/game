'use strict';
/*
 * 공통 화면: 첫 페이지(이름·게임 선택·입장 코드), 대기실, 채팅, 서버 통신.
 * 게임별 화면은 public/games/*.js 가 window.GAMES[게임id] 에 등록한다.
 *
 * 게임 화면 모듈 인터페이스
 *   rulesHtml(lobby)          규칙 설명 HTML (lobby는 대기실 정보, 첫 페이지에서는 null)
 *   renderSettings(S, isHost) 대기실 '게임 설정' 카드 안쪽 HTML
 *   renderGame(S)             게임 진행 화면 HTML
 *   myTurn(S)                 지금 내가 행동해야 하면 true
 *   actions                   { 이름: (버튼요소) => ... }  data-act="이름" 버튼을 누르면 호출
 *   reset()                   (선택) 새 게임/새 방에 들어갈 때 화면 상태 초기화
 *   renderKey(S)              (선택) 이 값이 바뀔 때만 게임 화면을 다시 그림 (그림판·입력칸 유지용)
 *   afterRender(S, full)      (선택) 매 폴링마다 호출. 타이머·진행 상황처럼 자주 바뀌는 부분을 직접 갱신
 *   pollMs(S)                 (선택) 바뀐 게 없을 때 서버가 기다려 주는 최대 시간(ms). 기본 1000.
 *                             바뀐 내용은 이 값과 상관없이 곧바로 온다. 남은 시간 표시를 자주 고쳐야 하면 줄인다
 * 설정 바꾸기: <input data-set="키"> (체크박스면 checked 값) 또는 data-set="키" data-value="값"
 */

const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
window.GAMES = window.GAMES || {};

let META = null;   // 게임 목록과 게임별 고정 정보
let S = null;      // 서버에서 받은 현재 방 상태
let lastKey = '';
let pollTimer = null;
let pollGen = 0;
const L = { chatSeq: -1, logLen: -1, homeMsg: '', rulesOpen: null };

// 탭마다 다른 플레이어가 되도록 sessionStorage 사용 (새로고침해도 유지)
const store = {
  get room() { return sessionStorage.getItem('bg_room'); },
  get pid() { return sessionStorage.getItem('bg_pid'); },
  set(room, pid) { sessionStorage.setItem('bg_room', room); sessionStorage.setItem('bg_pid', pid); },
  clear() { sessionStorage.removeItem('bg_room'); sessionStorage.removeItem('bg_pid'); },
};
const savedName = {
  get() { try { return localStorage.getItem('bg_name') || ''; } catch { return ''; } },
  set(v) { try { localStorage.setItem('bg_name', v); } catch { } },
};

// ---------------------------------------------------------------- 네트워크
async function api(path, body) {
  const opt = body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {};
  const res = await fetch(path, opt);
  const data = await res.json().catch(() => ({ error: '서버 응답을 읽을 수 없습니다.' }));
  if (!res.ok || data.error) {
    const e = new Error(data.error || '오류가 발생했습니다.');
    e.status = res.status;
    throw e;
  }
  return data;
}

async function act(type, extra = {}) {
  try {
    const res = await api('/api/action', { room: store.room, pid: store.pid, type, ...extra });
    if (res.state) applyState(res.state);      // 서버가 바뀐 화면을 함께 보내 준다
    poll();
  } catch (e) {
    toast(e.message);
    await poll(true);
  }
}

/** 받은 상태를 화면에 반영. 늦게 도착한 옛 상태(번호가 더 작음)는 버린다. */
function applyState(st) {
  if (!store.room || st.room !== store.room) return false;
  if (S && S.room === st.room && typeof S.ver === 'number' && typeof st.ver === 'number' && st.ver < S.ver) return false;
  S = st;
  document.body.classList.remove('disconnected');
  render();
  return true;
}

/*
 * 서버 상태 받아 오기. 내가 가진 상태 번호(ver)를 보내면, 서버는 무언가 바뀌는 즉시 답한다
 * (바뀐 게 없으면 pollDelay()만큼 기다렸다가 답함). 답을 받으면 곧바로 다시 묻는다.
 * now=true면 기다리지 않고 바로 받는다.
 */
async function poll(now) {
  const gen = ++pollGen;
  clearTimeout(pollTimer);
  if (!store.room) return;
  const room = store.room;
  const live = !now && S && S.room === room && typeof S.ver === 'number';
  let url = `/api/state?room=${encodeURIComponent(room)}&pid=${encodeURIComponent(store.pid)}`;
  if (live) url += `&ver=${S.ver}&wait=${pollDelay()}`;
  let next;
  try {
    const st = await api(url);
    applyState(st);
    next = typeof st.ver === 'number' ? 0 : pollDelay();   // 예전 서버면 원래처럼 쉬었다가 묻기
  } catch (e) {
    if (gen !== pollGen || store.room !== room) return;     // 이미 방을 나왔거나 새로 묻는 중
    if (e.status === 404) {
      store.clear();
      S = null;
      L.homeMsg = e.message;
      render(true);
      return;
    }
    document.body.classList.add('disconnected');
    next = 1000;
  }
  if (gen === pollGen) pollTimer = setTimeout(poll, next);
}

/** 상태가 바뀌지 않을 때 서버가 기다려 주는 최대 시간. 게임 화면 모듈이 pollMs(S)를 주면 그 값을 쓴다. */
function pollDelay() {
  const m = S && S.game && GAMES[S.game_type];
  return (m && m.pollMs && m.pollMs(S)) || 1000;
}

let toastTimer;
function toast(msg) {
  const t = $('#toast');
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('show'), 3200);
}

// ---------------------------------------------------------------- 공통 도우미 (게임 모듈에서도 사용)
const gameInfo = id => META.games.find(g => g.id === id);
const gameMeta = id => gameInfo(id).meta;
const mod = () => GAMES[S.game_type];
const isHost = () => S && S.host === S.you;
const nameOf = id => esc((S.game && S.game.names && S.game.names[id]) || (S.players.find(p => p.id === id) || {}).name || '?');
const isOnline = id => (S.players.find(p => p.id === id) || {}).online;

/** 게임이 끝났을 때 보여줄 버튼. '대기실로 가기'는 누구나 각자 누를 수 있다. */
function endActions() {
  return isHost()
    ? `<button class="primary big" data-act="start">같은 멤버로 바로 다시 하기</button>
       <button class="ghost" data-act="to-lobby">대기실로 가기 (설정 변경)</button>`
    : `<button class="ghost big" data-act="to-lobby">대기실로 가기</button>
       <span class="hint">방장이 새 게임을 시작하면 자동으로 함께 들어갑니다.</span>`;
}

// ---------------------------------------------------------------- 렌더링
function render(force) {
  const main = $('#main');
  if (!S) {
    $('#side').hidden = true;
    $('#roominfo').innerHTML = '';
    document.title = '보드게임 라운지';
    if (force || !$('#home')) main.innerHTML = renderHome();
    return;
  }
  $('#side').hidden = false;
  const m = mod();
  const info = gameInfo(S.game_type);
  const view = S.game && m.renderKey ? m.renderKey(S) : { ...S, chat: null };
  const key = JSON.stringify([S.game_type, view, m.state || null]);
  const full = key !== lastKey || !!force;
  if (full) {
    lastKey = key;
    $('#roominfo').innerHTML = `
      <span class="gname">${esc(info.icon)} ${esc(info.title)}</span>
      <span class="code">방 코드 <b>${esc(S.room)}</b></span>
      <button class="mini" data-act="copy">초대 링크 복사</button>`;
    main.innerHTML = S.game ? renderGameShell() : renderLobby();
  }
  if (S.game && m.afterRender) m.afterRender(S, full);
  renderLog();
  const need = S.game && S.game.phase !== 'end' && m.myTurn(S);
  document.title = (need ? '● 내 차례 — ' : '') + info.title;
  renderChat();
}

function renderHome() {
  const params = new URLSearchParams(location.search);
  const room = (params.get('room') || '').toUpperCase();
  const cards = META.games.map(g => `
    <article class="gcard">
      <div class="gtop"><span class="gicon">${esc(g.icon)}</span>
        <div><h3>${esc(g.title)}</h3><div class="gmeta">${g.min}~${g.max}명 · ${esc(g.time)}</div></div>
      </div>
      <p class="tagline">${esc(g.tagline)}</p>
      <div class="actions">
        <button class="primary" data-act="create" data-game="${esc(g.id)}">방 만들기</button>
        <button class="ghost" data-act="rules" data-game="${esc(g.id)}">${L.rulesOpen === g.id ? '규칙 닫기' : '규칙 보기'}</button>
      </div>
      ${L.rulesOpen === g.id ? `<div class="rules-pop">${GAMES[g.id].rulesHtml(null)}</div>` : ''}
    </article>`).join('');
  return `
  <div id="home">
    <section class="card namebox">
      <label for="name">내 이름</label>
      <input id="name" maxlength="12" placeholder="게임에서 쓸 닉네임" value="${esc(savedName.get())}">
      <span class="hint">이 이름으로 방을 만들거나 들어갑니다. 브라우저에 저장돼요.</span>
    </section>
    ${L.homeMsg ? `<div class="notice">${esc(L.homeMsg)}</div>` : ''}
    <section>
      <h2 class="sec-title">게임 선택</h2>
      <div class="gamegrid">
        ${cards}
        <article class="gcard soon"><div class="gtop"><span class="gicon">＋</span><div><h3>새 게임 준비 중</h3></div></div>
          <p class="tagline">더 많은 게임이 추가될 예정입니다.</p></article>
      </div>
    </section>
    <section class="card codebox">
      <h2>입장 코드로 참가</h2>
      <p class="hint">친구가 만든 방의 4자리 코드를 입력하세요.</p>
      <div class="row"><input id="roomcode" maxlength="4" placeholder="ABCD" value="${esc(room)}"><button class="primary" data-act="join">입장</button></div>
      <p class="hint">혼자 테스트할 때는 브라우저 탭을 여러 개 열면 탭마다 다른 플레이어가 됩니다.</p>
    </section>
  </div>`;
}

function renderLobby() {
  const m = mod();
  const info = gameInfo(S.game_type);
  const lb = S.lobby;
  const host = isHost();
  const n = S.players.length;
  const watching = S.players.filter(p => p.watching).length;
  const players = S.players.map(p => `
    <li class="pl ${p.online ? '' : 'off'}">
      <span class="dot" title="${p.online ? '접속 중' : '연결 끊김'}"></span>
      <span class="nm">${esc(p.name)}</span>
      ${p.id === S.host ? '<span class="tag host">방장</span>' : ''}
      ${p.id === S.you ? '<span class="tag me">나</span>' : ''}
      ${p.watching ? '<span class="tag wait">결과 보는 중</span>' : ''}
      ${host && p.id !== S.you ? `<button class="mini ghost" data-act="kick" data-target="${esc(p.id)}">내보내기</button>` : ''}
    </li>`).join('');
  return `
  <section class="card">
    <div class="card-head"><h2>${esc(info.icon)} ${esc(info.title)} 대기실</h2><span class="count">${n} / ${info.max}명</span></div>
    <ul class="plist">${players}</ul>
    ${n < info.min ? `<p class="hint">시작하려면 ${info.min - n}명이 더 필요합니다. 위의 <b>초대 링크 복사</b>로 친구를 부르세요.</p>` : ''}
    ${watching ? `<p class="hint">아직 지난 게임 결과를 보는 사람이 ${watching}명 있어요. 게임을 시작하면 함께 들어옵니다.</p>` : ''}
    <div class="actions">
      ${host
        ? `<button class="primary big" data-act="start" ${lb.errors.length ? 'disabled' : ''}>게임 시작</button>`
        : '<span class="hint">방장이 게임을 시작하기를 기다리는 중…</span>'}
      ${S.last_game ? '<button class="ghost" data-act="to-result">지난 게임 결과 다시 보기</button>' : ''}
      <button class="ghost" data-act="leave">방 나가기</button>
    </div>
    ${lb.errors.map(e => `<div class="err">${esc(e)}</div>`).join('')}
  </section>
  <section class="card">
    <div class="card-head"><h2>게임 설정</h2>${host ? '' : '<span class="hint">방장만 바꿀 수 있습니다</span>'}</div>
    ${m.renderSettings(S, host)}
  </section>
  <section class="card"><h2>게임 방법</h2>${m.rulesHtml(lb)}</section>`;
}

function renderGameShell() {
  const html = mod().renderGame(S);
  const hostBar = isHost() && S.game.phase !== 'end'
    ? '<div class="hostbar"><button class="mini ghost" data-act="abort">게임 중단 (방장)</button></div>' : '';
  return html + hostBar;
}

function renderLog() {
  const box = $('#logbox');
  const log = (S.game && S.game.log) || [];
  box.hidden = !S.game;
  // 기록은 최근 80개만 오므로 개수와 마지막 줄을 함께 비교
  const sig = log.length + '|' + (log[log.length - 1] || '');
  if (sig === L.logLen) return;
  L.logLen = sig;
  const ol = $('#gamelog');
  ol.innerHTML = log.map(t => `<li>${esc(t)}</li>`).join('');
  ol.scrollTop = ol.scrollHeight;
}

function renderChat() {
  const chat = S.chat;
  const last = chat.length ? chat[chat.length - 1].seq : 0;
  if (last === L.chatSeq) return;
  L.chatSeq = last;
  const box = $('#chatlog');
  const nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 60;
  box.innerHTML = chat.map(m => m.name === null
    ? `<div class="msg sys">${esc(m.text)}</div>`
    : `<div class="msg"><b>${esc(m.name)}</b> ${esc(m.text)}</div>`).join('');
  if (nearBottom || box.dataset.init !== '1') { box.scrollTop = box.scrollHeight; box.dataset.init = '1'; }
}

// ---------------------------------------------------------------- 이벤트
function currentName() {
  const el = $('#name');
  const name = ((el && el.value) || savedName.get()).trim();
  if (!name) {
    toast('맨 위에 이름을 먼저 입력해 주세요.');
    if (el) el.focus();
    return null;
  }
  savedName.set(name);
  return name;
}

async function enter(kind, gameId) {
  const name = currentName();
  if (!name) return;
  try {
    const body = { name };
    if (kind === 'join') {
      body.room = ($('#roomcode').value || '').trim().toUpperCase();
      if (!body.room) { toast('입장 코드를 입력해 주세요.'); return; }
    } else {
      body.game = gameId;
    }
    const res = await api(kind === 'join' ? '/api/join' : '/api/create', body);
    store.set(res.room, res.pid);
    history.replaceState(null, '', '/?room=' + res.room);
    L.homeMsg = '';
    lastKey = '';
    L.chatSeq = -1;
    L.logLen = -1;
    Object.values(GAMES).forEach(g => g.reset && g.reset());
    poll();
  } catch (e) {
    toast(e.message);
  }
}

async function copyInvite() {
  const link = `${location.origin}/?room=${S.room}`;
  try {
    await navigator.clipboard.writeText(link);
    toast('초대 링크를 복사했습니다: ' + link);
  } catch {
    window.prompt('아래 링크를 복사해서 친구에게 보내세요', link);
  }
}

function leaveRoom() {
  pollGen++;                    // 기다리던 상태 요청이 '방에 없음' 오류로 돌아와도 무시
  clearTimeout(pollTimer);
  return api('/api/action', { room: store.room, pid: store.pid, type: 'leave' })
    .then(() => {
      pollGen++;
      clearTimeout(pollTimer);
      store.clear();
      S = null;
      L.homeMsg = '';
      history.replaceState(null, '', '/');
      render(true);
    })
    .catch(err => { toast(err.message); poll(); });
}

const CORE_ACTIONS = {
  create: b => enter('create', b.dataset.game),
  join: () => enter('join'),
  rules: b => { L.rulesOpen = L.rulesOpen === b.dataset.game ? null : b.dataset.game; render(true); },
  copy: () => copyInvite(),
  kick: b => act('kick', { target: b.dataset.target }),
  start: () => { mod().reset && mod().reset(); return act('start'); },
  leave: () => leaveRoom(),
  abort: () => {
    if (S.game && S.game.phase !== 'end' && !confirm('진행 중인 게임을 중단할까요?')) return;
    return act('abort');
  },
  'to-lobby': () => act('to_lobby'),
  'to-result': () => act('to_result'),
  home: () => {
    if (S) { toast('방에서 나가려면 대기실의 "방 나가기"를 누르세요.'); return; }
    render(true);
  },
};

document.addEventListener('click', e => {
  const el = e.target.closest('[data-act]');
  if (!el || el.disabled || el.getAttribute('aria-disabled') === 'true') return;
  const a = el.dataset.act;
  if (el.tagName === 'A') e.preventDefault();
  if (CORE_ACTIONS[a]) return CORE_ACTIONS[a](el);
  const m = S && mod();
  if (m && m.actions && m.actions[a]) return m.actions[a](el);
});

document.addEventListener('keydown', e => {
  const t = e.target;
  if ((e.key === 'Enter' || e.key === ' ') && t.getAttribute && t.getAttribute('role') === 'button' && t.dataset.act) {
    e.preventDefault();
    t.click();
  }
  if (e.key === 'Enter' && t.id === 'roomcode') enter('join');
});

document.addEventListener('input', e => {
  if (e.target.id === 'name') savedName.set(e.target.value.trim());
});

document.addEventListener('change', e => {
  const t = e.target;
  if (!t.dataset || !t.dataset.set) return;
  const value = t.dataset.value !== undefined ? t.dataset.value : (t.type === 'checkbox' ? t.checked : t.value);
  act('settings', { [t.dataset.set]: value });
});

$('#chatform').addEventListener('submit', e => {
  e.preventDefault();
  const inp = $('#chatin');
  const text = inp.value.trim();
  if (!text) return;
  inp.value = '';
  act('chat', { text });
});

// ---------------------------------------------------------------- 시작
(async function init() {
  try {
    META = await api('/api/meta');
  } catch {
    $('#main').innerHTML = '<div class="notice">서버에 연결할 수 없습니다. server.py가 실행 중인지 확인하세요.</div>';
    return;
  }
  META.games = META.games.filter(g => GAMES[g.id]);   // 화면 파일이 있는 게임만 표시
  const params = new URLSearchParams(location.search);
  const urlRoom = (params.get('room') || '').toUpperCase();
  if (store.room && urlRoom && urlRoom !== store.room) store.clear();
  if (store.room) poll(); else render(true);
})();
