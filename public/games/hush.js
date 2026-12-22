'use strict';
/* 쉿! 고양이 — 화면 모듈 (공통 인터페이스는 app.js 맨 위 설명 참고) */
(function () {
  const ID = 'hush';
  // sel: 한 번 눌러 고른 상자 {pid, idx, seq}, say: 말하려고 고른 내용 {round, cheese, cat}
  const state = { sel: null, say: null };
  const local = { turnAt: null, nextAt: null, ticker: null, polled: '' };
  const meta = () => gameMeta(ID);
  const now = () => performance.now();
  const inGame = () => S && S.game_type === ID && S.game;
  const FACE = { cheese: '🧀', cat: '🐱', empty: '텅' };
  const KIND = { cheese: '치즈', cat: '고양이', empty: '빈 상자' };
  const ROLE = {
    mouse: { icon: '🐭', name: '배고픈 생쥐', team: '생쥐 편', cls: 'good', goal: '고양이를 깨우지 않고 치즈를 모두 찾으세요.' },
    spy: { icon: '🕵️', name: '고양이 편 첩자', team: '고양이 편', cls: 'evil', goal: '들키지 않게 치즈를 못 찾게 하거나, 고양이 상자를 열게 만드세요.' },
  };

  function rulesHtml(lobby) {
    const pool = lobby
      ? `지금 인원 기준 생쥐 카드 <b>${lobby.mice}장</b> + 첩자 카드 <b>${lobby.spies}장</b>${lobby.mice + lobby.spies > lobby.preview_n ? ` 중 ${lobby.preview_n}장만 나눠요. 한 장이 남아서 첩자가 몇 명인지는 확실하지 않아요.` : '을 나눠요.'}`
      : '첩자는 4~6명이면 최대 2명, 7~8명이면 최대 3명이에요.';
    return `
    <ol class="howto">
      <li>모두 부엌에 숨어든 생쥐예요. 하지만 몇 명은 몰래 <b class="evil-t">고양이 편</b>! 내 정체는 나만 알아요. ${pool}</li>
      <li>상자는 한 사람당 5개. <b>🧀 치즈는 사람 수만큼</b>, <b>🐱 자는 고양이는 하나</b>, 나머지는 텅 빈 상자예요.</li>
      <li>내 상자에 치즈가 <b>몇 개</b>인지, 고양이가 <b>있는지</b>는 나만 알아요. 하지만 섞여 있어서 어느 상자인지는 나도 몰라요!</li>
      <li>내 상자에 뭐가 있는지 <b>💬 말하기</b>로 알려 주세요. 물론 <b>거짓말</b>도 돼요. 채팅으로도 이야기해 보세요.</li>
      <li>내 차례에는 <b>다른 사람의 상자</b> 하나를 열어요. 그 상자의 <b>주인이 다음 차례</b>예요.</li>
      <li>사람 수만큼 열면 라운드 끝. 안 연 상자를 모두 섞어 다시 나눠요. (5개 → 4개 → 3개 → 2개, <b>모두 4라운드</b>)</li>
      <li><b class="good-t">생쥐 편 승리:</b> 치즈를 모두 찾으면! <br><b class="evil-t">고양이 편 승리:</b> 고양이가 깨어나거나, 4라운드 안에 치즈를 다 못 찾으면!</li>
    </ol>`;
  }

  function renderSettings(S, host) {
    const lb = S.lobby, m = meta();
    const dis = host ? '' : 'disabled';
    const times = m.turn_times.map(v => `<option value="${v}" ${v === lb.turn_time ? 'selected' : ''}>${v ? `${v}초` : '없음'}</option>`).join('');
    return `
      <div class="rl-set">
        <label><span>차례 제한 시간</span><select data-set="turn_time" ${dis}>${times}</select></label>
      </div>
      <label class="role-opt ${lb.know ? 'on' : ''} ${host ? '' : 'dis'}">
        <input type="checkbox" data-set="know" ${lb.know ? 'checked' : ''} ${dis}>
        <span class="chip evil">🕵️ 첩자끼리 알기</span>
        <span class="rdesc">켜면 고양이 편 첩자들이 서로가 누구인지 알고 시작해요. 고양이 편이 조금 더 강해져요.</span>
      </label>
      <p class="hint">${lb.preview_n}명 기준: 🧀 치즈 ${lb.boxes.cheese}개 · 🐱 고양이 ${lb.boxes.cat}마리 · 빈 상자 ${lb.boxes.empty}개. 제한 시간을 넘기면 아무 상자나 열려요.</p>`;
  }

  function myTurn(S) {
    const g = S.game;
    return !!(g && g.phase === 'play' && g.me && g.turn === S.you);
  }

  function renderKey(S) {
    const g = S.game;
    return { g: { ...g, turn_left: null, next_in: null, log: null }, you: S.you, host: S.host, on: g.order.map(p => !!isOnline(p)) };
  }

  // ------------------------------------------------------------ 조각
  const contents = c => [
    `🧀 치즈 <b>${c.cheese}개</b>`,
    c.cat ? '🐱 <b class="evil-t">고양이 있음!</b>' : '🐱 고양이 없음',
    `빈 상자 ${c.empty}개`,
  ].map(t => `<span>${t}</span>`).join('');

  const claimText = c => `🧀 ${c.cheese}개 · 🐱 ${c.cat ? '있어요' : '없어요'}`;

  function progress(g) {
    const pips = Array.from({ length: g.cheese }, (_, i) => `<i class="${i < g.found ? 'on' : ''}">🧀</i>`).join('');
    return `<div class="hs-prog" title="찾은 치즈 ${g.found} / ${g.cheese}">${pips}<b>${g.found} / ${g.cheese}</b></div>`;
  }

  function boxHtml(g, pid, b, i, can) {
    const at = `data-b="${esc(pid)}:${i}"`;
    if (b.k) {
      return `<span class="hs-box ${b.open ? 'open' : 'peek'} k-${b.k}" ${at} title="${KIND[b.k]}${b.open ? '' : ' (안 열림)'}">${FACE[b.k]}</span>`;
    }
    const sel = can && state.sel && state.sel.pid === pid && state.sel.idx === i;
    return can
      ? `<button class="hs-box shut can ${sel ? 'sel' : ''}" data-act="hs-box" data-pid="${esc(pid)}" data-idx="${i}" aria-label="${nameOf(pid)}님의 ${i + 1}번째 상자${sel ? ' 열기' : ' 고르기'}">${sel ? '열기!' : '?'}</button>`
      : `<span class="hs-box shut">?</span>`;
  }

  function lastLine(g) {
    const l = g.last;
    if (!l) return '';
    const what = { cheese: '<b class="hs-gold">🧀 치즈 발견!</b>', empty: '텅 비었어요', cat: '<b class="evil-t">🐱 고양이가 깼어요!</b>' }[l.k];
    return `<p class="hs-last"><b>${nameOf(l.by)}</b>님이 <b>${nameOf(l.target)}</b>님의 상자를 열었어요 → ${what}</p>`;
  }

  // ------------------------------------------------------------ 화면
  function renderGame(S) {
    const g = S.game, you = S.you;
    if (g.phase === 'end') { state.sel = null; state.say = null; return renderEnd(S); }
    const mine = myTurn(S);
    if (state.sel && (!mine || state.sel.seq !== g.seq)) state.sel = null;
    if (state.say && (state.say.round !== g.round || g.phase !== 'play')) state.say = null;

    const sum = g.phase === 'sum';
    let title, sub;
    if (sum) {
      const got = g.history[g.history.length - 1].opens.filter(o => o.k === 'cheese').length;
      title = `라운드 ${g.round} 끝! 치즈 ${got}개를 찾았어요`;
      sub = `남은 상자를 모두 섞어서 <b>${g.hand - 1}개씩</b> 다시 나눠요. 다음 라운드는 <b>${nameOf(g.next_starter)}</b>님부터!`;
    } else if (mine) {
      title = '누구의 상자를 열까요?';
      sub = state.sel ? `<b>${nameOf(state.sel.pid)}</b>님의 상자를 골랐어요. <b>한 번 더 누르면</b> 열려요!` : '아래에서 다른 사람의 상자를 하나 고르세요.';
    } else {
      title = `${nameOf(g.turn)}님이 상자를 고르는 중…`;
      sub = '';
    }
    const banner = `
      <section class="card phase ${mine ? 'mine' : ''}">
        ${mine ? '<div class="yourturn">내 차례</div>' : ''}
        <div class="bf-head"><span class="tag">라운드 ${g.round} / ${g.rounds}</span>
          ${sum ? '' : `<span class="tag ${g.opens_left === 1 ? 'wait' : ''}">이번 라운드에 열 상자 ${g.opens_left}개 남음</span>`}</div>
        ${progress(g)}
        <h2>${title}</h2>
        ${sub ? `<div class="sub">${sub}</div>` : ''}
        ${lastLine(g)}
        <span class="hint" id="hs-timer"></span>
        ${sum && isHost() ? '<div class="actions"><button class="primary" data-act="hs-skip">바로 다음 라운드</button></div>' : ''}
      </section>`;

    return banner + (g.me ? mineHtml(S) : '') + playersHtml(S, mine);
  }

  function mineHtml(S) {
    const g = S.game, r = ROLE[g.role];
    let mates = '';
    if (g.mates) mates = `<p class="hs-mates">${g.mates.length ? `같은 편: ${g.mates.map(p => `<span class="kn evilk">${nameOf(p)}</span>`).join(' ')}` : '이번 판에는 다른 첩자가 없어요. 혼자예요!'}</p>`;
    const opened = g.left.cheese + g.left.cat + g.left.empty < g.hand;
    let say = '';
    if (g.phase === 'play') {
      const said = g.claims[S.you], d = state.say || {};
      const max = Math.min(g.hand, g.cheese - g.found + g.history[g.history.length - 1].opens.filter(o => o.k === 'cheese').length);
      const nums = Array.from({ length: max + 1 }, (_, i) =>
        `<button class="mini ${d.cheese === i ? 'on' : ''}" data-act="hs-say-cheese" data-v="${i}" aria-pressed="${d.cheese === i}">${i}</button>`).join('');
      const cats = [[false, '없어요'], [true, '있어요']].map(([v, t]) =>
        `<button class="mini ${d.cat === v ? 'on' : ''}" data-act="hs-say-cat" data-v="${v ? 1 : 0}" aria-pressed="${d.cat === v}">${t}</button>`).join('');
      const ready = d.cheese !== undefined && d.cat !== undefined;
      say = `<div class="hs-say">
        <span class="hs-saylab">💬 ${said ? `내가 한 말: <b>${claimText(said)}</b> <span class="hint">(바꿀 수 있어요)</span>` : '친구들에게 말하기 <span class="hint">(거짓말도 돼요)</span>'}</span>
        <div class="hs-sayrow"><span>🧀 치즈</span>${nums}</div>
        <div class="hs-sayrow"><span>🐱 고양이</span>${cats}
          <button class="mini primary" data-act="hs-say" ${ready ? '' : 'disabled'}>말하기</button></div>
      </div>`;
    }
    return `
      <section class="card rolecard team-${r.cls}">
        <div><span class="rc-name">${r.icon} ${r.name}</span><span class="rc-team">${r.team}</span></div>
        <p>${r.goal}</p>${mates}
        <div class="hs-have"><b>이번에 받은 내 상자 ${g.hand}개</b>${contents(g.dealt)}</div>
        ${opened ? `<div class="hs-have left"><b>아직 안 열린 것</b>${contents(g.left)}</div>` : ''}
        ${say}
      </section>`;
  }

  function playersHtml(S, mine) {
    const g = S.game, you = S.you;
    const extra = g.pool.mice + g.pool.spies > g.order.length;
    const rows = g.order.map(p => {
      const tags = [
        p === you ? '<span class="tag me">나</span>' : '',
        p === g.turn ? '<span class="tag lead">차례</span>' : '',
      ].join('');
      const c = g.claims[p];
      const can = mine && p !== you;
      return `<div class="hs-pl ${p === you ? 'me' : ''} ${g.phase === 'play' && p === g.turn ? 'turn' : ''}" data-p="${esc(p)}">
        <div class="hs-plhead"><span class="dot ${isOnline(p) ? '' : 'offd'}"></span><b>${nameOf(p)}</b>${tags}
          <span class="hs-claim ${c ? '' : 'none'}">${c ? `💬 ${claimText(c)}` : '아직 말 안 함'}</span></div>
        <div class="hs-boxes">${g.boxes[p].map((b, i) => boxHtml(g, p, b, i, can)).join('')}</div></div>`;
    }).join('');
    return `
      <section class="card"><h3>상자 <span class="hint">(${g.pool.mice}🐭 + ${g.pool.spies}🕵️ 카드${extra ? ' 중 한 장은 안 쓰여요' : ''})</span></h3>
        <div class="hs-pls">${rows}</div></section>
      ${historyHtml(g, false)}`;
  }

  /** 라운드별로 누가 뭐라고 말했고 무엇이 열렸는지. 끝난 뒤에는 실제 내용과 비교해 거짓말을 표시 */
  function historyHtml(g, ended) {
    const list = ended ? g.history : g.history.slice(0, -1);
    if (!list.length) return '';
    const head = list.map(h => `<th>라운드 ${h.round}</th>`).join('');
    const rows = g.order.map(p => `<tr><td class="tl">${nameOf(p)}</td>${list.map(h => {
      const c = h.claims[p], d = h.deal && h.deal[p];
      const opened = h.opens.filter(o => o.target === p).map(o => (o.k === 'empty' ? '▫️' : FACE[o.k])).join('');
      const lie = c && d && (c.cheese !== d.cheese || c.cat !== !!d.cat);
      return `<td><div class="${lie ? 'evil-t' : ''}">${c ? `💬 🧀${c.cheese}${c.cat ? '🐱' : ''}` : '<span class="hint">말 안 함</span>'}${lie ? ' 거짓말!' : ''}</div>
        ${d ? `<div class="hint">실제 🧀${d.cheese}${d.cat ? '🐱' : ''}</div>` : ''}
        <div class="hint">${opened ? `열림 ${opened}` : '&nbsp;'}</div></td>`;
    }).join('')}</tr>`).join('');
    const table = `<div class="tablewrap"><table class="hist hs-hist"><thead><tr><th></th>${head}</tr></thead><tbody>${rows}</tbody></table></div>`;
    return ended
      ? `<section class="card"><h3>누가 거짓말했을까?</h3>${table}</section>`
      : `<section class="card"><h3>지난 라운드에 한 말</h3>${table}</section>`;
  }

  function renderEnd(S) {
    const g = S.game;
    const good = g.winner === 'mouse';
    const won = g.role && g.role === g.winner;
    const side = good ? '🐭 생쥐 편 승리!' : '🕵️ 고양이 편 승리!';
    const cards = g.order.map(p => {
      const r = ROLE[g.roles[p]];
      return `<div class="hs-pl end-${r.cls} ${p === S.you ? 'me' : ''}">
        <div class="hs-plhead"><b>${nameOf(p)}</b>${p === S.you ? '<span class="tag me">나</span>' : ''}
          <span class="tag ${r.cls === 'good' ? 'goodk' : 'evilk'}">${r.icon} ${r.name}</span></div>
        <div class="hs-boxes">${g.boxes[p].map((b, i) => boxHtml(g, p, b, i, false)).join('')}</div></div>`;
    }).join('');
    const spare = g.spare.length ? `<p class="hint">쓰지 않은 역할 카드: ${g.spare.map(k => `${ROLE[k].icon} ${ROLE[k].name}`).join(', ')}</p>` : '';
    return `
      <section class="card phase end ${good ? 'good' : 'evil'}">
        <h2>${side}</h2>
        <div class="sub">${esc(g.reason)}${g.role ? ` <b>${won ? '내가 이겼어요! 🏆' : '아쉽게 졌어요.'}</b>` : ''}</div>
        ${progress(g)}
        <div class="actions">${endActions()}</div>
      </section>
      <section class="card"><h3>모두의 정체 <span class="hint">(흐린 상자는 끝까지 안 열린 상자)</span></h3><div class="hs-pls">${cards}</div>${spare}</section>
      ${historyHtml(g, true)}`;
  }

  // ------------------------------------------------------------ 타이머
  function afterRender(S) {
    const g = S.game;
    local.turnAt = g.turn_left === null ? null : now() + g.turn_left * 1000;
    local.nextAt = g.next_in === null ? null : now() + g.next_in * 1000;
    if (!local.ticker) local.ticker = setInterval(tickUI, 250);
    tickUI();
  }

  function tickUI() {
    const g = inGame();
    if (!g) { clearInterval(local.ticker); local.ticker = null; return; }
    const el = document.getElementById('hs-timer');
    const at = local.nextAt !== null ? local.nextAt : local.turnAt;
    if (!el || at === null) return;
    const s = Math.max(0, Math.ceil((at - now()) / 1000));
    el.textContent = local.nextAt !== null ? `${s}초 뒤 다음 라운드` : `⏱ ${s}초`;
    el.classList.toggle('low', local.nextAt === null && s <= 5);
    const key = `${g.phase}:${g.seq}`;
    if (s <= 0 && local.polled !== key) { local.polled = key; poll(); }
  }

  function draft(change) {
    state.say = { ...(state.say || {}), ...change, round: S.game.round };
    render();
  }

  /** 움직임: 연 상자는 뒤집히고, 새 라운드에는 상자를 다시 나눠 준다 (fx.js) */
  function fx(g, old) {
    const out = [], l = g.last;
    if (g.round !== old.round) out.push({ do: 'drop', at: '.hs-box', gap: 22, from: 70 });
    if (l && g.seq !== old.seq) {
      const box = `[data-b="${CSS.escape(l.target)}:${l.idx}"]`;
      out.push({ do: 'flip', at: box });
      if (l.k === 'cheese') out.push({ do: 'burst', at: box, text: '🧀', wait: 350 }, { do: 'pop', at: `.hs-prog i:nth-child(${g.found})`, wait: 900 });
      if (l.k === 'cat') out.push({ do: 'burst', at: box, text: '🐱', wait: 350 }, { do: 'shake', at: '.phase', wait: 500 });
    }
    g.order.filter(p => g.claims[p] && JSON.stringify(g.claims[p]) !== JSON.stringify(old.claims[p]))
      .forEach(p => out.push({ do: 'pop', at: `${FX.who(p)} .hs-claim` }));
    return out;
  }

  const turnOf = S => (S.game.phase === 'play' ? { key: `${S.game.round}:${S.game.turn}`, pid: S.game.turn } : null);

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
    reset() { state.sel = null; state.say = null; local.polled = ''; },
    actions: {
      'hs-box': b => {
        const pid = b.dataset.pid, idx = Number(b.dataset.idx), seq = S.game.seq;
        if (state.sel && state.sel.pid === pid && state.sel.idx === idx) {
          state.sel = null;
          return act('open', { target: pid, idx, seq });
        }
        state.sel = { pid, idx, seq };
        render();
      },
      'hs-say-cheese': b => draft({ cheese: Number(b.dataset.v) }),
      'hs-say-cat': b => draft({ cat: b.dataset.v === '1' }),
      'hs-say': () => {
        const { cheese, cat } = state.say;
        state.say = null;
        return act('claim', { cheese, cat });
      },
      'hs-skip': () => act('skip'),
    },
  };
})();
