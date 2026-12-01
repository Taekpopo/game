'use strict';
/* 숫자 암호 — 화면 모듈 (공통 인터페이스는 app.js 맨 위 설명 참고) */
(function () {
  const ID = 'cipher';
  const state = { sel: null, val: null };   // sel: {pid, idx}
  const CN = { b: '검정', w: '흰색' };
  const rank = c => (c === 'b' ? 0 : 1);
  const label = v => (v === 'J' ? '조커' : String(v));

  function rulesHtml(lobby) {
    const sizes = gameMeta(ID).hand_sizes;
    return `
    <ol class="howto">
      <li>검정·흰색 <b>0~11</b> 숫자 타일 24개를 씁니다. (선택: 색깔별 <b>조커</b> 1개씩 추가)</li>
      <li>처음에 2~3명은 <b>${sizes[2]}개</b>, 4명은 <b>${sizes[4]}개</b>씩 받습니다. 타일은 항상 <b>작은 수 → 큰 수</b> 순서로 놓이고, 같은 수면 <b>검정이 왼쪽</b>입니다. 타일 색은 모두에게 보입니다.</li>
      <li>내 차례가 되면 남은 타일 더미에서 <b>원하는 색</b>을 하나 뽑습니다.</li>
      <li>상대의 숨은 타일 하나를 골라 숫자를 말합니다.
        <b class="good-t">맞히면</b> 그 타일이 공개되고, 한 번 더 추측하거나 멈출 수 있습니다(멈추면 뽑은 타일을 숨긴 채 내 줄에 넣음).
        <b class="evil-t">틀리면</b> 뽑은 타일을 <b>공개한 채</b> 내 줄에 넣고 차례가 끝납니다.</li>
      <li>더미가 비면 뽑지 않고 추측합니다. 이때 틀리면 내 숨은 타일 하나를 직접 골라 공개합니다.</li>
      <li>조커는 원하는 자리에 놓을 수 있고, 추측할 때 '조커'라고 말해야 맞습니다.</li>
      <li>타일이 모두 공개되면 탈락. <b>마지막까지 숨은 타일이 남은 사람</b>이 승리합니다.</li>
    </ol>`;
  }

  function renderSettings(S, host) {
    const lb = S.lobby;
    return `
      <label class="role-opt ${lb.jokers ? 'on' : ''} ${host ? '' : 'dis'}">
        <input type="checkbox" data-set="jokers" ${lb.jokers ? 'checked' : ''} ${host ? '' : 'disabled'}>
        <span class="chip neutral">조커 사용</span>
        <span class="rdesc">검정·흰색 조커를 1개씩 추가합니다. 조커는 아무 자리에나 놓을 수 있어 추리가 더 어려워집니다.</span>
      </label>
      <p class="hint">지금 인원 기준 1인당 시작 타일: <b>${lb.hand_size}개</b></p>`;
  }

  function myTurn(S) {
    const g = S.game;
    if (!g || !g.me) return false;
    if (g.phase === 'setup') return g.my_pending.length > 0;
    return g.turn === S.you && ['draw', 'guess', 'continue', 'reveal', 'place'].includes(g.phase);
  }

  /** 선택한 상대 타일에 들어갈 수 없는 값(이미 보이는 숫자, 순서상 불가능한 숫자)을 계산 */
  function possibleValues(g, sel) {
    const tile = g.hands[sel.pid][sel.idx];
    const c = tile.color;
    const seen = new Set();
    const all = [];
    Object.values(g.hands).forEach(h => h.forEach(t => all.push(t)));
    if (g.drawn) all.push(g.drawn);
    if (g.placing) all.push(g.placing);
    g.my_pending.forEach(t => all.push(t));
    all.forEach(t => { if (t.num !== undefined && t.color === c) seen.add(t.num); });

    const hand = g.hands[sel.pid];
    let lo = null, hi = null;   // 같은 줄에서 왼쪽/오른쪽에 보이는 가장 가까운 숫자 타일
    for (let i = sel.idx - 1; i >= 0; i--) if (hand[i].num !== undefined && hand[i].num !== 'J') { lo = hand[i]; break; }
    for (let i = sel.idx + 1; i < hand.length; i++) if (hand[i].num !== undefined && hand[i].num !== 'J') { hi = hand[i]; break; }
    const key = (n, col) => n * 2 + rank(col);
    const out = [];
    for (let v = 0; v <= g.max_num; v++) {
      let ok = !seen.has(v);
      if (ok && lo && key(v, c) <= key(lo.num, lo.color)) ok = false;
      if (ok && hi && key(v, c) >= key(hi.num, hi.color)) ok = false;
      out.push({ v, ok });
    }
    if (g.jokers) out.push({ v: 'J', ok: !seen.has('J') });
    return out;
  }

  function tileHtml(t, opts = {}) {
    const known = t.num !== undefined;
    const cls = ['tile', t.color, t.revealed ? 'open' : 'shut', opts.own && !t.revealed ? 'own' : '', opts.click ? 'click' : '', opts.sel ? 'sel' : '', opts.fresh ? 'fresh' : ''].join(' ');
    const attrs = opts.click ? `data-act="${opts.act}" data-pid="${esc(opts.pid)}" data-idx="${opts.idx}" role="button" tabindex="0"` : '';
    const title = `${CN[t.color]} ${known ? label(t.num) : '?'}${t.revealed ? ' (공개)' : (opts.own ? ' (숨김 — 나만 보임)' : '')}`;
    return `<div class="${cls}" ${attrs} title="${title}">
      <span class="tnum">${known ? (t.num === 'J' ? '−' : t.num) : '?'}</span>
      ${t.revealed ? '<span class="tmark">공개</span>' : (opts.own ? '<span class="tmark">숨김</span>' : '')}
    </div>`;
  }

  function renderGame(S) {
    const g = S.game;
    const you = S.you;
    const meIn = !!g.me;
    const mine = g.turn === you;
    const ended = g.phase === 'end';
    if (!(mine && (g.phase === 'guess' || g.phase === 'reveal'))) { state.sel = null; state.val = null; }
    if (state.sel && g.hands[state.sel.pid] && g.hands[state.sel.pid][state.sel.idx] && g.hands[state.sel.pid][state.sel.idx].revealed) {
      state.sel = null; state.val = null;
    }

    // --- 안내 + 행동 ---
    let title = '', sub = '', actions = '';
    const cur = nameOf(g.turn);
    switch (g.phase) {
      case 'setup':
        if (g.my_pending.length) {
          title = '조커 자리 정하기';
          sub = '시작할 때 조커를 받았습니다. 아래 <b>내 줄</b>에서 조커를 놓을 자리(▼)를 누르세요.';
        } else {
          title = '조커 자리를 정하는 중…';
          sub = Object.keys(g.pending).map(nameOf).join(', ') + '님이 조커 자리를 정하고 있습니다.';
        }
        break;
      case 'draw':
        if (mine) {
          title = '타일을 뽑으세요';
          sub = '원하는 색을 골라 하나 뽑습니다. 뽑은 타일은 나만 볼 수 있습니다.';
          actions = ['b', 'w'].map(c => `<button class="tilebtn ${c}" data-act="ci-draw" data-color="${c}" ${g.pool[c] ? '' : 'disabled'}>${CN[c]} 뽑기 <small>(${g.pool[c]})</small></button>`).join('');
        } else {
          title = `${cur}님이 타일을 뽑는 중`;
        }
        break;
      case 'guess':
        if (mine) {
          title = g.streak ? `정답 ${g.streak}개째! 다음 추측` : '추측하기';
          if (!state.sel) {
            sub = '아래에서 상대의 <b>숨은 타일(?)</b>을 하나 고르세요.';
          } else {
            const t = g.hands[state.sel.pid][state.sel.idx];
            sub = `${nameOf(state.sel.pid)}님의 ${state.sel.idx + 1}번째 <b>${CN[t.color]}</b> 타일은 몇일까요?`;
            const pad = possibleValues(g, state.sel).map(({ v, ok }) =>
              `<button class="numbtn ${state.val === v ? 'chosen' : ''}" data-act="ci-val" data-v="${v}" ${ok ? '' : 'aria-disabled="true" disabled title="이미 보이거나 순서상 불가능한 숫자"'}>${v === 'J' ? '조커' : v}</button>`).join('');
            actions = `<div class="numpad">${pad}</div>
              <button class="primary big" data-act="ci-guess" ${state.val === null ? 'disabled' : ''}>${state.val === null ? '숫자를 고르세요' : `"${label(state.val)}"(이)라고 말하기`}</button>
              <span class="hint">흐리게 표시된 숫자는 이미 보이거나 순서상 들어갈 수 없는 숫자입니다.</span>`;
          }
          if (g.drawn) sub += '<div class="hint">틀리면 뽑은 타일이 모두에게 공개됩니다.</div>';
        } else {
          title = `${cur}님이 추측하는 중`;
        }
        break;
      case 'continue':
        if (mine) {
          title = '정답! 계속할까요?';
          sub = g.drawn ? '한 번 더 추측할 수 있습니다. 하지만 틀리면 뽑은 타일이 공개됩니다. 멈추면 뽑은 타일을 숨긴 채 내 줄에 넣습니다.'
                        : '한 번 더 추측할 수 있습니다. 하지만 틀리면 내 타일 하나를 공개해야 합니다.';
          actions = `<button class="vote yes" data-act="ci-decide" data-again="1">한 번 더 추측</button>
                     <button class="vote no" data-act="ci-decide" data-again="0">그만하기</button>`;
        } else {
          title = `${cur}님이 맞혔습니다! 계속할지 고르는 중`;
        }
        break;
      case 'reveal':
        if (mine) {
          title = '틀렸습니다 — 내 타일 하나 공개';
          sub = '남은 타일이 없어서 내 숨은 타일 중 하나를 직접 골라 공개해야 합니다. 아래 <b>내 줄</b>에서 고르세요.';
          if (state.sel) actions = `<button class="danger big" data-act="ci-reveal">${state.sel.idx + 1}번째 타일 공개하기</button>`;
        } else {
          title = `${cur}님이 자기 타일 하나를 공개하는 중`;
        }
        break;
      case 'place':
        if (mine) {
          title = '조커 자리 정하기';
          sub = `뽑은 조커를 ${g.placing && g.placing.revealed ? '<b>공개한 채</b>' : '숨긴 채'} 내 줄에 넣습니다. 아래 <b>내 줄</b>에서 자리(▼)를 누르세요.`;
        } else {
          title = `${cur}님이 조커 자리를 정하는 중`;
        }
        break;
      case 'end':
        title = g.winner === you ? '승리했습니다! 🏆' : `${nameOf(g.winner)}님 승리!`;
        sub = esc(g.reason) + ' 모든 타일이 공개되었습니다.';
        actions = endActions();
        break;
    }
    const turn = myTurn(S);
    const banner = `
      <section class="card phase ${ended ? 'end good' : ''} ${turn ? 'mine' : ''}">
        ${turn ? '<div class="yourturn">내 차례</div>' : ''}
        <h2>${title}</h2>
        ${sub ? `<div class="sub">${sub}</div>` : ''}
        ${actions ? `<div class="actions">${actions}</div>` : ''}
      </section>`;

    // --- 더미 & 최근 추측 ---
    let lg = '';
    if (g.last_guess) {
      const r = g.last_guess;
      lg = `<div class="recent"><b>최근 추측</b> · ${nameOf(r.by)} → ${nameOf(r.target)}님의 ${r.idx + 1}번째(${CN[r.color]}) 타일은 "${label(r.value)}"?
        <span class="${r.correct ? 'good-t' : 'evil-t'}">${r.correct ? '정답' : '틀림'}</span></div>`;
    }
    const info = `
      <section class="card poolbar">
        <div class="pool"><span class="hint">남은 타일</span>
          <span class="minitile b">${g.pool.b}</span><span class="minitile w">${g.pool.w}</span>
          ${g.jokers ? '<span class="tag">조커 포함</span>' : ''}
        </div>
        ${lg}
      </section>`;

    // --- 플레이어 줄 ---
    const rows = g.order.map(pid => {
      const hand = g.hands[pid];
      const isMe = pid === you;
      const out = g.out.includes(pid);
      const hidden = hand.filter(t => !t.revealed).length;
      const tags = [];
      if (pid === g.turn && !ended) tags.push('<span class="tag lead">차례</span>');
      if (isMe) tags.push('<span class="tag me">나</span>');
      if (out) tags.push('<span class="tag evilk">탈락</span>');
      if (ended && pid === g.winner) tags.push('<span class="tag goodk">승리</span>');
      if (g.phase === 'setup' && g.pending[pid]) tags.push('<span class="tag wait">조커 배치 중</span>');

      const canGuess = mine && meIn && g.phase === 'guess' && !isMe && !out;
      const canReveal = mine && g.phase === 'reveal' && isMe;
      const placing = isMe && ((g.phase === 'setup' && g.my_pending.length) || (g.phase === 'place' && mine));
      const fresh = g.last_guess && g.last_guess.target === pid && g.last_guess.correct ? g.last_guess.idx : -1;

      const slot = i => `<button class="slot" data-act="ci-slot" data-slot="${i}" title="여기에 조커 놓기">▼</button>`;
      let tiles = '';
      hand.forEach((t, i) => {
        if (placing) tiles += slot(i);
        const click = (canGuess && !t.revealed) || (canReveal && !t.revealed);
        const sel = state.sel && state.sel.pid === pid && state.sel.idx === i;
        tiles += tileHtml(t, { own: isMe, click, sel, pid, idx: i, act: canReveal ? 'ci-pick-own' : 'ci-pick', fresh: i === fresh });
      });
      if (placing) tiles += slot(hand.length);

      let extra = '';
      if (pid === g.turn && g.drawn && !ended) {
        extra = `<div class="drawn"><span class="hint">뽑은 타일</span>${tileHtml(g.drawn, { own: isMe })}</div>`;
      }
      if (placing) {
        const pt = g.phase === 'setup' ? g.my_pending[0] : g.placing;
        if (pt) extra = `<div class="drawn"><span class="hint">놓을 조커</span>${tileHtml(pt, { own: true })}</div>`;
      } else if (pid === g.turn && g.phase === 'place' && g.placing) {
        extra = `<div class="drawn"><span class="hint">놓을 조커</span>${tileHtml(g.placing, { own: false })}</div>`;
      }

      return `<div class="crow ${isMe ? 'me' : ''} ${out ? 'out' : ''} ${pid === g.turn && !ended ? 'turn' : ''}">
        <div class="crow-head"><span class="dot ${isOnline(pid) ? '' : 'offd'}"></span><b>${nameOf(pid)}</b> ${tags.join('')}
          <span class="hint right">숨은 타일 ${hidden}개</span></div>
        <div class="tiles">${tiles || '<span class="hint">타일 없음</span>'}${extra}</div>
      </div>`;
    }).join('');

    const legend = '<p class="hint">내 타일의 숫자는 나만 볼 수 있습니다(“숨김”). “공개” 표시가 있는 타일은 모두가 볼 수 있습니다.</p>';
    return banner + info + `<section class="card"><h3>플레이어</h3><div class="crows">${rows}</div>${legend}</section>`;
  }

  window.GAMES = window.GAMES || {};
  window.GAMES[ID] = {
    state,
    rulesHtml,
    renderSettings,
    renderGame,
    myTurn,
    reset() { state.sel = null; state.val = null; },
    actions: {
      'ci-draw': b => act('draw', { color: b.dataset.color }),
      'ci-pick': el => {
        const pid = el.dataset.pid, idx = Number(el.dataset.idx);
        const same = state.sel && state.sel.pid === pid && state.sel.idx === idx;
        state.sel = same ? null : { pid, idx };
        state.val = null;
        render(true);
      },
      'ci-pick-own': el => {
        const idx = Number(el.dataset.idx);
        state.sel = state.sel && state.sel.idx === idx ? null : { pid: S.you, idx };
        render(true);
      },
      'ci-val': b => { state.val = b.dataset.v === 'J' ? 'J' : Number(b.dataset.v); render(true); },
      'ci-guess': () => {
        const { pid, idx } = state.sel;
        const value = state.val;
        state.sel = null; state.val = null;
        return act('guess', { target: pid, idx, value });
      },
      'ci-decide': b => act('decide', { again: b.dataset.again === '1' }),
      'ci-reveal': () => { const idx = state.sel.idx; state.sel = null; return act('reveal', { idx }); },
      'ci-slot': b => act('place', { slot: Number(b.dataset.slot) }),
    },
  };
})();
