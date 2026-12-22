'use strict';
/* 유령 탈출 — 화면 모듈 (공통 인터페이스는 app.js 맨 위 설명 참고) */
(function () {
  const ID = 'ghost';
  const local = { gid: '', layout: null, pick: -1, sel: null };   // layout: 내 쪽 8칸의 착한(true)/나쁜(false)

  function rulesHtml() {
    return `
    <ol class="howto">
      <li><b>2명</b>이 하는 게임입니다. 각자 <b class="good-t">착한 유령 4마리</b>와 <b class="evil-t">나쁜 유령 4마리</b>를 갖고 6×6 판에서 겨룹니다.</li>
      <li>내 유령의 정체는 <b>나만</b> 볼 수 있어요. 상대 눈에는 모두 똑같은 유령으로 보입니다.</li>
      <li><b>배치:</b> 내 쪽 두 줄의 가운데 8칸에 유령을 원하는 대로 놓습니다. 둘 다 준비를 마치면 시작해요. (먼저 두는 사람은 무작위)</li>
      <li><b>내 차례:</b> 내 유령 하나를 위·아래·왼쪽·오른쪽으로 <b>한 칸</b> 움직입니다. 상대 유령이 있는 칸으로 가면 그 유령을 <b>잡아요</b>. 잡힌 유령의 정체는 모두에게 공개됩니다.</li>
      <li><b>출구:</b> 상대 쪽 맨 끝 줄의 <b>양쪽 모서리 칸</b>이 내 출구예요. 내 착한 유령이 출구에 있으면, 다음 내 차례에 움직이는 대신 <b>탈출</b>시킬 수 있습니다. 나쁜 유령은 탈출할 수 없어요.</li>
      <li><b>이기는 방법</b> (셋 중 하나)
        <ul>
          <li>상대의 <b class="good-t">착한 유령 4마리</b>를 모두 잡기</li>
          <li>내 <b class="evil-t">나쁜 유령 4마리</b>가 모두 잡히기 — 나쁜 유령을 착한 척 들이밀어 일부러 잡히게 하세요!</li>
          <li>내 착한 유령 하나를 출구로 <b>탈출</b>시키기</li>
        </ul></li>
      <li>그러니까 아무거나 잡으면 안 돼요. 상대가 일부러 내미는 유령은 나쁜 유령일지도 몰라요.</li>
    </ol>`;
  }

  function renderSettings(S) {
    const n = S.players.length;
    return `<p class="hint">설정할 것이 없어요. ${n < 2 ? '친구 한 명을 초대하면 시작할 수 있어요.' : '두 명이 모였어요. 시작하세요!'}
      먼저 두는 사람은 무작위로 정해집니다.</p>`;
  }

  function myTurn(S) {
    const g = S.game;
    if (!g || !g.me) return false;
    if (g.phase === 'setup') return !g.ready[S.you];
    return g.phase === 'play' && g.turn === S.you;
  }

  // ------------------------------------------------------------ 그림
  function ghostSvg(kind) {
    // kind: good | bad | unk
    const face = kind === 'good'
      ? '<circle cx="15" cy="19" r="2.6"/><circle cx="25" cy="19" r="2.6"/><path d="M15.5 25 q4.5 4 9 0" fill="none" stroke-width="2" stroke-linecap="round"/>'
      : kind === 'bad'
        ? '<path d="M11.5 14.5 l6 3 M28.5 14.5 l-6 3" stroke-width="2.2" stroke-linecap="round"/><circle cx="15.5" cy="20" r="2.4"/><circle cx="24.5" cy="20" r="2.4"/><path d="M15 27 q5 -3.5 10 0" fill="none" stroke-width="2" stroke-linecap="round"/>'
        : '<circle cx="15" cy="19" r="2.6"/><circle cx="25" cy="19" r="2.6"/><ellipse cx="20" cy="26" rx="2.2" ry="1.6"/>';
    return `<svg class="gh-svg ${kind}" viewBox="0 0 40 40" aria-hidden="true">
      <path class="gh-body" d="M7 36 V19 a13 13 0 0 1 26 0 V36 l-4.3 -3.2 -4.4 3.2 -4.3 -3.2 -4.3 3.2 -4.4 -3.2 z"/>
      <g class="gh-face">${face}</g></svg>`;
  }
  const kindOf = p => (p.good === undefined ? 'unk' : p.good ? 'good' : 'bad');
  const KIND_NAME = { good: '착한 유령', bad: '나쁜 유령', unk: '정체를 모르는 유령' };

  /** 화면 좌표 ↔ 판 좌표: 위쪽(side 1) 사람은 판을 180° 돌려서 내 쪽이 아래 */
  function flip(g, S) { return g.me ? g.side[S.you] === 1 : false; }
  const same = (a, b) => a && b && a[0] === b[0] && a[1] === b[1];

  function setupLayout(g, S) {
    const key = `${S.room}:${g.order.join(',')}:${g.log[0]}`;
    if (local.gid !== key || !local.layout) {
      local.gid = key;
      local.pick = -1;
      local.sel = null;
      local.layout = shuffled();
    }
    if (g.phase === 'setup' && g.me && g.ready[S.you]) {
      // 이미 낸 배치를 그대로 가져와서 '다시 고치기' 때 이어서 고칠 수 있게
      const at = {};
      g.board.forEach(p => { if (p.owner === S.you) at[`${p.r},${p.c}`] = p.good; });
      local.layout = g.home[S.you].map(([r, c]) => !!at[`${r},${c}`]);
    }
  }
  function shuffled() {
    const a = [true, true, true, true, false, false, false, false];
    for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; }
    return a;
  }

  function boardHtml(g, S) {
    const N = gameMeta(ID).size;
    const fl = flip(g, S);
    const you = S.you;
    const me = g.me;
    const opp = me ? g.order.find(p => p !== you) : null;
    const pieceAt = {};
    g.board.forEach(p => { pieceAt[`${p.r},${p.c}`] = p; });

    const setupMine = g.phase === 'setup' && me && !g.ready[you];
    const home = me ? g.home[you] : [];
    const homeIdx = {};
    home.forEach(([r, c], i) => { homeIdx[`${r},${c}`] = i; });

    const myTurnNow = g.phase === 'play' && me && g.turn === you;
    const sel = myTurnNow ? local.sel : null;
    const targets = new Set();
    if (sel) {
      [[-1, 0], [1, 0], [0, -1], [0, 1]].forEach(([dr, dc]) => {
        const r = sel[0] + dr, c = sel[1] + dc;
        if (r < 0 || c < 0 || r >= N || c >= N) return;
        const q = pieceAt[`${r},${c}`];
        if (!q || q.owner !== you) targets.add(`${r},${c}`);
      });
    }
    const myExits = me ? g.exits[you].map(x => x.join(',')) : [];
    const oppExits = opp ? g.exits[opp].map(x => x.join(',')) : [];
    const lastFrom = g.last && g.last.from ? g.last.from.join(',') : '';
    const lastTo = g.last && g.last.to ? g.last.to.join(',') : '';

    let cells = '';
    for (let vr = 0; vr < N; vr++) {
      for (let vc = 0; vc < N; vc++) {
        const r = fl ? N - 1 - vr : vr, c = fl ? N - 1 - vc : vc;
        const k = `${r},${c}`;
        const cls = ['gh-cell', (vr + vc) % 2 ? 'alt' : ''];
        let label = '';
        if (myExits.includes(k)) { cls.push('exit-mine'); label = '<span class="gh-exit">내 출구</span>'; }
        else if (oppExits.includes(k)) { cls.push('exit-opp'); label = '<span class="gh-exit">상대 출구</span>'; }
        if (!me) {
          const owner = g.order.find(p => g.exits[p].some(x => x.join(',') === k));
          if (owner) { cls.push('exit-opp'); label = `<span class="gh-exit">${esc(nameOf(owner))} 출구</span>`; }
        }
        if (k === lastFrom) cls.push('last-from');
        if (k === lastTo) cls.push('last-to');
        let inner = '';
        let attrs = '';
        let p = pieceAt[k];
        if (setupMine && k in homeIdx) {
          const good = local.layout[homeIdx[k]];
          p = { owner: you, good };
          cls.push('setup');
          if (local.pick === homeIdx[k]) cls.push('picked');
          attrs = `data-act="gh-swap" data-i="${homeIdx[k]}" role="button" tabindex="0"`;
        }
        if (p) {
          const kind = kindOf(p);
          const own = p.owner === you;
          const whose = own ? '내 ' : `${nameOf(p.owner)}님의 `;
          inner = `<div class="gh-piece ${own ? 'own' : 'foe'} ${kind}" title="${esc(whose + KIND_NAME[kind])}">${ghostSvg(kind)}</div>`;
          if (myTurnNow && own) {
            attrs = `data-act="gh-sel" data-r="${r}" data-c="${c}" role="button" tabindex="0"`;
            cls.push('can');
            if (same(sel, [r, c])) cls.push('sel');
          }
        }
        if (targets.has(k)) {
          cls.push(p ? 'target catch' : 'target');
          attrs = `data-act="gh-move" data-r="${r}" data-c="${c}" role="button" tabindex="0" title="${p ? '여기로 가서 잡기' : '여기로 움직이기'}"`;
        }
        cells += `<div class="${cls.join(' ')}" ${attrs}>${label}${inner}${targets.has(k) && !p ? '<span class="gh-dot"></span>' : ''}</div>`;
      }
    }
    return `<div class="gh-board" style="--n:${N}">${cells}</div>`;
  }

  function trayHtml(g, pid, you) {
    // pid가 잃은 유령(잡힌 것) 목록
    const list = g.out[pid] || [];
    const caught = list.filter(x => x.how === 'caught');
    const icons = caught.map(x => `<span class="gh-mini" title="${x.good ? '착한' : '나쁜'} 유령">${ghostSvg(x.good ? 'good' : 'bad')}</span>`).join('');
    const lost = g.lost[pid];
    const who = pid === you ? '내가 잃은 유령' : `${esc(nameOf(pid))}님이 잃은 유령`;
    return `<div class="gh-tray ${pid === you ? 'me' : ''}" data-p="${esc(pid)}">
      <div class="gh-tray-head"><span class="dot ${isOnline(pid) ? '' : 'offd'}"></span><b>${who}</b>
        <span class="hint">착한 <b class="good-t">${lost.good}</b>/4 · 나쁜 <b class="evil-t">${lost.bad}</b>/4</span></div>
      <div class="gh-tray-icons">${icons || '<span class="hint">아직 없음</span>'}</div>
    </div>`;
  }

  function renderGame(S) {
    const g = S.game;
    const you = S.you;
    const me = g.me;
    const opp = me ? g.order.find(p => p !== you) : g.order[1];
    const self = me ? you : g.order[0];
    setupLayout(g, S);
    if (g.phase !== 'play' || g.turn !== you) local.sel = null;
    if (local.sel && !g.board.some(p => p.owner === you && same([p.r, p.c], local.sel))) local.sel = null;

    let title = '', sub = '', actions = '', cls = '';
    if (g.phase === 'setup') {
      if (!me) {
        title = '유령을 배치하는 중';
      } else if (!g.ready[you]) {
        title = '내 유령을 배치하세요';
        sub = '내 쪽(아래) 8칸에서 <b>두 칸을 차례로 누르면</b> 자리가 바뀝니다. 파란 유령이 <b class="good-t">착한 유령</b>, 빨간 유령이 <b class="evil-t">나쁜 유령</b>이에요. 상대에게는 모두 똑같이 보입니다.';
        actions = `<button class="ghost" data-act="gh-shuffle">🎲 무작위로 섞기</button>
                   <button class="primary big" data-act="gh-ready">준비 완료</button>`;
      } else {
        title = g.ready[opp] ? '곧 시작합니다' : `${esc(nameOf(opp))}님이 배치하는 중…`;
        sub = '배치를 마쳤어요. 상대가 준비되면 바로 시작합니다.';
        if (!g.ready[opp]) actions = '<button class="ghost" data-act="gh-unready">배치 다시 고치기</button>';
      }
    } else if (g.phase === 'play') {
      const mine = me && g.turn === you;
      if (mine) {
        title = '내 차례';
        const sp = local.sel && g.board.find(p => p.owner === you && same([p.r, p.c], local.sel));
        const onExit = sp && g.exits[you].some(x => same(x, local.sel));
        if (!local.sel) sub = '움직일 <b>내 유령</b>을 누르세요.';
        else sub = '점이 찍힌 칸으로 움직이거나, 빨간 테두리의 상대 유령을 잡으세요. 다른 내 유령을 눌러 바꿀 수도 있어요.';
        if (onExit && sp.good) {
          actions = '<button class="primary big" data-act="gh-escape">🚪 이 유령 탈출시키기 (승리!)</button>';
          sub = '착한 유령이 출구에 있어요! 탈출시키면 바로 이깁니다.';
        } else if (onExit && !sp.good) {
          sub += '<div class="hint">나쁜 유령은 출구에 있어도 탈출할 수 없어요.</div>';
        }
      } else {
        title = me ? `${esc(nameOf(g.turn))}님 차례` : `${esc(nameOf(g.turn))}님 차례`;
        sub = '상대가 움직이는 중이에요.';
      }
      if (g.last && g.last.caught) {
        const k = g.last.caught === 'good' ? '<b class="good-t">착한 유령</b>' : '<b class="evil-t">나쁜 유령</b>';
        sub += `<div class="gh-news">💥 방금 ${esc(nameOf(g.last.by))}님이 잡은 유령은 ${k}이었어요.</div>`;
      }
    } else {
      const win = g.winner === you;
      cls = g.winner ? (win || !me ? 'end good' : 'end evil') : 'end';
      title = !g.winner ? '무승부' : win ? '승리했습니다! 🏆' : `${esc(nameOf(g.winner))}님 승리!`;
      sub = esc(g.reason) + ' <div class="hint">모든 유령의 정체가 공개되었어요.</div>';
      actions = endActions();
    }
    const turn = myTurn(S);
    const banner = `
      <section class="card phase ${cls} ${turn ? 'mine' : ''}">
        ${turn ? '<div class="yourturn">내 차례</div>' : ''}
        <h2>${title}</h2>
        ${sub ? `<div class="sub">${sub}</div>` : ''}
        ${actions ? `<div class="actions">${actions}</div>` : ''}
      </section>`;

    const readyTag = p => g.phase !== 'setup' ? '' : (g.ready[p] ? '<span class="tag goodk">준비 완료</span>' : '<span class="tag wait">배치 중</span>');
    const turnTag = p => (g.phase === 'play' && g.turn === p ? '<span class="tag lead">차례</span>' : '');
    const head = (p, where) => `<div class="gh-who ${where} ${g.phase === 'play' && g.turn === p ? 'turn' : ''}"><span class="dot ${isOnline(p) ? '' : 'offd'}"></span>
      <b>${esc(nameOf(p))}</b>${p === you ? '<span class="tag me">나</span>' : ''} ${turnTag(p)}${readyTag(p)}</div>`;

    const foot = g.phase === 'end' ? '' : `<div class="gh-foot">
        <span class="hint">${g.moves}수 · ${g.max_moves}수가 지나면 무승부</span>
        ${me ? '<button class="mini ghost" data-act="gh-resign">기권</button>' : ''}
      </div>`;

    const legend = g.phase === 'end'
      ? `<div class="gh-legend"><span>${ghostSvg('good')} 착한 유령</span><span>${ghostSvg('bad')} 나쁜 유령</span>
          <span><span class="gh-piece foe">${ghostSvg('good')}</span> 점선 = ${me ? '상대' : esc(nameOf(opp))} 유령</span></div>`
      : `<div class="gh-legend">
        <span>${ghostSvg('good')} 착한 유령</span><span>${ghostSvg('bad')} 나쁜 유령</span><span>${ghostSvg('unk')} 정체 모름</span>
      </div>`;

    return banner + `
      <section class="card gh-main">
        ${head(opp, 'top')}
        <div class="gh-wrap">${boardHtml(g, S)}</div>
        ${head(self, 'bottom')}
        ${legend}
        ${foot}
      </section>
      <section class="card gh-trays">${trayHtml(g, self, you)}${trayHtml(g, opp, you)}</section>`;
  }

  function pollMs(S) { return S.game && S.game.phase !== 'end' ? 700 : 1000; }

  /** 움직임: 유령이 원래 칸에서 새 칸으로 미끄러지고, 잡히면 펑 (fx.js) */
  function fx(g, old) {
    const l = g.last;
    if (!l || JSON.stringify([l, g.moves]) === JSON.stringify([old.last, old.moves])) return [];
    if (l.escape) return [{ do: 'burst', at: '.gh-cell.last-from', text: '🚪' }];
    const out = [{ do: 'slide', at: '.gh-cell.last-to .gh-piece', from: '.gh-cell.last-from' }];
    if (l.caught) {
      const loser = g.order.find(p => p !== l.by);
      out.push({ do: 'burst', at: '.gh-cell.last-to', text: '💥', wait: 330 }, { do: 'pop', at: `${FX.who(loser)} .gh-mini:last-child`, wait: 700 });
    }
    return out;
  }

  const turnOf = S => (S.game.phase === 'play' ? { key: S.game.turn, pid: S.game.turn } : null);

  window.GAMES = window.GAMES || {};
  window.GAMES[ID] = {
    rulesHtml,
    renderSettings,
    renderGame,
    myTurn,
    fx,
    turnOf,
    pollMs,
    reset() { local.gid = ''; local.layout = null; local.pick = -1; local.sel = null; },
    actions: {
      'gh-swap': el => {
        const i = +el.dataset.i;
        if (local.pick < 0) local.pick = i;
        else if (local.pick === i) local.pick = -1;
        else {
          const L = local.layout;
          [L[local.pick], L[i]] = [L[i], L[local.pick]];
          local.pick = -1;
        }
        render(true);
      },
      'gh-shuffle': () => { local.layout = shuffled(); local.pick = -1; render(true); },
      'gh-ready': () => {
        local.pick = -1;
        const goods = local.layout.map((v, i) => (v ? i : -1)).filter(i => i >= 0);
        return act('setup', { goods });
      },
      'gh-unready': () => act('unready'),
      'gh-sel': el => {
        const cell = [+el.dataset.r, +el.dataset.c];
        local.sel = same(local.sel, cell) ? null : cell;
        render(true);
      },
      'gh-move': el => {
        const from = local.sel;
        local.sel = null;
        return act('move', { from, to: [+el.dataset.r, +el.dataset.c] });
      },
      'gh-escape': () => { const at = local.sel; local.sel = null; return act('escape', { at }); },
      'gh-resign': () => { if (confirm('정말 기권할까요? 상대가 승리합니다.')) return act('resign'); },
    },
  };
})();
