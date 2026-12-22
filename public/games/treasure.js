'use strict';
/* 보물 지도 — 화면 모듈 (공통 인터페이스는 app.js 맨 위 설명 참고) */
(function () {
  const ID = 'treasure';
  const TEAMS = ['red', 'blue'];
  const ICON = { red: '💰', blue: '💰', sand: '🕳️', skull: '💀' };
  const KIND = { sand: '빈 땅', skull: '저주받은 해골' };
  // key1: 단계·차례·힌트 수가 바뀌면 숫자·적던 힌트를 비움 / key2: 판 곳이 늘면 고른 낱말을 비움
  const local = { key1: '', key2: '', sel: null, num: null, draft: '', turnAt: null, ticker: null, polled: '' };
  const meta = () => gameMeta(ID);
  const inGame = () => S && S.game_type === ID && S.game;
  const TN = t => meta().team_names[t];
  const TI = t => meta().team_icons[t];
  const other = t => (t === 'red' ? 'blue' : 'red');
  const numText = n => (n === null ? '∞' : String(n));

  const captainOf = (g, t) => g.order.find(p => g.team[p] === t && g.role[p] === 'captain');
  const myTeam = g => g.team[S.you];
  const myRole = g => g.role[S.you];
  const aiTeam = g => (g.mode === 'coop' ? other(g.first) : null);
  const isClueGiver = g => g.phase === 'clue' && myTeam(g) === g.turn_team && myRole(g) === 'captain';
  const isDigger = g => g.phase === 'guess' && myTeam(g) === g.turn_team && myRole(g) === 'crew';
  const isCoverer = g => g.phase === 'cover' && myRole(g) === 'captain';

  function rulesHtml() {
    const c = meta().counts;
    return `
    <ol class="howto">
      <li>두 해적단으로 나눠요. 팀마다 <b>🧭 선장 1명</b>, 나머지는 <b>⛏️ 선원</b>이에요. 팀은 게임을 시작한 뒤 첫 화면에서 각자 골라요.</li>
      <li>낱말 25개가 깔려요. 선장만 보는 <b>보물 지도</b>에 낱말마다 무엇이 묻혔는지 나와 있어요.
        <br>먼저 하는 팀 보물 ${c.first}개 · 나중 팀 ${c.second}개 · 빈 땅 ${c.sand}개 · <b>💀 저주받은 해골 1개</b></li>
      <li>선장은 차례마다 <b>한 단어 + 숫자</b>로 힌트를 줘요. 예) <b>"바다 2"</b> = 바다와 이어지는 우리 보물이 2개.
        판에 보이는 낱말이나 그 낱말이 들어간 말('눈'이 있을 때 '눈사람')은 쓸 수 없고, 힌트 말고 말이나 표정으로 알려 주면 안 돼요.</li>
      <li>선원은 의논해서 낱말을 하나씩 파요. 숫자가 N이면 <b>최대 N+1번</b>, 적어도 1번은 파야 해요. 0이나 ∞이면 횟수 제한이 없어요.
        <br>💰 우리 보물 → 계속 팔 수 있어요 · 🕳️ 빈 땅 → 차례 끝 · 💰 상대 보물 → 상대에게 넘어가고 차례 끝 · <b>💀 해골 → 바로 패배!</b></li>
      <li>우리 보물을 <b>먼저 모두 찾은 팀</b>이 이겨요. 상대가 실수로 우리 마지막 보물을 파 줘도 우리가 이겨요.</li>
      <li><b>🤝 협동 모드</b> (2~3명, 또는 모두 한 팀일 때): 상대 해적단은 사람 없이 움직여요. 우리 차례가 끝날 때마다
        선장이 상대 보물 하나를 골라 치워요. 상대 보물 ${c.second}개가 다 치워지기 전에 우리 보물 ${c.first}개를 찾으면 승리!
        남은 상대 보물이 많을수록 잘한 거예요.</li>
    </ol>`;
  }

  function renderSettings(S, host) {
    const lb = S.lobby, dis = host ? '' : 'disabled';
    const opts = meta().turn_times.map(v => `<option value="${v}" ${v === lb.turn_time ? 'selected' : ''}>${v ? `${v / 60 >= 1 && v % 60 === 0 ? `${v / 60}분` : `${v}초`}` : '없음'}</option>`).join('');
    return `
      <div class="rl-set">
        <label><span>차례 제한 시간</span><select data-set="turn_time" ${dis}>${opts}</select></label>
      </div>
      <p class="hint">팀과 선장은 <b>게임 시작</b>을 누른 다음 화면에서 각자 골라요. 4명부터 두 팀 대결, 2~3명이면 협동 모드가 돼요.</p>
      <p class="hint">차례 제한 시간을 넘기면 차례가 넘어가요. 힌트 주기와 땅 파기에 따로 적용돼요.</p>`;
  }

  function myTurn(S) {
    const g = S.game;
    if (g.phase === 'team') return isHost() && !g.setup_errors.length;
    return isClueGiver(g) || isDigger(g) || isCoverer(g);
  }

  function ensure(g) {
    const k1 = `${g.phase}:${g.turn_team}:${g.clues.length}`;
    const k2 = `${k1}:${g.board ? g.board.filter(c => c.open).length : 0}`;
    if (k1 !== local.key1) { local.key1 = k1; local.num = null; if (g.phase !== 'clue') local.draft = ''; }
    if (k2 !== local.key2) {                         // 새로 고를 때는 서버에 남은 내 이름표에서 시작
      local.key2 = k2;
      const m = g.phase === 'guess' && g.marks ? g.marks[S.you] : undefined;
      local.sel = m === undefined ? null : m;
    }
  }

  // ------------------------------------------------------------ 화면 조각
  const who = p => `<span class="tm-who ${p === S.you ? 'me' : ''}"><span class="dot" data-on="${esc(p)}"></span>${nameOf(p)}</span>`;

  function teamCol(g, t, picking) {
    const mem = g.order.filter(p => g.team[p] === t);
    if (!mem.length && !picking) {
      return `<div class="tm-col ${t}"><h3>${TI(t)} ${TN(t)}</h3><p class="hint">🤖 사람 없이 움직이는 상대예요</p></div>`;
    }
    const cap = captainOf(g, t);
    const crew = mem.filter(p => p !== cap);
    const mine = myTeam(g) === t;
    const pick = picking ? `<div class="tm-pick">
        <button data-act="tm-pick" data-team="${t}" data-role="captain" ${mine && myRole(g) === 'captain' ? 'disabled' : ''}>🧭 선장 할래요</button>
        <button data-act="tm-pick" data-team="${t}" data-role="crew" ${mine && myRole(g) === 'crew' ? 'disabled' : ''}>⛏️ 선원 할래요</button>
      </div>` : '';
    return `<div class="tm-col ${t}">
        <h3>${TI(t)} ${TN(t)} <span class="count">${mem.length}명</span></h3>
        <div class="tm-slot"><span class="tm-rl">🧭 선장</span>${cap ? who(cap) : '<span class="hint">비어 있어요</span>'}</div>
        <div class="tm-slot"><span class="tm-rl">⛏️ 선원</span>${crew.length ? crew.map(who).join('') : '<span class="hint">비어 있어요</span>'}</div>
        ${pick}
      </div>`;
  }

  function scoreHtml(g) {
    const ai = aiTeam(g);
    const chip = t => {
      const now = g.phase === 'cover' ? t === ai : t === g.turn_team;
      return `<span class="tm-chip ${t} ${now ? 'now turn' : ''}">${TI(t)} ${TN(t)}${t === ai ? ' 🤖' : ''} · 남은 보물 <b>${g.left[t]}</b></span>`;
    };
    return `<div class="tm-score">${chip(g.first)}${chip(other(g.first))}<span class="hint tm-timer" id="tm-timer"></span></div>`;
  }

  function statusHtml(g) {
    const t = g.turn_team;
    if (g.phase === 'clue') {
      return `<h2>${isClueGiver(g) ? '🧭 내가 힌트를 줄 차례예요!' : `${TI(t)} ${TN(t)} 선장 <b>${nameOf(captainOf(g, t))}</b>님이 힌트를 생각하는 중…`}</h2>`;
    }
    if (g.phase === 'cover') {
      return `<h2>${isCoverer(g) ? '🤖 상대 해적단 차례: 상대 보물 하나를 골라 치워 주세요' : `🤖 상대 해적단 차례: 선장 <b>${nameOf(captainOf(g, g.first))}</b>님이 상대 보물 하나를 치우는 중…`}</h2>
        <p class="hint">우리 힌트와 헷갈릴 만한 낱말을 치우면 좋아요. 상대 보물 ${g.left[aiTeam(g)]}개가 다 치워지기 전에 우리 보물을 모두 찾아야 해요.</p>`;
    }
    const left = g.guesses_left === null ? '횟수 제한 없음' : `앞으로 <b>${g.guesses_left}번</b> 더 팔 수 있어요`;
    return `<h2>${isDigger(g) ? '⛏️ 힌트에 맞는 낱말을 골라 파 보세요!' : `${TI(t)} ${TN(t)} 선원들이 고르는 중…`}</h2>
      <div class="tm-clue ${t}"><span class="hint">${TI(t)} 선장의 힌트</span>
        <span class="tm-cw">「${esc(g.clue.word)}」 <span class="tm-cn">${numText(g.clue.num)}</span></span>
        <span class="hint">${left}${g.dug ? ` · 이번 차례 ${g.dug}번 팠어요` : ''}</span></div>`;
  }

  function boardHtml(g) {
    const dig = isDigger(g), cover = isCoverer(g), ai = aiTeam(g);
    const marks = {};
    Object.entries(g.marks || {}).forEach(([p, i]) => { (marks[i] = marks[i] || []).push(p); });
    const cells = g.board.map((c, i) => {
      const peek = !c.open && g.key ? g.key[i] : null;
      const can = !c.open && (dig || (cover && peek === ai));
      const len = c.w.length >= 4 ? 'l4' : c.w.length === 3 ? 'l3' : '';
      const cls = ['tm-cell', len, c.open ? `open k-${c.open}` : '', peek ? `peek k-${peek}` : '', local.sel === i ? 'sel' : '', can ? 'can' : ''].join(' ');
      const icon = c.open ? ICON[c.open] : peek === 'skull' ? '💀' : '';
      const ms = (marks[i] || []).map(p => `<span class="tm-mk ${p === S.you ? 'me' : ''}">${nameOf(p)}</span>`).join('');
      const what = c.open ? (KIND[c.open] || `${TN(c.open)} 보물`) : peek ? (KIND[peek] || `${TN(peek)} 보물`) : '';
      return `<button class="${cls}" data-act="tm-cell" data-i="${i}" ${can ? '' : 'disabled'} aria-label="${esc(c.w)}${what ? ` (${what})` : ''}">
        ${icon ? `<i>${icon}</i>` : ''}<b>${esc(c.w)}</b>${ms ? `<span class="tm-mks">${ms}</span>` : ''}</button>`;
    }).join('');
    const sw = (k, text) => `<span class="tm-lg"><span class="tm-sw ${k}"></span>${text}</span>`;
    const legend = g.key ? `<p class="hint tm-legend">${g.phase === 'end' ? '전체 지도' : '🧭 선장만 보이는 지도'}:
      ${sw('red', TN('red'))}${sw('blue', TN('blue'))}${sw('sand', '빈 땅')}${sw('skull', '해골')}</p>` : '';
    return `<div class="tm-board">${cells}</div>${legend}`;
  }

  function controlsHtml(g) {
    let html = '';
    if (isClueGiver(g)) {
      const nums = [...Array(meta().max_num + 1).keys(), 'inf'].map(n => `<button class="${local.num === n ? 'on' : ''}" data-act="tm-num" data-n="${n}">${n === 'inf' ? '∞' : n}</button>`).join('');
      html = `<div class="tm-give">
          <label class="bf-label" for="tm-clue">힌트 낱말 (띄어쓰기 없이 한 단어)</label>
          <input id="tm-clue" maxlength="${meta().max_clue}" placeholder="예: 바다" autocomplete="off">
          <div class="bf-label">우리 보물 몇 개와 이어지나요?</div>
          <div class="tm-nums">${nums}</div>
          <p class="hint">숫자가 N이면 선원은 최대 N+1번 팔 수 있어요. 0이나 ∞이면 횟수 제한이 없어요.</p>
          <button class="primary big" data-act="tm-clue">🧭 힌트 주기</button>
        </div>`;
    } else if (isDigger(g)) {
      const w = local.sel !== null ? g.board[local.sel].w : null;
      html = `<div class="tm-go">
          <button class="primary big" data-act="tm-dig" ${w ? '' : 'disabled'}>⛏️ ${w ? `「${esc(w)}」 파기` : '낱말을 고르세요'}</button>
          <button class="big" data-act="tm-stop" ${g.dug ? '' : 'disabled'}>✋ 그만 파기<small>${g.dug ? '차례 넘기기' : '1번은 파야 해요'}</small></button>
        </div>
        <p class="hint">낱말을 누르면 모두에게 <b>내 이름표</b>가 보여요. 같이 의논한 뒤 파세요.</p>`;
    } else if (isCoverer(g)) {
      const w = local.sel !== null ? g.board[local.sel].w : null;
      html = `<div class="tm-go one"><button class="primary big" data-act="tm-cover" ${w ? '' : 'disabled'}>🤖 ${w ? `「${esc(w)}」 치우기` : '치울 상대 보물을 고르세요'}</button></div>`;
    } else if (g.phase === 'guess' && myRole(g) === 'captain' && myTeam(g) === g.turn_team) {
      html = '<p class="hint tm-quiet">🤐 선장은 말없이 지켜봐야 해요. 표정 관리!</p>';
    }
    const skip = isHost() ? '<div class="tm-hostskip"><button class="mini ghost" data-act="tm-skip">이번 차례 넘기기 (방장)</button></div>' : '';
    return html + skip;
  }

  function historyHtml(g) {
    if (!g.clues.length) return '<p class="hint">아직 나온 힌트가 없어요.</p>';
    return `<ol class="tm-hist">${g.clues.slice().reverse().map(c => `<li class="${c.team}">
        <b>${TI(c.team)} 「${esc(c.word)}」 ${numText(c.num)}</b>
        ${c.digs.map(d => `<span class="tm-dig k-${d.kind}">${ICON[d.kind]} ${esc(d.w)}</span>`).join('') || '<span class="hint">아직 안 팠어요</span>'}</li>`).join('')}</ol>`;
  }

  // ------------------------------------------------------------ 화면
  function renderTeam(S) {
    const g = S.game, host = isHost(), errs = g.setup_errors;
    const used = TEAMS.filter(t => g.order.some(p => g.team[p] === t));
    const mode = used.length === 1
      ? `🤝 <b>협동 모드</b>: 모두 ${TN(used[0])}이에요. 상대 해적단은 사람 없이 움직여요.`
      : '⚔️ <b>두 해적단 대결</b>';
    return `
      <section class="card phase ${host && !errs.length ? 'mine' : ''}">
        <h2>🗺️ 팀과 역할을 골라요</h2>
        <p class="hint">원하는 팀의 버튼을 누르세요. 팀마다 <b>선장 1명</b>과 <b>선원 1명 이상</b>이 필요해요.
          선장은 보물 지도를 보고 힌트를 주고, 선원은 힌트를 듣고 땅을 파요. 모두 한 팀이면 협동 모드가 돼요.</p>
        <div class="tm-cols">${teamCol(g, 'red', true)}${teamCol(g, 'blue', true)}</div>
        <p class="tm-mode">${mode}</p>
        ${errs.map(e => `<div class="err">${esc(e)}</div>`).join('')}
        <div class="actions">${host
          ? `<button class="primary big" data-act="tm-begin" ${errs.length ? 'disabled' : ''}>이 팀으로 시작</button>
             <button class="ghost" data-act="tm-shuffle">🎲 무작위로 섞기</button>`
          : '<span class="hint">방장이 시작하기를 기다리는 중…</span>'}</div>
      </section>`;
  }

  function renderPlay(S) {
    const g = S.game, mine = myTurn(S);
    return `
      <section class="card phase ${mine ? 'mine' : ''}">
        ${mine ? '<div class="yourturn">내 차례</div>' : ''}
        ${scoreHtml(g)}
        ${statusHtml(g)}
        ${boardHtml(g)}
        ${controlsHtml(g)}
      </section>
      <section class="card"><h3>해적단</h3><div class="tm-cols">${teamCol(g, 'red', false)}${teamCol(g, 'blue', false)}</div></section>
      <section class="card"><h3>지금까지 나온 힌트</h3>${historyHtml(g)}</section>`;
  }

  function renderEnd(S) {
    const g = S.game;
    let title;
    if (g.mode === 'coop') title = g.winner === g.first ? '🏆 보물을 모두 찾았어요!' : '😢 아쉽게 졌어요';
    else title = g.winners.includes(S.you) ? '승리했습니다! 🏆' : `${TI(g.winner)} ${esc(g.reason)}`;
    const extra = g.mode === 'coop' && g.score !== null
      ? `<br>남은 상대 보물 <b>${g.score}개</b> · 힌트 ${g.turns}번 (남은 상대 보물이 많을수록 잘한 거예요)` : '';
    return `
      <section class="card phase end ${g.winner === 'red' ? 'evil' : 'good'}">
        <h2>${title}</h2>
        <div class="sub">${g.mode === 'versus' && g.winners.includes(S.you) ? `${esc(g.reason)}<br>` : ''}${esc(g.why)}${extra}</div>
        <div class="actions">${endActions()}</div>
      </section>
      <section class="card"><h3>보물 지도</h3>${scoreHtml(g)}${boardHtml(g)}</section>
      <section class="card"><h3>해적단</h3><div class="tm-cols">${teamCol(g, 'red', false)}${teamCol(g, 'blue', false)}</div></section>
      <section class="card"><h3>나온 힌트</h3>${historyHtml(g)}</section>`;
  }

  function renderGame(S) {
    const g = S.game;
    ensure(g);
    if (g.phase === 'team') return renderTeam(S);
    if (g.phase === 'end') return renderEnd(S);
    return renderPlay(S);
  }

  // 접속 표시는 화면을 다시 그리지 않고 고친다 (선장이 힌트를 적는 중에 입력칸이 지워지지 않게)
  function renderKey(S) {
    const g = S.game;
    ensure(g);
    return { g: { ...g, turn_left: null, log: null }, you: S.you, host: S.host, sel: local.sel, num: local.num };
  }

  // ------------------------------------------------------------ 타이머 · 접속 표시
  function afterRender(S, full) {
    const g = S.game;
    local.turnAt = g.turn_left === null ? null : performance.now() + g.turn_left * 1000;
    document.querySelectorAll('#main [data-on]').forEach(el => el.classList.toggle('offd', !isOnline(el.dataset.on)));
    if (full) {
      const inp = document.getElementById('tm-clue');
      if (inp && inp.value !== local.draft) inp.value = local.draft;
    }
    if (!local.ticker) local.ticker = setInterval(tickUI, 250);
    tickUI();
  }

  function tickUI() {
    const g = inGame();
    if (!g) { clearInterval(local.ticker); local.ticker = null; return; }
    const el = document.getElementById('tm-timer');
    if (!el) return;
    if (local.turnAt === null) { el.textContent = ''; return; }
    const s = Math.max(0, Math.ceil((local.turnAt - performance.now()) / 1000));
    const text = `⏱ ${s}초`;
    if (el.textContent !== text) el.textContent = text;
    el.classList.toggle('low', s <= 10);
    const id = `${local.key2}`;
    if (s <= 0 && local.polled !== id) { local.polled = id; poll(); }
  }

  document.addEventListener('input', e => { if (e.target.id === 'tm-clue') local.draft = e.target.value; });
  document.addEventListener('keydown', e => {
    if (e.key === 'Enter' && e.target.id === 'tm-clue' && !e.isComposing) {
      e.preventDefault();
      window.GAMES[ID].actions['tm-clue']();
    }
  });

  /** 움직임: 판 칸은 뒤집히고, 힌트는 위에서 떨어진다 (fx.js) */
  function fx(g, old) {
    const out = [];
    if (!g.board || !old.board) return out;
    g.board.forEach((c, i) => {
      if (!c.open || old.board[i].open) return;
      const at = `.tm-cell[data-i="${i}"]`;
      out.push({ do: 'flip', at }, { do: 'burst', at, text: ICON[c.open], wait: 300 });
      if (c.open === 'skull') out.push({ do: 'shake', at: '.tm-board', wait: 450 });
    });
    if (g.clues.length > old.clues.length) out.push({ do: 'drop', at: '.tm-clue', from: 60 });
    return out;
  }

  function turnOf(S) {
    const g = S.game, t = g.turn_team;
    const what = { clue: `${TI(t)} ${TN(t)} 힌트 차례`, guess: `${TI(t)} ${TN(t)} 땅 파기`, cover: '🤖 상대 해적단 차례' }[g.phase];
    if (!what) return null;
    const mine = myTurn(S);
    return { key: `${g.phase}:${t}:${g.clues.length}`, mine, text: mine ? `내 차례! ${{ clue: '힌트를 주세요', guess: '땅을 파세요', cover: '상대 보물을 치우세요' }[g.phase]}` : what };
  }

  window.GAMES = window.GAMES || {};
  window.GAMES[ID] = {
    rulesHtml,
    renderSettings,
    renderGame,
    renderKey,
    afterRender,
    myTurn,
    fx,
    turnOf,
    reset() { local.key1 = ''; local.key2 = ''; local.sel = null; local.num = null; local.draft = ''; },
    actions: {
      'tm-pick': el => act('pick', { team: el.dataset.team, role: el.dataset.role }),
      'tm-shuffle': () => act('shuffle'),
      'tm-begin': () => act('begin'),
      'tm-num': el => { local.num = el.dataset.n === 'inf' ? 'inf' : +el.dataset.n; render(true); },
      'tm-clue': () => {
        const word = (local.draft || '').trim();
        if (!word) {
          toast('힌트 낱말을 적어 주세요.');
          const inp = document.getElementById('tm-clue');
          if (inp) inp.focus();
          return;
        }
        if (local.num === null) { toast('우리 보물 몇 개와 이어지는지 숫자를 골라 주세요.'); return; }
        return act('clue', { word, num: local.num });
      },
      'tm-cell': el => {
        const g = inGame();
        if (!g) return;
        const i = +el.dataset.i;
        local.sel = local.sel === i ? null : i;
        render(true);
        if (g.phase === 'guess') return act('mark', { idx: local.sel });
      },
      'tm-dig': () => {
        if (local.sel === null) return;
        const i = local.sel;
        local.sel = null;
        return act('dig', { idx: i });
      },
      'tm-stop': () => act('stop'),
      'tm-cover': () => {
        if (local.sel === null) return;
        const i = local.sel;
        local.sel = null;
        return act('cover', { idx: i });
      },
      'tm-skip': () => {
        if (!confirm('이번 차례를 넘길까요? (힌트를 못 받았거나 누가 접속이 끊겼을 때만 쓰세요)')) return;
        return act('skip');
      },
    },
  };
})();
