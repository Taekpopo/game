'use strict';
/* 뜨거운 감자 — 화면 모듈 (공통 인터페이스는 app.js 맨 위 설명 참고) */
(function () {
  const ID = 'potato';
  const local = { turnAt: null, ticker: null, polled: '' };
  const meta = () => gameMeta(ID);
  const now = () => performance.now();
  const inGame = () => S && S.game_type === ID && S.game;

  function rulesHtml() {
    return `
    <ol class="howto">
      <li>3~35 숫자가 적힌 <b>감자 카드</b> 33장 중 몇 장(기본 9장)을 아무도 모르게 빼고 시작해요.</li>
      <li>각자 <b>🧊 얼음</b>을 받아요. (2~5명 11개, 6명 9개, 7명 7개)</li>
      <li>가운데 감자 한 장이 뒤집혀요. 내 차례에는 둘 중 하나!
        <br><b>🧊 넘기기</b>: 내 얼음 1개를 감자 위에 올리고 다음 사람에게 넘겨요. (얼음이 없으면 못 넘겨요)
        <br><b>🥔 가져가기</b>: 감자와 그 위에 쌓인 얼음을 모두 가져가요. 그리고 새 감자로 <b>다시 내 차례</b>.</li>
      <li>감자가 모두 떨어지면 끝. 점수 = <b>내 감자 숫자의 합 − 내 얼음 개수</b>.</li>
      <li>이어진 숫자(예: 27·28·29)는 <b>줄줄이 감자</b>라서 가장 작은 숫자(27)만 세요!</li>
      <li><b>점수가 가장 낮은 사람</b>이 승리. 얼음 숨기기(설정)를 켜면 남의 얼음 개수는 끝날 때까지 안 보여요.</li>
    </ol>`;
  }

  function renderSettings(S, host) {
    const lb = S.lobby, m = meta();
    const dis = host ? '' : 'disabled';
    const opts = (list, cur) => list.map(([v, t]) => `<option value="${v}" ${String(v) === String(cur) ? 'selected' : ''}>${esc(t)}</option>`).join('');
    return `
      <div class="rl-set">
        <label><span>몰래 빼는 감자</span><select data-set="remove" ${dis}>${opts(m.remove_options.map(v => [v, `${v}장`]), lb.remove)}</select></label>
        <label><span>차례 제한 시간</span><select data-set="turn_time" ${dis}>${opts(m.turn_times.map(v => [v, v ? `${v}초` : '없음']), lb.turn_time)}</select></label>
      </div>
      <label class="role-opt ${lb.hide ? 'on' : ''} ${host ? '' : 'dis'}">
        <input type="checkbox" data-set="hide" ${lb.hide ? 'checked' : ''} ${dis}>
        <span class="chip neutral">🧊 얼음 숨기기</span>
        <span class="rdesc">다른 사람의 얼음 개수를 끝날 때까지 숨겨요. 끄면 모두 보여서 계산이 쉬워져요.</span>
      </label>
      <p class="hint">지금 인원이면 얼음 ${lb.chips}개씩, 감자 ${lb.cards}장으로 해요. 차례 제한 시간을 넘기면 얼음이 있으면 넘기고, 없으면 가져가요.</p>`;
  }

  function myTurn(S) {
    const g = S.game;
    return !!(g && g.phase === 'play' && g.turn === S.you);
  }

  function renderKey(S) {
    const g = S.game;
    return { g: { ...g, turn_left: null, log: null }, you: S.you, host: S.host, on: g.order.map(p => !!isOnline(p)) };
  }

  // ------------------------------------------------------------ 계산
  function runs(cards) {
    const out = [];
    [...cards].sort((a, b) => a - b).forEach(c => {
      if (out.length && c === out[out.length - 1][out[out.length - 1].length - 1] + 1) out[out.length - 1].push(c);
      else out.push([c]);
    });
    return out;
  }
  const points = cards => runs(cards).reduce((s, r) => s + r[0], 0);

  // ------------------------------------------------------------ 그림
  function heat(n) {
    const t = Math.max(0, Math.min(1, (n - 3) / 32));
    return `--heat:${t.toFixed(2)};--hue:${Math.round(42 - 34 * t)}`;
  }
  function potato(n, cls = '') {
    return `<span class="pt-potato ${cls}" style="${heat(n)}"><b>${n}</b></span>`;
  }
  function runsHtml(cards) {
    if (!cards.length) return '<span class="hint">아직 없음</span>';
    return runs(cards).map(r => `<span class="pt-run ${r.length > 1 ? 'chain' : ''}">${r.map((c, i) =>
      `<span class="pt-mini ${i ? 'free' : ''}" data-c="${c}" style="${heat(c)}">${c}</span>`).join('')}</span>`).join('');
  }
  const ice = n => (n === null || n === undefined ? '🧊 ?' : `🧊 ${n}`);

  // ------------------------------------------------------------ 화면
  function renderGame(S) {
    const g = S.game;
    if (g.phase === 'end') return renderEnd(S);
    const you = S.you, mine = g.turn === you;
    const last = g.last;
    let lastLine = '';
    if (last) {
      lastLine = last.kind === 'take'
        ? `방금 <b>${nameOf(last.pid)}</b>님이 ${last.card} 감자를 가져갔어요${last.pot ? ` (+얼음 ${last.pot}개)` : ''}`
        : `방금 <b>${nameOf(last.pid)}</b>님이 얼음을 올리고 넘겼어요`;
    }
    let ctrl = '';
    if (mine) {
      const myCards = g.cards[you], chips = g.chips[you];
      const before = points(myCards), after = points([...myCards, g.card]);
      const delta = (after - before) - g.pot;
      const joins = after - before < g.card;
      ctrl = `<div class="pt-ctrl">
        <button class="big pt-pass" data-act="pt-pass" ${chips > 0 ? '' : 'disabled'}>🧊 얼음 올리고 넘기기<small>${chips > 0 ? `내 얼음 ${chips} → ${chips - 1}` : '얼음이 없어요!'}</small></button>
        <button class="big primary pt-take" data-act="pt-take">🥔 가져가기<small>점수 ${delta >= 0 ? '+' : ''}${delta}${joins ? ' · 줄줄이!' : ''}</small></button>
      </div>`;
    }
    const players = g.order.map(p => {
      const tags = [
        p === you ? '<span class="tag me">나</span>' : '',
        p === g.turn ? '<span class="tag lead">차례</span>' : '',
      ].join('');
      const sc = g.score[p];
      return `<div class="pt-pl ${p === you ? 'me' : ''} ${p === g.turn ? 'turn' : ''}" data-p="${esc(p)}">
        <div class="pt-plhead"><span class="dot ${isOnline(p) ? '' : 'offd'}"></span><b>${nameOf(p)}</b>${tags}
          <span class="pt-plr"><span class="pt-ice">${ice(g.chips[p])}</span>
          <span class="pt-pts" title="감자 점수 − 얼음">${sc === null ? `감자 ${g.points[p]}점` : `<b>${sc}점</b>`}</span></span></div>
        <div class="pt-cards">${runsHtml(g.cards[p])}</div></div>`;
    }).join('');
    return `
      <section class="card phase ${mine ? 'mine' : ''}">
        ${mine ? '<div class="yourturn">내 차례</div>' : ''}
        <div class="bf-head"><span class="tag">남은 감자 ${g.deck}장</span><span class="tag">몰래 뺀 감자 ${g.removed_count}장</span>
          ${g.hide ? '<span class="tag wait">얼음 숨김</span>' : ''}</div>
        <h2>${mine ? '내 차례! 넘길까, 가져갈까?' : `${nameOf(g.turn)}님이 고민 중…`}</h2>
        <div class="sub"><span class="hint" id="pt-turn"></span></div>
        <div class="pt-table">
          ${potato(g.card, 'big')}
          <div class="pt-pot ${g.pot ? '' : 'empty'}"><span class="pt-icepile">${'<i>🧊</i>'.repeat(Math.min(g.pot, 12))}</span>
            <b>${g.pot ? `얼음 ${g.pot}개` : '얼음 없음'}</b></div>
        </div>
        ${lastLine ? `<p class="hint pt-last">${lastLine}</p>` : ''}
        ${ctrl}
      </section>
      <section class="card"><h3>플레이어 <span class="hint">(점수가 낮을수록 좋아요)</span></h3><div class="pt-pls">${players}</div></section>`;
  }

  function renderEnd(S) {
    const g = S.game, you = S.you;
    const won = g.winners.includes(you);
    const rows = g.ranking.map(r => `<tr class="${r.pid === you ? 'me' : ''}"><td><b>${r.place}위</b></td><td>${nameOf(r.pid)}</td>
      <td><b>${r.score}점</b></td><td>${r.points} − ${r.chips}</td><td class="pt-endcards">${runsHtml(g.cards[r.pid])}</td></tr>`).join('');
    return `
      <section class="card phase end good">
        <h2>${won ? '승리했습니다! 🏆' : esc(g.reason)}</h2>
        <div class="sub">${won ? esc(g.reason) : ''}</div>
        <div class="actions">${endActions()}</div>
      </section>
      <section class="card"><h3>최종 점수 <span class="hint">(감자 − 얼음, 낮을수록 좋아요)</span></h3>
        <div class="bl-rankwrap"><table class="bl-rank"><thead><tr><th>순위</th><th>이름</th><th>점수</th><th>감자 − 얼음</th><th>가져간 감자</th></tr></thead>
        <tbody>${rows}</tbody></table></div>
        <p class="hint">몰래 뺐던 감자: ${(g.removed || []).join(', ')}</p></section>`;
  }

  // ------------------------------------------------------------ 타이머
  function afterRender(S) {
    const g = S.game;
    local.turnAt = g.turn_left === null ? null : now() + g.turn_left * 1000;
    if (!local.ticker) local.ticker = setInterval(tickUI, 250);
    tickUI();
  }

  function tickUI() {
    const g = inGame();
    if (!g) { clearInterval(local.ticker); local.ticker = null; return; }
    const tl = document.getElementById('pt-turn');
    if (tl && local.turnAt !== null) {
      const s = Math.max(0, Math.ceil((local.turnAt - now()) / 1000));
      tl.textContent = `⏱ ${s}초`;
      tl.classList.toggle('low', s <= 5);
      if (s <= 0 && local.polled !== `${g.deck}:${g.pot}:${g.turn}`) { local.polled = `${g.deck}:${g.pot}:${g.turn}`; poll(); }
    }
  }

  /** 움직임: 얼음은 감자 위로 떨어지고, 가져간 감자는 그 사람 앞에 떨어진다 (fx.js) */
  function fx(g, old) {
    const l = g.last;
    if (!l) return [];
    const who = FX.who(l.pid);
    if (l.kind === 'take' && g.card !== old.card) {
      return [{ do: 'drop', at: `${who} [data-c="${l.card}"]` },
        { do: 'float', at: who, text: `🥔 ${l.card} 가져감${l.pot ? ` +🧊${l.pot}` : ''}`, tone: 'warn' },
        { do: 'flip', at: '.pt-potato.big', wait: 350 }];
    }
    if (l.kind !== 'take' && g.pot > old.pot) {
      return [{ do: 'drop', at: '.pt-icepile i:last-child' }, { do: 'pop', at: '.pt-pot b', wait: 400 },
        { do: 'float', at: who, text: '🧊 넘김', tone: 'info' }];
    }
    return [];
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
    actions: {
      'pt-pass': () => act('pass'),
      'pt-take': () => act('take'),
    },
  };
})();
