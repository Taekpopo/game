'use strict';
/* 허풍 주사위 — 화면 모듈 (공통 인터페이스는 app.js 맨 위 설명 참고) */
(function () {
  const ID = 'bluff';
  const local = { key: '', f: null, q: null, turnAt: null, nextAt: null, ticker: null, polled: '' };
  const meta = () => gameMeta(ID);
  const now = () => performance.now();
  const inGame = () => S && S.game_type === ID && S.game;
  const JOSA = { 1: '이', 2: '가', 3: '이', 4: '가', 5: '가', 6: '이' };
  const say = (q, f) => `${f}${JOSA[f]} ${q}개`;
  const IVORY = '#e9e2cf';

  function rulesHtml() {
    return `
    <ol class="howto">
      <li>모두 주사위 <b>5개</b>를 컵 안에서 굴려요. <b>내 주사위만</b> 볼 수 있어요.</li>
      <li>차례대로 <b>"모두의 주사위 중 3이 4개 이상!"</b>처럼 불러요. 다음 사람은 <b>더 높게</b> 부르거나(개수를 늘리거나, 같은 개수에 더 큰 눈) <b>의심!</b>을 외쳐요.</li>
      <li>의심하면 모두 공개! 부른 개수 <b>이상</b> 있으면 의심한 사람이, <b>모자라면</b> 부른 사람이 주사위 1개를 잃어요.</li>
      <li><b>1은 만능</b>(설정): 1은 어떤 눈으로도 세요. 1로 바꿔 부를 땐 개수를 <b>절반(올림)</b>까지 낮출 수 있고, 1에서 다른 눈으로 돌아갈 땐 <b>두 배 + 1개</b> 이상 불러야 해요. 첫 부르기는 1로 못 해요.</li>
      <li><b>딱 맞아!</b>(설정): 내 차례에 "정확히 그 개수"라고 외칠 수 있어요. 맞으면 주사위 1개를 되찾고(처음 개수까지), 틀리면 1개를 잃어요.</li>
      <li>주사위를 잃은 사람(딱 맞아는 외친 사람)이 다음 라운드를 시작해요. 주사위를 모두 잃으면 탈락!</li>
      <li><b>벼랑 끝 라운드</b>(설정): 누군가 처음으로 주사위가 1개가 되면, 다음 한 라운드는 1이 만능이 아니고 첫 부르기 뒤로 <b>눈을 바꿀 수 없어요</b>(개수만 올리기). 주사위가 1개인 사람만 눈을 바꿀 수 있어요.</li>
      <li><b>마지막까지 남은 한 명</b>이 승리!</li>
      <li><b>🧮 확률 도우미</b>(설정): 켜면 "예상 약 몇 개"(내 주사위 + 남의 주사위 평균)를 보여 주고, 내 차례에 가장 안전해 보이는 부르기를 미리 골라 줘요. 끄면 오로지 감과 눈치로!</li>
    </ol>`;
  }

  function renderSettings(S, host) {
    const lb = S.lobby, m = meta();
    const dis = host ? '' : 'disabled';
    const opts = (list, cur) => list.map(([v, t]) => `<option value="${v}" ${String(v) === String(cur) ? 'selected' : ''}>${esc(t)}</option>`).join('');
    const flag = (key, chip, desc) => `
      <label class="role-opt ${lb[key] ? 'on' : ''} ${host ? '' : 'dis'}">
        <input type="checkbox" data-set="${key}" ${lb[key] ? 'checked' : ''} ${dis}>
        <span class="chip neutral">${chip}</span><span class="rdesc">${desc}</span>
      </label>`;
    return `
      <div class="rl-set">
        <label><span>처음 주사위</span><select data-set="dice" ${dis}>${opts(m.dice_options.map(v => [v, `${v}개씩`]), lb.dice)}</select></label>
        <label><span>차례 제한 시간</span><select data-set="turn_time" ${dis}>${opts(m.turn_times.map(v => [v, v ? `${v}초` : '없음']), lb.turn_time)}</select></label>
      </div>
      ${flag('wild', '1은 만능', '1은 어떤 눈으로도 세요. 계산이 복잡해지지만 훨씬 재미있어요.')}
      ${flag('exact', '딱 맞아!', '내 차례에 "정확히 그 개수"를 외쳐 주사위를 되찾을 수 있어요.')}
      ${flag('cliff', '벼랑 끝 라운드', '처음으로 주사위가 1개가 된 사람이 생기면 한 라운드 동안 눈을 못 바꾸고 1도 만능이 아니에요.')}
      ${flag('hints', '🧮 확률 도우미', '"예상 약 몇 개"를 계산해 보여 주고, 내 차례에 가장 안전해 보이는 부르기를 미리 골라 둬요. 끄면 계산 없이 감으로 해요.')}
      <p class="hint">처음 해 보면 주사위 3~4개로 짧게 해 보세요. 차례 제한 시간을 넘기면 자동으로 의심해요(첫 부르기면 대신 불러 줘요).</p>`;
  }

  function myTurn(S) {
    const g = S.game;
    return !!(g && g.phase === 'bid' && g.turn === S.you);
  }

  function pollMs(S) { return S.game.phase === 'end' ? 1000 : 700; }

  // ------------------------------------------------------------ 계산
  const hits = (g, f, d, wild = g.wild) => d === f || (wild && f !== 1 && d === 1);
  const ownCount = (g, f) => (g.mine || []).filter(d => hits(g, f, d)).length;
  function expected(g, f) {
    const others = g.total - (g.mine || []).length;
    return ownCount(g, f) + others * (g.wild && f !== 1 ? 1 / 3 : 1 / 6);
  }
  const fmt = x => (Math.round(x * 10) / 10).toString();
  /** 확률 도우미(설정)가 켜져 있나 */
  const hintsOn = g => !g.rules || g.rules.hints !== false;

  /** 내 차례가 새로 오면 '예상 개수에 비해 가장 안전한' 부르기를 미리 골라 둠 (확률 도우미를 켰을 때만) */
  function ensureSel(g) {
    const key = `${g.round}:${g.bids.length}:${g.turn}:${g.phase}`;
    if (key === local.key) return;
    local.key = key; local.f = null; local.q = null;
    if (g.phase !== 'bid' || g.turn !== S.you || !g.mins || !hintsOn(g)) return;
    let best = null;
    for (let f = 1; f <= 6; f++) {
      const m = g.mins[f];
      if (m == null) continue;
      const score = expected(g, f) - m + f * 0.01;
      if (!best || score > best.score) best = { score, f, m };
    }
    if (best) { local.f = best.f; local.q = best.m; }
  }

  function renderKey(S) {
    const g = S.game;
    ensureSel(g);
    return {
      phase: g.phase, round: g.round, turn: g.turn, bids: g.bids, count: g.count, mine: g.mine,
      result: g.result && g.result.round, ranking: g.ranking, you: S.you, host: S.host,
      on: g.order.map(p => !!isOnline(p)), f: local.f, q: local.q,
    };
  }

  // ------------------------------------------------------------ 그림
  const PIPS = { 1: [[50, 50]], 2: [[28, 28], [72, 72]], 3: [[26, 26], [50, 50], [74, 74]],
    4: [[28, 28], [72, 28], [28, 72], [72, 72]], 5: [[27, 27], [73, 27], [50, 50], [27, 73], [73, 73]],
    6: [[28, 24], [72, 24], [28, 50], [72, 50], [28, 76], [72, 76]] };
  function die(v, color = IVORY, cls = '') {
    const pips = PIPS[v].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="9"/>`).join('');
    return `<svg class="bf-die ${cls}" viewBox="0 0 100 100" aria-label="${v}"><rect x="4" y="4" width="92" height="92" rx="20" fill="${color}"/>
      <g fill="#1a1f33">${pips}</g></svg>`;
  }
  const sw = (g, p) => `<span class="bf-sw" style="background:${g.color[p]}"></span>`;

  function bidLine(g, b, cls = '') {
    return `<span class="bf-call ${cls}">${die(b.f, IVORY, 'sm')}<b>${say(b.q, b.f)}</b> 이상</span>`;
  }

  function cupHtml(g) {
    if (!g.mine) {
      if (g.me && g.count[g.me] === 0) return '<div class="bf-cup out">💀 탈락했어요 — 남은 사람들의 허풍을 구경하세요</div>';
      return '';
    }
    const f = g.bid ? g.bid.f : null;
    const dice = g.mine.map(d => die(d, g.color[S.you], f && hits(g, f, d) ? 'hit' : '')).join('');
    const note = f ? `<span class="hint bf-mynote">내 컵에서 ${f} 눈으로 치는 주사위 <b>${ownCount(g, f)}개</b>${g.wild && f !== 1 ? ' (1 포함)' : ''}</span>` : '';
    return `<div class="bf-cup"><div class="bf-cuplabel">🥤 내 컵</div><div class="bf-dice">${dice}</div>${note}</div>`;
  }

  function controlsHtml(g) {
    const faces = [1, 2, 3, 4, 5, 6].map(f => {
      const m = g.mins[f];
      return `<button class="bf-face ${local.f === f ? 'on' : ''}" data-act="bf-face" data-f="${f}" ${m == null ? 'disabled' : ''}>
        ${die(f)}<small>${m == null ? '불가' : `${m}개~`}</small></button>`;
    }).join('');
    let pick = '';
    if (local.f != null) {
      const f = local.f, q = local.q, m = g.mins[f];
      const others = g.total - g.mine.length;
      pick = `
        <div class="bf-step">
          <button class="ghost" data-act="bf-q" data-d="-1" ${q <= m ? 'disabled' : ''}>−</button>
          <b>${q}개</b>
          <button class="ghost" data-act="bf-q" data-d="1" ${q >= g.total ? 'disabled' : ''}>+</button>
        </div>
        ${hintsOn(g) ? `<p class="hint bf-exp">내 것 ${ownCount(g, f)}개 + 남의 주사위 ${others}개 중 평균 ${fmt(expected(g, f) - ownCount(g, f))}개 ≈ <b>약 ${fmt(expected(g, f))}개</b></p>` : ''}
        <button class="primary big" data-act="bf-bid">🗣️ "${say(q, f)} 이상!" 부르기</button>`;
    }
    const calls = g.bid ? `
      <div class="bf-calls">
        <button class="danger big" data-act="bf-doubt">🔍 의심!</button>
        ${g.rules.exact ? `<button class="big bf-exactbtn" data-act="bf-exact">🎯 딱 ${g.bid.q}개!</button>` : ''}
      </div>` : '';
    return `<div class="bf-ctrl">
        <div class="bf-label">${g.bid ? '더 높게 부르기' : '첫 부르기'} — 눈을 고르세요</div>
        <div class="bf-faces">${faces}</div>${pick}${calls ? `<div class="bf-or">또는</div>${calls}` : ''}
      </div>`;
  }

  function badges(g) {
    const out = [`<span class="bf-round">라운드 ${g.round}</span>`, `<span class="tag">전체 주사위 ${g.total}개</span>`];
    if (g.wild) out.push('<span class="tag wait">1은 만능</span>');
    if (!hintsOn(g)) out.push('<span class="tag">🧮 확률 도우미 꺼짐</span>');
    if (g.cliff) out.push(`<span class="tag evilk">🧗 벼랑 끝 라운드 · 1은 만능 아님 · 눈 바꾸기 금지</span>`);
    return `<div class="bf-head">${out.join('')}</div>`;
  }

  function historyHtml(g, bids, extra = '') {
    if (!bids.length) return '<p class="hint">아직 아무도 안 불렀어요.</p>';
    return `<ol class="bf-hist">${bids.map((b, i) => `<li class="${i === bids.length - 1 ? 'last' : ''}">
      ${sw(g, b.pid)}<span class="bf-who">${nameOf(b.pid)}</span>${bidLine(g, b)}</li>`).join('')}${extra}</ol>`;
  }

  function playersHtml(g) {
    return g.order.map(p => {
      const n = g.count[p], dead = n === 0;
      const cup = Array.from({ length: g.start_dice }, (_, i) => `<span class="bf-pip ${i < n ? '' : 'lost'}" style="${i < n ? `background:${g.color[p]}` : ''}"></span>`).join('');
      const tags = [
        p === S.you ? '<span class="tag me">나</span>' : '',
        g.phase === 'bid' && p === g.turn ? '<span class="tag lead">차례</span>' : '',
        dead ? '<span class="tag evilk">탈락</span>' : '',
        !dead && n === 1 ? '<span class="tag wait">마지막 1개</span>' : '',
      ].join('');
      return `<div class="bf-pl ${p === S.you ? 'me' : ''} ${g.phase === 'bid' && p === g.turn ? 'turn' : ''} ${dead ? 'dead' : ''}" data-p="${esc(p)}">
        ${sw(g, p)}<span class="dot ${isOnline(p) ? '' : 'offd'}"></span><b>${nameOf(p)}</b>${tags}
        <span class="bf-cupmini" title="주사위 ${n}개">${cup}</span></div>`;
    }).join('');
  }

  function revealHtml(g, r) {
    const head = r.kind === 'doubt'
      ? `<b>${nameOf(r.caller)}</b>님이 <b>${nameOf(r.bidder)}</b>님의 "${say(r.q, r.f)} 이상"을 의심!`
      : `<b>${nameOf(r.caller)}</b>님이 "${say(r.q, r.f)}" 딱 맞아!`;
    let verdict;
    if (r.kind === 'doubt') {
      verdict = r.loser === r.caller
        ? `진짜였어요! 의심한 <b>${nameOf(r.loser)}</b>님 주사위 -1`
        : `허풍이었어요! <b>${nameOf(r.loser)}</b>님 주사위 -1`;
    } else {
      verdict = r.ok ? `딱 맞았어요! ${r.gainer ? `<b>${nameOf(r.caller)}</b>님 주사위 +1` : '(이미 처음 개수라 그대로)'}`
        : `틀렸어요! <b>${nameOf(r.caller)}</b>님 주사위 -1`;
    }
    const good = r.kind === 'doubt' ? r.loser !== r.caller : r.ok;
    const rows = g.order.filter(p => r.dice[p]).map(p => {
      const ds = r.dice[p].map(d => die(d, g.color[p], hits(g, r.f, d, r.wild) ? 'hit' : 'dim')).join('');
      const k = r.dice[p].filter(d => hits(g, r.f, d, r.wild)).length;
      return `<div class="bf-rrow ${p === S.you ? 'me' : ''}">${sw(g, p)}<span class="bf-who">${nameOf(p)}</span>
        <span class="bf-dice">${ds}</span><b class="bf-k">${k}</b></div>`;
    }).join('');
    const notes = [];
    if (r.out) notes.push(`💀 <b>${nameOf(r.out)}</b>님 탈락!`);
    if (g.phase !== 'end' && r.next) notes.push(`다음 라운드는 <b>${nameOf(r.next)}</b>님부터`);
    if (g.phase !== 'end' && r.cliff_next) notes.push(`🧗 <b>${nameOf(r.cliff_next)}</b>님 주사위가 1개! 다음은 벼랑 끝 라운드`);
    return `
      <div class="bf-rhead">${head}</div>
      <div class="bf-actual ${good ? 'good' : 'bad'}">${die(r.f, IVORY, 'big')}
        <span>실제 <b>${r.actual}개</b> <span class="hint">(부른 건 ${r.q}개${r.wild && r.f !== 1 ? ' · 1 포함' : ''})</span></span></div>
      <div class="bf-verdict">${verdict}</div>
      <div class="bf-reveal">${rows}</div>
      ${notes.length ? `<p class="bf-notes">${notes.join(' · ')}</p>` : ''}`;
  }

  // ------------------------------------------------------------ 화면
  function renderGame(S) {
    const g = S.game;
    ensureSel(g);
    if (g.phase === 'end') return renderEnd(S);
    if (g.phase === 'reveal') return renderReveal(S);
    return renderBid(S);
  }

  function renderBid(S) {
    const g = S.game, you = S.you;
    const mine = g.turn === you;
    const title = mine ? (g.bid ? '내 차례! 더 높게 부를까, 의심할까?' : '내 차례! 첫 부르기를 하세요') : `${nameOf(g.turn)}님 차례`;
    const cur = g.bid
      ? `<div class="bf-now"><span class="hint">지금 부른 것</span> ${sw(g, g.bid.pid)}<b>${nameOf(g.bid.pid)}</b> ${bidLine(g, g.bid, 'big')}
          ${g.mine && hintsOn(g) ? `<span class="hint">· 예상 약 ${fmt(expected(g, g.bid.f))}개</span>` : ''}</div>`
      : `<div class="bf-now empty">${mine ? '아직 아무도 안 불렀어요. 먼저 불러 주세요!' : `${nameOf(g.turn)}님이 첫 부르기를 고민 중…`}</div>`;
    const prev = g.result ? `<details class="bf-prev"><summary>지난 라운드 결과 보기</summary>${revealHtml(g, g.result)}</details>` : '';
    return `
      <section class="card phase ${mine ? 'mine' : ''}">
        ${mine ? '<div class="yourturn">내 차례</div>' : ''}
        ${badges(g)}
        <h2>${title}</h2>
        <div class="sub"><span class="hint" id="bf-turn"></span></div>
        ${cur}
        ${cupHtml(g)}
        ${mine ? controlsHtml(g) : ''}
      </section>
      <section class="card"><h3>이번 라운드 부르기</h3>${historyHtml(g, g.bids)}${prev}</section>
      <section class="card"><h3>플레이어</h3><div class="bf-pls">${playersHtml(g)}</div></section>`;
  }

  function renderReveal(S) {
    const g = S.game, r = g.result;
    const skip = isHost() ? '<div class="actions"><button class="primary" data-act="bf-skip">바로 다음 라운드</button></div>' : '';
    return `
      <section class="card phase">
        ${badges(g)}
        <h2>🔍 컵을 열어 봐요!</h2>
        ${revealHtml(g, r)}
        <div class="sub"><span class="hint" id="bf-next"></span></div>
        ${skip}
      </section>
      <section class="card"><h3>라운드 ${r.round} 부르기</h3>${historyHtml(g, r.bids)}</section>
      <section class="card"><h3>플레이어</h3><div class="bf-pls">${playersHtml(g)}</div></section>`;
  }

  function renderEnd(S) {
    const g = S.game, you = S.you;
    const title = g.winner === you ? '승리했습니다! 🏆' : `${nameOf(g.winner)}님 승리!`;
    const rows = g.ranking.map(r => `<tr class="${r.pid === you ? 'me' : ''}"><td><b>${r.place}위</b></td>
      <td>${sw(g, r.pid)}${nameOf(r.pid)}</td><td>${r.dice ? `주사위 ${r.dice}개 남음` : '탈락'}</td></tr>`).join('');
    return `
      <section class="card phase end good">
        <h2>${title}</h2>
        <div class="sub">${esc(g.reason)}</div>
        <div class="actions">${endActions()}</div>
      </section>
      <section class="card"><h3>최종 순위</h3>
        <div class="bl-rankwrap"><table class="bl-rank"><thead><tr><th>순위</th><th>이름</th><th>결과</th></tr></thead>
        <tbody>${rows}</tbody></table></div></section>
      ${g.result ? `<section class="card"><h3>마지막 공개</h3>${revealHtml(g, g.result)}</section>` : ''}`;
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
    const tl = document.getElementById('bf-turn');
    if (tl && local.turnAt !== null) {
      const s = Math.max(0, Math.ceil((local.turnAt - t) / 1000));
      tl.textContent = `⏱ ${s}초`;
      tl.classList.toggle('low', s <= 5);
      if (s <= 0) wake(`${g.round}:${g.turn}:${g.bids.length}:turn`);
    }
    const nx = document.getElementById('bf-next');
    if (nx && local.nextAt !== null) {
      const s = Math.max(0, Math.ceil((local.nextAt - t) / 1000));
      nx.textContent = `${s}초 뒤 다음 라운드`;
      if (s <= 0) wake(`${g.round}:next`);
    }
  }

  /** 움직임: 부른 말은 위에서 떨어지고, 의심하면 주사위가 차례로 뒤집히고, 새 라운드에는 컵을 굴린다 (fx.js) */
  function fx(g, old) {
    const out = [], r = g.result;
    if (g.round === old.round && g.bids.length > old.bids.length) {
      const b = g.bids[g.bids.length - 1];
      out.push({ do: 'drop', at: '.bf-now .bf-call', from: 60 }, { do: 'pop', at: '.bf-hist li.last' },
        { do: 'float', at: FX.who(b.pid), text: `🗣️ ${say(b.q, b.f)}`, tone: 'warn' });
    }
    if (r && old.phase === 'bid' && g.phase !== 'bid') {
      const n = Object.values(r.dice).reduce((s, d) => s + (d ? d.length : 0), 0), gap = Math.min(70, 1100 / Math.max(1, n));
      out.push({ do: 'flip', at: '.bf-reveal .bf-die', gap }, { do: 'pop', at: '.bf-actual', wait: n * gap + 200 },
        { do: 'pop', at: '.bf-verdict', wait: n * gap + 450 });
      g.order.filter(p => g.count[p] !== old.count[p]).forEach(p => out.push({ do: 'float', at: FX.who(p), wait: n * gap + 700,
        text: g.count[p] < old.count[p] ? '🎲 −1' : '🎲 +1', tone: g.count[p] < old.count[p] ? 'bad' : 'ok' }));
    }
    if (g.round !== old.round) out.push({ do: 'roll', at: '.bf-cup .bf-die', gap: 60 });
    return out;
  }

  const turnOf = S => (S.game.phase === 'bid' ? { key: `${S.game.round}:${S.game.turn}`, pid: S.game.turn } : null);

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
    reset() { local.key = ''; local.f = null; local.q = null; },
    actions: {
      'bf-face': el => {
        const g = inGame();
        if (!g || g.turn !== S.you || !g.mins) return;
        const f = +el.dataset.f, m = g.mins[f];
        if (m == null) return;
        local.f = f; local.q = m;
        render(true);
      },
      'bf-q': el => {
        const g = inGame();
        if (!g || local.f == null || !g.mins) return;
        const m = g.mins[local.f];
        local.q = Math.min(g.total, Math.max(m, local.q + (+el.dataset.d)));
        render(true);
      },
      'bf-bid': () => act('bid', { q: local.q, f: local.f }),
      'bf-doubt': () => act('doubt'),
      'bf-exact': () => act('exact'),
      'bf-skip': () => act('skip'),
    },
  };
})();
