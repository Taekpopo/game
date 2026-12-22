'use strict';
/* 비밀 금고 — 화면 모듈 (공통 인터페이스는 app.js 맨 위 설명 참고)
 *
 * 메모(규칙 줄 긋기·숫자 메모)는 서버에 보내지 않고 이 브라우저(localStorage)에만 저장한다.
 * 규칙 글의 @0 @1 @2 는 색깔 있는 해·달·별 표시로 바꿔 그린다.
 */
(function () {
  const ID = 'vault';
  const local = {
    gid: '', round: 0, busy: false,
    code: [null, null, null],            // 시험할 번호 (첫 검사 전까지 자유롭게 바꿈)
    guess: [null, null, null], guessOpen: false,
    notes: { r: {}, d: {} }, notesKey: '',
  };
  const NOTE_NEXT = [1, 2, 0];           // 메모: 없음 → 아님(줄 긋기) → 이거다(동그라미) → 없음

  const meta = () => gameMeta(ID);
  const D3 = [0, 1, 2];
  const full = code => code.every(v => v !== null && v !== undefined);
  const dial = (i, v) => `<span class="vt-d vd${i}">${esc(meta().dials[i].name)}${v === undefined ? '' : ` ${v}`}</span>`;
  const rule = text => esc(text).replace(/@([0-2])/g, (_, i) => dial(+i));
  const codeText = code => code.map((v, i) => `${meta().dials[i].name} ${v ?? '?'}`).join(', ');
  const codeHtml = (code, cls = '') =>
    `<span class="vt-code ${cls}" role="img" aria-label="${esc(codeText(code))}">${code.map((v, i) => `<span class="vt-n vd${i}">${v ?? '?'}</span>`).join('')}</span>`;
  const mark = ok => ok ? '<span class="vt-ok" aria-label="맞음">✓</span>' : '<span class="vt-no" aria-label="아님">✗</span>';
  const letter = s => meta().letters[s];

  // ------------------------------------------------------------ 메모 (이 브라우저에만 저장)
  function notes() {
    const key = `vt_notes:${S.game.gid}:${S.you}`;
    if (local.notesKey !== key) {
      local.notesKey = key;
      local.notes = { r: {}, d: {} };
      try {
        const saved = JSON.parse(localStorage.getItem(key) || 'null');
        if (saved && saved.r && saved.d) local.notes = saved;
        for (let i = localStorage.length - 1; i >= 0; i--) {         // 지난 게임 메모 정리
          const k = localStorage.key(i);
          if (k && k.startsWith('vt_notes:') && !k.startsWith(`vt_notes:${S.game.gid}:`)) localStorage.removeItem(k);
        }
      } catch { }
    }
    return local.notes;
  }
  function cycleNote(kind, id) {
    const n = notes();
    n[kind][id] = NOTE_NEXT[n[kind][id] || 0];
    if (!n[kind][id]) delete n[kind][id];
    try { localStorage.setItem(local.notesKey, JSON.stringify(n)); } catch { }
    render(true);
  }

  // ------------------------------------------------------------ 대기실
  function rulesHtml() {
    const m = meta();
    const dials = D3.map(i => dial(i)).join(' ');
    return `
    <ol class="howto">
      <li>금고 비밀번호는 ${dials} 세 숫자예요. 각각 <b>1~5</b>이고 같은 숫자가 겹칠 수도 있어요.</li>
      <li>감지기가 ${m.sensor_counts[0]}~${m.sensor_counts[m.sensor_counts.length - 1]}개 있고, 감지기마다 <b>규칙 카드</b>가 있어요.
        카드에 적힌 후보 중 <b>딱 하나만 진짜 규칙</b>인데, 어느 것인지는 숨겨져 있어요.</li>
      <li>라운드마다 시험할 번호를 하나 정하고 감지기를 <b>최대 ${m.tests_per_round}개</b> 골라 검사해요.
        그 번호가 감지기의 숨은 규칙에 맞으면 <span class="vt-ok">✓</span>, 아니면 <span class="vt-no">✗</span>. 결과는 <b>나만</b> 봐요.
        첫 검사를 하면 그 라운드의 번호는 바꿀 수 없어요.</li>
      <li>모두 동시에 진행해요. 다 했으면 <b>라운드 마치기</b>, 알 것 같으면 <b>정답 도전</b>! 모두 마치면 라운드가 끝나요.</li>
      <li>정답을 맞힌 사람이 나오면 게임 끝. 같은 라운드에 여럿이 맞혔다면 <b>검사를 가장 적게 한 사람</b>이 이겨요. 틀리면 탈락!</li>
      <li>추리 힌트: 문제는 언제나 <b>정답이 딱 하나</b>이고, <b>쓸모없는 감지기가 없게</b>(하나라도 빼면 정답이 여러 개) 만들어져요.</li>
    </ol>
    <p class="hint">예) 감지기 카드가 「${dial(0)} 크기 (3 기준)」이고 후보가 ${rule('@0 < 3')} / ${rule('@0 = 3')} / ${rule('@0 > 3')} 일 때,
      ${codeHtml([2, 4, 4], 'sm')} 을 검사해서 <span class="vt-ok">✓</span>가 나오면 진짜 규칙은 ${rule('@0 < 3')} 이에요.
      규칙을 누르면 <s>줄 긋기</s> → 동그라미로 메모할 수 있어요.</p>`;
  }

  function renderSettings(S, host) {
    const lb = S.lobby, m = meta();
    const opts = (list, cur) => list.map(([v, t]) => `<option value="${v}" ${v === cur ? 'selected' : ''}>${esc(t)}</option>`).join('');
    const lv = m.levels.find(l => l.id === lb.level) || m.levels[0];
    return `
      <div class="rl-set">
        <label><span>난이도</span>
          <select data-set="level" ${host ? '' : 'disabled'}>${opts(m.levels.map(l => [l.id, l.name]), lb.level)}</select></label>
        <label><span>감지기 수</span>
          <select data-set="sensors" ${host ? '' : 'disabled'}>${opts(m.sensor_counts.map(k => [k, `${k}개`]), lb.sensors)}</select></label>
      </div>
      <p class="hint"><b>${esc(lv.name)}</b>: ${esc(lv.desc)}. 처음이라면 <b>쉬움 · 감지기 4개</b>로 시작해 보세요. 혼자서도 할 수 있어요.</p>`;
  }

  // ------------------------------------------------------------ 게임 화면
  const stateOf = S => (S.game.me && S.game.status[S.you] ? S.game.status[S.you].state : 'watch');
  const current = g => (g.mine && g.mine.history.length ? g.mine.history[g.mine.history.length - 1] : null);

  function myTurn(S) {
    return S.game.phase === 'play' && stateOf(S) === 'play';
  }

  function renderKey(S) {
    const g = S.game;
    return { gid: g.gid, phase: g.phase, round: g.round, status: g.status, mine: g.mine, ranking: g.ranking,
             you: S.you, host: S.host, on: g.order.map(p => !!isOnline(p)) };
  }

  function renderGame(S) {
    const g = S.game;
    if (g.gid !== local.gid) {
      Object.assign(local, { gid: g.gid, round: g.round, code: [null, null, null], guess: [null, null, null], guessOpen: false, busy: false });
    }
    if (g.round !== local.round) {
      if (g.phase === 'play' && g.round > local.round) toast(`라운드 ${g.round} 시작!`);
      local.round = g.round;
      local.guessOpen = false;
    }
    return g.phase === 'end' ? renderEnd(S) : renderPlay(S);
  }

  function picker(code, act, disabled) {
    return D3.map(d => `
      <div class="vt-prow">${dial(d)}<div class="vt-digs">${meta().digits.map(v =>
        `<button class="vt-dig vd${d} ${code[d] === v ? 'on' : ''}" data-act="${act}" data-d="${d}" data-v="${v}" ${disabled ? 'disabled' : ''}
          aria-pressed="${code[d] === v}" aria-label="${esc(meta().dials[d].name)} ${v}">${v}</button>`).join('')}</div></div>`).join('');
  }

  function playersHtml(g, you) {
    return g.order.map(p => {
      const s = g.status[p];
      const tag = {
        play: `<span class="tag wait">생각 중 · 검사 ${s.used}</span>`,
        done: '<span class="tag done">마침</span>',
        guess: '<span class="tag lead">정답 도전!</span>',
        out: '<span class="tag evilk">탈락</span>',
      }[s.state];
      return `<span class="vt-pl ${p === you ? 'me' : ''} ${s.state}" data-p="${esc(p)}"><span class="dot ${isOnline(p) ? '' : 'offd'}"></span>
        <b>${nameOf(p)}</b>${tag}<small class="hint">총 ${s.total}번</small></span>`;
    }).join('');
  }

  function historyTable(hist, k) {
    const rows = hist.filter(h => h.checks.length).map(h => `<tr><td>${h.round}</td><td>${codeHtml(h.code, 'sm')}</td>${
      Array.from({ length: k }, (_, s) => { const c = h.checks.find(x => x[0] === s); return `<td>${c ? mark(c[1]) : ''}</td>`; }).join('')}</tr>`).join('');
    if (!rows) return '<p class="hint">아직 검사한 기록이 없어요.</p>';
    return `<div class="vt-histwrap"><table class="vt-hist"><thead><tr><th>라운드</th><th>번호</th>${
      Array.from({ length: k }, (_, s) => `<th>${letter(s)}</th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  function sensorHtml(g, sn, s, opt) {
    const n = notes();
    const rules = sn.rules.map((t, i) => {
      const cls = opt.active === undefined ? `n${n.r[`${s}-${i}`] || 0}` : (i === opt.active ? 'real' : 'fake');
      const tag = opt.active === undefined ? `data-act="vt-rule" data-s="${s}" data-i="${i}" title="눌러서 메모"` : 'disabled';
      return `<li><button class="vt-rule ${cls}" ${tag}>${rule(t)}</button></li>`;
    }).join('');
    const past = (opt.past || []).map(c => `<span class="vt-past">${codeHtml(c.code, 'sm')}${mark(c.ok)}</span>`).join('');
    return `<div class="vt-sensor ${opt.cls || ''}" data-s="${s}">
      <div class="vt-s-head"><span class="vt-letter">${letter(s)}</span><b>${rule(sn.title)}</b></div>
      <ul class="vt-rules">${rules}</ul>
      ${past ? `<div class="vt-s-past">${past}</div>` : ''}
      ${opt.foot || ''}
    </div>`;
  }

  function renderPlay(S) {
    const g = S.game, you = S.you, m = meta();
    const state = stateOf(S);
    const cur = state === 'out' ? null : current(g);
    const playing = state === 'play';
    const used = cur ? cur.checks.length : 0;
    const left = m.tests_per_round - used;
    const locked = !!(cur && cur.code);
    const code = locked ? cur.code : local.code;
    const alive = g.order.filter(p => g.status[p].state !== 'out');
    const finished = alive.filter(p => g.status[p].state !== 'play').length;
    const waiting = alive.length - finished;

    let title, sub;
    if (playing) {
      title = `라운드 ${g.round} · 번호를 정하고 감지기를 검사하세요`;
      sub = `이번 라운드 검사 <b>${left}번</b> 남음 · 결과는 나만 봐요`;
    } else if (state === 'done') {
      title = '라운드를 마쳤어요';
      sub = `다른 사람을 기다리는 중… (${finished}/${alive.length}명 마침)`;
    } else if (state === 'guess') {
      title = '정답 도전 제출!';
      sub = `라운드가 끝나면 결과가 나와요 (${finished}/${alive.length}명 마침). 맞히면 승리, 틀리면 탈락!`;
    } else if (state === 'out') {
      title = '탈락했어요';
      sub = '정답 도전에 실패했어요. 끝까지 구경하며 응원해 주세요!';
    } else {
      title = `라운드 ${g.round}`;
      sub = '구경 중입니다.';
    }

    const pick = playing ? `
      <div class="vt-pick">
        <div class="vt-pick-head"><b>시험할 번호</b>${locked
          ? '<span class="tag wait">🔒 이번 라운드 번호로 고정</span>'
          : '<span class="hint">숫자를 고른 뒤 아래 감지기에서 <b>검사</b>를 누르세요</span>'}</div>
        ${picker(code, 'vt-pick', locked)}
      </div>` : '';

    // 감지기: 이번 라운드 결과 + 지난 결과(번호와 ✓/✗)를 카드에 함께 보여 준다
    const hist = g.mine ? g.mine.history : [];
    const sensors = g.sensors.map((sn, s) => {
      const now = cur ? cur.checks.find(c => c[0] === s) : null;
      const past = hist.flatMap(h => h.checks.filter(c => c[0] === s).map(c => ({ code: h.code, ok: c[1] })));
      let foot = '';
      if (playing) {
        foot = now
          ? `<div class="vt-now">이번 라운드 ${mark(now[1])}</div>`
          : `<button class="vt-test" data-act="vt-test" data-s="${s}" ${left > 0 ? '' : 'disabled'}>${full(code) ? `${codeHtml(code, 'sm')} 검사` : '검사'}</button>`;
      }
      return sensorHtml(g, sn, s, { past, foot, cls: now ? (now[1] ? 'ok' : 'no') : '' });
    }).join('');

    const n = notes();
    const digitNotes = D3.map(d => `<div class="vt-prow">${dial(d)}<div class="vt-digs">${m.digits.map(v =>
      `<button class="vt-dn n${n.d[`${d}-${v}`] || 0}" data-act="vt-digit" data-d="${d}" data-v="${v}">${v}</button>`).join('')}</div></div>`).join('');

    let bar = '';
    const skip = isHost() && !playing && waiting > 0
      ? `<button class="mini ghost" data-act="vt-skip">기다리지 않고 라운드 끝내기 (방장)</button>` : '';
    if (playing) {
      bar = `<div class="vt-bar">
        ${local.guessOpen ? `<div class="vt-guess">
          <div class="vt-pick-head"><b>🔐 정답 도전</b><span class="hint">틀리면 탈락! 맞히면 라운드가 끝날 때 승리</span></div>
          ${picker(local.guess, 'vt-gpick', false)}
          <div class="actions"><button class="danger" data-act="vt-guess-send" ${full(local.guess) ? '' : 'disabled'}>이 번호로 도전</button>
            <button class="ghost" data-act="vt-guess-cancel">취소</button></div></div>` : ''}
        <div class="vt-bar-row">
          <span class="vt-bar-code">${codeHtml(code)}${locked ? ' 🔒' : ''}</span>
          <span class="hint">검사 ${left}번 남음</span>
          <span class="rl-sp"></span>
          <span class="vt-bar-btns"><button class="ghost" data-act="vt-finish">라운드 마치기</button>
          ${local.guessOpen ? '' : '<button class="primary" data-act="vt-guess-open">정답 도전…</button>'}</span>
        </div></div>`;
    } else if (state === 'done' || state === 'guess') {
      bar = `<div class="vt-bar"><div class="vt-bar-row">
        ${state === 'guess' && g.mine.guess ? `<span class="vt-bar-code">도전 ${codeHtml(g.mine.guess)}</span>` : '<span>✔ 라운드 마침</span>'}
        <span class="hint">${waiting}명 기다리는 중</span><span class="rl-sp"></span>
        <span class="vt-bar-btns">${skip}${state === 'done' ? '<button class="ghost" data-act="vt-resume">다시 검사하기</button>' : ''}</span>
      </div></div>`;
    } else if (skip) {
      bar = `<div class="vt-bar"><div class="vt-bar-row"><span class="hint">${waiting}명 기다리는 중</span><span class="rl-sp"></span>
        <span class="vt-bar-btns">${skip}</span></div></div>`;
    }

    return `
      <section class="card phase vt-main ${playing ? 'mine' : ''}">
        <div class="vt-head"><span class="vt-round">라운드 ${g.round}</span>
          <span class="hint">${esc((m.levels.find(l => l.id === g.level) || {}).name || '')} · 감지기 ${g.k}개</span></div>
        <h2>${title}</h2>
        <div class="sub">${sub}</div>
        <div class="vt-pls">${playersHtml(g, you)}</div>
        ${pick}
      </section>
      <section class="card">
        <div class="card-head"><h3>감지기</h3><span class="hint">규칙을 누르면 메모: <s>아님</s> → ◯ 이거다 → 지우기</span></div>
        <div class="vt-sensors">${sensors}</div>
      </section>
      ${g.me ? `<section class="card vt-notes">
        <div><h3>내 검사 기록</h3>${historyTable(hist, g.k)}</div>
        <div><div class="card-head"><h3>숫자 메모</h3><button class="mini ghost" data-act="vt-clear">메모 지우기</button></div>
          <div class="vt-dnotes">${digitNotes}</div>
          <p class="hint">누를 때마다 <s>아님</s> → ◯ 맞음 → 지우기. 메모는 이 브라우저에만 저장돼요.</p></div>
      </section>` : ''}
      ${bar}`;
  }

  function renderEnd(S) {
    const g = S.game, you = S.you;
    const win = g.winners;
    const title = !win.length ? '아무도 금고를 열지 못했어요 🔒'
      : win.includes(you) ? (win.length > 1 ? '공동 승리! 🏆' : '금고를 열었습니다! 🏆')
      : `${win.map(nameOf).join(', ')}님 ${win.length > 1 ? '공동 승리' : '승리'}!`;
    const result = (r, a) => ({
      win: '<span class="tag goodk">🏆 승리</span>',
      solved: '<span class="tag done">정답</span>',
      none: '<span class="tag">못 맞힘</span>',
      out: `<span class="tag evilk">탈락 · 라운드 ${a.out_round}</span>`,
    }[r.result]);
    const rows = g.ranking.map(r => {
      const a = g.all[r.pid];
      return `<tr class="${r.pid === you ? 'me' : ''}"><td><b>${r.place ? r.place + '위' : '-'}</b></td><td>${nameOf(r.pid)}</td>
        <td>${result(r, a)}</td><td>${a.guess ? codeHtml(a.guess, 'sm') : '-'}</td><td>${a.total}번</td></tr>`;
    }).join('');
    const sensors = g.sensors.map((sn, s) => sensorHtml(g, sn, s, { active: g.active[s] })).join('');
    const people = [...g.order].sort((a, b) => (b === you) - (a === you));
    const hists = people.map(p => `
      <details class="vt-who" ${p === you ? 'open' : ''}><summary><b>${nameOf(p)}</b> · 검사 ${g.all[p].total}번</summary>
        ${historyTable(g.all[p].history, g.k)}</details>`).join('');
    return `
      <section class="card phase end ${win.length ? 'good' : 'evil'}">
        <h2>${title}</h2>
        <div class="sub">${esc(g.reason)}</div>
        <div class="vt-answer"><span>비밀번호</span>${codeHtml(g.answer, 'big')}</div>
        <div class="actions">${endActions()}</div>
      </section>
      <section class="card">
        <h3>결과</h3>
        <div class="vt-histwrap"><table class="bl-rank">
          <thead><tr><th>순위</th><th>이름</th><th>결과</th><th>도전한 번호</th><th>검사</th></tr></thead>
          <tbody>${rows}</tbody></table></div>
        <p class="hint">같은 라운드에 맞힌 사람 중 검사를 가장 적게 한 사람이 승리합니다.</p>
      </section>
      <section class="card">
        <h3>감지기의 숨은 규칙</h3>
        <div class="vt-sensors">${sensors}</div>
      </section>
      <section class="card"><h3>검사 기록</h3>${hists}</section>`;
  }

  // ------------------------------------------------------------ 행동
  async function send(type, extra) {
    if (local.busy) return;
    local.busy = true;
    try { await act(type, extra); } finally { local.busy = false; }
  }

  /** 움직임: 검사 결과가 튀어나오고, 라운드를 마친 사람이 반짝인다 (fx.js) */
  function fx(g, old) {
    if (g.phase === 'end') return [{ do: 'flip', at: '.vt-answer .vt-n', gap: 260, wait: 200 }];
    if (g.round !== old.round) return [];
    const out = [], cur = current(g), was = current(old);
    (cur ? cur.checks.slice(was ? was.checks.length : 0) : []).forEach(c => out.push({ do: 'pop', at: `.vt-sensor[data-s="${c[0]}"] .vt-now` },
      { do: 'glow', at: `.vt-sensor[data-s="${c[0]}"]`, tone: c[1] ? 'ok' : 'bad' }));
    g.order.filter(p => g.status[p].state !== old.status[p].state && ['done', 'guess'].includes(g.status[p].state))
      .forEach(p => out.push({ do: 'glow', at: FX.who(p), tone: 'ok' }, { do: 'float', at: FX.who(p), text: g.status[p].state === 'guess' ? '🔐 정답 도전!' : '✔ 마침', tone: 'ok' }));
    return out;
  }

  window.GAMES = window.GAMES || {};
  window.GAMES[ID] = {
    rulesHtml,
    renderSettings,
    renderGame,
    renderKey,
    myTurn,
    fx,
    reset() { local.gid = ''; local.round = 0; local.guessOpen = false; local.busy = false; },
    actions: {
      'vt-pick': b => { local.code[+b.dataset.d] = +b.dataset.v; render(true); },
      'vt-gpick': b => { local.guess[+b.dataset.d] = +b.dataset.v; render(true); },
      'vt-test': b => {
        const cur = current(S.game);
        const code = cur && cur.code ? cur.code : local.code;
        if (!full(code)) { toast('위에서 해·달·별 숫자를 먼저 골라 주세요.'); return; }
        return send('test', { code, sensor: +b.dataset.s });
      },
      'vt-finish': () => {
        const cur = current(S.game);
        if (cur && !cur.checks.length && !confirm('이번 라운드에 검사를 하나도 안 했어요. 그래도 라운드를 마칠까요?')) return;
        local.guessOpen = false;
        return send('finish');
      },
      'vt-resume': () => send('resume'),
      'vt-guess-open': () => {
        const cur = current(S.game);
        local.guess = [...(cur && cur.code ? cur.code : local.code)];
        local.guessOpen = true;
        render(true);
      },
      'vt-guess-cancel': () => { local.guessOpen = false; render(true); },
      'vt-guess-send': () => {
        if (!full(local.guess)) return;
        if (!confirm(`비밀번호가 [${codeText(local.guess)}] 라고 도전할까요?\n틀리면 탈락합니다.`)) return;
        local.guessOpen = false;
        return send('guess', { code: local.guess });
      },
      'vt-skip': () => {
        if (!confirm('아직 라운드를 마치지 않은 사람을 기다리지 않고 이번 라운드를 끝낼까요?')) return;
        return send('skip');
      },
      'vt-rule': b => cycleNote('r', `${b.dataset.s}-${b.dataset.i}`),
      'vt-digit': b => cycleNote('d', `${b.dataset.d}-${b.dataset.v}`),
      'vt-clear': () => {
        if (!confirm('규칙 메모와 숫자 메모를 모두 지울까요? (검사 기록은 그대로)')) return;
        local.notes = { r: {}, d: {} };
        try { localStorage.setItem(local.notesKey, JSON.stringify(local.notes)); } catch { }
        render(true);
      },
    },
  };
})();
