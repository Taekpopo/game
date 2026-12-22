'use strict';
/* 짝꿍 그림 — 화면 모듈 (공통 인터페이스는 app.js 맨 위 설명 참고) */
(function () {
  const ID = 'spot';
  const local = {
    gid: '', vkey: '', seenAt: 0,      // 지금 보이는 카드 화면과 그 화면이 나타난 시각
    sent: -1,                          // 정답을 보낸 seq (같은 화면에서 두 번 보내지 않게)
    freezeUntil: 0, startAt: null, pauseAt: null, polled: '', ticker: null,
  };
  const meta = () => gameMeta(ID);
  const clock = () => performance.now();
  const inGame = () => S && S.game_type === ID && S.game;
  const sec = ms => (ms / 1000).toFixed(2) + '초';
  const sym = i => meta().symbols[i];

  function rulesHtml() {
    return `
    <ol class="howto">
      <li>카드마다 그림이 <b>8개</b> 있어요. 어떤 카드 두 장을 골라도 <b>똑같은 그림은 딱 하나</b>입니다. (크기와 방향은 달라요)</li>
      <li>가운데 카드와 내 카드를 보고, 둘에 똑같이 있는 <b>짝꿍 그림</b>을 찾아 누르세요. 어느 카드에서 눌러도 돼요.</li>
      <li><b>모으기:</b> 맞히면 가운데 카드를 가져와 내 카드 위에 올려요. 이제 그 카드가 내 카드! 가운데 더미가 다 떨어지면 끝, <b>많이 모은 사람</b>이 이깁니다.</li>
      <li><b>털어내기:</b> 카드를 똑같이 나눠 갖고 시작해요. 맞히면 내 카드를 가운데에 내려놓아요. <b>가장 먼저 다 털어낸 사람</b>이 이깁니다.</li>
      <li>틀린 그림을 누르면 <b>2초 동안 쉬어야</b> 해요. 아무거나 막 누르면 손해!</li>
      <li>각자 화면에 카드가 나타난 순간부터 누를 때까지의 <b>반응 시간</b>으로 판정해서, 인터넷이 느려도 불리하지 않아요. 혼자서도 기록 도전으로 할 수 있어요.</li>
    </ol>`;
  }

  function renderSettings(S, host) {
    const lb = S.lobby, m = meta();
    const dis = host ? '' : 'disabled';
    const opts = (list, cur) => list.map(([v, t]) => `<option value="${v}" ${String(v) === String(cur) ? 'selected' : ''}>${esc(t)}</option>`).join('');
    const howMode = lb.mode === 'tower'
      ? `각자 1장으로 시작하고 가운데 ${lb.center}장을 서로 가져가요. 많이 모은 사람이 이겨요.`
      : `1인당 ${lb.each}장씩 나눠 갖고 가운데 ${lb.center}장으로 시작해요. 먼저 다 털어낸 사람이 이겨요.`;
    return `
      <div class="rl-set">
        <label><span>방식</span><select data-set="mode" ${dis}>${opts(m.modes.map(x => [x.id, x.name]), lb.mode)}</select></label>
        <label><span>카드 수</span><select data-set="cards" ${dis}>${opts(m.cards.map(v => [v, v === 57 ? `${v}장 (전부)` : `${v}장`]), lb.cards)}</select></label>
      </div>
      <p class="hint">${howMode} 카드가 많을수록 오래 걸려요.</p>`;
  }

  function myTurn(S) {
    const g = S.game;
    return !!(g && g.phase === 'play' && g.me && g.piles[S.you].count && !g.hidden);
  }

  function pollMs() { return 1000; }   // 바뀐 내용은 서버가 즉시 보내 준다. 남은 시간은 내 시계로 센다

  function renderKey(S) {
    const g = S.game;
    return {
      gid: g.gid, phase: g.phase, seq: g.seq, hidden: g.hidden, judge: g.judge, last: g.last && g.last.id,
      counts: g.order.map(p => g.piles[p].count), you: S.you, host: S.host, on: g.order.map(p => !!isOnline(p)),
      ranking: g.ranking, w: Math.round(window.innerWidth / 40), h: Math.round(window.innerHeight / 40),
    };
  }

  // ------------------------------------------------------------ 카드 그리기
  function rand(seed) {             // 카드마다 같은 배치가 나오도록 씨앗값 난수
    let a = seed >>> 0;
    return () => {
      a = (a + 0x6D2B79F5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  const hash = s => [...String(s)].reduce((h, c) => (Math.imul(h, 31) + c.charCodeAt(0)) >>> 0, 7);

  function cardSize() {
    const narrow = window.innerWidth <= 640;
    if (narrow) return Math.max(170, Math.min(window.innerWidth - 64, Math.floor((window.innerHeight - 290) / 2), 330));
    const box = document.querySelector('main') || document.body;
    const w = Math.min(box.clientWidth || 800, 760);
    return Math.max(180, Math.min(300, Math.floor((w - 90) / 2)));
  }

  function cardHtml(g, card, opts = {}) {
    if (!card) return `<div class="sp-card empty" style="--s:${opts.size}px"><span class="hint">${opts.emptyText || '카드 없음'}</span></div>`;
    const S0 = opts.size;
    const r = rand(hash(`${g.gid}:${card.id}`));
    const turn = r() * 360;
    const syms = card.s.map((id, i) => {
      let x = 50, y = 50, base = 0.2;
      if (i > 0) {
        const a = (turn + (i - 1) * 360 / 7 + (r() - 0.5) * 16) * Math.PI / 180;
        const rad = 31 + r() * 5;
        x = 50 + rad * Math.cos(a);
        y = 50 + rad * Math.sin(a);
        base = 0.165;
      }
      const scale = 0.72 + r() * 0.55;
      const rot = Math.round((r() - 0.5) * 160);
      const fs = Math.round(S0 * base * scale);
      const cls = ['sp-sym', opts.hot === id ? 'hot' : ''].join(' ');
      return `<span class="${cls}" ${opts.live ? `data-sym="${id}"` : ''} title="${esc(sym(id).name)}"
        style="left:${x.toFixed(1)}%;top:${y.toFixed(1)}%;font-size:${fs}px;transform:translate(-50%,-50%) rotate(${rot}deg)">${sym(id).e}</span>`;
    }).join('');
    return `<div class="sp-card ${opts.live ? 'live' : ''} ${opts.cls || ''}" ${opts.idAttr ? `id="${opts.idAttr}"` : ''} style="--s:${S0}px">${syms}</div>`;
  }

  // ------------------------------------------------------------ 화면
  function renderGame(S) {
    const g = S.game;
    if (g.gid !== local.gid) { local.gid = g.gid; local.vkey = ''; local.sent = -1; local.freezeUntil = 0; }
    return g.phase === 'end' ? renderEnd(S) : renderPlay(S);
  }

  function countLabel(g, p) {
    const c = g.piles[p].count;
    return g.mode === 'tower' ? `${c}장 모음` : (c ? `${c}장 남음` : '다 털어냄!');
  }

  function playersHtml(g, S) {
    const hits = g.judge ? g.judge.hits : [];
    return g.order.map(p => `<span class="sp-pl ${p === S.you ? 'me' : ''} ${hits.includes(p) ? 'hit' : ''}" data-p="${esc(p)}">
        <span class="dot ${isOnline(p) ? '' : 'offd'}"></span>${esc(nameOf(p))}
        <b>${countLabel(g, p)}</b>${hits.includes(p) ? ' 👀' : ''}</span>`).join('');
  }

  function flashHtml(g, size) {
    const r = g.last;
    if (!r) return '';
    const others = r.others.map(o => `${esc(nameOf(o.pid))} ${sec(o.rt)}`).join(' · ');
    const s = sym(r.sym);
    const what = g.mode === 'tower' ? '가운데 카드를 가져가요' : '카드 한 장을 털어냈어요';
    return `<div class="sp-flash">
      <div class="sp-fl-t">${r.by === S.you ? '내가 찾았다! 🎉' : `${esc(nameOf(r.by))}님이 찾았어요!`}</div>
      <div class="sp-fl-s"><span class="sp-fl-e">${s.e}</span> <b>${esc(s.name)}</b> · ${sec(r.rt)} · ${what}
        ${others ? `<br><small>아깝다: ${others}</small>` : ''}</div>
      <div class="sp-fl-cards">${r.cards.map(c => cardHtml(g, c, { size, hot: r.sym, cls: 'mini' })).join('')}</div>
    </div>`;
  }

  function renderPlay(S) {
    const g = S.game, you = S.you;
    const size = cardSize();
    const me = g.me && g.piles[you];
    let title, sub = '';
    if (g.phase === 'ready') {
      title = '곧 시작합니다';
      sub = '가운데 카드와 내 카드에서 <b>똑같은 그림</b>을 찾아 누르세요!';
    } else if (g.hidden) {
      title = g.last && g.last.by === you ? '정답! 🎉' : '정답이 나왔어요';
      sub = '다음 카드가 곧 나와요…';
    } else if (g.judge) {
      title = `👀 ${g.judge.hits.map(p => esc(nameOf(p))).join(', ')}님이 찾았어요!`;
      sub = '판정 중… 더 빨리 찾은 사람이 있을까요?';
    } else if (me && !me.count) {
      title = '카드를 다 털어냈어요!';
      sub = '다른 사람이 끝날 때까지 구경하세요.';
    } else {
      title = '짝꿍 그림을 찾으세요!';
      sub = '가운데 카드와 내 카드에 <b>똑같이 있는 그림</b>을 누르세요. 틀리면 2초 쉬어요.';
    }

    let stage;
    if (g.phase === 'ready') {
      stage = '<div class="sp-count" id="sp-count"></div>';
    } else if (g.hidden) {
      stage = flashHtml(g, Math.round(size * 0.62));
    } else {
      const centerLabel = g.mode === 'tower' ? `가운데 · 남은 ${g.center.left}장` : `가운데 · ${g.center.left}장`;
      const myLabel = me ? `내 카드 · ${countLabel(g, you)}` : '';
      stage = `
        <div class="sp-slot"><div class="sp-lab">${centerLabel}</div>
          ${cardHtml(g, g.center.card, { size, live: !!me, cls: 'center' })}</div>
        ${me ? `<div class="sp-slot mine"><div class="sp-lab">${myLabel}</div>
          <div class="sp-mywrap" id="sp-mine">
            ${cardHtml(g, g.piles[you].top, { size, live: true, emptyText: '다 털어냈어요!' })}
            <div class="sp-freeze" id="sp-freeze" hidden></div>
          </div></div>` : ''}`;
    }
    return `
      <section class="card phase sp-main ${myTurn(S) ? 'mine' : ''}">
        <div class="sp-head">
          <span class="sp-mode">${g.mode === 'tower' ? '모으기' : '털어내기'}</span>
          <span class="hint">카드 ${g.total}장</span>
        </div>
        <h2>${title}</h2>
        <div class="sub sp-sub">${sub}</div>
        <div class="sp-stage" id="sp-stage">${stage}</div>
        <div class="sp-players">${playersHtml(g, S)}</div>
      </section>`;
  }

  function renderEnd(S) {
    const g = S.game, you = S.you;
    const win = g.winners;
    const both = win.length > 1;
    const solo = g.n === 1;
    const title = solo ? '기록 도전 끝! 🎉'
      : win.includes(you) ? (both ? '공동 1등! 🏆' : '승리했습니다! 🏆')
        : `${win.map(p => esc(nameOf(p))).join(', ')}님 ${both ? '공동 1등' : '승리'}!`;
    const rows = g.ranking.map(r => {
      const st = g.stats[r.pid];
      const avg = st.wins ? sec(st.sum / st.wins) : '-';
      return `<tr class="${r.pid === you ? 'me' : ''}">
        <td><b>${r.place}위</b></td><td>${esc(nameOf(r.pid))}</td>
        <td>${g.mode === 'tower' ? `${r.cards}장` : (r.cards ? `${r.cards}장 남음` : '다 털어냄')}</td>
        <td>${st.wins}</td><td>${st.wrong}</td><td>${avg}</td><td>${st.best === null ? '-' : sec(st.best)}</td></tr>`;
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
          <thead><tr><th>순위</th><th>이름</th><th>카드</th><th title="찾은 횟수">정답</th><th title="틀린 그림을 누른 횟수">실수</th><th>평균</th><th>최고</th></tr></thead>
          <tbody>${rows}</tbody></table></div>
        ${quick ? `<p class="hint">⚡ 가장 빠른 눈: <b>${esc(nameOf(quick))}</b> (${sec(g.stats[quick].best)})</p>` : ''}
      </section>
      ${g.last ? `<section class="card"><h3>마지막 카드</h3>${flashHtml(g, Math.min(200, cardSize()))}</section>` : ''}`;
  }

  // ------------------------------------------------------------ 매 폴링마다 / 0.1초마다
  function afterRender(S, full) {
    const g = S.game;
    const t = clock();
    const key = `${g.gid}:${g.seq}:${g.hidden ? 0 : 1}`;
    if (key !== local.vkey) { local.vkey = key; local.seenAt = t; }   // 카드가 내 화면에 나타난 순간
    local.startAt = g.starts_in === null ? null : t + g.starts_in * 1000;
    local.pauseAt = g.pause_in === null ? null : t + g.pause_in * 1000;
    if (g.frozen_in !== null) local.freezeUntil = Math.max(local.freezeUntil, t + g.frozen_in * 1000);
    if (!full) {
      const pl = document.querySelector('.sp-players');
      if (pl) pl.innerHTML = playersHtml(g, S);
    }
    // 휴대폰: 게임이 시작되면 카드 두 장이 한 화면에 들어오게 게임 영역을 맨 위로
    if (g.phase !== 'end' && local.scrolled !== g.gid && window.innerWidth <= 640) {
      local.scrolled = g.gid;
      const box = document.querySelector('.sp-main');
      if (box) box.scrollIntoView({ block: 'start' });
    }
    if (!local.ticker) local.ticker = setInterval(tickUI, 100);
    tickUI();
  }

  function tickUI() {
    const g = inGame();
    if (!g) { clearInterval(local.ticker); local.ticker = null; return; }
    const t = clock();
    const wake = id => { if (local.polled !== id) { local.polled = id; poll(); } };
    const cnt = document.getElementById('sp-count');
    if (cnt && local.startAt !== null) {
      const s = Math.ceil((local.startAt - t) / 1000);
      cnt.textContent = s > 0 ? s : '시작!';
      if (s <= 0) wake(`${g.gid}:start`);
    }
    if (local.pauseAt !== null && t >= local.pauseAt) wake(`${g.gid}:${g.seq}:pause`);
    const fz = document.getElementById('sp-freeze');
    if (fz) {
      const left = local.freezeUntil - t;
      fz.hidden = left <= 0;
      if (left > 0) fz.textContent = `땡! ${(left / 1000).toFixed(1)}초 쉬기`;
      const mine = document.getElementById('sp-mine');
      if (mine) mine.classList.toggle('frozen', left > 0);
    }
  }

  // ------------------------------------------------------------ 누르기
  function press(el) {
    const g = inGame();
    if (!g || g.phase !== 'play' || g.hidden || !g.me || !g.piles[S.you].count) return;
    const t = clock();
    const id = Number(el.dataset.sym);
    if (t < local.freezeUntil) return;
    if (local.sent === g.seq) return;
    const mine = g.piles[S.you].top, mid = g.center.card;
    if (!mine || !mid) return;
    const ok = mine.s.includes(id) && mid.s.includes(id);
    const rt = Math.max(0, Math.round(t - local.seenAt));
    if (ok) {
      local.sent = g.seq;
      document.querySelectorAll(`#sp-stage [data-sym="${id}"]`).forEach(x => x.classList.add('hot'));
    } else {
      local.freezeUntil = t + meta().freeze * 1000;
      el.classList.remove('miss'); void el.offsetWidth; el.classList.add('miss');
      tickUI();
    }
    act('claim', { seq: g.seq, sym: id, rt });
  }

  // 누르는 순간(pointerdown) 바로 보낸다. click은 손을 뗄 때라 늦다.
  document.addEventListener('pointerdown', e => {
    if (!inGame()) return;
    const el = e.target.closest && e.target.closest('.sp-card.live [data-sym]');
    if (!el) return;
    e.preventDefault();
    press(el);
  });

  let resizeT = null;
  window.addEventListener('resize', () => {
    clearTimeout(resizeT);
    resizeT = setTimeout(() => { if (inGame()) render(true); }, 150);
  });

  /** 움직임: 찾은 순간에만. 문제 카드는 보이는 시간이 달라지지 않게 그대로 둔다 (fx.js) */
  function fx(g, old) {
    if (!g.last || (old.last && old.last.id === g.last.id)) return [];
    return [{ do: 'pop', at: '.sp-fl-t' }, { do: 'pop', at: '.sp-fl-cards .sp-card', gap: 120 }, { do: 'glow', at: FX.who(g.last.by), tone: 'ok' }];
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
    pollMs,
    reset() { local.gid = ''; local.vkey = ''; local.sent = -1; local.freezeUntil = 0; },
    actions: {},
  };
})();
