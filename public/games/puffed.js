'use strict';
/* 뻥튀기 장수 — 화면 모듈 (공통 인터페이스는 app.js 맨 위 설명 참고) */
(function () {
  const ID = 'puffed';
  const ANY = '*';
  const local = { key: '', card: null, s: null, n: null, turnAt: null, openAt: null, ticker: null, polled: '' };
  const meta = () => gameMeta(ID);
  const now = () => performance.now();
  const inGame = () => S && S.game_type === ID && S.game;
  const LENGTHS = { short: '짧게', normal: '보통', long: '길게' };

  const suit = s => `${meta().icons[s]} ${meta().suits[s]}`;
  const say = (s, n) => `${suit(s)} ${n}`;

  function rulesHtml() {
    return `
    <ol class="howto">
      <li>카드는 <b>🌽 옥수수 · 🍚 쌀 · 🥜 땅콩</b>의 1~10이 3장씩, 그리고 만능 카드 10장이에요. 손패 <b>6장</b>으로 시작해요.</li>
      <li>내 차례에는 둘 중 하나!
        <br><b>🤫 내기</b>: 카드 1장을 <b>엎어 놓고</b> 재료와 숫자를 불러요. <b>거짓말해도 돼요!</b>
        <br><b>💤 쉬기</b>: 카드 1장을 뽑고 다음 사람에게 넘겨요.</li>
      <li>새 더미의 첫 카드는 원하는 재료로 <b>1~3</b>, 그다음부터는 <b>같은 재료로 더 큰 숫자</b>만 부를 수 있어요. 10 다음에는 같은 재료로 다시 1~3이에요.</li>
      <li>맨 위 카드가 수상하면 <b>차례가 아니어도 누구나</b> 의심! <b>"숫자 뻥!"</b>과 <b>"재료 뻥!"</b> 중 하나를 골라야 하고, <b>고른 것만</b> 확인해요.
        다음 카드가 그 위를 덮으면 더는 의심할 수 없어요.</li>
      <li>이긴 사람은 더미를 <b>모두 가져가요</b>(장당 1점). 진 사람은 <b>2장을 뽑고</b> 새 더미를 시작해요.</li>
      <li><b>만능 카드</b>: 숫자 만능은 숫자는 언제나 맞지만 재료는 언제나 틀려요. 재료 만능은 그 반대예요.</li>
      <li>손패의 <b>마지막 카드</b>를 내면 모두가 믿을지 의심할지 정해요. 아무도 의심하지 않거나 의심을 이겨 내면 <b>🏅 황금 뻥튀기(10점)</b>를 받고 새로 6장을 뽑아요.</li>
      <li>황금 뻥튀기 <b>2개</b>를 모으면 바로 승리! 3개가 모두 나가거나 뽑을 카드가 떨어져도(🌙 장사 끝) 끝나요.
        <br>점수 = <b>가져간 카드 + 황금 뻥튀기 × 10 − 남은 손패</b>.</li>
    </ol>`;
  }

  function renderSettings(S, host) {
    const lb = S.lobby, m = meta();
    const dis = host ? '' : 'disabled';
    const opts = (list, cur) => list.map(([v, t]) => `<option value="${v}" ${String(v) === String(cur) ? 'selected' : ''}>${esc(t)}</option>`).join('');
    return `
      <div class="rl-set">
        <label><span>게임 길이</span><select data-set="length" ${dis}>${opts(Object.entries(LENGTHS), lb.length)}</select></label>
        <label><span>의심할 시간</span><select data-set="doubt_time" ${dis}>${opts(m.doubt_times.map(v => [v, v ? `${v}초` : '없음']), lb.doubt_time)}</select></label>
        <label><span>차례 제한 시간</span><select data-set="turn_time" ${dis}>${opts(m.turn_times.map(v => [v, v ? `${v}초` : '없음']), lb.turn_time)}</select></label>
      </div>
      <p class="hint"><b>의심할 시간</b>: 카드가 나온 뒤 이 시간 동안은 다음 카드로 덮을 수 없어요. 모두에게 의심할 틈을 줘요. (의심과 쉬기는 바로 할 수 있어요)</p>
      <p class="hint">지금 인원이면 카드를 모두 ${lb.draws}장 뽑았을 때 장사가 끝나요. 차례 제한 시간을 넘기면 자동으로 쉬어요.</p>`;
  }

  function myTurn(S) {
    const g = S.game;
    return !!(g && ((g.phase === 'play' && g.turn === S.you) || (g.phase === 'last' && g.can_doubt)));
  }

  // ------------------------------------------------------------ 고른 카드와 부를 말
  const fits = (c, trait, v) => c[trait] === ANY || (c[trait] !== null && c[trait] === v);

  /** 더미가 바뀌면 부를 말을 다시 고르게 함. 재료가 하나뿐이면 미리 골라 둔다. */
  function ensureSel(g) {
    const top = g.stack.length ? g.stack[g.stack.length - 1].seq : 0;
    const key = `${g.phase}:${g.turn}:${top}:${g.result ? g.result.seq : 0}`;
    if (key !== local.key) { local.key = key; local.s = null; local.n = null; local.card = null; }
    if (local.card !== null && !(g.hand || []).some(c => c.id === local.card)) local.card = null;
    if (g.legal && g.legal.suits.length === 1) local.s = g.legal.suits[0];
  }

  /** 카드를 고르면, 솔직하게 부를 수 있을 때는 그 말을 미리 골라 준다 */
  function preset(g, c) {
    if (g.legal.suits.includes(c.s)) local.s = c.s;
    if (g.legal.nums.includes(c.n) && (c.s === local.s)) local.n = c.n;
  }

  function renderKey(S) {
    const g = S.game;
    ensureSel(g);
    return { g: { ...g, turn_left: null, open_in: null, log: null }, you: S.you, host: S.host,
      on: g.order.map(p => !!isOnline(p)), sel: [local.card, local.s, local.n] };
  }

  // ------------------------------------------------------------ 그림
  function face(c, cls = '') {
    if (c.n === ANY) return `<span class="pf-card wild ${cls}"><b>1–10</b><i>🔢</i><small>숫자 만능</small></span>`;
    if (c.s === ANY) return `<span class="pf-card wild ${cls}"><b class="pf-all">🌽🍚🥜</b><small>재료 만능</small></span>`;
    return `<span class="pf-card s${c.s} ${cls}"><b>${c.n}</b><i>${meta().icons[c.s]}</i><small>${meta().suits[c.s]}</small></span>`;
  }
  const back = (cls = '') => `<span class="pf-card back ${cls}"><i>🍿</i></span>`;
  const trophies = n => '🏅'.repeat(n);

  // ------------------------------------------------------------ 화면 조각
  function headHtml(g) {
    return `<div class="bf-head"><span class="tag">뽑을 카드 ${g.deck}장</span>
      <span class="tag wait">🏅 남은 황금 뻥튀기 ${g.trophies_left}개</span></div>`;
  }

  function lastLine(g) {
    const l = g.last;
    if (!l || l.kind === 'play') return '';
    const text = l.kind === 'pass' ? `방금 <b>${nameOf(l.pid)}</b>님이 쉬었어요 (카드 1장 뽑음)`
      : `🏅 아무도 의심하지 않아서 <b>${nameOf(l.pid)}</b>님이 황금 뻥튀기를 받았어요!`;
    return `<p class="hint pf-lastline">${text}</p>`;
  }

  function stackHtml(g) {
    if (!g.stack.length) {
      return `<div class="pf-table empty"><span class="pf-card slot"></span><div class="pf-said"><span class="hint">새 더미 — 원하는 재료로 1~3부터 시작해요</span></div></div>`;
    }
    const top = g.stack[g.stack.length - 1], n = g.stack.length;
    const under = Array.from({ length: Math.min(n - 1, 3) }, (_, i) => back(`u${i + 1}`)).join('');
    const mine = g.my_top ? `<span class="hint">실제로 낸 카드: <b>${esc(cardText(g.my_top))}</b> (나만 보여요)</span>` : '';
    return `<div class="pf-table">
        <div class="pf-pile">${under}${back('top')}<span class="pf-count">${n}장</span></div>
        <div class="pf-said"><span class="hint">${nameOf(top.pid)}님이 불렀어요</span>
          <b class="pf-call s${top.s}">"${say(top.s, top.n)}!"</b>${mine}</div>
      </div>`;
  }

  function cardText(c) {
    if (c.n === ANY) return '숫자 만능';
    if (c.s === ANY) return '재료 만능';
    return say(c.s, c.n);
  }

  function doubtHtml(g) {
    if (!g.can_doubt) return '';
    const top = g.stack[g.stack.length - 1];
    const trust = g.phase === 'last' ? `<button class="big pf-trust" data-act="pf-trust" data-seq="${top.seq}">👍 믿을게<small>의심 안 함</small></button>` : '';
    return `<div class="pf-doubts">
        <button class="danger big" data-act="pf-doubt" data-trait="n" data-seq="${top.seq}">🔢 숫자 뻥!<small>${top.n} 아니지?</small></button>
        <button class="danger big" data-act="pf-doubt" data-trait="s" data-seq="${top.seq}">${meta().icons[top.s]} 재료 뻥!<small>${meta().suits[top.s]} 아니지?</small></button>
        ${trust}</div>`;
  }

  function handHtml(g) {
    if (!g.hand) return '';
    const can = g.phase === 'play' && g.turn === S.you;
    const cards = g.hand.map(c => `<button class="pf-h ${local.card === c.id ? 'on' : ''}" data-act="pf-card" data-id="${c.id}" ${can ? '' : 'disabled'}
      aria-label="${esc(cardText(c))}">${face(c)}</button>`).join('');
    return `<div class="pf-handbox"><div class="bf-cuplabel">🖐 내 손패 ${g.hand.length}장</div><div class="pf-hand">${cards || '<span class="hint">손패를 모두 냈어요!</span>'}</div></div>`;
  }

  function controlsHtml(g) {
    const lg = g.legal, c = g.hand.find(x => x.id === local.card);
    const suits = lg.suits.length > 1
      ? `<div class="pf-suits">${lg.suits.map(s => `<button class="pf-opt s${s} ${local.s === s ? 'on' : ''}" data-act="pf-s" data-s="${s}">${suit(s)}</button>`).join('')}</div>` : '';
    const nums = `<div class="pf-nums">${lg.nums.map(n => `<button class="pf-opt ${local.n === n ? 'on' : ''}" data-act="pf-n" data-n="${n}">${n}</button>`).join('')}</div>`;
    const ready = c && local.s !== null && local.n !== null;
    let note = '카드 한 장과 부를 말을 고르세요';
    if (c && !ready) note = '이제 뭐라고 부를지 고르세요';
    if (ready) {
      const nOk = fits(c, 'n', local.n), sOk = fits(c, 's', local.s);
      note = nOk && sOk ? '😇 이 말은 진짜예요' : `🤥 ${!nOk && !sOk ? '숫자도 재료도' : (nOk ? '재료가' : '숫자가')} 뻥이에요`;
    }
    const lastCard = g.hand.length === 1 ? ' (마지막 카드!)' : '';
    return `<div class="bf-ctrl">
        <div class="bf-label">${lg.suits.length > 1 ? '뭐라고 부를까요?' : `뭐라고 부를까요? 재료는 ${suit(lg.suits[0])} 그대로`}</div>
        ${suits}${nums}
        <p class="hint pf-note">${note}</p>
        <div class="pf-go">
          <button class="primary big" id="pf-play" data-act="pf-play" data-ready="${ready ? 1 : 0}" ${ready ? '' : 'disabled'}>🤫 ${ready ? `"${say(local.s, local.n)}!" 하고 내기${lastCard}` : '내기'}<small id="pf-open"></small></button>
          <button class="big" data-act="pf-pass">💤 쉬기<small>카드 1장 뽑기</small></button>
        </div>
      </div>`;
  }

  function playersHtml(g) {
    const top = g.stack.length ? g.stack[g.stack.length - 1] : null;
    return g.order.map(p => {
      const turn = g.phase === 'play' && p === g.turn;
      const tags = [
        p === S.you ? '<span class="tag me">나</span>' : '',
        turn ? '<span class="tag lead">차례</span>' : '',
        g.phase === 'last' && top.pid === p ? '<span class="tag lead">마지막 카드!</span>' : '',
        g.phase === 'last' && g.trusted.includes(p) ? '<span class="tag done">믿음</span>' : '',
        g.phase === 'last' && top.pid !== p && !g.trusted.includes(p) ? '<span class="tag wait">고민 중</span>' : '',
      ].join('');
      return `<div class="pf-pl ${p === S.you ? 'me' : ''} ${turn ? 'turn' : ''}" data-p="${esc(p)}">
        <span class="dot ${isOnline(p) ? '' : 'offd'}"></span><b>${nameOf(p)}</b>${tags}
        <span class="pf-stat"><span title="남은 손패" class="${g.counts[p] <= 2 ? 'few' : ''}">🖐 ${g.counts[p]}</span><span title="가져간 카드">📦 ${g.won[p]}</span>
          <span title="황금 뻥튀기">${trophies(g.trophies[p])}</span><b title="가져간 카드 + 황금 뻥튀기 × 10 − 손패">${g.score[p]}점</b></span></div>`;
    }).join('');
  }

  function resultHtml(g, r) {
    const trait = r.trait === 'n' ? '숫자' : '재료';
    const lines = [`📦 <b>${nameOf(r.winner)}</b>님이 더미 <b>${r.pile}장</b>을 가져가요`,
      `🃏 <b>${nameOf(r.loser)}</b>님은 카드 ${r.drawn}장을 뽑아요`];
    if (r.trophy) lines.push(`🏅 <b>${nameOf(r.owner)}</b>님이 황금 뻥튀기를 받아요! (+${meta().trophy_points}점)`);
    return `
      <div class="pf-rhead"><b>${nameOf(r.caller)}</b> → <b>${nameOf(r.owner)}</b> "${trait} 뻥!"</div>
      <div class="pf-reveal">
        <div class="pf-rsay"><span class="hint">부른 말</span><b class="pf-call s${r.s}">"${say(r.s, r.n)}!"</b></div>
        <span class="pf-arrow">→</span>
        ${face(r.card, 'big')}
      </div>
      <div class="bf-actual ${r.honest ? 'good' : 'bad'}"><b>${r.honest ? `😇 ${trait}는 진짜였어요!` : `🎈 ${trait}가 뻥이었어요!`}</b></div>
      <ul class="pf-lines">${lines.map(l => `<li>${l}</li>`).join('')}</ul>`;
  }

  // ------------------------------------------------------------ 화면
  function renderGame(S) {
    const g = S.game;
    ensureSel(g);
    if (g.phase === 'end') return renderEnd(S);
    if (g.phase === 'reveal') return renderReveal(S);
    const mine = g.phase === 'play' && g.turn === S.you;
    const top = g.stack.length ? g.stack[g.stack.length - 1] : null;
    let title;
    if (g.phase === 'last') {
      title = top.pid === S.you ? '마지막 카드를 냈어요! 모두의 대답을 기다려요' : `${nameOf(top.pid)}님의 마지막 카드! 믿을까, 의심할까?`;
    } else title = mine ? '내 차례! 카드를 낼까, 쉴까?' : `${nameOf(g.turn)}님 차례`;
    const prev = g.result ? `<details class="bf-prev"><summary>지난 의심 결과 보기</summary>${resultHtml(g, g.result)}</details>` : '';
    const hist = g.stack.length
      ? `<ol class="pf-hist">${g.stack.map((t, i) => `<li class="${i === g.stack.length - 1 ? 'last' : ''}">${nameOf(t.pid)} <b>${say(t.s, t.n)}</b></li>`).join('')}</ol>`
      : '<p class="hint">아직 아무도 안 냈어요.</p>';
    const need = mine || (g.phase === 'last' && g.can_doubt);
    return `
      <section class="card phase ${need ? 'mine' : ''}">
        ${mine ? '<div class="yourturn">내 차례</div>' : ''}
        ${headHtml(g)}
        <h2>${title}</h2>
        <div class="sub"><span class="hint" id="pf-turn"></span></div>
        ${stackHtml(g)}${lastLine(g)}
        ${doubtHtml(g)}
        ${handHtml(g)}
        ${mine ? controlsHtml(g) : ''}
      </section>
      <section class="card"><h3>플레이어</h3><div class="pf-pls">${playersHtml(g)}</div></section>
      <section class="card"><h3>지금 더미에서 부른 말</h3>${hist}${prev}</section>`;
  }

  function renderReveal(S) {
    const g = S.game;
    const skip = isHost() ? '<div class="actions"><button class="primary" data-act="pf-skip">바로 계속하기</button></div>' : '';
    return `
      <section class="card phase">
        ${headHtml(g)}
        <h2>🔍 카드를 뒤집어 봐요!</h2>
        ${resultHtml(g, g.result)}
        <p class="hint">다음은 <b>${nameOf(g.turn)}</b>님이 새 더미를 시작해요 · <span id="pf-turn"></span></p>
        ${skip}
        ${handHtml(g)}
      </section>
      <section class="card"><h3>플레이어</h3><div class="pf-pls">${playersHtml(g)}</div></section>`;
  }

  function renderEnd(S) {
    const g = S.game, you = S.you;
    const won = g.winners.includes(you);
    const rows = g.ranking.map(r => `<tr class="${r.pid === you ? 'me' : ''}"><td><b>${r.place}위</b></td><td>${nameOf(r.pid)}</td>
      <td><b>${r.score}점</b></td><td>${r.won}</td><td>${r.trophies ? `+${r.trophies * meta().trophy_points}` : '–'}</td><td>−${r.hand}</td></tr>`).join('');
    return `
      <section class="card phase end good">
        <h2>${won ? '승리했습니다! 🏆' : esc(g.reason)}</h2>
        <div class="sub">${won ? `${esc(g.reason)}<br>` : ''}${esc(g.why)}</div>
        <div class="actions">${endActions()}</div>
      </section>
      <section class="card"><h3>최종 점수</h3>
        <div class="bl-rankwrap"><table class="bl-rank"><thead><tr><th>순위</th><th>이름</th><th>점수</th><th title="가져간 카드">📦</th><th title="황금 뻥튀기">🏅</th><th title="남은 손패">🖐</th></tr></thead>
        <tbody>${rows}</tbody></table></div>
        <p class="hint">📦 가져간 카드 · 🏅 황금 뻥튀기 · 🖐 남은 손패(감점)</p>
        ${g.instant ? '<p class="hint">황금 뻥튀기 2개를 모으면 점수와 상관없이 바로 승리해요.</p>' : ''}</section>
      ${g.result ? `<section class="card"><h3>마지막 의심</h3>${resultHtml(g, g.result)}</section>` : ''}`;
  }

  // ------------------------------------------------------------ 타이머
  function afterRender(S) {
    const g = S.game, t = now();
    local.turnAt = g.turn_left === null ? null : t + g.turn_left * 1000;
    local.openAt = g.open_in === null ? null : t + g.open_in * 1000;
    if (!local.ticker) local.ticker = setInterval(tickUI, 100);
    tickUI();
  }

  function tickUI() {
    const g = inGame();
    if (!g) { clearInterval(local.ticker); local.ticker = null; return; }
    const t = now();
    const btn = document.getElementById('pf-play');
    if (btn) {                                        // 의심할 시간이 끝나야 덮을 수 있음
      const wait = local.openAt !== null && local.openAt > t;
      btn.disabled = wait || btn.dataset.ready !== '1';
      const text = wait ? `의심할 시간 ${Math.ceil((local.openAt - t) / 1000)}초` : '';
      const el = document.getElementById('pf-open');
      if (el.textContent !== text) el.textContent = text;
    }
    const tl = document.getElementById('pf-turn');
    if (tl && local.turnAt !== null) {
      const s = Math.max(0, Math.ceil((local.turnAt - t) / 1000));
      const text = g.phase === 'reveal' ? `${s}초 뒤 계속` : g.phase === 'last' ? `⏱ ${s}초 안에 답하지 않으면 믿는 것으로 해요` : `⏱ ${s}초`;
      if (tl.textContent !== text) tl.textContent = text;
      tl.classList.toggle('low', g.phase !== 'reveal' && s <= 5);
      const id = `${local.key}:${g.deck}`;
      if (s <= 0 && local.polled !== id) { local.polled = id; poll(); }
    }
  }

  /** 움직임: 낸 카드는 더미 위로 떨어지고, 의심하면 카드가 뒤집힌다 (fx.js) */
  function fx(g, old) {
    const out = [], who = FX.who;
    const top = g.stack[g.stack.length - 1], was = old.stack[old.stack.length - 1];
    if (top && (!was || top.seq > was.seq)) {
      out.push({ do: 'drop', at: '.pf-pile .top' }, { do: 'pop', at: '.pf-table .pf-call', wait: 380 },
        { do: 'float', at: who(top.pid), text: '🤫 카드 냄', tone: 'warn' });
    }
    const r = g.result;
    if (r && (!old.result || old.result.seq !== r.seq)) {
      out.push({ do: 'flip', at: '.pf-reveal .pf-card', wait: 450 }, { do: 'pop', at: '.bf-actual', wait: 950 },
        { do: 'float', at: who(r.winner), text: `📦 +${r.pile}장`, tone: 'ok', wait: 1200 },
        { do: 'float', at: who(r.loser), text: `🃏 ${r.drawn}장 뽑음`, tone: 'bad', wait: 1200 });
    }
    if (g.last && g.last.kind === 'pass' && old.turn === g.last.pid && g.turn !== old.turn) {
      out.push({ do: 'float', at: who(g.last.pid), text: '💤 쉬기', tone: 'info' });
    }
    g.order.filter(p => g.trophies[p] > old.trophies[p])
      .forEach(p => out.push({ do: 'float', at: who(p), text: '🏅 황금 뻥튀기!', tone: 'warn', wait: r && r.trophy ? 1700 : 0 }));
    return out;
  }

  const turnOf = S => (S.game.phase === 'play' ? { key: S.game.turn, pid: S.game.turn } : null);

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
    reset() { local.key = ''; local.card = null; local.s = null; local.n = null; },
    actions: {
      'pf-card': el => {
        const g = inGame();
        if (!g || !g.legal || g.turn !== S.you) return;
        const c = g.hand.find(x => x.id === +el.dataset.id);
        if (!c) return;
        local.card = c.id;
        preset(g, c);
        render(true);
      },
      'pf-s': el => { local.s = +el.dataset.s; render(true); },
      'pf-n': el => { local.n = +el.dataset.n; render(true); },
      'pf-play': () => {
        if (local.card === null || local.s === null || local.n === null) return;
        return act('play', { card: local.card, s: local.s, n: local.n });
      },
      'pf-pass': () => act('pass'),
      'pf-doubt': el => act('doubt', { trait: el.dataset.trait, seq: +el.dataset.seq }),
      'pf-trust': el => act('trust', { seq: +el.dataset.seq }),
      'pf-skip': () => act('skip'),
    },
  };
})();
