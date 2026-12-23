'use strict';
/* 여우 구슬 — 화면 모듈 (공통 인터페이스는 app.js 맨 위 설명 참고) */
(function () {
  const ID = 'fox';
  // sel: 한 번 눌러 고른 구슬 {n, seq}, memo: 상대 숫자에 그은 줄 {duel, out: Set}
  const state = { sel: null, memo: null };
  const local = { turnAt: null, nextAt: null, ticker: null, polled: '' };
  const meta = () => gameMeta(ID);
  const now = () => performance.now();
  const inGame = () => S && S.game_type === ID && S.game;
  const COLOR = { w: '흰', b: '검은' };
  const colorOf = n => (n % 2 ? 'w' : 'b');
  const ODD = [1, 3, 5, 7, 9], EVEN = [2, 4, 6, 8];
  const eul = n => ([2, 4, 5, 9].includes(n) ? '를' : '을');       // 7을, 9를

  function rulesHtml() {
    return `
    <ol class="howto">
      <li><b>2명</b>이 하는 게임이에요. 각자 <b>1~9 구슬</b>을 하나씩 가져요. <b>홀수는 흰 구슬</b>(1·3·5·7·9), <b>짝수는 검은 구슬</b>(2·4·6·8)이에요.</li>
      <li>라운드마다 한 사람이 <b>먼저</b> 구슬을 놓고, 상대는 그 구슬의 <b>색만 보고</b> 자기 구슬을 놓아요. 한 번 쓴 구슬은 다시 못 써요.</li>
      <li><b>큰 숫자</b>가 라운드를 이겨요. 같으면 비겨요. 단, <b>🦊 1은 9를 이겨요!</b> (방장이 끌 수 있어요)</li>
      <li>라운드가 끝나면 <b>이겼는지 졌는지만</b> 알려 줘요. 숫자는 대결이 끝나야 공개돼요. 색과 승패를 보고 상대에게 남은 숫자를 읽어 보세요.</li>
      <li>라운드를 <b>이긴 사람이 다음에 먼저</b> 놓아요. 비기면 순서가 그대로예요. 맨 처음은 무작위예요.</li>
      <li>9라운드 동안 더 많이 이기면 <b>대결 승리</b>. 역전할 수 없게 되면 바로 끝나요. 대결을 <b>먼저 2번</b>(설정에 따라 1~3번) 이기면 최종 승리!</li>
    </ol>`;
  }

  function renderSettings(S, host) {
    const lb = S.lobby, m = meta();
    const dis = host ? '' : 'disabled';
    const wins = m.win_options.map(v => `<option value="${v}" ${v === lb.win_to ? 'selected' : ''}>${v === 1 ? '한 판 승부' : `먼저 ${v}번 이기기`}</option>`).join('');
    const times = m.turn_times.map(v => `<option value="${v}" ${v === lb.turn_time ? 'selected' : ''}>${v ? `${v}초` : '없음'}</option>`).join('');
    return `
      <div class="rl-set">
        <label><span>대결 수</span><select data-set="win_to" ${dis}>${wins}</select></label>
        <label><span>차례 제한 시간</span><select data-set="turn_time" ${dis}>${times}</select></label>
      </div>
      <label class="role-opt ${lb.one9 ? 'on' : ''} ${host ? '' : 'dis'}">
        <input type="checkbox" data-set="one9" ${lb.one9 ? 'checked' : ''} ${dis}>
        <span class="chip good">🦊 1은 9를 이긴다</span>
        <span class="rdesc">끄면 1은 이길 수 없는 숫자가 되고, 9는 절대 지지 않아요.</span>
      </label>
      <p class="hint">제한 시간을 넘기면 남은 구슬 중 아무거나 놓여요.</p>`;
  }

  const canPlace = g => g.phase === 'play' && !!g.me && g.turn === g.me;

  function myTurn(S) {
    const g = S.game;
    if (!g || !g.me) return false;
    return canPlace(g) || (g.phase === 'duel' && !g.ready.includes(g.me));
  }

  function renderKey(S) {
    const g = S.game;
    return { g: { ...g, turn_left: null, next_in: null, log: null }, you: S.you, host: S.host, on: g.order.map(p => !!isOnline(p)) };
  }

  // ------------------------------------------------------------ 조각
  /** 화면에 보여 주는 순서: 내가 왼쪽(위), 상대가 오른쪽(아래). 구경하는 사람은 자리 순서대로 */
  const seats = g => (g.me ? [g.me, g.order.find(p => p !== g.me)] : g.order);
  const cur = g => g.duels[g.duels.length - 1];

  /** 구슬 하나. 숫자를 모르면 색만 */
  function orb(o, cls = '') {
    const name = `${COLOR[o.c]} 구슬${o.n ? ` ${o.n}` : ''}`;
    return `<span class="fo-orb c-${o.c} ${cls}" title="${name}">${o.n || '?'}</span>`;
  }

  function winPips(g, p) {
    return `<span class="fo-pips" title="이긴 대결 ${g.wins[p]} / ${g.win_to}">${Array.from({ length: g.win_to }, (_, i) => `<i class="${i < g.wins[p] ? 'on' : ''}"></i>`).join('')}</span>`;
  }

  /** 가운데 대결장: 두 사람의 점수와 이번 라운드에 놓은 구슬 */
  function arena(g) {
    const d = cur(g), last = d.rounds[d.rounds.length - 1];
    const side = p => {
      const o = g.placed[p];
      const ring = g.phase === 'show' && last.win ? `<i class="fo-ring ${last.win === p ? 'won' : 'lost'}"></i>` : '';
      const turn = g.phase === 'play' && g.turn === p;
      return `<div class="fo-side ${turn ? 'turn' : ''}" data-p="${esc(p)}">
        <div class="fo-name"><span class="dot ${isOnline(p) ? '' : 'offd'}"></span><b>${nameOf(p)}</b>${p === g.me ? '<span class="tag me">나</span>' : ''}</div>
        ${winPips(g, p)}
        <div class="fo-slot">${ring}${o ? orb(o, 'big') : `<span class="fo-empty">${turn ? '…' : ''}</span>`}</div>
        <div class="fo-under">${g.phase === 'play' && g.first === p ? '<span class="tag">먼저</span>' : '&nbsp;'}</div>
      </div>`;
    };
    const [a, b] = seats(g);
    return `<div class="fo-arena">${side(a)}
      <div class="fo-mid"><span class="hint">라운드 승</span><b class="fo-score"><span>${d.score[a]}</span> : <span>${d.score[b]}</span></b></div>${side(b)}</div>`;
  }

  /** 라운드별 기록. 상대 숫자는 대결이 끝나야 나온다 */
  function table(g, d, reveal) {
    const [a, b] = seats(g);
    const cols = Array.from({ length: g.orbs }, (_, i) => d.rounds[i]);
    const head = cols.map((r, i) => `<span class="fo-no ${!d.over && i === d.rounds.length - (g.phase === 'show' ? 1 : 0) ? 'now' : ''}">${i + 1}</span>`).join('');
    const trick = r => g.one9 && r.o[a].n && r.o[b].n && Math.abs(r.o[a].n - r.o[b].n) === g.orbs - 1;
    const fresh = i => (g.phase === 'show' && !d.over && i === d.rounds.length - 1 ? 'fresh' : '');      // 방금 끝난 라운드
    const row = p => cols.map((r, i) => (r
      ? `<span class="fo-cell ${r.win === p ? 'win' : r.win ? 'lose' : ''} ${fresh(i)}">${orb(r.o[p], `mini ${reveal && p !== g.me ? 'rev' : ''}`)}</span>`
      : '<span class="fo-cell none"></span>')).join('');
    const mid = cols.map((r, i) => {
      if (!r) return '<span></span>';
      const mark = !r.win ? '비김' : g.me ? (r.win === a ? '승' : '패') : (r.win === a ? '▲' : '▼');
      return `<span class="fo-mark ${!r.win ? '' : r.win === a ? 'w' : 'l'} ${fresh(i)}">${trick(r) ? '🦊' : ''}${mark}</span>`;
    }).join('');
    const rest = d.rest && d.rounds.length < g.orbs
      ? `<p class="hint">안 쓴 구슬 — ${[a, b].map(p => `${nameOf(p)}: <b>${d.rest[p].join(', ')}</b>`).join(' · ')}</p>` : '';
    const fox = d.over && d.rounds.some(trick) ? '<p class="hint">🦊 = 1이 9를 이긴 라운드</p>' : '';
    return `<div class="fo-table">
        <div class="fo-row nos">${head}</div>
        <div class="fo-lab">${nameOf(a)}</div><div class="fo-row">${row(a)}</div>
        <div class="fo-row marks">${mid}</div>
        <div class="fo-lab">${nameOf(b)}</div><div class="fo-row">${row(b)}</div>
      </div>${rest}${fox}`;
  }

  // ------------------------------------------------------------ 화면
  function renderGame(S) {
    const g = S.game;
    const mine = canPlace(g);
    if (state.sel && (!mine || state.sel.seq !== g.seq || !g.hand.includes(state.sel.n))) state.sel = null;
    if (!state.memo || state.memo.duel !== g.duels.length || g.phase === 'end') state.memo = { duel: g.duels.length, out: new Set() };
    if (g.phase === 'end') return renderEnd(S);
    if (g.phase === 'duel') return renderDuel(S);

    const d = cur(g), last = d.rounds[d.rounds.length - 1];
    let title, sub = '', cls = '';
    if (g.phase === 'show') {
      cls = 'fo-result';
      title = !last.win ? '비겼어요!' : last.win === g.me ? '이번 라운드를 이겼어요!' : g.me ? '이번 라운드를 졌어요…' : `${nameOf(last.win)}님이 이겼어요!`;
      sub = last.win ? '숫자는 대결이 끝나면 공개돼요.' : '같은 숫자였어요.';
    } else if (mine) {
      const seen = Object.values(g.placed)[0];
      title = seen ? '어떤 구슬로 받을까요?' : '먼저 구슬을 놓으세요';
      sub = state.sel ? `<b>${state.sel.n}</b>${eul(state.sel.n)} 골랐어요. <b>한 번 더 누르면</b> 놓아요!`
        : seen ? `상대가 <b>${COLOR[seen.c]} 구슬</b>을 놓았어요. ${seen.c === 'w' ? '홀수' : '짝수'}예요.` : '상대에게는 색만 보여요.';
    } else {
      title = `${nameOf(g.turn)}님이 구슬을 고르는 중…`;
      if (g.me && g.placed[g.me]) sub = '내 구슬의 색을 보고 고민하고 있어요.';
    }
    return `
      <section class="card phase ${mine ? 'mine' : ''}">
        ${mine ? '<div class="yourturn">내 차례</div>' : ''}
        <div class="bf-head"><span class="tag">대결 ${g.duels.length}</span><span class="tag">라운드 ${g.round} / ${g.orbs}</span>
          <span class="tag">대결 ${g.win_to}번 먼저 이기면 승리</span><span class="hint" id="fo-timer"></span></div>
        <h2 class="${cls}">${title}</h2>
        <div class="sub">${sub || '&nbsp;'}</div>
        ${arena(g)}
      </section>
      ${g.me ? handHtml(g, mine) + rivalHtml(g) : ''}
      <section class="card"><h3>이번 대결 기록</h3>${table(g, d, false)}</section>
      ${pastHtml(g, g.duels.slice(0, -1))}`;
  }

  function handHtml(g, mine) {
    const one = n => {
      const have = g.hand.includes(n), sel = state.sel && state.sel.n === n;
      if (!have) return `<span class="fo-orb c-${colorOf(n)} used" title="쓴 구슬">${n}</span>`;
      return `<button class="fo-orb c-${colorOf(n)} ${sel ? 'sel' : ''}" data-act="fo-orb" data-n="${n}" ${mine ? '' : 'disabled'}
        aria-label="${COLOR[colorOf(n)]} 구슬 ${n} ${sel ? '놓기' : '고르기'}">${n}</button>`;
    };
    return `<section class="card fo-hand ${mine ? 'can' : ''}"><h3>내 구슬</h3>
      <div class="fo-line"><span>흰 (홀수)</span>${ODD.map(one).join('')}</div>
      <div class="fo-line"><span>검은 (짝수)</span>${EVEN.map(one).join('')}</div></section>`;
  }

  function rivalHtml(g) {
    const p = seats(g)[1], c = g.colors[p];
    const one = n => {
      const out = state.memo.out.has(n);
      return `<button class="fo-note c-${colorOf(n)} ${out ? 'out' : ''}" data-act="fo-memo" data-n="${n}" aria-pressed="${out}" aria-label="상대 ${n} ${out ? '지운 것 되돌리기' : '지우기'}">${n}</button>`;
    };
    return `<section class="card"><h3>${nameOf(p)}님에게 남은 구슬 <span class="hint">흰 <b>${c.w}</b>개 · 검은 <b>${c.b}</b>개</span></h3>
      <div class="fo-notes">${[...ODD, ...EVEN].map(one).join('')}</div>
      <p class="hint">나만 보는 메모예요. 이미 쓴 것 같은 숫자를 눌러서 지워 보세요.</p></section>`;
  }

  const duelTitle = (g, d) => (!d.win ? '비김' : `${nameOf(d.win)}님 승`);

  function pastHtml(g, list) {
    if (!list.length) return '';
    const [a, b] = seats(g);
    return `<section class="card"><h3>지난 대결 <span class="hint">(숫자 공개)</span></h3>${list.map((d, i) => `
      <details class="fo-past"><summary>대결 ${i + 1} · ${duelTitle(g, d)} <span class="hint">${d.score[a]} : ${d.score[b]}</span></summary>${table(g, d, false)}</details>`).join('')}</section>`;
  }

  /** 대결 하나가 끝난 화면: 숫자를 모두 공개하고, 둘 다 준비되면 다음 대결 */
  function renderDuel(S) {
    const g = S.game, d = cur(g), [a, b] = seats(g);
    const title = !d.win ? '이번 대결은 비겼어요!' : d.win === g.me ? `대결 ${g.duels.length} 승리! 🎉` : `${nameOf(d.win)}님이 이번 대결을 이겼어요`;
    const ready = g.me && g.ready.includes(g.me);
    const wait = g.order.filter(p => !g.ready.includes(p));
    return `
      <section class="card phase ${g.me && !ready ? 'mine' : ''}">
        <div class="bf-head"><span class="tag">대결 ${g.duels.length} 끝</span><span class="hint" id="fo-timer"></span></div>
        <h2 class="fo-result">${title}</h2>
        <div class="sub">라운드 승 ${d.score[a]} : ${d.score[b]}${d.win ? '' : ' — 아무도 승리를 얻지 못하고 한 번 더 겨뤄요.'}</div>
        <div class="fo-total">${[a, b].map(p => `<span data-p="${esc(p)}"><b>${nameOf(p)}</b> ${winPips(g, p)}</span>`).join('')}</div>
        ${g.me ? `<div class="actions"><button class="primary big" data-act="fo-next" ${ready ? 'disabled' : ''}>다음 대결 시작</button>
          ${ready ? `<span class="hint">${wait.map(nameOf).join(', ')}님을 기다리는 중…</span>` : g.ready.length ? '<span class="hint">상대가 준비됐어요!</span>' : ''}</div>` : ''}
      </section>
      <section class="card"><h3>숫자 공개!</h3>${table(g, d, true)}</section>
      ${pastHtml(g, g.duels.slice(0, -1))}`;
  }

  function renderEnd(S) {
    const g = S.game, d = cur(g), won = g.winner === g.me, [a, b] = seats(g);
    const cls = !g.winner ? '' : won || !g.me ? 'good' : 'evil';
    return `
      <section class="card phase end ${cls}">
        <h2>${!g.winner ? '무승부' : won ? '승리했습니다! 🏆' : `${nameOf(g.winner)}님 승리!`}</h2>
        <div class="sub">${esc(g.reason)} <span class="hint">(대결 ${g.wins[a]} : ${g.wins[b]})</span></div>
        <div class="actions">${endActions()}</div>
      </section>
      <section class="card"><h3>마지막 대결 <span class="hint">${duelTitle(g, d)} · ${d.score[a]} : ${d.score[b]}</span></h3>${table(g, d, true)}</section>
      ${pastHtml(g, g.duels.slice(0, -1))}`;
  }

  // ------------------------------------------------------------ 타이머
  function afterRender(S) {
    const g = S.game;
    local.turnAt = g.turn_left === null ? null : now() + g.turn_left * 1000;
    local.nextAt = g.phase !== 'duel' || g.next_in === null ? null : now() + g.next_in * 1000;
    if (!local.ticker) local.ticker = setInterval(tickUI, 250);
    tickUI();
  }

  function tickUI() {
    const g = inGame();
    if (!g) { clearInterval(local.ticker); local.ticker = null; return; }
    const el = document.getElementById('fo-timer');
    const at = local.nextAt !== null ? local.nextAt : local.turnAt;
    if (!el || at === null) return;
    const s = Math.max(0, Math.ceil((at - now()) / 1000));
    el.textContent = local.nextAt !== null ? `${s}초 뒤 자동으로 다음 대결` : `⏱ ${s}초`;
    el.classList.toggle('low', local.nextAt === null && s <= 5);
    const key = `${g.phase}:${g.seq}`;
    if (s <= 0 && local.polled !== key) { local.polled = key; poll(); }
  }

  /** 움직임: 놓은 구슬은 떨어지고, 라운드 결과는 구슬이 멈춘 뒤에 나온다. 대결이 끝나면 숫자가 차례로 뒤집힌다 (fx.js) */
  function fx(g, old) {
    const out = [], slot = p => `.fo-side${FX.who(p)} .fo-slot`;
    if (g.phase === 'play' || g.phase === 'show') {
      const fresh = Object.keys(g.placed).filter(p => !old.placed[p] || old.seq < g.seq - 1);
      fresh.forEach(p => out.push({ do: 'drop', at: `${slot(p)} .fo-orb` }));
    }
    if (g.phase === 'show' && old.phase !== 'show') {
      const win = cur(g).rounds[cur(g).rounds.length - 1].win, wait = 800;
      out.push({ do: 'pop', at: '.fo-result, .fo-table .fresh', wait });
      if (win) {
        out.push({ do: 'pop', at: '.fo-ring', wait }, { do: 'float', at: slot(win), text: '승!', tone: 'ok', wait },
          { do: 'shake', at: `${slot(g.order.find(p => p !== win))} .fo-orb`, wait },
          { do: 'pop', at: `.fo-score span:nth-child(${seats(g).indexOf(win) + 1})`, wait });
      } else out.push({ do: 'float', at: '.fo-score', text: '🤝 비김', tone: 'info', wait });
    }
    if ((g.phase === 'duel' || g.phase === 'end') && old.phase === 'show') {
      out.push({ do: 'flip', at: '.fo-orb.rev', gap: 160, wait: 300 });
      const w = cur(g).win;
      if (w && g.phase === 'duel') out.push({ do: 'pop', at: `.fo-total ${FX.who(w)} .fo-pips i:nth-child(${g.wins[w]})`, wait: 500 });
    }
    if (g.phase === 'duel') {
      g.ready.filter(p => !old.ready.includes(p)).forEach(p => out.push({ do: 'float', at: `.fo-total ${FX.who(p)}`, text: '준비!', tone: 'ok' }));
    }
    if (g.phase === 'play' && old.phase === 'duel') out.push({ do: 'drop', at: '.fo-hand .fo-orb', gap: 40, from: 60 });
    return out;
  }

  const turnOf = S => (S.game.phase === 'play' ? { key: `${S.game.duels.length}:${S.game.round}:${S.game.turn}`, pid: S.game.turn } : null);

  window.GAMES = window.GAMES || {};
  window.GAMES[ID] = {
    state,
    rulesHtml,
    renderSettings,
    renderGame,
    renderKey,
    afterRender,
    myTurn,
    fx,
    turnOf,
    reset() { state.sel = null; state.memo = null; local.polled = ''; },
    actions: {
      'fo-orb': b => {
        const n = Number(b.dataset.n), seq = S.game.seq;
        if (state.sel && state.sel.n === n) {
          state.sel = null;
          return act('place', { n, seq });
        }
        state.sel = { n, seq };
        render(true);
      },
      'fo-memo': b => {
        const n = Number(b.dataset.n), out = state.memo.out;
        if (!out.delete(n)) out.add(n);
        render(true);
      },
      'fo-next': () => act('next'),
    },
  };
})();
