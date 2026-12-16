'use strict';
/*
 * 그림 릴레이 — 화면 모듈 (공통 인터페이스는 app.js 맨 위 설명 참고)
 *
 * 그림은 이미지가 아니라 선 좌표로 주고받는다: [도구, x0, y0, x1, y1, ...] (800×600 기준)
 * 그래서 그림판·리뷰·저장 이미지 어디서든 같은 그림을 원하는 해상도로 깨끗하게 다시 그린다.
 * 그림 데이터는 /api/blob 으로 한 번만 받아 기억해 둔다 (1초마다 오는 상태에는 주소만 들어 있음).
 */
(function () {
  const ID = 'relay';
  const W = 800, H = 600;
  const INK = '#1d1d1f', PAPER = '#ffffff';
  const FONT = 'system-ui, -apple-system, "Segoe UI", "Malgun Gothic", "Apple SD Gothic Neo", sans-serif';
  const KIND = { word: '제시어 정하기', draw: '그리기', guess: '맞히기' };

  const state = { view: null };          // 리뷰에서 직접 고른 스케치북 (null = 지금 넘기는 스케치북 따라가기)
  const blobs = new Map();               // 'gid|ref' → 선 데이터
  const loading = new Map();
  const local = { key: '', text: '', autoSent: '', sending: false, deadline: null, follow: '', overlayUrl: null, wild: '' };
  let pad = null;
  let ticker = null;

  const meta = () => gameMeta(ID);
  const toolWidth = t => meta().tools[t];
  const rawName = id => (S.game.names && S.game.names[id]) || '?';

  // ------------------------------------------------------------ 그림 그리기 (공통)
  function strokePath(ctx, s) {
    const w = toolWidth(s[0]);
    const color = s[0] === 3 ? PAPER : INK;
    if (s.length <= 3) {
      ctx.fillStyle = color;
      ctx.beginPath(); ctx.arc(s[1], s[2], w / 2, 0, Math.PI * 2); ctx.fill();
      return;
    }
    ctx.strokeStyle = color; ctx.lineWidth = w; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
    ctx.beginPath(); ctx.moveTo(s[1], s[2]);
    for (let i = 3; i < s.length; i += 2) ctx.lineTo(s[i], s[i + 1]);
    ctx.stroke();
  }

  /** (x, y)에서 시작해 너비 w(높이는 w×3/4)로 그림 하나를 그린다 */
  function paintStrokes(ctx, strokes, x, y, w) {
    const k = w / W;
    ctx.save();
    ctx.translate(x, y); ctx.scale(k, k);
    ctx.beginPath(); ctx.rect(0, 0, W, H); ctx.clip();
    ctx.fillStyle = PAPER; ctx.fillRect(0, 0, W, H);
    strokes.forEach(s => strokePath(ctx, s));
    ctx.restore();
  }

  /** 화면에 보이는 크기 × 화면 배율로 캔버스 픽셀 크기를 맞춘다 */
  function fitCanvas(cv) {
    const r = cv.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 3);
    const w = Math.max(1, Math.round((r.width || 400) * dpr));
    const h = Math.round(w * H / W);
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    return w;
  }

  function paintView(cv, strokes) {
    const w = fitCanvas(cv);
    const ctx = cv.getContext('2d');
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    if (!strokes) {
      ctx.fillStyle = '#f1f1f4'; ctx.fillRect(0, 0, cv.width, cv.height);
      ctx.fillStyle = '#9a9aa5'; ctx.font = `${Math.round(w / 26)}px ${FONT}`;
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText('그림 불러오는 중…', cv.width / 2, cv.height / 2);
      return;
    }
    paintStrokes(ctx, strokes, 0, 0, w);
  }

  function loadBlob(gid, ref) {
    const k = gid + '|' + ref;
    if (blobs.has(k)) return Promise.resolve(blobs.get(k));
    if (!loading.has(k)) {
      const q = `room=${encodeURIComponent(store.room)}&pid=${encodeURIComponent(store.pid)}&ref=${encodeURIComponent(ref)}`;
      loading.set(k, api('/api/blob?' + q)
        .then(d => { blobs.set(k, d.strokes); return d.strokes; })
        .finally(() => loading.delete(k)));
    }
    return loading.get(k);
  }

  /** 화면에 있는 그림 자리(canvas.rl-view)를 채운다 */
  function paintViews() {
    const gid = S.game.gid;
    document.querySelectorAll('#main canvas.rl-view').forEach(cv => {
      if (cv.dataset.state) return;
      const ref = cv.dataset.ref;
      const k = gid + '|' + ref;
      if (blobs.has(k)) { paintView(cv, blobs.get(k)); cv.dataset.state = 'done'; return; }
      cv.dataset.state = 'loading';
      paintView(cv, null);
      loadBlob(gid, ref)
        .then(st => { if (cv.isConnected) { paintView(cv, st); cv.dataset.state = 'done'; } })
        .catch(() => { cv.dataset.state = ''; });   // 다음 폴링 때 다시 시도
    });
  }

  // ------------------------------------------------------------ 그림판 (게임 내내 같은 캔버스를 다시 붙여 씀)
  function createPad() {
    const cv = document.createElement('canvas');
    cv.className = 'rl-canvas';
    const ctx = cv.getContext('2d');
    const p = { cv, strokes: [], tool: 1, cur: null, pointer: null, points: 0, warned: false };

    p.redraw = () => {
      const w = fitCanvas(cv);
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      paintStrokes(ctx, p.strokes, 0, 0, w);
    };
    p.load = strokes => {
      p.strokes = (strokes || []).map(s => s.slice());
      p.points = p.strokes.reduce((a, s) => a + (s.length - 1) / 2, 0);
      p.cur = null; p.pointer = null; p.warned = false;
      if (cv.isConnected) p.redraw();
      syncTools();
    };
    p.undo = () => {
      if (!p.strokes.length || p.cur) return;
      const s = p.strokes.pop();
      p.points -= (s.length - 1) / 2;
      p.redraw(); saveDraft(); syncTools();
    };
    p.clear = () => { p.load([]); saveDraft(); };

    const pos = e => {
      const r = cv.getBoundingClientRect();
      const x = Math.round(Math.min(W, Math.max(0, (e.clientX - r.left) / r.width * W)));
      const y = Math.round(Math.min(H, Math.max(0, (e.clientY - r.top) / r.height * H)));
      return [x, y];
    };
    const scaled = fn => {
      const k = cv.width / W;
      ctx.save(); ctx.setTransform(k, 0, 0, k, 0, 0); fn(); ctx.restore();
    };
    const full = () => {
      if (p.points < meta().max_points) return false;
      if (!p.warned) { p.warned = true; toast('그림이 너무 복잡해서 더 그릴 수 없어요. 조금 지우고 그려 주세요.'); }
      return true;
    };

    cv.addEventListener('pointerdown', e => {
      if (p.pointer !== null || (e.pointerType === 'mouse' && e.button !== 0) || !p.enabled || full()) return;
      e.preventDefault();
      try { cv.setPointerCapture(e.pointerId); } catch { }
      p.pointer = e.pointerId;
      const [x, y] = pos(e);
      p.cur = [p.tool, x, y];
      p.strokes.push(p.cur);
      p.points++;
      scaled(() => strokePath(ctx, p.cur));
    });
    cv.addEventListener('pointermove', e => {
      if (e.pointerId !== p.pointer || !p.cur) return;
      e.preventDefault();
      const list = (e.getCoalescedEvents && e.getCoalescedEvents()) || [];
      for (const ev of (list.length ? list : [e])) {
        const [x, y] = pos(ev);
        const s = p.cur, n = s.length;
        const dx = x - s[n - 2], dy = y - s[n - 1];
        if (dx * dx + dy * dy < 4) continue;          // 2px 미만 움직임은 건너뜀 (데이터 절약)
        if (full()) break;
        s.push(x, y);
        p.points++;
        scaled(() => strokePath(ctx, [s[0], s[n - 2], s[n - 1], x, y]));
      }
    });
    const end = e => {
      if (e.pointerId !== p.pointer) return;
      p.pointer = null; p.cur = null;
      saveDraft(); syncTools();
    };
    cv.addEventListener('pointerup', end);
    cv.addEventListener('pointercancel', end);
    cv.addEventListener('lostpointercapture', end);
    cv.addEventListener('contextmenu', e => e.preventDefault());
    if (window.ResizeObserver) new ResizeObserver(() => { if (cv.isConnected) p.redraw(); }).observe(cv);
    return p;
  }

  function syncTools() {
    if (!pad) return;
    document.querySelectorAll('#main .rl-tool').forEach(b => b.classList.toggle('on', Number(b.dataset.tool) === pad.tool));
    const u = document.getElementById('rl-undo');
    if (u) u.disabled = !pad.strokes.length;
  }

  // 새로고침해도 그리던 그림·쓰던 글이 남도록 탭 저장소에 보관
  function saveDraft() {
    try {
      sessionStorage.setItem('rl_draft', JSON.stringify({ key: local.key, strokes: pad ? pad.strokes : [], text: local.text }));
    } catch { }
  }
  function readDraft() {
    try { return JSON.parse(sessionStorage.getItem('rl_draft') || 'null'); } catch { return null; }
  }

  /** 단계가 바뀌면 그림판과 입력칸을 비우고, 같은 단계의 임시 저장본이 있으면 되살린다 */
  function syncTask(g) {
    const key = g.phase === 'end' || !g.task ? '' : `${g.gid}:${g.step}`;
    if (key === local.key) return;
    local.key = key;
    local.text = '';
    if (!pad) pad = createPad();
    pad.tool = 1;
    const d = readDraft();
    if (key && d && d.key === key) { pad.load(d.strokes || []); local.text = d.text || ''; }
    else pad.load([]);
  }

  // ------------------------------------------------------------ 규칙 · 설정
  function rulesHtml() {
    return `
    <ol class="howto">
      <li>모두 <b>동시에</b> 진행합니다. 각자 자기 <b>스케치북</b>을 한 권씩 가지고 시작해요.</li>
      <li>게임 전에 방장이 <b>제시어 분류</b>(영화·애니·게임·동물·음식·스포츠·동작·속담·엉뚱한 장면 … 19가지, 2천 개가 넘는 제시어)를 여러 개 골라 둡니다.</li>
      <li><b>1단계:</b> 고른 분류에서 나온 <b>제시어 카드 3장</b> 중 하나를 꼭 골라 내 스케치북의 첫 장을 채웁니다. 다른 카드로 바꿀 수는 없어요.
        <b>아무거나</b> 카드가 나오면 원하는 제시어를 직접 쓸 수 있어요.</li>
      <li>그다음부터 스케치북이 <b>옆 사람에게 한 칸씩</b> 넘어갑니다. 받은 스케치북의 <b>바로 앞 장만</b> 보고,
        글이면 <b>그림으로 그리고</b>, 그림이면 <b>무엇인지 적습니다</b>. 그보다 앞 장은 볼 수 없어요.</li>
      <li>그림은 <b>검은 펜 하나</b>로 간단히 스케치합니다. (가는 펜 · 굵은 펜 · 지우개) 글자나 숫자는 쓰지 마세요.</li>
      <li>인원이 <b>짝수</b>면 제시어를 정한 사람이 자기 제시어를 먼저 그립니다. 그래서 스케치북은 항상 '맞히기'로 끝나요.</li>
      <li>모든 스케치북이 주인에게 돌아오면 <b>리뷰</b>! 방장이나 스케치북 주인이 한 장씩 넘기며 어디서 엉뚱해졌는지 함께 봅니다.</li>
      <li>다 본 스케치북은 <b>제시어 → 그림 → 추측 → …</b> 전체를 <b>고화질 이미지 한 장</b>으로 저장할 수 있어요.</li>
      <li>점수는 없어요. 가장 웃긴 스케치북을 함께 골라 보세요!</li>
    </ol>`;
  }

  function renderSettings(S, host) {
    const lb = S.lobby, m = meta();
    const opts = (list, cur) => list.map(v => `<option value="${v}" ${v === cur ? 'selected' : ''}>${v ? v + '초' : '제한 없음'}</option>`).join('');
    const dis = host ? '' : 'disabled';
    const cats = lb.cats || [];
    const catRows = m.cats.map(c => {
      const on = cats.includes(c.name);
      return `<label class="rl-catopt ${on ? 'on' : ''} ${host ? '' : 'dis'}">
        <input type="checkbox" data-set="cat" data-value="${esc(c.name)}" ${on ? 'checked' : ''} ${dis}>
        <span>${esc(c.name)}</span><small>${c.count}</small></label>`;
    }).join('');
    return `
      <div class="rl-set">
        <label><span>그리기 제한 시간</span>
          <select data-set="draw_time" ${dis}>${opts(m.draw_times, lb.draw_time)}</select></label>
        <label><span>맞히기 제한 시간</span>
          <select data-set="guess_time" ${dis}>${opts(m.guess_times, lb.guess_time)}</select></label>
      </div>
      <p class="hint">시간이 다 되면 그리던 그림·쓰던 답이 그대로 자동으로 제출됩니다.
        지금 인원이면 스케치북 한 권이 <b>${lb.steps}장</b>입니다.${lb.even ? ' (짝수 인원이라 제시어를 정한 사람이 자기 제시어를 먼저 그립니다)' : ''}</p>
      <div class="rl-cathead">
        <h3>제시어 분류 <span class="hint">(여러 개 고를 수 있어요 · ${cats.length}개, 제시어 ${lb.words}개)</span></h3>
        ${host ? `<span class="rl-catbtns">
          <button class="mini ghost" data-act="rl-cats-all" ${cats.length === m.cats.length ? 'disabled' : ''}>모두 고르기</button>
          <button class="mini ghost" data-act="rl-cats-none" ${cats.length ? '' : 'disabled'}>모두 빼기</button></span>` : ''}
      </div>
      <div class="rl-catpick">${catRows}</div>
      <label class="rl-catopt wildopt ${lb.wild ? 'on' : ''} ${host ? '' : 'dis'}">
        <input type="checkbox" data-set="wild" ${lb.wild ? 'checked' : ''} ${dis}>
        <span>✍️ 아무거나 카드</span><small>가끔 나오면 제시어를 직접 써요</small></label>
      <p class="hint">각자 고른 분류에서 나온 카드 <b>${m.suggest}장</b> 중 하나를 꼭 골라야 해요. (다른 카드로 바꾸기 없음)
        분류를 ${m.suggest}개 이상 고르면 카드 3장이 모두 다른 분류에서 나와요.</p>`;
  }

  function myTurn(S) {
    const g = S.game;
    return !!(g && g.phase !== 'end' && g.task && !g.task.mine);
  }

  function renderKey(S) {
    const g = S.game;
    const k = { gid: g.gid, phase: g.phase, step: g.step, host: S.host, you: S.you };
    if (g.phase === 'end') { k.review = g.review; return k; }
    k.task = g.task;
    k.limit = g.limit;
    k.over = g.left !== null && g.left <= 0;
    return k;
  }

  // ------------------------------------------------------------ 진행 화면
  function renderGame(S) {
    const g = S.game;
    syncTask(g);
    return g.phase === 'end' ? renderReview(S) : renderPlay(S);
  }

  function renderPlay(S) {
    const g = S.game, t = g.task;
    const over = g.left !== null && g.left <= 0;
    const need = !!(t && !t.mine);
    let title = '', sub = '', body = '';

    if (!t) {
      title = `${KIND[g.phase]} 중`;
      sub = '이번 게임에는 참가하지 않았습니다. 게임이 끝나면 리뷰를 함께 볼 수 있어요.';
    } else if (g.phase === 'word') {
      if (!t.mine) {
        const hasWild = t.suggest.some(o => o.wild);
        const open = hasWild && local.wild === `${g.gid}:${g.step}`;
        title = '내 스케치북의 제시어를 고르세요';
        sub = '카드 하나를 고르면 다른 사람들이 그 제시어를 그리고 맞히게 됩니다. 리뷰 전까지는 나만 볼 수 있어요.' +
          (hasWild ? '<div class="rl-wildnote">🎉 <b>아무거나</b> 카드가 나왔어요! 누르면 원하는 제시어를 직접 쓸 수 있어요.</div>' : '');
        body = `
          <div class="rl-cards">
            ${t.suggest.map(o => o.wild
              ? `<button class="rl-card wild ${open ? 'on' : ''}" data-act="rl-wild"><span class="rl-cat">${esc(o.cat)}</span><b>${esc(o.word)} ✍️</b><small>직접 쓰기</small></button>`
              : `<button class="rl-card" data-act="rl-pick" data-word="${esc(o.word)}"><span class="rl-cat">${esc(o.cat)}</span><b>${esc(o.word)}</b></button>`).join('')}
          </div>
          ${open ? `<div class="row rl-write">
            <input id="rl-text" maxlength="${meta().max_word}" placeholder="그리고 싶은 제시어를 직접 써 주세요" value="${esc(local.text)}" autocomplete="off">
            <button class="primary" data-act="rl-send">정하기</button>
          </div>` : ''}`;
      } else {
        title = '제시어를 정했어요';
        sub = `내 제시어: <b class="rl-quote">${esc(t.mine.text)}</b> <span class="rl-cat">${esc(t.mine.cat || '')}</span>
          <div class="hint">다른 사람들을 기다리는 중…</div>`;
        body = '<div class="actions"><button class="ghost" data-act="rl-edit">다시 고르기</button></div>';
      }
    } else if (g.phase === 'draw') {
      const p = t.prev;
      const prompt = p.skipped ? '(빈칸)' : p.text;
      const promptBox = `
        <div class="rl-prompt">
          <span class="hint">${nameOf(p.by)}님이 ${g.step === 1 ? '정한 제시어' : '적은 내용'}${g.step === 1 && p.cat ? ` · <span class="rl-cat">${esc(p.cat)}</span>` : ''}</span>
          <div class="rl-quote">${esc(prompt)}</div>
          ${p.skipped ? '<div class="hint">앞 사람이 시간 안에 적지 못했어요. 자유롭게 아무거나 그려 주세요.</div>' : ''}
        </div>`;
      if (!t.mine) {
        title = '이걸 그림으로 그려 주세요';
        sub = '글자나 숫자는 쓰지 말고 그림으로만 표현해 주세요.';
        body = promptBox + `
          <div class="rl-tools">
            <button class="rl-tool" data-act="rl-tool" data-tool="1">✏️ 가는 펜</button>
            <button class="rl-tool" data-act="rl-tool" data-tool="2">🖊️ 굵은 펜</button>
            <button class="rl-tool" data-act="rl-tool" data-tool="3">🧽 지우개</button>
            <span class="rl-sp"></span>
            <button class="mini ghost" id="rl-undo" data-act="rl-undo">↶ 되돌리기</button>
            <button class="mini ghost" data-act="rl-clear">모두 지우기</button>
          </div>
          <div id="rl-pad-slot" class="rl-pad-slot"></div>
          <div class="actions">
            <button class="primary big" data-act="rl-send">다 그렸어요</button>
            ${g.limit ? '<span class="hint">시간이 다 되면 그린 데까지 자동으로 제출됩니다.</span>' : ''}
          </div>`;
      } else {
        title = '그림을 냈어요';
        sub = '<span class="hint">다른 사람들을 기다리는 중…</span>';
        body = promptBox + `<canvas class="rl-view rl-mine" data-ref="${esc(t.mine.ref)}"></canvas>
          ${over ? '' : '<div class="actions"><button class="ghost" data-act="rl-edit">고치기</button></div>'}`;
      }
    } else if (g.phase === 'guess') {
      const p = t.prev;
      const pic = `<div class="rl-picwrap"><span class="hint">${nameOf(p.by)}님의 그림</span>
        <canvas class="rl-view" data-ref="${esc(p.ref)}"></canvas>
        ${p.skipped ? '<div class="hint">앞 사람이 시간 안에 그리지 못했어요. 떠오르는 아무 말이나 적어 주세요.</div>' : ''}</div>`;
      if (!t.mine) {
        title = '이 그림은 무엇일까요?';
        sub = '보이는 대로 적어 주세요. 앞 장의 제시어는 볼 수 없어요.';
        body = pic + `
          <div class="row rl-write">
            <input id="rl-text" maxlength="${meta().max_guess}" placeholder="무엇을 그린 걸까요?" value="${esc(local.text)}" autocomplete="off">
            <button class="primary" data-act="rl-send">제출</button>
          </div>
          ${g.limit ? '<p class="hint">시간이 다 되면 쓰던 답이 자동으로 제출됩니다.</p>' : ''}`;
      } else {
        title = '답을 냈어요';
        sub = `내 답: <b class="rl-quote">${esc(t.mine.text) || '(빈칸)'}</b><div class="hint">다른 사람들을 기다리는 중…</div>`;
        body = pic + (over ? '' : '<div class="actions"><button class="ghost" data-act="rl-edit">고치기</button></div>');
      }
    }

    const banner = `
      <section class="card phase ${need ? 'mine' : ''}">
        ${need ? '<div class="yourturn">내 차례</div>' : ''}
        <div class="rl-head">
          <span class="rl-step">${g.step + 1} / ${g.steps}단계 · ${KIND[g.phase]}</span>
          ${g.limit ? '<span id="rl-timer" class="rl-timer"></span>' : ''}
        </div>
        <h2>${title}</h2>
        ${sub ? `<div class="sub">${sub}</div>` : ''}
        ${body}
      </section>`;
    const progress = `
      <section class="card">
        <div class="card-head"><h3>진행 상황</h3><span class="hint" id="rl-count"></span></div>
        <div id="rl-progress" class="rl-progress"></div>
        ${isHost() ? `<div class="actions"><button class="ghost mini" data-act="rl-force">기다리지 않고 넘어가기 (방장)</button>
          <span class="hint">연결이 끊긴 사람이 있을 때 쓰세요. 안 낸 칸은 비워 둡니다.</span></div>` : ''}
      </section>`;
    return banner + progress;
  }

  function updateProgress(S) {
    const g = S.game;
    const box = document.getElementById('rl-progress');
    if (!box) return;
    const done = new Set(g.done);
    const html = g.order.map(p => {
      const on = isOnline(p);
      return `<span class="rl-pp ${done.has(p) ? 'ok' : ''} ${on ? '' : 'off'}">
        <span class="dot ${on ? '' : 'offd'}"></span>${nameOf(p)}${p === S.you ? ' <small>(나)</small>' : ''}
        <b>${done.has(p) ? '✓' : '…'}</b></span>`;
    }).join('');
    if (box.dataset.sig !== html) { box.dataset.sig = html; box.innerHTML = html; }
    const cnt = document.getElementById('rl-count');
    if (cnt) cnt.textContent = `${done.size} / ${g.order.length}명 완료`;
  }

  function fmtTime(sec) {
    const s = Math.max(0, Math.ceil(sec));
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
  }

  /** 0.25초마다: 타이머 숫자 갱신 + 시간이 다 되면 자동 제출 */
  function tick() {
    if (!S || S.game_type !== ID || !S.game || S.game.phase === 'end') return;
    const g = S.game;
    if (!g.limit || local.deadline === null) return;
    const left = Math.max(0, (local.deadline - Date.now()) / 1000);
    const el = document.getElementById('rl-timer');
    if (el) {
      el.textContent = left > 0 ? '⏱ ' + fmtTime(left) : '⏱ 시간 끝!';
      el.classList.toggle('low', left <= 10);
    }
    if (left <= 0 && g.task && !g.task.mine) {
      const key = `${g.gid}:${g.step}`;
      if (local.autoSent !== key && !local.sending) {
        local.autoSent = key;
        send(true);
      }
    }
  }

  async function send(auto) {
    const g = S.game, t = g.task;
    if (!t || t.mine || local.sending) return;
    let body;
    if (g.phase === 'draw') {
      if (!auto && !pad.strokes.length && !confirm('아직 아무것도 그리지 않았어요. 빈 그림으로 낼까요?')) return;
      body = { strokes: pad.strokes };
    } else {
      const inp = document.getElementById('rl-text');
      const text = ((inp ? inp.value : local.text) || '').trim();
      if (!text && !auto) {
        toast(g.phase === 'word' ? '쓰고 싶은 제시어를 입력해 주세요.' : '답을 적어 주세요.');
        if (inp) inp.focus();
        return;
      }
      body = { text };
    }
    local.sending = true;
    try { await act('submit', { ...body, auto: !!auto }); } finally { local.sending = false; }
  }

  async function edit() {
    const g = S.game, t = g.task;
    if (!t || !t.mine) return;
    if (t.mine.kind === 'draw') {
      try { pad.load(await loadBlob(g.gid, t.mine.ref)); } catch (e) { toast(e.message); return; }
    } else {
      local.text = t.mine.free || g.phase === 'guess' ? (t.mine.text || '') : '';
      if (t.mine.free) local.wild = `${g.gid}:${g.step}`;     // 직접 쓴 제시어였으면 입력칸을 다시 열어 둠
    }
    saveDraft();
    await act('unsubmit');
  }

  // ------------------------------------------------------------ 리뷰
  const label = (e, s) => (s === 0 ? '제시어' + (e.cat ? ` · ${e.cat}` : '') : e.kind === 'draw' ? '그림' : '추측');
  const norm = s => String(s || '').replace(/\s+/g, '').toLowerCase();

  function pageHtml(e, s, fresh) {
    const head = `<div class="rl-page-head"><span class="rl-no">${s + 1}</span><b>${nameOf(e.by)}</b><span class="hint">님의 ${label(e, s)}</span></div>`;
    const body = e.kind === 'draw'
      ? `<canvas class="rl-view" data-ref="${esc(e.ref)}"></canvas>${e.skipped ? '<div class="hint">시간 안에 그리지 못했어요</div>' : ''}`
      : `<div class="rl-text ${s === 0 ? 'first' : ''}">${e.skipped ? '<span class="rl-blank">(빈칸 — 시간 안에 적지 못함)</span>' : esc(e.text)}</div>`;
    return `<div class="rl-page ${fresh ? 'fresh' : ''}" ${fresh ? 'id="rl-fresh"' : ''}>${head}${body}</div>`;
  }

  function verdictText(ch) {
    const first = ch.entries[0], last = ch.entries[ch.entries.length - 1];
    if (!first || !last || last.kind !== 'text') return '';
    if (!last.skipped && norm(first.text) === norm(last.text)) return '🎯 처음 제시어가 끝까지 그대로 전달됐어요!';
    return `처음 「${first.text}」 → 마지막 「${last.skipped ? '(빈칸)' : last.text}」`;
  }

  function renderReview(S) {
    const g = S.game, rv = g.review;
    const cur = rv.chain;
    const followKey = `${g.gid}:${cur}`;
    if (local.follow !== followKey) { local.follow = followKey; state.view = null; }
    const sel = state.view === null ? cur : state.view;
    const ch = rv.chains[sel];
    const owner = g.order[cur];
    const canCtl = isHost() || S.you === owner;
    const total = g.steps;
    const complete = ch.entries.length >= total;

    const tabs = g.order.map((o, i) => {
      const open = rv.all || i <= cur;
      return `<button class="rl-tab ${i === sel ? 'on' : ''} ${!rv.all && i === cur ? 'live' : ''}" data-act="rl-view" data-i="${i}" ${open ? '' : 'disabled'}>${open ? '' : '🔒 '}${nameOf(o)}</button>`;
    }).join('');

    const liveChain = !rv.all && sel === cur;
    const pages = ch.entries.map((e, s) => pageHtml(e, s, liveChain && s === rv.step && !(cur === 0 && s === 0)))
      .join('<div class="rl-arrow">↓</div>');
    const remain = total - ch.entries.length;
    const more = remain > 0 ? `<div class="rl-more">남은 장 ${remain}장</div>` : '';
    const verdict = complete ? `<div class="rl-verdict">${esc(verdictText(ch))}</div>` : '';

    let controls = '';
    if (!rv.all) {
      const lastPage = rv.step >= total - 1, lastChain = cur >= g.order.length - 1;
      const next = !lastPage ? '다음 장 ▶' : (lastChain ? '리뷰 마치기 ✓' : '다음 스케치북 ▶');
      controls = `<div class="rl-ctl">
        ${sel !== cur ? `<button class="ghost" data-act="rl-view" data-i="${cur}">지금 넘기는 스케치북으로</button>` : ''}
        ${canCtl
          ? `<button class="primary big" data-act="rl-next">${next}</button>
             ${!lastPage ? '<button class="ghost" data-act="rl-rest">이 스케치북 끝까지</button>' : ''}
             ${isHost() ? '<button class="ghost mini" data-act="rl-all">전부 한꺼번에 공개</button>' : ''}`
          : `<span class="hint">${nameOf(owner)}님이나 방장이 한 장씩 넘깁니다.</span>`}
      </div>`;
    }

    const banner = `
      <section class="card phase end good">
        <h2>${rv.all ? '모든 스케치북 공개 완료!' : '리뷰 시간! 🎉'}</h2>
        <div class="sub">${rv.all
          ? '스케치북을 골라 다시 보거나, <b>이미지로 저장</b>해 보세요.'
          : `지금은 <b>${nameOf(owner)}님의 스케치북</b>을 넘기는 중입니다. (${cur + 1} / ${g.order.length}권)`}</div>
        <div class="actions">${rv.all ? endActions() : '<button class="ghost mini" data-act="to-lobby">먼저 대기실로 가기</button>'}</div>
      </section>`;

    return banner + `
      <section class="card rl-review">
        <div class="rl-tabs">${tabs}</div>
        <div class="card-head">
          <h3>${nameOf(ch.owner)}님의 스케치북 <span class="hint">${ch.entries.length} / ${total}장</span></h3>
          ${complete ? `<button class="mini" data-act="rl-save" data-i="${sel}">🖼️ 이미지로 저장</button>` : ''}
        </div>
        <div class="rl-pages">${pages}${more}${verdict}</div>
        ${controls}
      </section>`;
  }

  // ------------------------------------------------------------ 고화질 이미지 저장
  const C = { paper: '#f7f4ec', card: '#ffffff', line: '#ddd6c6', ink: '#1d1d1f', muted: '#8b8577', accent: '#4a6cf7', first: '#eef2ff' };
  const font = (weight, px) => `${weight} ${Math.round(px)}px ${FONT}`;

  function wrapText(ctx, text, maxW) {
    const lines = [];
    let line = '';
    for (const ch of String(text)) {
      const next = line + ch;
      if (line && ctx.measureText(next).width > maxW) { lines.push(line.trimEnd()); line = ch.trim() ? ch : ''; }
      else line = next;
    }
    if (line) lines.push(line);
    return lines.length ? lines : [''];
  }

  function rrect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }

  /** 그림 너비 dw 기준으로 전체 배치를 계산 */
  function layout(ch, dw) {
    const u = dw / 1200;
    const m = document.createElement('canvas').getContext('2d');
    const pad = Math.round(64 * u);
    let y = pad + Math.round(200 * u);
    const items = ch.entries.map((e, s) => {
      if (s > 0) y += Math.round(80 * u);
      const it = { e, s, y, headH: Math.round(66 * u) };
      if (e.kind === 'draw') it.bodyH = Math.round(dw * H / W);
      else {
        m.font = font(800, 60 * u);
        it.lines = wrapText(m, e.skipped ? '(빈칸 — 시간 안에 적지 못함)' : e.text, dw - 120 * u);
        it.bodyH = Math.round(it.lines.length * 82 * u + 76 * u);
      }
      y += it.headH + it.bodyH;
      return it;
    });
    m.font = font(700, 36 * u);
    const vLines = wrapText(m, verdictText(ch), dw - 80 * u);
    const vY = y + Math.round(56 * u);
    const vH = Math.round(vLines.length * 50 * u + 50 * u);
    y = vY + vH + Math.round(60 * u);
    const footY = y;
    y += Math.round(40 * u) + pad;
    return { dw, u, pad, items, vLines, vY, vH, footY, Wd: dw + pad * 2, Hd: y };
  }

  function buildImage(g, ch, strokes) {
    // 휴대폰 브라우저의 캔버스 한도(약 1,600만 픽셀) 안에서 가능한 가장 큰 크기로
    let lay = null;
    for (const dw of [1600, 1400, 1200, 1000, 800, 640]) {
      lay = layout(ch, dw);
      if (lay.Wd * lay.Hd <= 15.5e6) break;
    }
    const { u, pad, dw } = lay;
    const cv = document.createElement('canvas');
    cv.width = lay.Wd; cv.height = lay.Hd;
    const ctx = cv.getContext('2d');
    ctx.fillStyle = C.paper; ctx.fillRect(0, 0, cv.width, cv.height);
    ctx.textBaseline = 'alphabetic'; ctx.textAlign = 'left';

    // 머리말
    const d = new Date();
    const date = `${d.getFullYear()}.${String(d.getMonth() + 1).padStart(2, '0')}.${String(d.getDate()).padStart(2, '0')}`;
    ctx.fillStyle = C.accent; ctx.font = font(800, 30 * u);
    ctx.fillText('그림 릴레이', pad, pad + 36 * u);
    ctx.fillStyle = C.ink; ctx.font = font(800, 68 * u);
    ctx.fillText(`${rawName(ch.owner)}님의 스케치북`, pad, pad + 118 * u);
    ctx.fillStyle = C.muted; ctx.font = font(500, 28 * u);
    ctx.fillText(`${g.order.length}명 · ${g.steps}장 · ${date}`, pad, pad + 166 * u);

    lay.items.forEach(it => {
      const cx = lay.Wd / 2;
      if (it.s > 0) {   // ↓ 화살표
        const ay = it.y - 40 * u;
        ctx.strokeStyle = C.muted; ctx.lineWidth = 6 * u; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
        ctx.beginPath(); ctx.moveTo(cx, ay - 22 * u); ctx.lineTo(cx, ay + 18 * u);
        ctx.moveTo(cx - 16 * u, ay + 4 * u); ctx.lineTo(cx, ay + 20 * u); ctx.lineTo(cx + 16 * u, ay + 4 * u); ctx.stroke();
      }
      // 번호 · 이름 · 종류
      const hy = it.y + 30 * u;
      ctx.fillStyle = C.accent;
      ctx.beginPath(); ctx.arc(pad + 24 * u, hy, 24 * u, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#fff'; ctx.font = font(800, 26 * u); ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(String(it.s + 1), pad + 24 * u, hy + 1 * u);
      ctx.textAlign = 'left';
      ctx.fillStyle = C.ink; ctx.font = font(800, 34 * u);
      const nm = rawName(it.e.by);
      ctx.fillText(nm, pad + 62 * u, hy);
      const nw = ctx.measureText(nm).width;
      ctx.fillStyle = C.muted; ctx.font = font(500, 30 * u);
      ctx.fillText(`님의 ${label(it.e, it.s)}`, pad + 62 * u + nw + 4 * u, hy);
      ctx.textBaseline = 'alphabetic';

      const by = it.y + it.headH;
      const r = 22 * u;
      if (it.e.kind === 'draw') {
        ctx.save(); rrect(ctx, pad, by, dw, it.bodyH, r); ctx.clip();
        paintStrokes(ctx, strokes[it.s] || [], pad, by, dw);
        ctx.restore();
        ctx.strokeStyle = C.line; ctx.lineWidth = 4 * u; rrect(ctx, pad, by, dw, it.bodyH, r); ctx.stroke();
      } else {
        ctx.fillStyle = it.s === 0 ? C.first : C.card; rrect(ctx, pad, by, dw, it.bodyH, r); ctx.fill();
        ctx.strokeStyle = C.line; ctx.lineWidth = 4 * u; ctx.stroke();
        ctx.fillStyle = it.e.skipped ? C.muted : C.ink; ctx.font = font(800, 60 * u);
        ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
        it.lines.forEach((ln, k) => ctx.fillText(ln, cx, by + 38 * u + 41 * u + k * 82 * u));
        ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic';
      }
    });

    // 처음 → 마지막 비교
    if (lay.vLines.length && lay.vLines[0]) {
      ctx.fillStyle = 'rgba(255, 191, 71, .18)'; rrect(ctx, pad, lay.vY, dw, lay.vH, 22 * u); ctx.fill();
      ctx.fillStyle = '#8a5a00'; ctx.font = font(700, 36 * u); ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      lay.vLines.forEach((ln, k) => ctx.fillText(ln, lay.Wd / 2, lay.vY + 25 * u + 25 * u + k * 50 * u));
    }
    ctx.fillStyle = C.muted; ctx.font = font(500, 26 * u); ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillText('그림 릴레이 · 보드게임 라운지', lay.Wd / 2, lay.footY + 20 * u);
    return cv;
  }

  async function exportChain(i) {
    const g = S.game;
    const ch = g.review.chains[i];
    if (!ch || ch.entries.length < g.steps) { toast('끝까지 공개된 스케치북만 저장할 수 있어요.'); return; }
    toast('이미지를 만드는 중…');
    let strokes;
    try {
      strokes = await Promise.all(ch.entries.map(e => (e.kind === 'draw' ? loadBlob(g.gid, e.ref) : null)));
    } catch (e) {
      toast('그림을 불러오지 못했어요: ' + e.message);
      return;
    }
    const cv = buildImage(g, ch, strokes);
    const d = new Date();
    const stamp = `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}`;
    const file = `그림릴레이_${rawName(ch.owner).replace(/[\\/:*?"<>|\s]+/g, '_')}_${stamp}.png`;
    cv.toBlob(blob => {
      if (!blob) { toast('이미지를 만들지 못했어요.'); return; }
      showImage(blob, file, cv.width, cv.height);
    }, 'image/png');
  }

  function closeOverlay() {
    const ov = document.getElementById('rl-overlay');
    if (ov) ov.remove();
    if (local.overlayUrl) { URL.revokeObjectURL(local.overlayUrl); local.overlayUrl = null; }
  }

  function showImage(blob, file, w, h) {
    closeOverlay();
    const url = URL.createObjectURL(blob);
    local.overlayUrl = url;
    // 안드로이드 앱 안에서는 다운로드 링크가 동작하지 않으므로 앱에 이미지를 넘겨 사진첩에 저장한다
    const app = window.BoardGameApp && window.BoardGameApp.saveImage ? window.BoardGameApp : null;
    const ov = document.createElement('div');
    ov.className = 'rl-overlay';
    ov.id = 'rl-overlay';
    ov.innerHTML = `
      <div class="rl-ov-box" role="dialog" aria-label="이미지 저장">
        <div class="rl-ov-bar">
          <b>이미지 저장</b>
          <span class="hint">${w} × ${h}px · ${(blob.size / 1048576).toFixed(1)}MB</span>
          ${app ? '<button class="primary" data-save>사진첩에 저장</button>'
                : `<a class="btnlike primary" href="${url}" download="${esc(file)}">다운로드</a>`}
          <button data-close>닫기</button>
        </div>
        <p class="hint">${app ? "휴대폰 사진첩의 '보드게임 라운지' 앨범에 저장돼요."
                              : '휴대폰에서 다운로드가 안 되면 아래 이미지를 길게 눌러 저장하세요.'}</p>
        <div class="rl-ov-img"><img src="${url}" alt="스케치북 전체 이미지"></div>
      </div>`;
    ov.addEventListener('click', e => {
      if (e.target === ov || e.target.closest('[data-close]')) closeOverlay();
      else if (app && e.target.closest('[data-save]')) {
        toast('저장하는 중…');
        const reader = new FileReader();
        reader.onload = () => app.saveImage(reader.result, file);
        reader.onerror = () => toast('이미지를 읽지 못했어요.');
        reader.readAsDataURL(blob);
      }
    });
    document.body.appendChild(ov);
  }

  // ------------------------------------------------------------ 매 폴링마다
  function afterRender(S, full) {
    const g = S.game;
    if (!ticker) ticker = setInterval(tick, 250);
    if (g.phase !== 'end') {
      local.deadline = g.left === null || g.left === undefined ? null : Date.now() + g.left * 1000;
      updateProgress(S);
      const slot = document.getElementById('rl-pad-slot');
      if (slot && pad) {
        pad.enabled = true;
        if (pad.cv.parentNode !== slot) { slot.appendChild(pad.cv); pad.redraw(); }
        syncTools();
      }
      tick();
    }
    paintViews();
    if (full && g.phase === 'end' && state.view === null) {
      const fresh = document.getElementById('rl-fresh');
      const fk = `${g.gid}:${g.review.chain}.${g.review.step}`;
      if (fresh && local.lastFresh && local.lastFresh !== fk) fresh.scrollIntoView({ block: 'center', behavior: 'smooth' });
      local.lastFresh = fk;
    }
  }

  document.addEventListener('keydown', e => {
    if (!S || S.game_type !== ID || !S.game) return;
    if (e.key === 'Escape') closeOverlay();
    if (e.target.id === 'rl-text' && e.key === 'Enter' && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); send(false); }
    if ((e.ctrlKey || e.metaKey) && (e.key || '').toLowerCase() === 'z' && e.target.tagName !== 'INPUT' && document.getElementById('rl-pad-slot')) {
      e.preventDefault(); pad && pad.undo();
    }
  });
  document.addEventListener('input', e => {
    if (e.target.id === 'rl-text') { local.text = e.target.value; saveDraft(); }
  });

  window.GAMES = window.GAMES || {};
  window.GAMES[ID] = {
    state,
    rulesHtml,
    renderSettings,
    renderGame,
    renderKey,
    afterRender,
    myTurn,
    reset() {
      state.view = null;
      blobs.clear();
      local.key = ''; local.autoSent = ''; local.follow = ''; local.lastFresh = ''; local.wild = '';
      closeOverlay();
    },
    actions: {
      'rl-pick': b => act('submit', { text: b.dataset.word }),
      'rl-wild': () => {
        const g = S.game;
        local.wild = `${g.gid}:${g.step}`;
        render(true);
        const inp = document.getElementById('rl-text');
        if (inp) inp.focus();
      },
      'rl-cats-all': () => act('settings', { cats_all: true }),
      'rl-cats-none': () => act('settings', { cats_all: false }),
      'rl-send': () => send(false),
      'rl-edit': () => edit(),
      'rl-tool': b => { pad.tool = Number(b.dataset.tool); syncTools(); },
      'rl-undo': () => pad.undo(),
      'rl-clear': () => { if (pad.strokes.length && confirm('그림을 모두 지울까요?')) pad.clear(); },
      'rl-force': () => {
        const g = S.game;
        const left = g.order.filter(p => !g.done.includes(p)).map(rawName);
        if (!confirm(`${left.join(', ')}님이 아직 내지 않았어요.\n기다리지 않고 다음 단계로 넘어갈까요? (안 낸 칸은 비워 둡니다)`)) return;
        return act('force');
      },
      'rl-next': () => act('rv_next'),
      'rl-rest': () => act('rv_rest'),
      'rl-all': () => { if (confirm('남은 스케치북을 모두 한꺼번에 공개할까요?')) return act('rv_all'); },
      'rl-view': b => { state.view = Number(b.dataset.i) === S.game.review.chain && !S.game.review.all ? null : Number(b.dataset.i); render(true); },
      'rl-save': b => exportChain(Number(b.dataset.i)),
    },
  };
})();
