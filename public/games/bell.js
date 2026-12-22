'use strict';
/* 딱 다섯 — 화면 모듈 (공통 인터페이스는 app.js 맨 위 설명 참고)
 *
 * 공정한 판정: 카드가 '내 화면에 나타난 순간'부터 종을 친 순간까지의 반응 시간을 재서 보낸다.
 * 서버는 잠깐 종소리를 모은 뒤 반응 시간이 가장 짧은 사람을 고르므로 인터넷이 느려도 불리하지 않다.
 */
(function () {
  const ID = 'bell';
  const PIPS = { 1: [5], 2: [1, 9], 3: [1, 5, 9], 4: [1, 3, 7, 9], 5: [1, 3, 5, 7, 9] };   // 주사위 눈 자리 (3×3)
  const local = {
    gid: '', seq: -1, seenAt: 0,          // 지금 보이는 화면 번호와 그 화면이 나타난 시각
    lastRing: 0, myJudge: '', heardJudge: '',
    flashId: 0, flashUntil: 0,
    flipAt: null, autoAt: null, endAt: null, pauseAt: 0, ticker: null,
  };
  const sound = { ctx: null, on: true };
  try { sound.on = localStorage.getItem('bl_sound') !== '0'; } catch { }

  const meta = () => gameMeta(ID);
  const fruit = id => meta().fruits.find(f => f.id === id) || { emoji: '?', name: '?', color: '#888' };
  const clock = () => performance.now();
  const sec = ms => (ms / 1000).toFixed(2) + '초';
  const inGame = () => S && S.game_type === ID && S.game;

  // ------------------------------------------------------------ 소리 (파일 없이 직접 합성)
  function audio() {
    if (!sound.on) return null;
    try {
      if (!sound.ctx) sound.ctx = new (window.AudioContext || window.webkitAudioContext)();
      if (sound.ctx.state === 'suspended') sound.ctx.resume();
      return sound.ctx;
    } catch { return null; }
  }
  function beep(wrong) {
    const ctx = audio();
    if (!ctx) return;
    const t = ctx.currentTime;
    const tones = wrong ? [[190, .07, .35, 'square'], [150, .05, .35, 'square']]
                        : [[1318, .22, 1.1, 'sine'], [1976, .09, .7, 'sine'], [2637, .04, .45, 'sine']];
    tones.forEach(([f, vol, len, type]) => {
      const o = ctx.createOscillator();
      const g = ctx.createGain();
      o.type = type;
      o.frequency.value = f;
      g.gain.setValueAtTime(0.0001, t);
      g.gain.exponentialRampToValueAtTime(vol, t + 0.008);
      g.gain.exponentialRampToValueAtTime(0.0001, t + len);
      o.connect(g);
      g.connect(ctx.destination);
      o.start(t);
      o.stop(t + len + 0.05);
    });
  }

  // ------------------------------------------------------------ 카드
  function cardHtml(card, cls = '') {
    if (!card) return `<div class="bl-card none ${cls}"><span>펼친 카드 없음</span></div>`;
    const [f, n] = card;
    const fr = fruit(f);
    const pips = (PIPS[n] || []).map(pos =>
      `<i style="grid-row:${Math.ceil(pos / 3)};grid-column:${(pos - 1) % 3 + 1}">${fr.emoji}</i>`).join('');
    return `<div class="bl-card ${cls}" style="--fc:${fr.color}" role="img" aria-label="${esc(fr.name)} ${n}개" title="${esc(fr.name)} ${n}개">${pips}</div>`;
  }

  // ------------------------------------------------------------ 대기실
  function rulesHtml() {
    const m = meta();
    const fruits = m.fruits.map(f => `${f.emoji} ${f.name}`).join(' · ');
    const copies = Object.entries(m.copies).map(([k, c]) => `${k}개짜리 ${c}장`).join(', ');
    return `
    <ol class="howto">
      <li>과일 카드 ${m.deck}장(${fruits} — 과일마다 ${copies})을 모두에게 똑같이 나눠 <b>뒷면</b>으로 쌓아 둡니다. 5명 이상이면 카드 2벌을 씁니다.</li>
      <li>차례가 되면 <b>카드 뒤집기</b>(또는 <b>Enter</b>)로 맨 위 카드를 내 앞에 펼칩니다. 각자 <b>맨 위 카드만</b> 보입니다.</li>
      <li>보이는 카드에서 <b>같은 과일이 딱 ${m.target}개</b>가 되면 재빨리 <b>종</b>(또는 <b>스페이스바</b>)을 치세요! 4개나 6개는 안 돼요.</li>
      <li><b class="good-t">맞으면</b> 가장 빨리 친 사람이 펼쳐진 카드를 <b>모두</b> 가져가고, 다음 카드를 뒤집습니다.</li>
      <li><b class="evil-t">틀리면</b> 종을 친 사람이 다른 사람들에게 카드를 <b>1장씩</b> 줍니다. 줄 카드가 모자라면 탈락!</li>
      <li>뒤집을 카드가 없으면 차례를 건너뜁니다(종은 칠 수 있어요). 펼친 카드까지 모두 잃으면 탈락합니다.</li>
      <li>마지막 한 명이 남거나 게임 시간이 끝나면 끝. <b>카드를 가장 많이 가진 사람</b>이 이깁니다.</li>
      <li>인터넷 속도는 걱정 마세요. 카드가 <b>내 화면에 나타난 순간</b>부터 잰 반응 시간으로 누가 빨랐는지 판정합니다.</li>
    </ol>`;
  }

  function renderSettings(S, host) {
    const lb = S.lobby, m = meta();
    const opts = (list, cur, fmt) => list.map(v => `<option value="${v}" ${v === cur ? 'selected' : ''}>${fmt(v)}</option>`).join('');
    return `
      <div class="rl-set">
        <label><span>자동 뒤집기</span>
          <select data-set="flip_time" ${host ? '' : 'disabled'}>${opts(m.flip_times, lb.flip_time, v => v ? `${v}초 안에 안 뒤집으면 자동` : '끔')}</select></label>
        <label><span>게임 시간</span>
          <select data-set="minutes" ${host ? '' : 'disabled'}>${opts(m.minutes, lb.minutes, v => v ? `${v}분` : '제한 없음')}</select></label>
      </div>
      <p class="hint">지금 인원이면 1인당 카드 <b>${lb.cards}장</b>${lb.decks > 1 ? ' (5명 이상이라 카드 2벌)' : ''}.
        게임 시간이 끝나면 카드를 가장 많이 가진 사람이 이깁니다.
        자동 뒤집기를 끄면 자리를 비운 사람이 있을 때 게임이 멈출 수 있어요.</p>`;
  }

  // ------------------------------------------------------------ 게임 화면
  function myTurn(S) {
    const g = S.game;
    return !!(g && g.phase === 'play' && g.turn === S.you);
  }

  function pollMs() {
    return 1000;   // 뒤집기·종·판정은 서버가 바뀌는 즉시 보내 준다. 남은 시간은 내 시계로 센다
  }

  function renderKey(S) {
    const g = S.game;
    return {
      gid: g.gid, phase: g.phase, seq: g.seq, turn: g.turn, piles: g.piles, out: g.out, judge: g.judge,
      last: g.last && g.last.id, stall: g.stall_in !== null, timed: g.time_left !== null,
      you: S.you, host: S.host, on: g.order.map(p => !!isOnline(p)), sound: sound.on, ranking: g.ranking,
    };
  }

  function initLocal(g) {
    local.gid = g.gid;
    local.seq = -1;
    local.myJudge = '';
    local.heardJudge = '';
    local.flashId = g.last ? g.last.id : 0;   // 들어오기 전 결과는 다시 띄우지 않음
    local.flashUntil = 0;
  }

  function renderGame(S) {
    const g = S.game;
    if (g.gid !== local.gid) initLocal(g);
    return g.phase === 'end' ? renderEnd(S) : renderPlay(S);
  }

  function renderPlay(S) {
    const g = S.game, you = S.you;
    const meIn = !!g.me && !g.out.includes(you);
    const fresh = g.seq !== local.seq;     // 새로 뒤집힌 카드에만 애니메이션
    let title, sub;
    if (g.judge) {
      title = `🔔 ${g.judge.hits.map(nameOf).join(', ')}님이 종을 쳤어요!`;
      sub = '판정 중… 가장 반응이 빠른 사람은?';
    } else if (g.turn === null) {
      title = '모두 카드를 다 뒤집었어요';
      sub = `딱 ${meta().target}개가 보이면 마지막으로 종을 치세요! 곧 게임이 끝납니다.`;
    } else if (g.turn === you) {
      title = '내 차례! 카드를 뒤집으세요';
      sub = '<b>카드 뒤집기</b>를 누르세요 <span id="bl-auto" class="hint"></span>';
    } else {
      title = `${nameOf(g.turn)}님이 뒤집을 차례`;
      sub = meIn ? `같은 과일이 <b>딱 ${meta().target}개</b>가 되면 바로 종을 치세요!`
                 : (g.me ? '탈락했어요. 끝까지 구경하며 응원해 주세요!' : '구경 중입니다.');
    }

    const seats = g.order.map(p => {
      const pl = g.piles[p];
      const out = g.out.includes(p);
      const rang = g.judge && g.judge.hits.includes(p);
      const turn = p === g.turn && !g.judge;
      const tags = [];
      if (p === you) tags.push('<span class="tag me">나</span>');
      if (out) tags.push('<span class="tag evilk">탈락</span>');
      else if (turn) tags.push('<span class="tag lead">차례</span>');
      if (rang) tags.push('<span class="tag wait">🔔</span>');
      return `<div class="bl-seat ${p === you ? 'me' : ''} ${turn ? 'turn' : ''} ${out ? 'out' : ''} ${rang ? 'rang' : ''}">
        <div class="bl-name"><span class="dot ${isOnline(p) ? '' : 'offd'}"></span><b>${nameOf(p)}</b>${tags.join('')}</div>
        <div class="bl-pair">
          <div class="bl-deck ${pl.down ? '' : 'empty'}" title="뒤집을 카드 ${pl.down}장"><b>${pl.down}</b></div>
          ${cardHtml(pl.top, fresh && g.flipper === p && pl.top ? 'fresh' : '')}
        </div>
        <div class="bl-count">뒤집을 ${pl.down} · 펼친 ${pl.up}</div>
      </div>`;
    }).join('');

    const mine = g.me ? g.piles[you].down + g.piles[you].up : 0;
    const flipLabel = g.turn === you ? '카드 뒤집기' : (g.turn ? `${nameOf(g.turn)}님 차례` : '뒤집을 카드 없음');
    return `
      <section class="card phase bl-main ${g.turn === you && !g.judge ? 'mine' : ''} ${g.judge ? 'judging' : ''}">
        <div class="bl-head">
          ${g.me ? `<span class="bl-mine">내 카드 <b>${mine}</b>장</span>` : ''}
          <span class="rl-sp"></span>
          <span class="rl-timer" id="bl-time" ${g.time_left === null ? 'hidden' : ''}></span>
          <button class="mini ghost" data-act="bl-sound">${sound.on ? '🔊 소리 켬' : '🔇 소리 끔'}</button>
        </div>
        <h2>${title}</h2>
        <div class="sub">${sub}</div>
        <div class="bl-stage">
          <div class="bl-table">${seats}</div>
          <div class="bl-flash" id="bl-flash" hidden>${g.last ? flashHtml(g.last) : ''}</div>
        </div>
        <div class="bl-ctl">
          <button class="primary big bl-flipbtn" id="bl-flip" data-act="bl-flip" disabled>${flipLabel}<small class="bl-key">Enter</small></button>
          <button class="bl-bell" id="bl-bell" data-bell ${meIn ? '' : 'disabled'} aria-label="종 치기">
            <span class="bl-bell-ic">🔔</span><small>종 치기<span class="bl-key"> · Space</span></small></button>
        </div>
      </section>`;
  }

  function flashHtml(r) {
    const board = r.board.map(([, f, n]) => cardHtml([f, n], 'mini' + (r.fruits.includes(f) ? ' hot' : ''))).join('');
    if (r.ok) {
      const what = r.fruits.length
        ? r.fruits.map(f => `${fruit(f).emoji} ${esc(fruit(f).name)}`).join(', ') + ` 딱 ${meta().target}개!`
        : '카드가 바뀌기 직전에 딱 맞췄어요!';
      const next = r.hits.filter(h => h.pid !== r.by && h.ok).map(h => `${nameOf(h.pid)} ${sec(h.rt)}`).join(' · ');
      return `<div class="bl-fl ok">
        <div class="bl-fl-t">🔔 ${nameOf(r.by)} 정답! <span>${sec(r.rt)}</span></div>
        <div class="bl-fl-s">${what} · 카드 <b>${r.gain}장</b> 획득${next ? `<br><small>아깝다: ${next}</small>` : ''}</div>
        <div class="bl-fl-board">${board}</div></div>`;
    }
    return `<div class="bl-fl bad">
      <div class="bl-fl-t">❌ ${r.wrong.map(nameOf).join(', ')} 땡!</div>
      <div class="bl-fl-s">딱 ${meta().target}개가 아니었어요 · 다른 사람에게 1장씩</div>
      <div class="bl-fl-board">${board || '<span class="hint">펼친 카드 없음</span>'}</div></div>`;
  }

  function renderEnd(S) {
    const g = S.game, you = S.you;
    const win = g.winners;
    const both = win.length > 1;
    const title = win.includes(you) ? (both ? '공동 1등! 🏆' : '승리했습니다! 🏆')
      : `${win.map(nameOf).join(', ')}님 ${both ? '공동 1등' : '승리'}!`;
    const rows = g.ranking.map(r => {
      const st = g.stats[r.pid];
      return `<tr class="${r.pid === you ? 'me' : ''}">
        <td><b>${r.place}위</b></td><td>${nameOf(r.pid)}</td>
        <td>${r.out ? '<span class="tag evilk">탈락</span>' : `${r.cards}장`}</td>
        <td>${st.wins}</td><td>${st.wrong}</td><td>${st.best === null ? '-' : sec(st.best)}</td></tr>`;
    }).join('');
    const quick = g.order.filter(p => g.stats[p].best !== null).sort((a, b) => g.stats[a].best - g.stats[b].best)[0];
    return `
      <section class="card phase end good">
        <h2>${title}</h2>
        <div class="sub">${esc(g.reason)}</div>
        <div class="actions">${endActions()}</div>
      </section>
      <section class="card">
        <h3>결과</h3>
        <div class="bl-rankwrap"><table class="bl-rank">
          <thead><tr><th>순위</th><th>이름</th><th>카드</th><th title="맞게 친 종">정답</th><th title="잘못 친 종">실수</th><th title="가장 빠른 반응 시간">최고 반응</th></tr></thead>
          <tbody>${rows}</tbody></table></div>
        ${quick ? `<p class="hint">⚡ 오늘의 번개손: <b>${nameOf(quick)}</b> (${sec(g.stats[quick].best)})</p>` : ''}
      </section>`;
  }

  // ------------------------------------------------------------ 매 폴링마다 / 0.1초마다
  function afterRender(S, full) {
    const g = S.game;
    if (g.gid !== local.gid) initLocal(g);
    const t = clock();
    if (g.seq !== local.seq) { local.seq = g.seq; local.seenAt = t; }
    // 서버가 알려 준 '남은 초'를 내 시계 기준 시각으로 바꿔 둔다
    local.flipAt = g.flip_in === null ? null : t + g.flip_in * 1000;
    local.autoAt = g.auto_in === null ? null : t + g.auto_in * 1000;
    local.endAt = g.time_left === null ? null : t + g.time_left * 1000;
    local.pauseAt = g.pause_in ? t + g.pause_in * 1000 : 0;
    // 소리: 누가 종을 치면 '딩', 틀리면 '삑'. 판정 하나는 '직전 결과 번호'로 구분한다
    const judgeKey = id => `${g.gid}:${id}`;
    const heard = id => local.heardJudge === judgeKey(id) || local.myJudge === judgeKey(id);
    if (g.judge) {
      const id = g.last ? g.last.id : 0;
      if (!heard(id)) beep(false);
      local.heardJudge = judgeKey(id);
    }
    if (g.last && g.last.id !== local.flashId) {          // 새 판정 결과
      local.flashId = g.last.id;
      local.flashUntil = t + 2300;
      if (!g.last.ok) beep(true);
      else if (!heard(g.last.id - 1)) beep(false);         // 판정 중 화면을 못 보고 바로 결과를 받은 경우
    }
    if (!local.ticker) local.ticker = setInterval(tickUI, 100);
    tickUI();
  }

  function tickUI() {
    if (!inGame()) { clearInterval(local.ticker); local.ticker = null; return; }
    const g = S.game, t = clock();
    if (g.phase !== 'play') return;
    const fb = document.getElementById('bl-flip');
    if (fb) fb.disabled = !(g.turn === S.you && !g.judge && local.flipAt !== null && t >= local.flipAt);
    const auto = document.getElementById('bl-auto');
    if (auto) auto.textContent = local.autoAt === null ? '' : `· ${Math.max(0, Math.ceil((local.autoAt - t) / 1000))}초 뒤 자동으로 뒤집혀요`;
    const tm = document.getElementById('bl-time');
    if (tm && local.endAt !== null) {
      const s = Math.max(0, Math.ceil((local.endAt - t) / 1000));
      tm.textContent = `⏱ ${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
      tm.classList.toggle('low', s <= 30);
    }
    const fl = document.getElementById('bl-flash');
    if (fl) fl.hidden = !(g.last && g.last.id === local.flashId && t < local.flashUntil);
  }

  // ------------------------------------------------------------ 행동
  function ring() {
    const g = inGame();
    if (!g || g.phase !== 'play' || !g.me || g.out.includes(S.you)) return;
    const t = clock();
    if (t - local.lastRing < 400) return;           // 연타 방지
    local.lastRing = t;
    const b = document.getElementById('bl-bell');
    if (b) { b.classList.remove('ding'); void b.offsetWidth; b.classList.add('ding'); }
    if (t < local.pauseAt) { toast('늦었어요! 이미 판정이 끝났어요.'); return; }
    local.myJudge = `${g.gid}:${g.last ? g.last.id : 0}`;
    beep(false);
    act('ring', { seq: local.seq, rt: Math.max(0, Math.round(t - local.seenAt)) });
  }

  function flip() {
    const g = inGame();
    if (!g || g.phase !== 'play' || g.turn !== S.you || g.judge) return;
    if (local.flipAt === null || clock() < local.flipAt) return;
    local.flipAt = null;                               // 응답이 오기 전 두 번 누르기 방지
    act('flip');
  }

  // 종은 누르는 순간(pointerdown) 바로 친다. click은 손을 뗄 때라 늦다.
  document.addEventListener('pointerdown', e => {
    if (!inGame()) return;
    if (sound.on && !sound.ctx) audio();             // 브라우저 소리 잠금 풀기 (사용자 조작이 있어야 함)
    const b = e.target.closest && e.target.closest('[data-bell]');
    if (!b || b.disabled) return;
    e.preventDefault();
    ring();
  });

  const typing = el => el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT' || el.isContentEditable);
  document.addEventListener('keydown', e => {
    const g = inGame();
    if (!g || g.phase !== 'play' || typing(e.target)) return;
    if (e.code === 'Space' || e.key === ' ') {
      e.preventDefault();
      if (!e.repeat) ring();
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (!e.repeat) flip();
    }
  });
  document.addEventListener('keyup', e => {          // 버튼에 포커스가 있을 때 스페이스로 버튼이 눌리지 않게
    const g = inGame();
    if (g && g.phase === 'play' && !typing(e.target) && (e.code === 'Space' || e.key === ' ')) e.preventDefault();
  });

  // 차례가 아주 빨리 돌아서 글자 알림 없이 테두리만 반짝인다 (fx.js)
  const turnOf = S => (S.game.turn ? { key: S.game.turn, pid: S.game.turn, quiet: true } : null);

  window.GAMES = window.GAMES || {};
  window.GAMES[ID] = {
    rulesHtml,
    renderSettings,
    renderGame,
    renderKey,
    afterRender,
    myTurn,
    turnOf,
    pollMs,
    reset() { local.gid = ''; local.seq = -1; local.flashId = 0; local.flashUntil = 0; },
    actions: {
      'bl-flip': () => flip(),
      'bl-sound': () => {
        sound.on = !sound.on;
        try { localStorage.setItem('bl_sound', sound.on ? '1' : '0'); } catch { }
        if (sound.on) beep(false);
        render(true);
      },
    },
  };
})();
