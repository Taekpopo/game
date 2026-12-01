'use strict';

const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

let META = null;   // 역할/규칙 정보
let S = null;      // 서버에서 받은 현재 상태
let lastKey = '';
let pollTimer = null;
let pollGen = 0;
const L = { sel: null, hideRole: false, chatSeq: -1, logLen: -1, homeMsg: '' };

// 탭마다 다른 플레이어가 되도록 sessionStorage 사용 (새로고침해도 유지)
const store = {
  get room() { return sessionStorage.getItem('ot_room'); },
  get pid() { return sessionStorage.getItem('ot_pid'); },
  set(room, pid) { sessionStorage.setItem('ot_room', room); sessionStorage.setItem('ot_pid', pid); },
  clear() { sessionStorage.removeItem('ot_room'); sessionStorage.removeItem('ot_pid'); },
};
const savedName = {
  get() { try { return localStorage.getItem('ot_name') || ''; } catch { return ''; } },
  set(v) { try { localStorage.setItem('ot_name', v); } catch { } },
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
    await api('/api/action', { room: store.room, pid: store.pid, type, ...extra });
  } catch (e) {
    toast(e.message);
  }
  await poll();
}

async function poll() {
  const gen = ++pollGen;
  clearTimeout(pollTimer);
  if (!store.room) return;
  try {
    S = await api(`/api/state?room=${encodeURIComponent(store.room)}&pid=${encodeURIComponent(store.pid)}`);
    document.body.classList.remove('disconnected');
    render();
  } catch (e) {
    if (e.status === 404) {
      store.clear();
      S = null;
      L.homeMsg = e.message;
      render(true);
      return;
    }
    document.body.classList.add('disconnected');
  }
  if (gen === pollGen) pollTimer = setTimeout(poll, 1000);
}

let toastTimer;
function toast(msg) {
  const t = $('#toast');
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('show'), 3200);
}

// ---------------------------------------------------------------- 공통 조각
const roleName = r => META.roles[r].name;
const roleTeam = r => META.roles[r].team;
const chip = r => `<span class="chip ${roleTeam(r)}">${esc(roleName(r))}</span>`;
const nameOf = id => esc((S.game && S.game.names[id]) || (S.players.find(p => p.id === id) || {}).name || '?');
const isOnline = id => (S.players.find(p => p.id === id) || {}).online;

function deckSummary(deck) {
  const good = deck.filter(r => roleTeam(r) === 'good');
  const evil = deck.filter(r => roleTeam(r) === 'evil');
  const group = list => {
    const counts = {};
    list.forEach(r => { counts[r] = (counts[r] || 0) + 1; });
    return Object.entries(counts).map(([r, c]) => chip(r) + (c > 1 ? `<span class="x">×${c}</span>` : '')).join(' ');
  };
  return `<div class="deck"><div><b class="good-t">승무원 ${good.length}</b> ${group(good)}</div>
          <div><b class="evil-t">침투자 ${evil.length}</b> ${group(evil)}</div></div>`;
}

function rulesTable(highlight) {
  const rows = [];
  for (let n = META.min; n <= META.max; n++) {
    const [g, e] = META.team_counts[n];
    const sizes = META.sizes[n].map((s, i) => `<td>${s}${n >= 7 && i === 3 ? '<sup>★</sup>' : ''}</td>`).join('');
    rows.push(`<tr class="${n === highlight ? 'hl' : ''}"><th>${n}명</th><td>${g} : ${e}</td>${sizes}</tr>`);
  }
  return `<div class="tablewrap"><table class="rules">
    <thead><tr><th>인원</th><th>승무원 : 침투자</th><th>임무1</th><th>임무2</th><th>임무3</th><th>임무4</th><th>임무5</th></tr></thead>
    <tbody>${rows.join('')}</tbody></table></div>
    <p class="hint">숫자는 임무에 보낼 인원입니다. ★ 7명 이상에서 4번째 임무는 사보타주 카드가 2장 나와야 실패합니다.</p>`;
}

const HOWTO = `
  <ol class="howto">
    <li>모두에게 비밀리에 <b class="good-t">승무원</b> 또는 <b class="evil-t">침투자</b> 역할이 주어집니다. 침투자들은 대부분 서로를 압니다.</li>
    <li>매 라운드 <b>지휘관</b>이 임무에 보낼 팀을 제안하고, 전원이 찬성/반대 투표를 합니다. 과반 찬성이면 출발, 아니면 지휘관이 다음 사람에게 넘어갑니다.</li>
    <li>한 임무에서 팀 제안이 <b>5번 연속 부결</b>되면 침투자가 승리합니다.</li>
    <li>임무 팀원은 몰래 <b>성공</b> 또는 <b>사보타주</b> 카드를 냅니다. 승무원은 성공만 낼 수 있습니다. 사보타주가 1장이라도 나오면 실패합니다(7명 이상 4번째 임무는 2장).</li>
    <li>임무 5개 중 <b>3개가 성공하면 승무원</b>, <b>3개가 실패하면 침투자</b> 승리. 단, 승무원이 이겨도 <b>추적자</b>가 통신관을 맞히면 침투자가 역전합니다.</li>
    <li><b>보안 스캐너</b>(선택 규칙): 2·3·4번째 임무 뒤 스캐너를 가진 사람이 한 명의 진영을 몰래 확인하고 스캐너를 넘겨줍니다.</li>
  </ol>`;

// ---------------------------------------------------------------- 렌더링
function render(force) {
  const main = $('#main');
  if (!S) {
    $('#side').hidden = true;
    $('#roominfo').innerHTML = '';
    document.title = '궤도의 배신자';
    if (force || !$('#home')) main.innerHTML = renderHome();
    return;
  }
  $('#side').hidden = false;
  const key = JSON.stringify([{ ...S, chat: null, players: S.players }, L.sel, L.hideRole]);
  if (key !== lastKey || force) {
    lastKey = key;
    $('#roominfo').innerHTML = `
      <span class="code">방 코드 <b>${esc(S.room)}</b></span>
      <button class="mini" data-act="copy">초대 링크 복사</button>`;
    main.innerHTML = S.game ? renderGame() : renderLobby();
    renderLog();
    const need = S.game && myTurn(S.game);
    document.title = (need ? '● 내 차례 — ' : '') + '궤도의 배신자';
  }
  renderChat();
}

function renderHome() {
  const params = new URLSearchParams(location.search);
  const room = (params.get('room') || '').toUpperCase();
  return `
  <div id="home">
    <section class="hero">
      <h1>궤도의 배신자</h1>
      <p>궤도 정거장에 침투자가 숨어 있다. 서로를 의심하며 임무를 완수하는 5~10인 정체 숨김 추리 게임.</p>
    </section>
    ${L.homeMsg ? `<div class="notice">${esc(L.homeMsg)}</div>` : ''}
    <section class="card entry">
      <label>내 이름<input id="name" maxlength="12" placeholder="닉네임" value="${esc(savedName.get())}"></label>
      <div class="entry-actions">
        <div class="col">
          <h3>새 방 만들기</h3>
          <button class="primary" data-act="create">방 만들기</button>
        </div>
        <div class="col">
          <h3>코드로 입장</h3>
          <div class="row"><input id="roomcode" maxlength="4" placeholder="ABCD" value="${esc(room)}"><button class="primary" data-act="join">입장</button></div>
        </div>
      </div>
      <p class="hint">혼자 테스트할 때는 브라우저 탭을 여러 개 열면 탭마다 다른 플레이어가 됩니다.</p>
    </section>
    <section class="card"><h2>게임 방법</h2>${HOWTO}</section>
    <section class="card"><h2>인원별 구성</h2>${rulesTable()}</section>
  </div>`;
}

function renderLobby() {
  const lb = S.lobby;
  const isHost = S.host === S.you;
  const n = S.players.length;
  const players = S.players.map(p => `
    <li class="pl ${p.online ? '' : 'off'}">
      <span class="dot" title="${p.online ? '접속 중' : '연결 끊김'}"></span>
      <span class="nm">${esc(p.name)}</span>
      ${p.id === S.host ? '<span class="tag host">방장</span>' : ''}
      ${p.id === S.you ? '<span class="tag me">나</span>' : ''}
      ${isHost && p.id !== S.you ? `<button class="mini ghost" data-act="kick" data-target="${esc(p.id)}">내보내기</button>` : ''}
    </li>`).join('');

  const roleRows = META.optional.map(r => {
    const info = META.roles[r];
    const on = lb.roles.includes(r);
    const req = META.requires[r];
    const blocked = req && !lb.roles.includes(req);
    const disabled = !isHost || lb.auto || (!on && blocked);
    return `<label class="role-opt ${on ? 'on' : ''} ${disabled ? 'dis' : ''}">
      <input type="checkbox" data-role="${r}" ${on ? 'checked' : ''} ${disabled ? 'disabled' : ''}>
      <span class="chip ${info.team}">${esc(info.name)}</span>
      <span class="rdesc">${esc(info.desc)}${req ? ` <em>(${esc(roleName(req))} 필요)</em>` : ''}</span>
    </label>`;
  }).join('');

  const sizes = lb.sizes.map((s, i) => `<div class="ms small"><div class="mnum">임무 ${i + 1}</div><div class="msize">${s}명</div>${lb.needed[i] > 1 ? '<div class="mneed">사보타주 2장</div>' : ''}</div>`).join('');
  const preview = n < META.min ? `${META.min}명 기준 미리보기` : `${lb.preview_n}명 구성`;

  return `
  <section class="card">
    <div class="card-head"><h2>대기실</h2><span class="count">${n} / ${META.max}명</span></div>
    <ul class="plist">${players}</ul>
    ${n < META.min ? `<p class="hint">시작하려면 ${META.min - n}명이 더 필요합니다. 위의 <b>초대 링크 복사</b>로 친구를 부르세요.</p>` : ''}
    <div class="actions">
      ${isHost
        ? `<button class="primary big" data-act="start" ${lb.errors.length ? 'disabled' : ''}>게임 시작</button>`
        : '<span class="hint">방장이 게임을 시작하기를 기다리는 중…</span>'}
      <button class="ghost" data-act="leave">방 나가기</button>
    </div>
    ${lb.errors.map(e => `<div class="err">${esc(e)}</div>`).join('')}
  </section>

  <section class="card">
    <div class="card-head"><h2>게임 설정</h2>${isHost ? '' : '<span class="hint">방장만 바꿀 수 있습니다</span>'}</div>
    <label class="switch ${isHost ? '' : 'dis'}">
      <input type="checkbox" id="auto" ${lb.auto ? 'checked' : ''} ${isHost ? '' : 'disabled'}>
      <span>인원수에 맞춰 추천 구성 자동 적용</span>
    </label>
    <div class="roles">${roleRows}</div>
    <label class="role-opt ${lb.scanner ? 'on' : ''} ${(!isHost || lb.auto) ? 'dis' : ''}">
      <input type="checkbox" id="scanner" ${lb.scanner ? 'checked' : ''} ${(!isHost || lb.auto) ? 'disabled' : ''}>
      <span class="chip neutral">보안 스캐너</span>
      <span class="rdesc">2·3·4번째 임무 뒤, 스캐너를 가진 사람이 한 명의 진영을 몰래 확인합니다. (7명 이상 추천)</span>
    </label>
    <h3>${preview}</h3>
    ${lb.deck.length ? deckSummary(lb.deck) : ''}
    <div class="board">${sizes}</div>
  </section>

  <section class="card"><h2>게임 방법</h2>${HOWTO}</section>
  <section class="card"><h2>인원별 구성</h2>${rulesTable(lb.preview_n)}</section>`;
}

function myTurn(g) {
  const you = S.you;
  if (!g.me) return false;
  switch (g.phase) {
    case 'team': return g.leader === you;
    case 'vote': return !g.voted.includes(you);
    case 'mission': return g.team.includes(you) && !g.me.card;
    case 'scan': return g.scanner_holder === you;
    case 'assassin': return g.me.role === 'hunter';
    default: return false;
  }
}

function clickable(g, pid) {
  const me = g.me, you = S.you;
  if (!me) return false;
  if (g.phase === 'team') return g.leader === you;
  if (g.phase === 'scan') return g.scanner_holder === you && pid !== you && !g.scanner_past.includes(pid);
  if (g.phase === 'assassin') return me.role === 'hunter' && pid !== you;
  return false;
}

function renderGame() {
  const g = S.game;
  const me = g.me;
  const you = S.you;
  const isHost = S.host === you;
  const ended = g.phase === 'end';

  // --- 현재 단계 안내 + 행동 패널 ---
  let title = '', sub = '', actions = '';
  const teamNames = list => list.map(nameOf).join(', ') || '—';
  switch (g.phase) {
    case 'team':
      if (g.leader === you) {
        title = '당신이 지휘관입니다';
        sub = `임무 ${g.mission + 1}에 보낼 <b>${g.team_size}명</b>을 아래 플레이어 카드에서 골라 주세요. (자신도 포함 가능)`;
        actions = `<button class="primary big" data-act="propose" ${g.proposal.length === g.team_size ? '' : 'disabled'}>팀 제안하기 (${g.proposal.length}/${g.team_size})</button>`;
      } else {
        title = `${nameOf(g.leader)}님이 팀을 고르는 중`;
        sub = `임무 ${g.mission + 1} · ${g.team_size}명 · 현재 선택: ${teamNames(g.proposal)}`;
      }
      break;
    case 'vote': {
      const mine = me ? me.vote : null;
      title = '팀 구성 투표';
      sub = `지휘관 ${nameOf(g.leader)}의 제안 → <b>${teamNames(g.proposal)}</b><br>투표 완료 ${g.voted.length}/${g.n}`;
      if (me) {
        actions = `
          <button class="vote yes ${mine === true ? 'chosen' : ''}" data-act="vote" data-v="1">찬성</button>
          <button class="vote no ${mine === false ? 'chosen' : ''}" data-act="vote" data-v="0">반대</button>
          ${mine !== null ? '<span class="hint">모두 투표하기 전까지는 바꿀 수 있습니다.</span>' : ''}`;
      }
      if (g.rejects === g.max_rejects - 1) sub += '<div class="warn">⚠ 이번 제안이 부결되면 침투자가 승리합니다!</div>';
      break;
    }
    case 'mission': {
      title = `임무 ${g.mission + 1} 진행 중`;
      sub = `팀: <b>${teamNames(g.team)}</b> · 카드 제출 ${g.submitted.length}/${g.team.length}` +
        (g.needed[g.mission] > 1 ? ' · 이번 임무는 사보타주 2장이 있어야 실패합니다' : '');
      if (me && g.team.includes(you)) {
        if (me.card) {
          actions = '<span class="hint">카드를 제출했습니다. 다른 팀원을 기다리는 중…</span>';
        } else {
          const good = me.team === 'good';
          actions = `
            <button class="vote yes" data-act="card" data-v="1">성공</button>
            <button class="vote no" data-act="card" data-v="0" ${good ? 'disabled title="승무원은 성공만 낼 수 있습니다"' : ''}>사보타주</button>
            ${good ? '<span class="hint">승무원은 성공 카드만 낼 수 있습니다.</span>' : '<span class="hint">아무도 누가 어떤 카드를 냈는지 알 수 없습니다.</span>'}`;
        }
      }
      break;
    }
    case 'scan':
      if (g.scanner_holder === you) {
        title = '보안 스캐너 사용';
        sub = '진영을 확인할 사람을 고르세요. 결과는 나에게만 보이며, 스캐너는 그 사람에게 넘어갑니다. (이미 스캐너를 가졌던 사람은 고를 수 없음)';
        actions = `<button class="primary big" data-act="confirm-scan" ${L.sel ? '' : 'disabled'}>${L.sel ? nameOf(L.sel) + ' 스캔하기' : '대상을 고르세요'}</button>`;
      } else {
        title = `${nameOf(g.scanner_holder)}님이 보안 스캐너를 사용하는 중`;
        sub = '스캔 결과는 사용한 사람만 봅니다. 결과를 사실대로 말할지는 그 사람 마음입니다.';
      }
      break;
    case 'assassin':
      title = '마지막 기회: 추적자의 저격';
      if (me && me.role === 'hunter') {
        sub = '승무원이 임무 3개를 성공했습니다. <b>통신관</b>이라고 생각하는 사람을 고르세요. 맞히면 침투자 승리! (채팅으로 동료와 상의할 수 있습니다)';
        actions = `<button class="danger big" data-act="confirm-assassin" ${L.sel ? '' : 'disabled'}>${L.sel ? nameOf(L.sel) + ' 저격하기' : '대상을 고르세요'}</button>`;
      } else if (me && me.team === 'evil') {
        sub = '추적자가 통신관을 고르고 있습니다. 채팅으로 추적자를 도와주세요.';
      } else {
        sub = '승무원이 임무 3개를 성공했습니다! 하지만 추적자가 통신관을 맞히면 역전패합니다…';
      }
      break;
    case 'end':
      title = g.winner === 'good' ? '승무원 승리!' : '침투자 승리!';
      sub = esc(g.reason);
      actions = isHost
        ? `<button class="primary big" data-act="start">같은 멤버로 바로 다시 하기</button>
           <button class="ghost" data-act="abort">대기실로 (설정 변경)</button>`
        : '<span class="hint">방장이 다음 게임을 준비하는 중…</span>';
      break;
  }

  const banner = `
    <section class="card phase ${ended ? 'end ' + g.winner : ''} ${myTurn(g) ? 'mine' : ''}">
      ${myTurn(g) ? '<div class="yourturn">내 차례</div>' : ''}
      <h2>${title}</h2>
      <div class="sub">${sub}</div>
      ${actions ? `<div class="actions">${actions}</div>` : ''}
    </section>`;

  // --- 내 역할 ---
  let roleCard = '';
  if (me) {
    const know = Object.entries(me.knowledge);
    roleCard = `
    <section class="card rolecard ${L.hideRole ? '' : 'team-' + me.team}">
      <div class="card-head"><h3>내 역할</h3><button class="mini ghost" data-act="hide-role">${L.hideRole ? '보기' : '가리기'}</button></div>
      ${L.hideRole ? '<p class="hint">역할이 가려져 있습니다.</p>' : `
        <div class="rc-name">${esc(me.role_name)} <span class="rc-team">${me.team === 'good' ? '승무원 진영' : '침투자 진영'}</span></div>
        <p>${esc(me.desc)}</p>
        <div class="know">${know.length
          ? '<b>알고 있는 정보</b> ' + know.map(([pid, label]) => `<span class="kn ${label.includes('통신관') ? 'goodk' : 'evilk'}">${nameOf(pid)} · ${esc(label)}</span>`).join(' ')
          : '<span class="hint">시작할 때 알게 된 정보가 없습니다.</span>'}
          ${me.note ? `<div class="hint">${esc(me.note)}</div>` : ''}
        </div>
        ${me.scans.length ? '<div class="know"><b>스캔 결과</b> ' + me.scans.map(s => `<span class="kn ${s.team === 'good' ? 'goodk' : 'evilk'}">${nameOf(s.target)} · ${s.team === 'good' ? '승무원' : '침투자'}</span>`).join(' ') + '</div>' : ''}`}
    </section>`;
  } else {
    roleCard = '<section class="card"><p class="hint">관전 중입니다. 다음 게임부터 참가할 수 있습니다.</p></section>';
  }

  // --- 임무 보드 ---
  const missions = g.sizes.map((s, i) => {
    const r = g.results[i];
    const cls = r ? (r.success ? 'ok' : 'fail') : (i === g.mission && !ended ? 'cur' : '');
    return `<div class="ms ${cls}">
      <div class="mnum">임무 ${i + 1}</div>
      <div class="msize">${r ? (r.success ? '성공' : '실패') : s + '명'}</div>
      ${r ? `<div class="mfails">사보타주 ${r.fails}장</div>` : (g.needed[i] > 1 ? '<div class="mneed">사보타주 2장 필요</div>' : '')}
    </div>`;
  }).join('');
  const track = Array.from({ length: g.max_rejects }, (_, i) =>
    `<span class="rj ${i < g.rejects ? 'on' : ''} ${i === g.max_rejects - 1 ? 'last' : ''}">${i + 1}</span>`).join('');
  const board = `
    <section class="card">
      <div class="board">${missions}</div>
      <div class="track"><span class="hint">연속 부결</span>${track}<span class="hint">5번째 부결 시 침투자 승리</span></div>
      <details class="deckinfo"><summary>이번 게임 역할 구성</summary>${deckSummary(g.deck)}</details>
    </section>`;

  // --- 플레이어 ---
  const cards = g.order.map((pid, idx) => {
    const tags = [];
    if (pid === g.leader && !ended) tags.push('<span class="tag lead">지휘관</span>');
    if (g.scanner && pid === g.scanner_holder && !ended) tags.push('<span class="tag scan">스캐너</span>');
    if (pid === you) tags.push('<span class="tag me">나</span>');
    if (me && !L.hideRole && me.knowledge[pid]) {
      const k = me.knowledge[pid];
      tags.push(`<span class="tag ${k.includes('통신관') ? 'goodk' : 'evilk'}">${esc(k)}</span>`);
    }
    if (me && !L.hideRole) {
      me.scans.filter(s => s.target === pid).forEach(s =>
        tags.push(`<span class="tag ${s.team === 'good' ? 'goodk' : 'evilk'}">스캔: ${s.team === 'good' ? '승무원' : '침투자'}</span>`));
    }
    if (g.phase === 'vote' && g.voted.includes(pid)) tags.push('<span class="tag done">투표 완료</span>');
    if (g.phase === 'mission' && g.team.includes(pid)) tags.push(`<span class="tag ${g.submitted.includes(pid) ? 'done' : 'wait'}">${g.submitted.includes(pid) ? '제출 완료' : '임무 중'}</span>`);
    if (ended && g.roles) tags.push(chip(g.roles[pid]));
    if (ended && g.assassin_target === pid) tags.push('<span class="tag evilk">저격당함</span>');

    const inTeam = (g.phase === 'team' || g.phase === 'vote') ? g.proposal.includes(pid) : g.phase === 'mission' ? g.team.includes(pid) : false;
    const can = clickable(g, pid);
    const sel = L.sel === pid && (g.phase === 'scan' || g.phase === 'assassin');
    const endCls = ended && g.roles ? 'end-' + roleTeam(g.roles[pid]) : '';
    const lv = g.last_vote && !ended && g.phase !== 'vote' ? g.last_vote.votes[pid] : undefined;
    return `<div class="pcard ${inTeam ? 'inteam' : ''} ${sel ? 'sel' : ''} ${can ? 'click' : ''} ${isOnline(pid) ? '' : 'off'} ${endCls}" data-pid="${esc(pid)}" ${can ? 'role="button" tabindex="0"' : ''}>
      <div class="seat">${idx + 1}</div>
      <div class="pname"><span class="dot"></span>${nameOf(pid)}${lv !== undefined ? `<span class="lv ${lv ? 'y' : 'n'}" title="직전 투표">${lv ? '찬' : '반'}</span>` : ''}</div>
      <div class="tags">${tags.join('')}</div>
    </div>`;
  }).join('');
  const players = `<section class="card"><div class="card-head"><h3>플레이어 (좌석 순서)</h3><span class="hint">카드 오른쪽 '찬/반'은 직전 투표</span></div><div class="pgrid">${cards}</div></section>`;

  // --- 최근 결과 ---
  let recent = '';
  if (g.last_vote) {
    const v = g.last_vote;
    const yes = g.order.filter(p => v.votes[p]);
    const no = g.order.filter(p => !v.votes[p]);
    recent += `<div class="recent"><b>최근 투표</b> · 임무 ${v.mission + 1} ${v.attempt}번째 제안 · 지휘관 ${nameOf(v.leader)} · 팀 ${teamNames(v.team)} →
      <span class="${v.approved ? 'good-t' : 'evil-t'}">${v.approved ? '가결' : '부결'}</span><br>
      찬성: ${teamNames(yes)} / 반대: ${teamNames(no)}</div>`;
  }
  if (g.results.length) {
    const r = g.results[g.results.length - 1];
    recent += `<div class="recent"><b>최근 임무</b> · 임무 ${g.results.length} <span class="${r.success ? 'good-t' : 'evil-t'}">${r.success ? '성공' : '실패'}</span> · 팀 ${teamNames(r.team)} · 사보타주 ${r.fails}장</div>`;
  }
  if (recent) recent = `<section class="card">${recent}</section>`;

  // --- 투표 기록 ---
  let history = '';
  if (g.vote_history.length) {
    const head = g.order.map(p => `<th>${nameOf(p)}</th>`).join('');
    const rows = g.vote_history.map(v => `<tr>
      <td>${v.mission + 1}-${v.attempt}</td><td>${nameOf(v.leader)}</td><td class="tl">${teamNames(v.team)}</td>
      <td class="${v.approved ? 'good-t' : 'evil-t'}">${v.approved ? '가결' : '부결'}</td>
      ${g.order.map(p => `<td class="${v.votes[p] ? 'y' : 'n'}">${v.votes[p] ? '○' : '×'}</td>`).join('')}
    </tr>`).join('');
    history = `<section class="card"><details ${ended ? 'open' : ''}><summary><b>전체 투표 기록</b> (${g.vote_history.length}회)</summary>
      <div class="tablewrap"><table class="hist"><thead><tr><th>임무-시도</th><th>지휘관</th><th>팀</th><th>결과</th>${head}</tr></thead><tbody>${rows}</tbody></table></div>
    </details></section>`;
  }

  const hostBar = isHost && !ended
    ? '<div class="hostbar"><button class="mini ghost" data-act="abort">게임 중단 (방장)</button></div>' : '';

  return banner + roleCard + board + players + recent + history + hostBar;
}

function renderLog() {
  const box = $('#logbox');
  const log = S.game ? S.game.log : [];
  box.hidden = !S.game;
  if (log.length === L.logLen) return;
  L.logLen = log.length;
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
async function enter(kind) {
  const name = ($('#name').value || '').trim();
  if (!name) { toast('이름을 입력해 주세요.'); return; }
  savedName.set(name);
  try {
    const body = { name };
    if (kind === 'join') {
      body.room = ($('#roomcode').value || '').trim().toUpperCase();
      if (!body.room) { toast('방 코드를 입력해 주세요.'); return; }
    }
    const res = await api(kind === 'join' ? '/api/join' : '/api/create', body);
    store.set(res.room, res.pid);
    history.replaceState(null, '', '/?room=' + res.room);
    L.homeMsg = '';
    lastKey = '';
    L.chatSeq = -1;
    L.logLen = -1;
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

document.addEventListener('click', e => {
  const btn = e.target.closest('[data-act]');
  if (btn && !btn.disabled) {
    const a = btn.dataset.act;
    switch (a) {
      case 'create': return enter('create');
      case 'join': return enter('join');
      case 'copy': return copyInvite();
      case 'kick': return act('kick', { target: btn.dataset.target });
      case 'start': return act('start');
      case 'leave':
        return api('/api/action', { room: store.room, pid: store.pid, type: 'leave' })
          .then(() => { pollGen++; clearTimeout(pollTimer); store.clear(); S = null; L.homeMsg = ''; history.replaceState(null, '', '/'); render(true); })
          .catch(err => toast(err.message));
      case 'abort':
        if (S.game && S.game.phase !== 'end' && !confirm('진행 중인 게임을 중단할까요?')) return;
        return act('abort');
      case 'propose': return act('propose');
      case 'vote': return act('vote', { approve: btn.dataset.v === '1' });
      case 'card': return act('card', { success: btn.dataset.v === '1' });
      case 'confirm-scan': { const t = L.sel; L.sel = null; return act('scan', { target: t }); }
      case 'confirm-assassin': {
        if (!confirm(`${nameOf(L.sel)}님을 통신관으로 지목할까요? 되돌릴 수 없습니다.`)) return;
        const t = L.sel; L.sel = null; return act('assassinate', { target: t });
      }
      case 'hide-role': L.hideRole = !L.hideRole; return render(true);
    }
    return;
  }
  const card = e.target.closest('.pcard.click');
  if (card && S && S.game) {
    const pid = card.dataset.pid;
    const g = S.game;
    if (g.phase === 'team') return act('toggle', { target: pid });
    L.sel = L.sel === pid ? null : pid;
    render(true);
  }
});

document.addEventListener('keydown', e => {
  if ((e.key === 'Enter' || e.key === ' ') && e.target.classList && e.target.classList.contains('click')) {
    e.preventDefault();
    e.target.click();
  }
  if (e.key === 'Enter' && e.target.id === 'roomcode') enter('join');
  if (e.key === 'Enter' && e.target.id === 'name') enter($('#roomcode').value.trim() ? 'join' : 'create');
});

document.addEventListener('change', e => {
  const t = e.target;
  if (t.dataset.role) act('settings', { role: t.dataset.role });
  else if (t.id === 'auto') act('settings', { auto: t.checked });
  else if (t.id === 'scanner') act('settings', { scanner: t.checked });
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
  const params = new URLSearchParams(location.search);
  const urlRoom = (params.get('room') || '').toUpperCase();
  if (store.room && urlRoom && urlRoom !== store.room) store.clear();
  if (store.room) poll(); else render(true);
})();
