'use strict';
/* 개미굴 스파이 — 화면 모듈 (공통 인터페이스는 app.js 맨 위 설명 참고) */
(function () {
  const ID = 'tunnel';
  const N = 1, E = 2, S_ = 4, W = 8;
  const local = { key: '', sel: null, rot: 0, turnAt: null, nextAt: null, ticker: null, polled: '' };
  const meta = () => gameMeta(ID);
  const now = () => performance.now();
  const inGame = () => S && S.game_type === ID && S.game;
  const rot180 = b => ((b << 2) | (b >> 2)) & 15;
  const TOOL_IC = { jaw: '🦷', feel: '📡', leg: '🦵' };
  const toolName = t => meta().tools[t];
  /** 받침이 있으면 '을', 없으면 '를' (턱을 · 다리를 · 더듬이를) */
  const obj = w => { const c = w.charCodeAt(w.length - 1) - 0xAC00; return w + (c >= 0 && c % 28 ? '을' : '를'); };

  function rulesHtml() {
    return `
    <ol class="howto">
      <li>라운드마다 역할을 몰래 받아요. 대부분 <b>🐜 일개미</b>이고 <b>🕵️ 흰개미 스파이</b>가 몇 명 섞여 있어요. (역할 카드 한 장은 남겨 둬서 스파이가 몇 명인지 정확히는 몰라요)</li>
      <li>왼쪽 <b>개미집</b>에서 오른쪽 <b>목표 카드 3장</b> 쪽으로 굴을 파요. 셋 중 하나만 <b>🍯 꿀단지</b>, 나머지는 <b>🪨 돌덩이</b>예요.</li>
      <li>내 차례에는 카드 한 장을 내요: <b>굴 카드 놓기</b> · <b>행동 카드 쓰기</b> · <b>아무 카드나 1장 버리기</b>.</li>
      <li><b>굴 카드</b>는 맞닿는 면이 모두 맞게(굴은 굴끼리, 흙은 흙끼리) 놓고, 개미집에서 굴이 이어져야 해요. 카드는 180도 돌려 놓을 수 있어서, ㅏ자 카드라면 <b>ㅏ / ㅓ</b> 두 방향 중 골라 놓아요. 돌멩이로 막힌 굴은 길을 잇지 못해요.</li>
      <li><b>🤕 다침</b>(🦷 턱 · 📡 더듬이 · 🦵 다리): 다른 사람에게 써서 굴을 못 파게 해요. 한 곳이라도 다치면 굴 카드를 못 놓아요. <b>💊 치료</b>로 고쳐요.</li>
      <li><b>🔍 정찰</b>: 목표 카드 하나를 나만 몰래 봐요. <b>💥 무너뜨리기</b>: 판의 굴 카드 하나를 없애요.</li>
      <li><b>🃏 뽑기 버튼 규칙</b>(설정): 카드를 낸 뒤 <b>카드 뽑기</b>를 직접 눌러야 해요. <b>다음 사람이 카드를 내기 전에</b> 안 누르면 그 카드는 못 받고, 손패가 1장 줄어든 채로 계속해요!</li>
      <li>개미집에서 이어진 굴이 <b>꿀단지에 닿으면 일개미 승리</b>. 모두의 손패가 떨어질 때까지 못 닿으면 <b>스파이 승리</b>.</li>
      <li>점수는 <b>🍯 꿀 카드</b>(꿀 1개 16장 · 2개 8장 · 3개 4장, 모두 28장)로 받아요. 꿀 카드 더미는 게임 내내 하나를 같이 써요.</li>
      <li><b>일개미 승리</b>: 일개미 수만큼 꿀 카드를 뒤집고, 꿀단지에 닿게 한 일개미부터 <b>오른쪽(차례 반대 방향)</b>으로 돌아가며 남은 것 중 가장 큰 카드를 한 장씩 가져가요. 스파이가 닿게 했다면 그 스파이 오른쪽 첫 일개미부터! 스파이는 못 받아요.</li>
      <li><b>스파이 승리</b>: 스파이 1명이면 꿀 <b>4개</b>, 2~3명이면 <b>3개씩</b>, 4명이면 <b>2개씩</b>을 꿀 카드로 받아요. 라운드가 모두 끝나면 꿀이 가장 많은 사람이 승리!</li>
      <li>카드 수는 원작과 같아요: 굴 카드 40장(이어진 굴 31 · 막힌 굴 9) + 개미집 1 + 목표 3, 행동 카드 27장(다침 9 · 치료 9 · 정찰 6 · 무너뜨리기 3), 역할 카드 11장(스파이 4 · 일개미 7).</li>
    </ol>`;
  }

  function renderSettings(S, host) {
    const lb = S.lobby, m = meta();
    const dis = host ? '' : 'disabled';
    const opts = (list, cur) => list.map(([v, t]) => `<option value="${v}" ${String(v) === String(cur) ? 'selected' : ''}>${esc(t)}</option>`).join('');
    return `
      <div class="rl-set">
        <label><span>라운드</span><select data-set="rounds" ${dis}>${opts(m.rounds.map(v => [v, `${v}라운드`]), lb.rounds)}</select></label>
        <label><span>차례 제한 시간</span><select data-set="turn_time" ${dis}>${opts(m.turn_times.map(v => [v, v ? `${v}초` : '없음']), lb.turn_time)}</select></label>
      </div>
      <label class="role-opt ${lb.draw_button ? 'on' : ''} ${host ? '' : 'dis'}">
        <input type="checkbox" data-set="draw_button" ${lb.draw_button ? 'checked' : ''} ${dis}>
        <span class="chip neutral">🃏 뽑기 버튼 규칙</span>
        <span class="rdesc">카드를 낸 뒤 '카드 뽑기'를 직접 눌러야 해요. 다음 사람이 카드를 내기 전에 안 누르면 그 카드는 못 받고 손패가 1장 줄어요. 끄면 카드를 내자마자 자동으로 뽑아요.</span>
      </label>
      <p class="hint">${lb.preview_n}명 기준: 역할 카드 스파이 ${lb.spies}장 + 일개미 ${lb.ants}장 중 ${lb.preview_n}장을 몰래 나눠 줘요 (1장은 남김). 손패는 ${lb.hand}장.
        차례 제한 시간을 넘기면 카드 1장을 자동으로 버려요.</p>`;
  }

  function myTurn(S) {
    const g = S.game;
    return !!(g && g.phase === 'play' && (g.turn === S.you || g.draw_wait === S.you));
  }

  // ------------------------------------------------------------ 카드 그림 (세로로 긴 2:3 카드, 100 × 150)
  const DIRT = '#4b3526', SOIL = '#3b2a1e', TUN = '#e6c792', ROCK = '#8f877b';
  const VB = 'viewBox="0 0 100 150"';
  const ARM = [[N, '<rect x="33" y="0" width="34" height="75"/>'], [E, '<rect x="50" y="58" width="50" height="34"/>'],
    [S_, '<rect x="33" y="75" width="34" height="75"/>'], [W, '<rect x="0" y="58" width="50" height="34"/>']];
  const STUB = [[N, '<rect x="33" y="0" width="34" height="38"/>', 50, 40], [E, '<rect x="74" y="58" width="26" height="34"/>', 72, 75],
    [S_, '<rect x="33" y="112" width="34" height="38"/>', 50, 110], [W, '<rect x="0" y="58" width="26" height="34"/>', 28, 75]];
  const SPECK = `<g fill="${SOIL}"><circle cx="14" cy="22" r="4"/><circle cx="84" cy="27" r="3"/><circle cx="17" cy="128" r="3"/><circle cx="85" cy="124" r="4"/><circle cx="62" cy="14" r="2"/><circle cx="20" cy="104" r="2"/></g>`;

  function tunnelSvg(exits, dead, extra = '', cls = '') {
    let tun = '', rocks = '';
    if (!dead) {
      tun = ARM.filter(([s]) => exits & s).map(([, r]) => r).join('') + (exits ? '<rect x="33" y="58" width="34" height="34" rx="9"/>' : '');
    } else {
      STUB.filter(([s]) => exits & s).forEach(([, r, cx, cy]) => {
        tun += r;
        rocks += `<circle cx="${cx}" cy="${cy}" r="13" fill="${ROCK}" stroke="#2a1e15" stroke-width="3"/>`;
      });
    }
    return `<svg class="tn-svg ${cls}" ${VB} aria-hidden="true"><rect width="100" height="150" rx="8" fill="${DIRT}"/>${SPECK}<g fill="${TUN}">${tun}</g>${rocks}${extra}</svg>`;
  }
  const emo = (e, size = 40, y = 89) => `<text x="50" y="${y}" text-anchor="middle" font-size="${size}">${e}</text>`;

  function cellSvg(g, c) {
    if (c.kind === 'start') return tunnelSvg(c.exits, false, emo('🐜', 36, 88), 'start');
    if (c.kind === 'goal') {
      if (c.hidden) {
        const peek = g.peeks && g.peeks[c.goal];
        const tip = peek ? `<text x="78" y="34" text-anchor="middle" font-size="26">${peek === 'gold' ? '🍯' : '🪨'}</text>` : '';
        return `<svg class="tn-svg goalback" ${VB} aria-hidden="true"><rect width="100" height="150" rx="8" fill="#2a3a63"/>
          <rect x="7" y="7" width="86" height="136" rx="7" fill="none" stroke="#7aa2ff" stroke-opacity=".45" stroke-width="3" stroke-dasharray="6 5"/>
          <text x="50" y="93" text-anchor="middle" font-size="50" font-weight="800" fill="#cfe0ff">?</text>${tip}</svg>`;
      }
      return tunnelSvg(c.exits, false, emo(c.gold ? '🍯' : '🪨', 40, 89), c.gold ? 'gold' : 'stone');
    }
    return tunnelSvg(c.exits, c.dead);
  }

  function cardFace(c, rot) {
    if (c.type === 'path') return tunnelSvg(rot ? rot180(c.exits) : c.exits, c.dead);
    if (c.type === 'break') return `<span class="tn-act break"><i>${TOOL_IC[c.tool]}</i><b>${toolName(c.tool)}</b><small>다침</small></span>`;
    if (c.type === 'fix') return `<span class="tn-act fix"><i>${c.tools.map(t => TOOL_IC[t]).join('')}</i><b>${c.tools.map(toolName).join('·')}</b><small>치료</small></span>`;
    if (c.type === 'scout') return '<span class="tn-act scout"><i>🔍</i><b>정찰</b><small>목표 보기</small></span>';
    return '<span class="tn-act cavein"><i>💥</i><b>무너뜨리기</b><small>굴 없애기</small></span>';
  }

  // ------------------------------------------------------------ 상태
  const selCard = g => (g.hand || []).find(c => c.id === local.sel) || null;
  const pathCells = g => g.board.filter(c => c.kind === 'path');
  const hiddenGoals = g => g.board.filter(c => c.kind === 'goal' && c.hidden);

  function usable(g, c) {
    const me = S.you;
    if (c.type === 'path') return !g.broken[me].length && (g.spots[c.id] || []).length > 0;
    if (c.type === 'break') return g.order.some(p => p !== me && !g.broken[p].includes(c.tool));
    if (c.type === 'fix') return g.order.some(p => c.tools.some(t => g.broken[p].includes(t)));
    if (c.type === 'scout') return hiddenGoals(g).length > 0;
    return pathCells(g).length > 0;
  }

  function ensureSel(g) {
    const key = `${g.round}:${g.phase}`;
    if (key !== local.key) { local.key = key; local.sel = null; local.rot = 0; }
    if (local.sel !== null && !selCard(g)) { local.sel = null; local.rot = 0; }
  }

  function renderKey(S) {
    const g = S.game;
    ensureSel(g);
    return { g: { ...g, turn_left: null, next_in: null, log: null }, sel: local.sel, rot: local.rot,
      you: S.you, host: S.host, on: g.order.map(p => !!isOnline(p)) };
  }

  // ------------------------------------------------------------ 판
  function boardHtml(g, active) {
    const [x0, x1, y0, y1] = meta().bounds;
    const at = {};
    g.board.forEach(c => { at[`${c.x},${c.y}`] = c; });
    const sel = active ? selCard(g) : null;
    const spots = new Set(), targets = new Set();
    let ghost = 0;
    if (sel && sel.type === 'path') {
      (g.spots[sel.id] || []).filter(s => s[2] === local.rot).forEach(s => spots.add(`${s[0]},${s[1]}`));
      ghost = local.rot ? rot180(sel.exits) : sel.exits;
    } else if (sel && sel.type === 'cavein') {
      pathCells(g).forEach(c => targets.add(`${c.x},${c.y}`));
    } else if (sel && sel.type === 'scout') {
      hiddenGoals(g).forEach(c => targets.add(`${c.x},${c.y}`));
    }
    const last = g.last && g.last.x !== undefined ? `${g.last.x},${g.last.y}` : '';
    let cells = '';
    for (let y = y0; y <= y1; y++) {
      for (let x = x0; x <= x1; x++) {
        const k = `${x},${y}`, c = at[k];
        const spot = `data-xy="${k}"`, data = `${spot} data-act="tn-cell" data-x="${x}" data-y="${y}"`;
        if (spots.has(k)) {
          cells += `<button class="tn-cell spot" ${data} aria-label="여기에 놓기">${tunnelSvg(ghost, sel.dead, '', 'ghost')}</button>`;
        } else if (c && targets.has(k)) {
          cells += `<button class="tn-cell target ${sel.type}" ${data} aria-label="${sel.type === 'scout' ? '이 목표 보기' : '이 굴 무너뜨리기'}">${cellSvg(g, c)}</button>`;
        } else if (c) {
          cells += `<div class="tn-cell ${c.kind} ${k === last ? 'last' : ''}" ${spot}>${cellSvg(g, c)}</div>`;
        } else {
          cells += `<div class="tn-cell empty ${k === last ? 'gone' : ''}" ${spot}></div>`;
        }
      }
    }
    return `<div class="tn-boardwrap"><div class="tn-board" style="grid-template-columns:repeat(${x1 - x0 + 1}, minmax(0, 1fr))">${cells}</div></div>`;
  }

  // ------------------------------------------------------------ 손패와 조작
  function roleBox(g) {
    if (!g.me || !g.role) return '';
    const spy = g.role === 'spy';
    const peeks = Object.entries(g.peeks || {}).map(([i, v]) =>
      `<span class="tag ${v === 'gold' ? 'done' : ''}">${meta().goal_names[i]} = ${v === 'gold' ? '🍯 꿀단지' : '🪨 돌덩이'}</span>`).join('');
    return `<div class="tn-role ${spy ? 'spy' : 'ant'}">
      <span class="tn-role-ic">${spy ? '🕵️' : '🐜'}</span>
      <span><b>나는 ${spy ? '흰개미 스파이' : '일개미'}</b><br><small>${spy ? '굴이 꿀단지에 닿지 못하게 몰래 방해하세요!' : '동료와 함께 꿀단지까지 굴을 이으세요!'}</small></span>
      ${peeks ? `<span class="tn-peeks">정찰: ${peeks}</span>` : ''}
    </div>`;
  }

  function drawBox(g) {
    if (!g.me) return '';
    if (!g.draw_button) return `<p class="hint tn-autodraw">카드를 내면 자동으로 한 장 뽑아요. (남은 더미 ${g.deck}장)</p>`;
    const can = g.draw_wait === S.you && g.deck > 0;
    const msg = can ? '다음 사람이 카드를 내기 전에 누르세요!'
      : (!g.deck ? '더미가 비었어요' : '카드를 낸 뒤에 누를 수 있어요');
    return `<div class="tn-drawbox ${can ? 'on' : ''}">
      <button class="tn-draw" data-act="tn-draw" ${can ? '' : 'disabled'}>🃏 카드 뽑기</button>
      <span class="hint">${msg}${g.lost[S.you] ? ` · 이번 라운드 못 뽑은 카드 ${g.lost[S.you]}장` : ''}</span>
    </div>`;
  }

  const spotCount = (g, c, rot) => (g.spots[c.id] || []).filter(s => s[2] === rot).length;
  /** 굴 모양 이름 (180도 돌리면 ㅏ ↔ ㅓ, ㅜ ↔ ㅗ, ┐ ↔ └, ┌ ↔ ┘) */
  const SHAPE = { [N | E | S_]: 'ㅏ', [N | S_ | W]: 'ㅓ', [E | S_ | W]: 'ㅜ', [N | E | W]: 'ㅗ',
    [S_ | W]: '┐', [N | E]: '└', [E | S_]: '┌', [N | W]: '┘', [S_]: '아래', [N]: '위', [E]: '오른쪽', [W]: '왼쪽' };

  /** 돌려 놓을 수 있는 카드: 두 방향을 그림으로 나란히 보여 주고 고르게 한다 */
  function orientPicker(g, c) {
    const opt = rot => {
      const ex = rot ? rot180(c.exits) : c.exits, k = spotCount(g, c, rot);
      return `<button class="tn-ori ${local.rot === rot ? 'on' : ''} ${k ? '' : 'none'}" data-act="tn-orient" data-rot="${rot}"
        aria-pressed="${local.rot === rot}" aria-label="${SHAPE[ex] || ''} 방향${k ? `, ${k}군데` : ', 놓을 곳 없음'}">
        ${tunnelSvg(ex, c.dead)}<b>${SHAPE[ex] || (rot ? '방향 2' : '방향 1')}</b><small>${k ? `${k}군데` : '놓을 곳 없음'}</small></button>`;
    };
    return `<div class="tn-orient"><span class="tn-orient-t">방향 고르기</span>${opt(0)}${opt(1)}</div>`;
  }

  function controls(g) {
    const sel = selCard(g);
    const mine = g.turn === S.you;
    if (!sel) {
      return `<p class="hint tn-guide">${mine ? '낼 카드를 고르세요. 쓸 데가 없는 카드는 골라서 버릴 수도 있어요.' : '내 차례가 되면 카드를 골라 낼 수 있어요.'}</p>`;
    }
    const discard = `<button class="ghost mini" data-act="tn-discard" ${mine ? '' : 'disabled'}>🗑️ 이 카드 버리기</button>`;
    if (!mine) return `<p class="hint tn-guide">내 차례가 되면 낼 수 있어요.</p>`;
    let body = '';
    const me = S.you;
    if (sel.type === 'path') {
      const n = spotCount(g, sel, local.rot), m = spotCount(g, sel, local.rot ^ 1);
      const turns = rot180(sel.exits) !== sel.exits;
      if (g.broken[me].length) {
        body = `<span class="tn-warn">🤕 다친 곳이 있어서 굴을 팔 수 없어요. 치료를 받거나 다른 카드를 내세요.</span>`;
      } else {
        body = turns ? orientPicker(g, sel) : '';
        body += n ? `<span>판에서 <b class="tn-green">초록 칸</b>을 눌러 놓으세요 (${n}군데)</span>`
          : `<span class="tn-warn">${turns ? '이 방향으로는' : '이 카드는'} 놓을 곳이 없어요.${turns && m ? ' 다른 방향을 골라 보세요!' : ''}</span>`;
      }
    } else if (sel.type === 'break') {
      const btns = g.order.filter(p => p !== me).map(p => {
        const has = g.broken[p].includes(sel.tool);
        return `<button class="mini tn-tgt" data-act="tn-target" data-t="${esc(p)}" ${has ? 'disabled' : ''}>${nameOf(p)}${has ? ' (이미 다침)' : ''}</button>`;
      }).join('');
      body = `<span>${TOOL_IC[sel.tool]} ${obj(toolName(sel.tool))} 다치게 할 사람:</span><span class="tn-tgts">${btns}</span>`;
    } else if (sel.type === 'fix') {
      const btns = [];
      g.order.forEach(p => sel.tools.filter(t => g.broken[p].includes(t)).forEach(t => {
        btns.push(`<button class="mini tn-tgt" data-act="tn-target" data-t="${esc(p)}" data-tool="${t}">${p === me ? '나' : nameOf(p)} · ${TOOL_IC[t]} ${toolName(t)}</button>`);
      }));
      body = btns.length ? `<span>고칠 곳:</span><span class="tn-tgts">${btns.join('')}</span>`
        : '<span class="tn-warn">이 카드로 고칠 다친 곳이 아무에게도 없어요.</span>';
    } else if (sel.type === 'scout') {
      const btns = hiddenGoals(g).map(c => `<button class="mini tn-tgt" data-act="tn-goal" data-goal="${c.goal}">${meta().goal_names[c.goal]} 목표</button>`).join('');
      body = btns ? `<span>몰래 볼 목표 (판에서 눌러도 돼요):</span><span class="tn-tgts">${btns}</span>` : '<span class="tn-warn">뒤집히지 않은 목표가 없어요.</span>';
    } else {
      body = pathCells(g).length ? '<span>판에서 <b class="tn-red">무너뜨릴 굴</b>을 누르세요.</span>' : '<span class="tn-warn">무너뜨릴 굴이 없어요.</span>';
    }
    return `<div class="tn-ctrl">${body}${discard}</div>`;
  }

  function handHtml(g) {
    if (!g.me) return '';
    const cards = g.hand.map(c => {
      const on = local.sel === c.id;
      return `<button class="tn-hcard ${on ? 'on' : ''} ${usable(g, c) ? '' : 'nouse'}" data-act="tn-sel" data-id="${c.id}">${cardFace(c, on && local.rot)}</button>`;
    }).join('') || '<span class="hint">손패가 없어요. 이번 라운드는 구경해요.</span>';
    return `<div class="tn-hand">${cards}</div>${controls(g)}${drawBox(g)}`;
  }

  function playersHtml(g, reveal) {
    return g.order.map(p => {
      const broken = (g.broken[p] || []).map(t => `<span class="tn-hurt" data-tool="${t}" title="${toolName(t)} 다침">${TOOL_IC[t]}</span>`).join('');
      const role = reveal ? reveal.roles[p] : (p === S.you ? g.role : null);
      const tags = [
        p === S.you ? '<span class="tag me">나</span>' : '',
        role ? `<span class="tag ${role === 'spy' ? 'evilk' : 'goodk'}">${role === 'spy' ? '🕵️ 스파이' : '🐜 일개미'}</span>` : '',
        g.phase === 'play' && p === g.turn ? '<span class="tag lead">차례</span>' : '',
        g.phase === 'play' && p === g.draw_wait ? '<span class="tag wait">뽑는 중…</span>' : '',
        g.lost[p] ? `<span class="tag evilk">못 뽑음 ${g.lost[p]}</span>` : '',
        reveal && reveal.gain[p] ? `<span class="tag done">🍯 ${(reveal.cards && reveal.cards[p] || []).join('+')} → +${reveal.gain[p]}점</span>` : '',
      ].join('');
      return `<div class="tn-pl ${p === S.you ? 'me' : ''} ${g.phase === 'play' && p === g.turn ? 'turn' : ''}" data-p="${esc(p)}">
        <span class="dot ${isOnline(p) ? '' : 'offd'}"></span><b>${nameOf(p)}</b>${tags}${broken}
        <span class="tn-plr">${g.phase === 'play' ? `<span class="tn-cnt" title="손패">🂠 ${g.counts[p]}</span>` : ''}<span class="tn-sc">${g.score[p]}점</span></span></div>`;
    }).join('');
  }

  function badges(g) {
    return `<div class="bf-head"><span class="bf-round">라운드 ${g.round}/${g.rounds}</span>
      <span class="tag">더미 ${g.deck}장</span><span class="tag">버린 카드 ${g.discards}장</span><span class="tag">🍯 꿀 카드 ${g.gold_left}장</span>
      ${g.draw_button ? '<span class="tag wait">🃏 뽑기 버튼 규칙</span>' : ''}</div>`;
  }

  // ------------------------------------------------------------ 화면
  function renderGame(S) {
    const g = S.game;
    ensureSel(g);
    if (g.phase === 'end') return renderEnd(S);
    if (g.phase === 'result') return renderResult(S);
    const mine = g.turn === S.you;
    const title = mine ? '내 차례! 카드 한 장을 내세요'
      : (g.draw_wait === S.you ? '카드 뽑기를 눌러요!' : `${nameOf(g.turn)}님 차례`);
    return `
      <section class="card phase ${mine || g.draw_wait === S.you ? 'mine' : ''}">
        ${mine ? '<div class="yourturn">내 차례</div>' : ''}
        ${badges(g)}
        <h2>${title}</h2>
        <div class="sub"><span class="hint" id="tn-turn"></span></div>
        ${roleBox(g)}
        ${boardHtml(g, mine)}
        ${handHtml(g)}
      </section>
      <section class="card"><h3>플레이어</h3><div class="tn-pls">${playersHtml(g)}</div></section>`;
  }

  function resultHead(g, r) {
    const ant = r.team === 'ant';
    const spyFound = ant && r.roles[r.finder] === 'spy';
    const order = ant && r.pickers && r.pickers.length
      ? `<div class="hint">꿀 카드 ${r.pickers.length}장을 ${r.pickers.map(p => `${nameOf(p)}(${r.cards[p].join('+') || 0})`).join(' → ')} 순서로 큰 것부터 가져갔어요.</div>` : '';
    return `<h2>${ant ? '🍯 일개미 승리!' : '🕵️ 흰개미 스파이 승리!'}</h2>
      <div class="sub">${ant ? `<b>${nameOf(r.finder)}</b>님이 ${meta().goal_names[r.gold]} 꿀단지까지 굴을 이었어요.${spyFound ? ' (그런데 스파이였어요!)' : ''}`
        : `아무도 ${meta().goal_names[r.gold]} 꿀단지에 닿지 못했어요.${r.spies ? '' : ' (그런데 이번 라운드엔 스파이가 없었어요!)'}`}</div>${order}`;
  }

  function renderResult(S) {
    const g = S.game, r = g.result;
    const skip = isHost() ? '<button class="primary" data-act="tn-skip">바로 다음 라운드</button>' : '';
    return `
      <section class="card phase ${r.team === 'ant' ? 'end good' : 'end evil'}">
        ${badges(g)}
        ${resultHead(g, r)}
        <div class="actions">${skip}<span class="hint" id="tn-next"></span></div>
        ${boardHtml(g, false)}
      </section>
      <section class="card"><h3>정체 공개 · 점수</h3><div class="tn-pls">${playersHtml(g, r)}</div></section>`;
  }

  function renderEnd(S) {
    const g = S.game, you = S.you;
    const won = g.winners.includes(you);
    const heads = g.history.map(h => `<th>R${h.round} ${h.team === 'ant' ? '🐜' : '🕵️'}</th>`).join('');
    const rows = g.ranking.map(r => `<tr class="${r.pid === you ? 'me' : ''}"><td><b>${r.place}위</b></td><td>${nameOf(r.pid)}</td>
      ${g.history.map(h => `<td>${h.gain[r.pid] ? `+${h.gain[r.pid]}` : '·'}</td>`).join('')}<td><b>${r.score}점</b></td></tr>`).join('');
    const r = g.result;
    return `
      <section class="card phase end good">
        <h2>${won ? '승리했습니다! 🏆' : esc(g.reason)}</h2>
        <div class="sub">${won ? esc(g.reason) : ''}</div>
        <div class="actions">${endActions()}</div>
      </section>
      <section class="card"><h3>최종 순위</h3>
        <div class="bl-rankwrap"><table class="bl-rank"><thead><tr><th>순위</th><th>이름</th>${heads}<th>합계</th></tr></thead>
        <tbody>${rows}</tbody></table></div></section>
      ${r ? `<section class="card"><h3>마지막 라운드</h3>${resultHead(g, r)}${boardHtml(g, false)}<div class="tn-pls">${playersHtml(g, r)}</div></section>` : ''}`;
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
    const tl = document.getElementById('tn-turn');
    if (tl) {
      if (local.turnAt !== null) {
        const s = Math.max(0, Math.ceil((local.turnAt - t) / 1000));
        tl.textContent = `⏱ ${s}초`;
        tl.classList.toggle('low', s <= 5);
        if (s <= 0) wake(`${g.round}:${g.turn}:${g.deck}:${g.discards}:turn`);
      } else tl.textContent = '';
    }
    const nx = document.getElementById('tn-next');
    if (nx && local.nextAt !== null) {
      const s = Math.max(0, Math.ceil((local.nextAt - t) / 1000));
      nx.textContent = `${s}초 뒤 다음 라운드`;
      if (s <= 0) wake(`${g.round}:next`);
    }
  }

  // ------------------------------------------------------------ 행동
  function play(extra) {
    const id = local.sel;
    local.sel = null;
    const rot = local.rot;
    local.rot = 0;
    return act('play', { card: id, rot, ...extra });
  }

  /** 움직임: 굴 카드는 판 위로 떨어지고, 목표는 뒤집히고, 행동 카드는 받은 사람 줄에 표시된다 (fx.js) */
  function fx(g, old) {
    if (g.round !== old.round) return [];
    const out = [], who = FX.who, l = g.last;
    const map = b => Object.fromEntries(b.map(c => [`${c.x},${c.y}`, c]));
    const now = map(g.board), was = map(old.board);
    const cell = k => `[data-xy="${k}"]`;
    Object.keys(now).filter(k => !was[k]).forEach(k => out.push({ do: 'drop', at: cell(k), from: 80 }));
    Object.keys(was).filter(k => !now[k]).forEach(k => out.push({ do: 'burst', at: cell(k), text: '💥' }, { do: 'shake', at: '.tn-board' }));
    Object.keys(now).filter(k => was[k] && was[k].hidden && !now[k].hidden).forEach(k => out.push({ do: 'flip', at: cell(k), wait: 650 },
      { do: 'burst', at: cell(k), text: now[k].gold ? '🍯' : '🪨', wait: 1100 }));
    g.order.forEach(p => {
      g.broken[p].filter(t => !old.broken[p].includes(t)).forEach(t => out.push({ do: 'shake', at: who(p) },
        { do: 'pop', at: `${who(p)} [data-tool="${t}"]`, wait: 250 }, { do: 'float', at: who(p), text: `🤕 ${toolName(t)} 다침`, tone: 'bad' }));
      old.broken[p].filter(t => !g.broken[p].includes(t)).forEach(t => out.push({ do: 'glow', at: who(p), tone: 'ok' },
        { do: 'float', at: who(p), text: `💊 ${toolName(t)} 치료`, tone: 'ok' }));
    });
    if (l && g.discards > old.discards) {
      if (l.kind === 'discard') out.push({ do: 'float', at: who(l.pid), text: '🗑️ 카드 버림' });
      if (l.kind === 'scout') out.push({ do: 'float', at: who(l.pid), text: '🔍 몰래 정찰', tone: 'info' });
    }
    return out;
  }

  const turnOf = S => (S.game.phase === 'play' ? { key: `${S.game.round}:${S.game.turn}`, pid: S.game.turn } : null);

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
    reset() { local.key = ''; local.sel = null; local.rot = 0; },
    actions: {
      'tn-sel': el => {
        const id = +el.dataset.id;
        if (local.sel === id) { local.sel = null; local.rot = 0; render(true); return; }
        local.sel = id;
        // 처음 방향: 그대로 놓을 곳이 없고 돌리면 놓을 곳이 있으면 돌린 쪽으로
        const g = inGame(), c = g && selCard(g);
        local.rot = c && c.type === 'path' && !spotCount(g, c, 0) && spotCount(g, c, 1) ? 1 : 0;
        render(true);
      },
      'tn-rot': () => { local.rot ^= 1; render(true); },
      'tn-orient': el => { local.rot = +el.dataset.rot ? 1 : 0; render(true); },
      'tn-cell': el => {
        const g = inGame(), sel = g && selCard(g);
        if (!sel) return;
        const x = +el.dataset.x, y = +el.dataset.y;
        if (sel.type === 'path') return play({ x, y });
        if (sel.type === 'cavein') return play({ x, y });
        if (sel.type === 'scout') {
          const c = g.board.find(b => b.x === x && b.y === y);
          if (c && c.kind === 'goal') return play({ goal: c.goal });
        }
      },
      'tn-target': el => play({ target: el.dataset.t, ...(el.dataset.tool ? { tool: el.dataset.tool } : {}) }),
      'tn-goal': el => play({ goal: +el.dataset.goal }),
      'tn-discard': () => {
        const id = local.sel;
        local.sel = null; local.rot = 0;
        return act('discard', { card: id });
      },
      'tn-draw': () => act('draw'),
      'tn-skip': () => act('skip'),
    },
  };
})();
