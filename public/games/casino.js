'use strict';
/* 주사위 카지노 — 화면 모듈 (공통 인터페이스는 app.js 맨 위 설명 참고) */
(function () {
  const ID = 'casino';
  const local = { key: '', sel: null, turnAt: null, nextAt: null, ticker: null, polled: '' };
  const meta = () => gameMeta(ID);
  const now = () => performance.now();
  const inGame = () => S && S.game_type === ID && S.game;
  const NEUTRAL = 'neutral';
  const WHITE = '#f2f2f2';
  const won = v => `${v}만`;

  function rulesHtml() {
    return `
    <ol class="howto">
      <li>1~6번 <b>카지노 6곳</b>에 라운드마다 지폐가 깔려요. (카지노마다 합이 5만 원 이상)</li>
      <li>각자 주사위 <b>8개</b>. 내 차례에 남은 주사위를 <b>모두 굴리고</b>, 나온 눈 하나를 골라 그 눈이 나온 주사위를 <b>전부</b> 같은 번호 카지노에 놓아요.</li>
      <li>모두 주사위를 다 놓으면 정산! 카지노마다 주사위를 <b>가장 많이 놓은 사람</b>이 가장 큰 지폐를, 다음 사람이 다음 지폐를 가져가요.</li>
      <li>단, 주사위 수가 <b>같은 사람끼리는 모두 꽝</b>! 그다음 사람에게 기회가 넘어가요.</li>
      <li><b>흰 주사위</b>(설정): 각자 흰 주사위를 더 받아 함께 굴려요. 흰 주사위는 주인 없는 손님이라 돈은 못 받지만, 순위와 동점에는 끼어들어요. 2~3명일 때 재미있어요.</li>
      <li>정해진 라운드가 끝나면 <b>돈이 가장 많은 사람</b>이 승리! (같으면 지폐가 많은 사람)</li>
    </ol>`;
  }

  function renderSettings(S, host) {
    const lb = S.lobby, m = meta();
    const dis = host ? '' : 'disabled';
    const opts = (list, cur) => list.map(([v, t]) => `<option value="${v}" ${String(v) === String(cur) ? 'selected' : ''}>${esc(t)}</option>`).join('');
    return `
      <div class="rl-set">
        <label><span>라운드</span><select data-set="rounds" ${dis}>${opts(m.rounds.map(v => [v, `${v}라운드`]), lb.rounds)}</select></label>
        <label><span>차례 제한 시간</span><select data-set="turn_time" ${dis}>${opts(m.turn_times.map(v => [v, v ? `${v}초` : '없음']), lb.turn_time)}</select></label>
      </div>
      <label class="role-opt ${lb.neutral ? 'on' : ''} ${host ? '' : 'dis'}">
        <input type="checkbox" data-set="neutral" ${lb.neutral ? 'checked' : ''} ${dis}>
        <span class="chip neutral">흰 주사위</span>
        <span class="rdesc">각자 흰 주사위 ${lb.neutral_each}개를 더 받아요. 돈은 못 받지만 순위·동점에 끼어드는 방해꾼이에요. 2~3명일 때 추천!</span>
      </label>
      <p class="hint">차례 제한 시간을 넘기면 자동으로 굴려서 가장 많이 나온 눈을 놓아요. 자리를 비우는 사람이 있을 때 쓰세요.</p>`;
  }

  function myTurn(S) {
    const g = S.game;
    return !!(g && g.phase === 'play' && g.turn === S.you);
  }

  function pollMs(S) { return S.game.phase === 'end' ? 1000 : 700; }

  function renderKey(S) {
    const g = S.game;
    return {
      phase: g.phase, round: g.round, turn: g.turn, rolled: g.rolled, casinos: g.casinos, money: g.money,
      left: g.left, wleft: g.wleft, last: g.last, ranking: g.ranking, you: S.you, host: S.host,
      on: g.order.map(p => !!isOnline(p)), sel: local.sel,
    };
  }

  // ------------------------------------------------------------ 그림
  const PIPS = { 1: [[50, 50]], 2: [[28, 28], [72, 72]], 3: [[26, 26], [50, 50], [74, 74]],
    4: [[28, 28], [72, 28], [28, 72], [72, 72]], 5: [[27, 27], [73, 27], [50, 50], [27, 73], [73, 73]],
    6: [[28, 24], [72, 24], [28, 50], [72, 50], [28, 76], [72, 76]] };
  function die(v, color, cls = '') {
    const pips = PIPS[v].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="9"/>`).join('');
    return `<svg class="cs-die ${cls}" viewBox="0 0 100 100" aria-label="${v}"><rect x="4" y="4" width="92" height="92" rx="20" fill="${color}"/>
      <g fill="#1a1f33">${pips}</g></svg>`;
  }
  const colorOf = (g, owner) => (owner === NEUTRAL ? WHITE : g.color[owner]);
  const ownerName = owner => (owner === NEUTRAL ? '흰 주사위' : nameOf(owner));

  /** 지금 이대로 끝나면 받을 돈 (동점은 모두 꽝) */
  function preview(bills, placed) {
    const counts = {};
    Object.entries(placed).forEach(([o, k]) => { if (k > 0) (counts[k] = counts[k] || []).push(o); });
    const alone = Object.entries(counts).filter(([, os]) => os.length === 1).map(([k, os]) => [+k, os[0]]).sort((a, b) => b[0] - a[0]);
    const got = {};
    alone.forEach(([, o], i) => { if (i < bills.length) got[o] = bills[i]; });
    const tied = new Set(Object.values(counts).filter(os => os.length > 1).flat());
    return { got, tied };
  }

  function casinoHtml(g, c, opts = {}) {
    const { got, tied } = preview(c.bills, c.placed);
    const rows = Object.entries(c.placed).filter(([, k]) => k > 0).sort((a, b) => b[1] - a[1]).map(([o, k]) => {
      const dice = Array.from({ length: k }, () => `<span class="cs-pip" style="background:${colorOf(g, o)}"></span>`).join('');
      const tag = tied.has(o) ? '<span class="cs-tie">동점 꽝</span>' : (got[o] ? `<span class="cs-get">+${won(got[o])}</span>` : '');
      return `<div class="cs-row ${tied.has(o) ? 'tied' : ''} ${o === S.you ? 'me' : ''}" data-o="${esc(o)}">
        <span class="cs-who">${ownerName(o)}</span><span class="cs-pips">${dice}</span><b>${k}</b>${tag}</div>`;
    }).join('');
    const bills = c.bills.map(b => `<span class="cs-bill">${won(b)}</span>`).join('');
    return `<div class="cs-casino ${opts.hot ? 'hot' : ''} ${opts.can ? 'can' : ''}" data-cv="${c.v}" ${opts.can ? `data-act="cs-pick" data-v="${c.v}" role="button" tabindex="0"` : ''}>
      <div class="cs-ch">${die(c.v, '#e9e2cf', 'big')}<div class="cs-bills">${bills}</div></div>
      <div class="cs-rows">${rows || '<span class="hint">아직 아무도 안 놓았어요</span>'}</div>
    </div>`;
  }

  function rollHtml(g, roll, opts = {}) {
    // 눈별로 묶어서 보여 줌
    const groups = {};
    roll.forEach(d => { (groups[d.v] = groups[d.v] || []).push(d); });
    return Object.keys(groups).sort((a, b) => a - b).map(v => {
      const ds = groups[v];
      const own = ds.filter(d => !d.w).length, white = ds.length - own;
      const faces = ds.map(d => die(+v, d.w ? WHITE : g.color[opts.pid])).join('');
      const label = own ? `${own}개${white ? ` + 흰 ${white}` : ''}` : `흰 ${white}개`;
      if (!opts.pick) return `<div class="cs-grp ${opts.chosen === +v ? 'chosen' : ''}"><div class="cs-faces">${faces}</div><small>${v}번 · ${label}</small></div>`;
      return `<button class="cs-grp pick ${local.sel === +v ? 'chosen' : ''}" data-act="cs-pick" data-v="${v}">
        <div class="cs-faces">${faces}</div><small>${v}번 카지노 · ${label}</small></button>`;
    }).join('');
  }

  function playersHtml(g) {
    return g.order.map(p => {
      const dice = g.left[p], white = g.wleft[p];
      return `<div class="cs-pl ${p === S.you ? 'me' : ''} ${p === g.turn ? 'turn' : ''}" data-p="${esc(p)}">
        <span class="cs-sw" style="background:${g.color[p]}"></span><span class="dot ${isOnline(p) ? '' : 'offd'}"></span>
        <b>${nameOf(p)}</b>${p === S.you ? '<span class="tag me">나</span>' : ''}${p === g.turn ? '<span class="tag lead">차례</span>' : ''}
        <span class="cs-money">${won(g.money[p])}</span>
        <span class="hint">🎲 ${dice}${g.neutral ? ` · 흰 ${white}` : ''}</span>
      </div>`;
    }).join('');
  }

  // ------------------------------------------------------------ 화면
  function renderGame(S) {
    const g = S.game;
    const key = `${g.round}:${g.turn}:${g.rolled ? 1 : 0}`;
    if (key !== local.key) { local.key = key; local.sel = null; }
    return g.phase === 'end' ? renderEnd(S) : renderPlay(S);
  }

  function renderPlay(S) {
    const g = S.game, you = S.you;
    const mine = g.phase === 'play' && g.turn === you;
    let title = '', sub = '', actions = '';
    if (g.phase === 'payout') {
      const r = g.result;
      title = `💰 라운드 ${r.round} 정산`;
      const gains = g.order.map(p => `<span class="cs-gain"><span class="cs-sw" style="background:${g.color[p]}"></span>${nameOf(p)} <b>+${won(r.gain[p])}</b></span>`).join('');
      sub = `<div class="cs-gains">${gains}</div><span class="hint" id="cs-next"></span>`;
      if (isHost()) actions = '<button class="primary" data-act="cs-skip">바로 다음 라운드</button>';
    } else if (mine && !g.rolled) {
      title = '내 차례! 주사위를 굴리세요';
      sub = `남은 주사위 ${g.left[you]}개${g.wleft[you] ? ` + 흰 ${g.wleft[you]}개` : ''} <span class="hint" id="cs-turn"></span>`;
      actions = '<button class="primary big cs-rollbtn" data-act="cs-roll">🎲 주사위 굴리기</button>';
    } else if (mine) {
      title = '놓을 눈을 고르세요';
      sub = `고른 눈이 나온 주사위를 <b>모두</b> 그 번호 카지노에 놓아요. <span class="hint" id="cs-turn"></span>`;
      actions = `<div class="cs-roll">${rollHtml(g, g.rolled, { pid: you, pick: true })}</div>` +
        (local.sel ? `<button class="primary big" data-act="cs-place">${local.sel}번 카지노에 놓기</button>` : '');
    } else {
      title = `${nameOf(g.turn)}님 차례`;
      sub = (g.rolled ? `${nameOf(g.turn)}님이 굴렸어요. 어디에 놓을까요?` : '주사위를 굴리는 중…') + ' <span class="hint" id="cs-turn"></span>';
      if (g.rolled) actions = `<div class="cs-roll">${rollHtml(g, g.rolled, { pid: g.turn })}</div>`;
    }
    let lastHtml = '';
    if (g.phase === 'play' && g.last && g.last.pid !== g.turn) {
      const l = g.last;
      lastHtml = `<div class="cs-last"><span class="hint">방금</span> <b>${nameOf(l.pid)}</b>: ${l.v}번 카지노에 ${l.own ? `${l.own}개` : ''}${l.white ? `${l.own ? ' + ' : ''}흰 ${l.white}개` : ''}
        <div class="cs-roll small">${rollHtml(g, l.roll, { pid: l.pid, chosen: l.v })}</div></div>`;
    }
    const hotV = mine ? local.sel : (g.phase === 'play' && g.last ? g.last.v : null);
    const canPick = mine && g.rolled ? new Set(g.rolled.map(d => d.v)) : new Set();
    const board = g.casinos.map(c => casinoHtml(g, c, { hot: hotV === c.v, can: canPick.has(c.v) })).join('');
    return `
      <section class="card phase ${mine ? 'mine' : ''}">
        ${mine ? '<div class="yourturn">내 차례</div>' : ''}
        <div class="cs-head"><span class="cs-round">라운드 ${g.round}/${g.rounds}</span></div>
        <h2>${title}</h2>
        <div class="sub">${sub}</div>
        ${actions ? `<div class="actions cs-actions">${actions}</div>` : ''}
        ${lastHtml}
      </section>
      <section class="card"><div class="cs-board">${board}</div>
        <p class="hint">${g.phase === 'payout'
          ? '숫자 옆 <b>+금액</b>이 이번 라운드에 받은 돈이에요. 주사위 수가 같은 사람은 모두 꽝!'
          : '숫자 옆 <b>+금액</b>은 지금 이대로 끝나면 받을 돈이에요. 주사위 수가 같으면 모두 꽝!'}</p></section>
      <section class="card"><h3>플레이어</h3><div class="cs-pls">${playersHtml(g)}</div></section>`;
  }

  function renderEnd(S) {
    const g = S.game, you = S.you;
    const win = g.winners;
    const both = win.length > 1;
    const title = win.includes(you) ? (both ? '공동 1등! 🏆' : '승리했습니다! 🏆') : `${win.map(nameOf).join(', ')}님 ${both ? '공동 1등' : '승리'}!`;
    const rows = g.ranking.map(r => `<tr class="${r.pid === you ? 'me' : ''}"><td><b>${r.place}위</b></td>
      <td><span class="cs-sw" style="background:${g.color[r.pid]}"></span>${nameOf(r.pid)}</td><td><b>${won(r.money)}</b></td>
      <td class="cs-bl">${g.bills_won[r.pid].map(won).join(' ') || '-'}</td></tr>`).join('');
    const board = g.result.casinos.map(c => casinoHtml(g, { v: c.v, bills: c.bills, placed: c.placed })).join('');
    return `
      <section class="card phase end good">
        <h2>${title}</h2>
        <div class="sub">${esc(g.reason)}</div>
        <div class="actions">${endActions()}</div>
      </section>
      <section class="card"><h3>최종 순위</h3>
        <div class="bl-rankwrap"><table class="bl-rank"><thead><tr><th>순위</th><th>이름</th><th>돈</th><th>받은 지폐</th></tr></thead>
        <tbody>${rows}</tbody></table></div></section>
      <section class="card"><h3>마지막 라운드</h3><div class="cs-board">${board}</div></section>`;
  }

  // ------------------------------------------------------------ 타이머
  function afterRender(S) {
    const g = S.game, t = now();
    local.turnAt = g.turn_left === null ? null : t + g.turn_left * 1000;
    local.nextAt = g.next_in === null ? null : t + g.next_in * 1000;
    if (!local.ticker) local.ticker = setInterval(tickUI, 250);
    tickUI();
  }

  function tickUI() {
    const g = inGame();
    if (!g) { clearInterval(local.ticker); local.ticker = null; return; }
    const t = now();
    const wake = id => { if (local.polled !== id) { local.polled = id; poll(); } };
    const tl = document.getElementById('cs-turn');
    if (tl && local.turnAt !== null) {
      const s = Math.max(0, Math.ceil((local.turnAt - t) / 1000));
      tl.textContent = `⏱ ${s}초`;
      tl.classList.toggle('low', s <= 5);
      if (s <= 0) wake(`${g.round}:${g.turn}:${g.log.length}:turn`);
    }
    const nx = document.getElementById('cs-next');
    if (nx && local.nextAt !== null) {
      const s = Math.max(0, Math.ceil((local.nextAt - t) / 1000));
      nx.textContent = `${s}초 뒤 다음 라운드`;
      if (s <= 0) wake(`${g.round}:next`);
    }
  }

  /** 움직임: 주사위를 굴리면 데굴데굴, 놓으면 그 카지노로 떨어진다 (fx.js) */
  function fx(g, old) {
    const out = [], l = g.last;
    if (g.rolled && JSON.stringify(g.rolled) !== JSON.stringify(old.rolled)) out.push({ do: 'roll', at: '.cs-actions .cs-die', gap: 55 });
    if (l && JSON.stringify(l) !== JSON.stringify(old.last)) {
      const spot = `[data-cv="${l.v}"]`;
      const pips = (o, k) => k && out.push({ do: 'drop', at: `${spot} [data-o="${CSS.escape(o)}"] .cs-pip:nth-last-child(-n+${k})`, gap: 70, from: 80 });
      pips(l.pid, l.own);
      pips(NEUTRAL, l.white);
      out.push({ do: 'glow', at: spot, tone: 'info' }, { do: 'float', at: FX.who(l.pid), text: `🎲 ${l.v}번에 ${l.own + l.white}개`, tone: 'info' });
    }
    if (g.phase === 'payout' && old.phase === 'play') out.push({ do: 'pop', at: '.cs-gain', gap: 160, wait: 700 });
    return out;
  }

  const turnOf = S => (S.game.phase === 'play' ? { key: `${S.game.round}:${S.game.turn}`, pid: S.game.turn } : null);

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
    pollMs,
    reset() { local.key = ''; local.sel = null; },
    actions: {
      'cs-roll': () => act('roll'),
      'cs-pick': el => {
        const g = inGame();
        if (!g || g.turn !== S.you || !g.rolled) return;
        const v = +el.dataset.v;
        if (!g.rolled.some(d => d.v === v)) return;
        local.sel = local.sel === v ? null : v;
        render(true);
      },
      'cs-place': () => { const v = local.sel; local.sel = null; return act('place', { v }); },
      'cs-skip': () => act('skip'),
    },
  };
})();
