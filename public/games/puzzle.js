'use strict';
/* 빈틈없이 — 화면 모듈 (공통 인터페이스는 app.js 맨 위 설명 참고)
 *
 * 조각 놓기는 서버와 상관없이 이 화면 안에서만 처리하고(local), 다 채우면 배치를 서버로 보내 검사받는다.
 * 조작: 끌어서 놓기 · 조각을 톡 누르면 돌리기 · 오른쪽 클릭이나 '뒤집기' 버튼으로 뒤집기 · 키보드 R/F
 * 시간: 퍼즐이 '내 화면에 나타난 순간'부터 재서 보낸다 (인터넷이 느려도 불리하지 않게).
 */
(function () {
  const ID = 'puzzle';
  const TRAY = 0.6;                     // 조각 보관함 크기 (판 위 크기 대비)
  const local = {
    key: '', pieces: [], sel: -1, board: new Set(), cs: 40, ts: 24,
    shownAt: null, sent: false, myMs: null, polled: '',
    startAt: null, endAt: null, nextAt: null, ticker: null, drag: null,
  };

  const meta = () => gameMeta(ID);
  const now = () => performance.now();
  const inGame = () => S && S.game_type === ID && S.game;
  const sec = ms => (ms / 1000).toFixed(1) + '초';
  const K = (r, c) => r * 100 + c;

  // ------------------------------------------------------------ 모양 계산
  const norm = cells => {
    const r0 = Math.min(...cells.map(x => x[0])), c0 = Math.min(...cells.map(x => x[1]));
    return cells.map(([r, c]) => [r - r0, c - c0]).sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  };
  const rotate = cells => norm(cells.map(([r, c]) => [c, -r]));
  const mirror = cells => norm(cells.map(([r, c]) => [r, -c]));
  const size = cells => [Math.max(...cells.map(x => x[0])) + 1, Math.max(...cells.map(x => x[1])) + 1];

  function occupied(except) {
    const s = new Set();
    local.pieces.forEach((p, i) => {
      if (i !== except && p.at) p.shape.forEach(([r, c]) => s.add(K(p.at[0] + r, p.at[1] + c)));
    });
    return s;
  }
  function fits(i, shape, at) {
    const occ = occupied(i);
    return shape.every(([r, c]) => { const k = K(at[0] + r, at[1] + c); return local.board.has(k) && !occ.has(k); });
  }

  // ------------------------------------------------------------ 라운드 준비 (새로고침해도 이어서 하도록 저장)
  const saveKey = () => `pz_state:${S.you}`;
  function save() {
    try { sessionStorage.setItem(saveKey(), JSON.stringify({ key: local.key, pieces: local.pieces, shownAt: Date.now() - (now() - local.shownAt) })); } catch { }
  }
  function setup(g) {
    const key = `${g.gid}:${g.round}`;
    if (local.key === key && local.pieces.length) return;
    local.key = key;
    local.sel = -1;
    local.sent = false;
    local.myMs = null;
    local.board = new Set(g.puzzle.board.map(([r, c]) => K(r, c)));
    local.pieces = g.puzzle.pieces.map(p => ({ shape: norm(p.cells), at: null, color: p.color }));
    // 처음 본 순간부터 시간을 잰다. 늦게 들어온(새로고침 등) 경우엔 서버 경과 시간에서 최대 1.5초만 빼 준다
    local.shownAt = now() - Math.max(0, (g.elapsed || 0) - 1.5) * 1000;
    try {
      const saved = JSON.parse(sessionStorage.getItem(saveKey()) || 'null');
      if (saved && saved.key === key && saved.pieces.length === local.pieces.length) {
        local.pieces = saved.pieces;
        local.shownAt = Math.min(local.shownAt, now() - (Date.now() - saved.shownAt));
      }
    } catch { }
  }

  /** 칸 크기: 화면 너비와 높이 둘 다 고려 — 휴대폰에서도 판과 조각 보관함이 한 화면에 들어오게 */
  function cellSize(g) {
    const main = document.getElementById('main');
    const avail = Math.max(240, (main ? main.clientWidth : 600) - 60);
    const narrow = window.innerWidth <= 560;
    const byW = Math.floor(avail / Math.max(g.puzzle.cols, 5));
    const byH = Math.floor(window.innerHeight * (narrow ? 0.32 : 0.45) / g.puzzle.rows);
    local.cs = Math.max(26, Math.min(52, byW, byH));
    local.ts = Math.round(local.cs * (narrow ? 0.55 : TRAY));
    return local.cs;
  }

  // ------------------------------------------------------------ 그리기
  function pieceHtml(p, i, cs, cls = '', style = '') {
    const [h, w] = size(p.shape);
    const blocks = p.shape.map(([r, c]) => `<i style="left:${c * cs}px;top:${r * cs}px;width:${cs}px;height:${cs}px"></i>`).join('');
    return `<div class="pz-piece ${cls}" ${i === null ? '' : `data-p="${i}"`} style="width:${w * cs}px;height:${h * cs}px;--pc:${p.color};${style}">${blocks}</div>`;
  }

  function boardHtml(P, pieces, cs, id) {
    const cells = P.board.map(([r, c]) => `<b class="pz-cell" style="left:${c * cs}px;top:${r * cs}px;width:${cs}px;height:${cs}px"></b>`).join('');
    const placed = pieces.map((p, i) => p.at
      ? pieceHtml(p, id ? i : null, cs, `placed ${id && i === local.sel ? 'sel' : ''}`, `left:${p.at[1] * cs}px;top:${p.at[0] * cs}px`) : '').join('');
    return `<div class="pz-board" ${id ? `id="${id}"` : ''} style="width:${P.cols * cs}px;height:${P.rows * cs}px">${cells}${placed}${
      id ? '<div class="pz-ghost" id="pz-ghost" hidden></div>' : ''}</div>`;
  }

  function playHtml(g) {
    const solved = local.sent || (g.me && g.status[S.you].done);
    const passed = g.me && g.status[S.you].passed;
    const cs = local.cs, ts = local.ts;
    const tray = local.pieces.map((p, i) => p.at ? '' : `<div class="pz-slot ${i === local.sel ? 'sel' : ''}">${pieceHtml(p, i, ts, 'tray')}</div>`).join('');
    const sel = local.sel >= 0 && !solved && !passed;
    return `
      <div class="pz-stage ${solved ? 'solved' : ''} ${passed ? 'passed' : ''}">
        ${boardHtml(g.puzzle, local.pieces, cs, 'pz-board')}
        ${solved ? `<div class="pz-done">🎉 완성! ${local.myMs !== null ? sec(local.myMs) : (g.status[S.you].ms !== null ? sec(g.status[S.you].ms) : '')}</div>` : ''}
        ${passed ? '<div class="pz-done gray">포기했어요</div>' : ''}
        ${solved || passed || !g.me ? '' : `
          <div class="pz-tools">
            <button class="mini" data-act="pz-rot" ${sel ? '' : 'disabled'}>⟳ 돌리기<span class="pz-key"> R</span></button>
            <button class="mini" data-act="pz-flip" ${sel ? '' : 'disabled'}>⇋ 뒤집기<span class="pz-key"> F</span></button>
            <button class="mini ghost" data-act="pz-out" ${sel && local.pieces[local.sel].at ? '' : 'disabled'}>↩ 빼기</button>
            <button class="mini ghost" data-act="pz-clear" ${local.pieces.some(p => p.at) ? '' : 'disabled'}>모두 빼기</button>
          </div>
          <div class="pz-tray">${tray || '<span class="hint">조각을 모두 올렸어요. 빈칸이 남았다면 조각을 옮기거나 돌려 보세요.</span>'}</div>
          <p class="hint pz-help">끌어서 판에 놓기 · <b>톡 누르면 돌리기</b> · 뒤집기는 버튼<span class="pz-key">(또는 오른쪽 클릭)</span></p>`}
      </div>`;
  }

  function drawPlay() {
    const box = document.getElementById('pz-play');
    const g = inGame();
    if (!box || !g || g.phase !== 'play') return;
    box.innerHTML = playHtml(g);
    save();
  }

  // ------------------------------------------------------------ 대기실
  function rulesHtml() {
    const m = meta();
    return `
    <ol class="howto">
      <li>라운드마다 모두에게 <b>똑같은 퍼즐</b>이 나와요: 빈칸 모양의 판 하나와 조각 ${m.levels.map(l => l.pieces).join('~')}개.</li>
      <li>조각을 <b>모두</b> 써서 판을 <b>빈틈없이, 겹치지 않게</b> 채우세요. 조각은 돌리거나 뒤집을 수 있어요.</li>
      <li>조작: 조각을 <b>끌어서</b> 판에 놓고, <b>톡 누르면 돌리기</b>, <b>뒤집기</b> 버튼(또는 오른쪽 클릭)으로 뒤집기. 키보드 R/F도 돼요.</li>
      <li>다 채우는 순간 자동으로 완성! 빨리 완성한 순서대로 <b>${m.points[0]}점 · ${m.points[1]}점</b>, 나머지 완성한 사람은 <b>1점</b>이에요.</li>
      <li>모두 완성하거나 제한 시간이 끝나면 라운드 끝. 정답 예시를 보여 주고 다음 라운드로 넘어가요.</li>
      <li>마지막 라운드가 끝나면 점수가 가장 높은 사람이 승리! (같으면 완성한 퍼즐 수, 그다음 완성 시간 합으로 비교)</li>
      <li>시간은 퍼즐이 <b>내 화면에 나타난 순간</b>부터 재요. 인터넷 속도는 걱정 마세요.</li>
    </ol>`;
  }

  function renderSettings(S, host) {
    const lb = S.lobby, m = meta();
    const opts = (list, cur) => list.map(([v, t]) => `<option value="${v}" ${String(v) === String(cur) ? 'selected' : ''}>${esc(t)}</option>`).join('');
    const lv = m.levels.find(l => l.id === lb.level) || m.levels[0];
    const dis = host ? '' : 'disabled';
    return `
      <div class="rl-set">
        <label><span>난이도</span><select data-set="level" ${dis}>${opts(m.levels.map(l => [l.id, `${l.name} (조각 ${l.pieces}개)`]), lb.level)}</select></label>
        <label><span>라운드</span><select data-set="rounds" ${dis}>${opts(m.rounds.map(v => [v, `${v}라운드`]), lb.rounds)}</select></label>
        <label><span>라운드 제한 시간</span><select data-set="time" ${dis}>${opts(m.times.map(v => [v, v ? `${v}초` : '제한 없음']), lb.time)}</select></label>
      </div>
      <p class="hint"><b>${esc(lv.name)}</b>: ${esc(lv.desc)}. 혼자서도 기록 도전으로 할 수 있어요.
        제한 시간이 없으면 자리를 비운 사람이 있을 때 방장이 라운드를 끝내야 해요.</p>`;
  }

  // ------------------------------------------------------------ 게임 화면
  function myTurn(S) {
    const g = S.game;
    return g.phase === 'play' && !!g.me && !g.status[S.you].done && !g.status[S.you].passed;
  }

  function pollMs(S) {
    return { ready: 400, play: 700, result: 700 }[S.game.phase] || 1000;
  }

  function renderKey(S) {
    const g = S.game;
    const base = { gid: g.gid, phase: g.phase, round: g.round, you: S.you, host: S.host };
    // 퍼즐을 푸는 동안에는 다른 사람 상태가 바뀌어도 화면을 다시 그리지 않는다 (끌던 조각이 사라지지 않게)
    if (g.phase === 'play') return { ...base, mine: g.me && g.status[S.you] };
    return { ...base, status: g.status, scores: g.scores, last: g.last, ranking: g.ranking };
  }

  function renderGame(S) {
    const g = S.game;
    if (g.phase === 'end') return renderEnd(S);
    if (g.phase === 'play') {
      setup(g);
      cellSize(g);
    }
    const head = `<div class="pz-head">
        <span class="pz-round">라운드 ${g.round}/${g.rounds}</span>
        <span class="hint">${esc((meta().levels.find(l => l.id === g.level) || {}).name || '')}</span>
        <span class="rl-sp"></span>
        <span class="rl-timer" id="pz-time" ${g.phase === 'play' && g.time_left !== null ? '' : 'hidden'}></span></div>`;
    let body;
    if (g.phase === 'ready') {
      body = `<h2>라운드 ${g.round} 준비!</h2><div class="sub">퍼즐이 곧 나타나요. 조각을 돌리고 뒤집어 빈칸을 채우세요.</div>
        <div class="pz-count" id="pz-count">3</div>`;
    } else if (g.phase === 'play') {
      const st = g.me ? g.status[S.you] : null;
      const done = st && (st.done || local.sent);
      body = `<h2>${done ? '완성! 다른 사람을 기다리는 중' : st && st.passed ? '포기했어요 · 다른 사람을 기다리는 중' : '빈칸을 빈틈없이 채우세요!'}</h2>
        <div class="sub pz-sub">${done || (st && st.passed) ? '라운드가 끝나면 결과와 정답 예시가 나와요.' : '조각을 <b>모두</b> 써야 해요. 다 채우면 자동으로 완성됩니다.'}</div>
        <div id="pz-play">${playHtml(g)}</div>`;
    } else {
      body = resultHtml(g);
    }
    const foot = [];
    if (g.phase === 'play' && myTurn(S)) foot.push('<button class="ghost mini" data-act="pz-pass">이번 퍼즐 포기</button>');
    if (isHost() && (g.phase === 'play' || g.phase === 'ready')) foot.push('<button class="ghost mini" data-act="pz-skip">라운드 끝내기 (방장)</button>');
    if (isHost() && g.phase === 'result') foot.push('<button class="primary" data-act="pz-skip">바로 다음 라운드</button>');
    return `
      <section class="card phase pz-main ${myTurn(S) ? 'mine' : ''}">
        ${head}${body}
        <div class="pz-status" id="pz-status">${statusHtml(g)}</div>
        ${foot.length ? `<div class="actions">${foot.join('')}</div>` : ''}
      </section>`;
  }

  function statusHtml(g) {
    return g.order.map(p => {
      const st = g.status[p], sc = g.scores[p];
      let tag = '<span class="tag wait">푸는 중…</span>';
      if (st.done) tag = `<span class="tag done">✔ ${sec(st.ms)}</span>`;
      else if (st.passed) tag = '<span class="tag">포기</span>';
      else if (g.phase === 'result') tag = '<span class="tag">못 함</span>';
      else if (g.phase === 'ready') tag = '';
      return `<span class="pz-pl ${p === S.you ? 'me' : ''}"><span class="dot ${isOnline(p) ? '' : 'offd'}"></span><b>${nameOf(p)}</b>${tag}<small class="hint">${sc.pts}점</small></span>`;
    }).join('');
  }

  function resultHtml(g) {
    const L = g.last;
    const first = L && L.results[0];
    const rows = L ? L.results.map(r => `<tr class="${r.pid === S.you ? 'me' : ''}"><td><b>${r.place}등</b></td><td>${nameOf(r.pid)}</td>
        <td>${sec(r.ms)}</td><td class="pz-plus">+${r.pts}</td><td>${g.scores[r.pid].pts}점</td></tr>`).join('')
      + L.missed.map(p => `<tr class="${p === S.you ? 'me' : ''}"><td>-</td><td>${nameOf(p)}</td><td>${g.status[p].passed ? '포기' : '못 함'}</td><td>+0</td><td>${g.scores[p].pts}점</td></tr>`).join('') : '';
    const sol = g.solution ? boardHtml(g.puzzle, g.solution.map((cells, i) => {
      const r0 = Math.min(...cells.map(x => x[0])), c0 = Math.min(...cells.map(x => x[1]));
      return { shape: norm(cells), at: [r0, c0], color: g.puzzle.pieces[i].color };
    }), Math.min(34, local.cs || 34)) : '';
    return `
      <h2>${first ? `⚡ ${nameOf(first.pid)}님이 가장 빨랐어요! (${sec(first.ms)})` : '아무도 완성하지 못했어요'}</h2>
      <div class="sub">라운드 ${L ? L.round : g.round} 결과${g.phase === 'result' ? ' · <span id="pz-next"></span>' : ''}</div>
      <div class="pz-result">
        <div class="bl-rankwrap"><table class="bl-rank"><thead><tr><th>순위</th><th>이름</th><th>시간</th><th>점수</th><th>합계</th></tr></thead>
          <tbody>${rows}</tbody></table></div>
        ${sol ? `<div class="pz-sol"><div class="hint">정답 예시</div>${sol}</div>` : ''}
      </div>`;
  }

  function renderEnd(S) {
    const g = S.game, you = S.you;
    const win = g.winners;
    const title = !win.length ? '아무도 퍼즐을 완성하지 못했어요'
      : win.includes(you) ? (win.length > 1 ? '공동 1등! 🏆' : '우승했습니다! 🏆')
      : `${win.map(nameOf).join(', ')}님 ${win.length > 1 ? '공동 1등' : '우승'}!`;
    const rows = g.ranking.map(r => {
      const sc = g.scores[r.pid];
      return `<tr class="${r.pid === you ? 'me' : ''}"><td><b>${r.place}위</b></td><td>${nameOf(r.pid)}</td><td><b>${sc.pts}점</b></td>
        <td>${sc.solved}/${g.rounds}</td><td>${sc.solved ? sec(sc.total_ms / sc.solved) : '-'}</td><td>${sc.best === null ? '-' : sec(sc.best)}</td></tr>`;
    }).join('');
    const fast = g.order.filter(p => g.scores[p].best !== null).sort((a, b) => g.scores[a].best - g.scores[b].best)[0];
    return `
      <section class="card phase end ${win.length ? 'good' : 'evil'}">
        <h2>${title}</h2>
        <div class="sub">${esc(g.reason)}</div>
        <div class="actions">${endActions()}</div>
      </section>
      <section class="card">
        <h3>최종 순위</h3>
        <div class="bl-rankwrap"><table class="bl-rank">
          <thead><tr><th>순위</th><th>이름</th><th>점수</th><th>완성</th><th>평균 시간</th><th>최고 기록</th></tr></thead>
          <tbody>${rows}</tbody></table></div>
        ${fast ? `<p class="hint">⚡ 가장 빠른 완성: <b>${nameOf(fast)}</b> (${sec(g.scores[fast].best)})</p>` : ''}
      </section>
      <section class="card">${resultHtml(g)}</section>`;
  }

  // ------------------------------------------------------------ 매 폴링마다 / 0.2초마다
  function afterRender(S, full) {
    const g = S.game;
    const t = now();
    local.startAt = g.starts_in === null ? null : t + g.starts_in * 1000;
    local.endAt = g.time_left === null ? null : t + g.time_left * 1000;
    local.nextAt = g.next_in === null ? null : t + g.next_in * 1000;
    if (!full) {                                   // 다른 사람 진행 상황만 바꿔 끼운다
      const st = document.getElementById('pz-status');
      if (st) st.innerHTML = statusHtml(g);
    }
    if (!local.ticker) local.ticker = setInterval(tickUI, 200);
    tickUI();
  }

  function tickUI() {
    const g = inGame();
    if (!g) { clearInterval(local.ticker); local.ticker = null; return; }
    const t = now();
    const wake = id => { if (local.polled !== id) { local.polled = id; poll(); } };   // 시간이 되면 바로 새 상태를 받아 온다
    const cnt = document.getElementById('pz-count');
    if (cnt && local.startAt !== null) {
      const s = Math.ceil((local.startAt - t) / 1000);
      cnt.textContent = s > 0 ? s : '시작!';
      if (s <= 0) wake(`${g.gid}:${g.round}:start`);
    }
    const tm = document.getElementById('pz-time');
    if (tm && local.endAt !== null) {
      const s = Math.max(0, Math.ceil((local.endAt - t) / 1000));
      tm.textContent = `⏱ ${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
      tm.classList.toggle('low', s <= 10);
      if (s <= 0) wake(`${g.gid}:${g.round}:end`);
    }
    const nx = document.getElementById('pz-next');
    if (nx && local.nextAt !== null) {
      const s = Math.max(0, Math.ceil((local.nextAt - t) / 1000));
      nx.textContent = `${s}초 뒤 다음 라운드`;
      if (s <= 0) wake(`${g.gid}:${g.round}:next`);
    }
  }

  // ------------------------------------------------------------ 조작
  const canPlay = () => { const g = inGame(); return g && g.phase === 'play' && g.me && myTurn(S) && !local.sent; };

  function turn(i, how) {
    const p = local.pieces[i];
    if (!p || !canPlay()) return;
    const old = p.shape;
    const shape = how === 'flip' ? mirror(old) : rotate(old);
    if (p.at) {
      const [h, w] = size(old), [h2, w2] = size(shape);
      const c = [p.at[0] + Math.floor((h - h2) / 2), p.at[1] + Math.floor((w - w2) / 2)];
      const tries = [c, p.at, [c[0], c[1] + 1], [c[0] + 1, c[1]], [c[0], c[1] - 1], [c[0] - 1, c[1]]];
      p.at = tries.find(a => fits(i, shape, a)) || null;      // 판 위에서 안 맞으면 보관함으로
    }
    p.shape = shape;
    local.sel = i;
    drawPlay();
    checkDone();
  }

  function checkDone() {
    if (!canPlay() || !local.pieces.every(p => p.at)) return;
    const cells = local.pieces.map(p => p.shape.map(([r, c]) => [p.at[0] + r, p.at[1] + c]));
    if (cells.flat().length !== local.board.size) return;
    local.sent = true;
    local.myMs = Math.round(now() - local.shownAt);
    drawPlay();
    act('solve', { cells, ms: local.myMs }).then(() => {
      const g = inGame();
      if (g && g.phase === 'play' && g.me && !g.status[S.you].done) {   // 서버가 받지 않았으면 다시 할 수 있게
        local.sent = false;
        local.myMs = null;
        drawPlay();
      }
    });
  }

  function ghost(d) {
    const gh = document.getElementById('pz-ghost');
    if (!gh) return;
    if (!d.at) { gh.hidden = true; return; }
    const p = local.pieces[d.i], cs = local.cs;
    gh.hidden = false;
    gh.className = 'pz-ghost ' + (fits(d.i, p.shape, d.at) ? 'ok' : 'bad');
    gh.style.left = d.at[1] * cs + 'px';
    gh.style.top = d.at[0] * cs + 'px';
    gh.innerHTML = p.shape.map(([r, c]) => `<i style="left:${c * cs}px;top:${r * cs}px;width:${cs}px;height:${cs}px"></i>`).join('');
  }

  document.addEventListener('pointerdown', e => {
    const el = e.target.closest && e.target.closest('#pz-play .pz-piece[data-p]');
    if (!el || !canPlay() || (e.pointerType === 'mouse' && e.button !== 0)) return;
    e.preventDefault();
    const i = +el.dataset.p;
    const rect = el.getBoundingClientRect();
    const scale = el.classList.contains('tray') ? local.cs / local.ts : 1;
    local.drag = { i, id: e.pointerId, x0: e.clientX, y0: e.clientY, key: local.key, src: el,
                   dx: (e.clientX - rect.left) * scale, dy: (e.clientY - rect.top) * scale, moved: false, fl: null, at: null };
  });

  document.addEventListener('pointermove', e => {
    const d = local.drag;
    if (!d || e.pointerId !== d.id) return;
    if (!d.moved && Math.hypot(e.clientX - d.x0, e.clientY - d.y0) < 6) return;
    e.preventDefault();
    const p = local.pieces[d.i], cs = local.cs;
    if (!d.moved) {
      d.moved = true;
      local.sel = d.i;
      d.src.classList.add('lifted');
      const wrap = document.createElement('div');
      wrap.innerHTML = pieceHtml(p, null, cs, 'floating');
      d.fl = wrap.firstChild;
      document.body.appendChild(d.fl);
    }
    const left = e.clientX - d.dx, top = e.clientY - d.dy;
    d.fl.style.transform = `translate(${left}px, ${top}px)`;
    const board = document.getElementById('pz-board');
    if (!board) return;
    const b = board.getBoundingClientRect();
    const r = Math.round((top - b.top) / cs), c = Math.round((left - b.left) / cs);
    const [h, w] = size(p.shape);
    const P = inGame().puzzle;
    d.at = r > -h && c > -w && r < P.rows && c < P.cols ? [r, c] : null;   // 판과 조금이라도 겹치면 미리보기
    ghost(d);
  }, { passive: false });

  function endDrag(e, cancel) {
    const d = local.drag;
    if (!d || e.pointerId !== d.id) return;
    local.drag = null;
    if (d.fl) d.fl.remove();
    if (d.key !== local.key || !canPlay()) { drawPlay(); return; }   // 그새 라운드가 바뀜
    if (!d.moved) {
      if (!cancel) turn(d.i, 'rot');                                  // 톡 누르기 = 돌리기
      return;
    }
    const p = local.pieces[d.i];
    p.at = !cancel && d.at && fits(d.i, p.shape, d.at) ? d.at : null;
    local.sel = d.i;
    drawPlay();
    checkDone();
  }
  document.addEventListener('pointerup', e => endDrag(e, false));
  document.addEventListener('pointercancel', e => endDrag(e, true));

  document.addEventListener('contextmenu', e => {                     // 오른쪽 클릭 = 뒤집기
    const el = e.target.closest && e.target.closest('#pz-play .pz-piece[data-p]');
    if (!el || !canPlay()) return;
    e.preventDefault();
    turn(+el.dataset.p, 'flip');
  });

  const typing = el => el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT' || el.isContentEditable);
  document.addEventListener('keydown', e => {
    if (!canPlay() || typing(e.target) || local.sel < 0 || e.ctrlKey || e.metaKey || e.altKey) return;
    const k = e.key.toLowerCase();
    if (k === 'r' || k === 'ㄱ') { e.preventDefault(); turn(local.sel, 'rot'); }
    else if (k === 'f' || k === 'ㄹ') { e.preventDefault(); turn(local.sel, 'flip'); }
  });

  window.addEventListener('resize', () => {
    const g = inGame();
    if (!g || g.phase !== 'play' || local.drag) return;
    const before = local.cs;
    if (cellSize(g) !== before) drawPlay();
  });

  /** 움직임: 누가 먼저 완성하면 알려 준다 (푸는 중에는 화면을 건드리지 않음, fx.js) */
  function fx(g, old, S) {
    if (g.round !== old.round) return [];
    return g.order.filter(p => p !== S.you && g.status[p].done && !old.status[p].done)
      .map(p => ({ do: 'note', text: `✔ ${nameOf(p)}님 완성!`, tone: 'ok' }));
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
    reset() { local.key = ''; local.pieces = []; local.sent = false; local.drag = null; },
    actions: {
      'pz-rot': () => turn(local.sel, 'rot'),
      'pz-flip': () => turn(local.sel, 'flip'),
      'pz-out': () => {
        const p = local.pieces[local.sel];
        if (!p || !canPlay()) return;
        p.at = null;
        drawPlay();
      },
      'pz-clear': () => {
        if (!canPlay()) return;
        local.pieces.forEach(p => { p.at = null; });
        drawPlay();
      },
      'pz-pass': () => {
        if (!confirm('이번 퍼즐을 포기할까요? 이번 라운드는 0점이 됩니다.')) return;
        return act('pass');
      },
      'pz-skip': () => {
        const g = inGame();
        if (g && g.phase !== 'result' && !confirm('아직 푸는 사람이 있어도 이번 라운드를 끝낼까요?')) return;
        return act('skip');
      },
    },
  };
})();
