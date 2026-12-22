'use strict';
/* 궤도의 배신자 — 화면 모듈 (공통 인터페이스는 app.js 맨 위 설명 참고) */
(function () {
  const ID = 'traitors';
  const state = { sel: null, hideRole: false };
  const M = () => gameMeta(ID);
  const roleName = r => M().roles[r].name;
  const roleTeam = r => M().roles[r].team;
  const chip = r => `<span class="chip ${roleTeam(r)}">${esc(roleName(r))}</span>`;
  const teamNames = list => list.map(nameOf).join(', ') || '—';

  function deckSummary(deck) {
    const good = deck.filter(r => roleTeam(r) === 'good');
    const evil = deck.filter(r => roleTeam(r) === 'evil');
    const group = list => {
      const counts = {};
      list.forEach(r => { counts[r] = (counts[r] || 0) + 1; });
      return Object.entries(counts).map(([r, c]) => chip(r) + (c > 1 ? `<span class="x">×${c}</span>` : '')).join(' ');
    };
    return `<div class="deck"><div><b class="good-t">승무원 ${good.length}</b> ${group(good)}</div>
            <div><b class="evil-t">침투자 ${evil.length}</b> ${group(evil)}</div></div>`;
  }

  function rulesTable(highlight) {
    const info = gameInfo(ID);
    const rows = [];
    for (let n = info.min; n <= info.max; n++) {
      const [g, e] = M().team_counts[n];
      const sizes = M().sizes[n].map((s, i) => `<td>${s}${n >= 7 && i === 3 ? '<sup>★</sup>' : ''}</td>`).join('');
      rows.push(`<tr class="${n === highlight ? 'hl' : ''}"><th>${n}명</th><td>${g} : ${e}</td>${sizes}</tr>`);
    }
    return `<div class="tablewrap"><table class="rules">
      <thead><tr><th>인원</th><th>승무원 : 침투자</th><th>임무1</th><th>임무2</th><th>임무3</th><th>임무4</th><th>임무5</th></tr></thead>
      <tbody>${rows.join('')}</tbody></table></div>
      <p class="hint">숫자는 임무에 보낼 인원입니다. ★ 7명 이상에서 4번째 임무는 사보타주 카드가 2장 나와야 실패합니다.</p>`;
  }

  function rulesHtml(lobby) {
    return `
    <ol class="howto">
      <li>모두에게 비밀리에 <b class="good-t">승무원</b> 또는 <b class="evil-t">침투자</b> 역할이 주어집니다. 침투자들은 대부분 서로를 압니다.</li>
      <li>매 라운드 <b>지휘관</b>이 임무에 보낼 팀을 제안하고, 전원이 찬성/반대 투표를 합니다. 과반 찬성이면 출발, 아니면 지휘관이 다음 사람에게 넘어갑니다.</li>
      <li>한 임무에서 팀 제안이 <b>5번 연속 부결</b>되면 침투자가 승리합니다.</li>
      <li>임무 팀원은 몰래 <b>성공</b> 또는 <b>사보타주</b> 카드를 냅니다. 승무원은 성공만 낼 수 있습니다. 사보타주가 1장이라도 나오면 실패합니다(7명 이상 4번째 임무는 2장).</li>
      <li>임무 5개 중 <b>3개가 성공하면 승무원</b>, <b>3개가 실패하면 침투자</b> 승리. 단, 승무원이 이겨도 <b>추적자</b>가 통신관을 맞히면 침투자가 역전합니다.</li>
      <li><b>보안 스캐너</b>(선택 규칙): 2·3·4번째 임무 뒤 스캐너를 가진 사람이 한 명의 진영을 몰래 확인하고 스캐너를 넘겨줍니다.</li>
    </ol>
    <h3>인원별 구성</h3>
    ${rulesTable(lobby ? lobby.preview_n : null)}`;
  }

  function renderSettings(S, host) {
    const lb = S.lobby;
    const n = S.players.length;
    const info = gameInfo(ID);
    const roleRows = M().optional.map(r => {
      const ri = M().roles[r];
      const on = lb.roles.includes(r);
      const req = M().requires[r];
      const blocked = req && !lb.roles.includes(req);
      const disabled = !host || lb.auto || (!on && blocked);
      return `<label class="role-opt ${on ? 'on' : ''} ${disabled ? 'dis' : ''}">
        <input type="checkbox" data-set="role" data-value="${r}" ${on ? 'checked' : ''} ${disabled ? 'disabled' : ''}>
        <span class="chip ${ri.team}">${esc(ri.name)}</span>
        <span class="rdesc">${esc(ri.desc)}${req ? ` <em>(${esc(roleName(req))} 필요)</em>` : ''}</span>
      </label>`;
    }).join('');
    const sizes = lb.sizes.map((s, i) => `<div class="ms small"><div class="mnum">임무 ${i + 1}</div><div class="msize">${s}명</div>${lb.needed[i] > 1 ? '<div class="mneed">사보타주 2장</div>' : ''}</div>`).join('');
    const preview = n < info.min ? `${info.min}명 기준 미리보기` : `${lb.preview_n}명 구성`;
    return `
      <label class="switch ${host ? '' : 'dis'}">
        <input type="checkbox" data-set="auto" ${lb.auto ? 'checked' : ''} ${host ? '' : 'disabled'}>
        <span>인원수에 맞춰 추천 구성 자동 적용</span>
      </label>
      <div class="roles">${roleRows}</div>
      <label class="role-opt ${lb.scanner ? 'on' : ''} ${(!host || lb.auto) ? 'dis' : ''}">
        <input type="checkbox" data-set="scanner" ${lb.scanner ? 'checked' : ''} ${(!host || lb.auto) ? 'disabled' : ''}>
        <span class="chip neutral">보안 스캐너</span>
        <span class="rdesc">2·3·4번째 임무 뒤, 스캐너를 가진 사람이 한 명의 진영을 몰래 확인합니다. (7명 이상 추천)</span>
      </label>
      <h3>${preview}</h3>
      ${lb.deck.length ? deckSummary(lb.deck) : ''}
      <div class="board">${sizes}</div>`;
  }

  function myTurn(S) {
    const g = S.game, you = S.you;
    if (!g || !g.me) return false;
    switch (g.phase) {
      case 'team': return g.leader === you;
      case 'vote': return !g.voted.includes(you);
      case 'mission': return g.team.includes(you) && !g.me.card;
      case 'scan': return g.scanner_holder === you;
      case 'assassin': return g.me.role === 'hunter';
      default: return false;
    }
  }

  function clickable(g, you, pid) {
    if (!g.me) return false;
    if (g.phase === 'team') return g.leader === you;
    if (g.phase === 'scan') return g.scanner_holder === you && pid !== you && !g.scanner_past.includes(pid);
    if (g.phase === 'assassin') return g.me.role === 'hunter' && pid !== you;
    return false;
  }

  function renderGame(S) {
    const g = S.game;
    const me = g.me;
    const you = S.you;
    const ended = g.phase === 'end';
    if (!['scan', 'assassin'].includes(g.phase)) state.sel = null;

    // --- 현재 단계 안내 + 행동 패널 ---
    let title = '', sub = '', actions = '';
    switch (g.phase) {
      case 'team':
        if (g.leader === you) {
          title = '당신이 지휘관입니다';
          sub = `임무 ${g.mission + 1}에 보낼 <b>${g.team_size}명</b>을 아래 플레이어 카드에서 골라 주세요. (자신도 포함 가능)`;
          actions = `<button class="primary big" data-act="propose" ${g.proposal.length === g.team_size ? '' : 'disabled'}>팀 제안하기 (${g.proposal.length}/${g.team_size})</button>`;
        } else {
          title = `${nameOf(g.leader)}님이 팀을 고르는 중`;
          sub = `임무 ${g.mission + 1} · ${g.team_size}명 · 현재 선택: ${teamNames(g.proposal)}`;
        }
        break;
      case 'vote': {
        const mine = me ? me.vote : null;
        title = '팀 구성 투표';
        sub = `지휘관 ${nameOf(g.leader)}의 제안 → <b>${teamNames(g.proposal)}</b><br>투표 완료 ${g.voted.length}/${g.n}`;
        if (me) {
          actions = `
            <button class="vote yes ${mine === true ? 'chosen' : ''}" data-act="vote" data-v="1">찬성</button>
            <button class="vote no ${mine === false ? 'chosen' : ''}" data-act="vote" data-v="0">반대</button>
            ${mine !== null ? '<span class="hint">모두 투표하기 전까지는 바꿀 수 있습니다.</span>' : ''}`;
        }
        if (g.rejects === g.max_rejects - 1) sub += '<div class="warn">⚠ 이번 제안이 부결되면 침투자가 승리합니다!</div>';
        break;
      }
      case 'mission':
        title = `임무 ${g.mission + 1} 진행 중`;
        sub = `팀: <b>${teamNames(g.team)}</b> · 카드 제출 ${g.submitted.length}/${g.team.length}` +
          (g.needed[g.mission] > 1 ? ' · 이번 임무는 사보타주 2장이 있어야 실패합니다' : '');
        if (me && g.team.includes(you)) {
          if (me.card) {
            actions = '<span class="hint">카드를 제출했습니다. 다른 팀원을 기다리는 중…</span>';
          } else {
            const good = me.team === 'good';
            actions = `
              <button class="vote yes" data-act="card" data-v="1">성공</button>
              <button class="vote no" data-act="card" data-v="0" ${good ? 'disabled title="승무원은 성공만 낼 수 있습니다"' : ''}>사보타주</button>
              ${good ? '<span class="hint">승무원은 성공 카드만 낼 수 있습니다.</span>' : '<span class="hint">아무도 누가 어떤 카드를 냈는지 알 수 없습니다.</span>'}`;
          }
        }
        break;
      case 'scan':
        if (g.scanner_holder === you) {
          title = '보안 스캐너 사용';
          sub = '진영을 확인할 사람을 아래 카드에서 고르세요. 결과는 나에게만 보이며, 스캐너는 그 사람에게 넘어갑니다. (이미 스캐너를 가졌던 사람은 고를 수 없음)';
          actions = `<button class="primary big" data-act="tr-scan" ${state.sel ? '' : 'disabled'}>${state.sel ? nameOf(state.sel) + ' 스캔하기' : '대상을 고르세요'}</button>`;
        } else {
          title = `${nameOf(g.scanner_holder)}님이 보안 스캐너를 사용하는 중`;
          sub = '스캔 결과는 사용한 사람만 봅니다. 결과를 사실대로 말할지는 그 사람 마음입니다.';
        }
        break;
      case 'assassin':
        title = '마지막 기회: 추적자의 저격';
        if (me && me.role === 'hunter') {
          sub = '승무원이 임무 3개를 성공했습니다. <b>통신관</b>이라고 생각하는 사람을 아래 카드에서 고르세요. 맞히면 침투자 승리! (채팅으로 동료와 상의할 수 있습니다)';
          actions = `<button class="danger big" data-act="tr-assassin" ${state.sel ? '' : 'disabled'}>${state.sel ? nameOf(state.sel) + ' 저격하기' : '대상을 고르세요'}</button>`;
        } else if (me && me.team === 'evil') {
          sub = '추적자가 통신관을 고르고 있습니다. 채팅으로 추적자를 도와주세요.';
        } else {
          sub = '승무원이 임무 3개를 성공했습니다! 하지만 추적자가 통신관을 맞히면 역전패합니다…';
        }
        break;
      case 'end':
        title = g.winner === 'good' ? '승무원 승리!' : '침투자 승리!';
        sub = esc(g.reason);
        actions = endActions();
        break;
    }
    const turn = myTurn(S);
    const banner = `
      <section class="card phase ${ended ? 'end ' + g.winner : ''} ${turn ? 'mine' : ''}">
        ${turn ? '<div class="yourturn">내 차례</div>' : ''}
        <h2>${title}</h2>
        <div class="sub">${sub}</div>
        ${actions ? `<div class="actions">${actions}</div>` : ''}
      </section>`;

    // --- 내 역할 ---
    let roleCard;
    if (me) {
      const know = Object.entries(me.knowledge);
      roleCard = `
      <section class="card rolecard ${state.hideRole ? '' : 'team-' + me.team}">
        <div class="card-head"><h3>내 역할</h3><button class="mini ghost" data-act="tr-hide">${state.hideRole ? '보기' : '가리기'}</button></div>
        ${state.hideRole ? '<p class="hint">역할이 가려져 있습니다.</p>' : `
          <div class="rc-name">${esc(me.role_name)} <span class="rc-team">${me.team === 'good' ? '승무원 진영' : '침투자 진영'}</span></div>
          <p>${esc(me.desc)}</p>
          <div class="know">${know.length
            ? '<b>알고 있는 정보</b> ' + know.map(([pid, label]) => `<span class="kn ${label.includes('통신관') ? 'goodk' : 'evilk'}">${nameOf(pid)} · ${esc(label)}</span>`).join(' ')
            : '<span class="hint">시작할 때 알게 된 정보가 없습니다.</span>'}
            ${me.note ? `<div class="hint">${esc(me.note)}</div>` : ''}
          </div>
          ${me.scans.length ? '<div class="know"><b>스캔 결과</b> ' + me.scans.map(s => `<span class="kn ${s.team === 'good' ? 'goodk' : 'evilk'}">${nameOf(s.target)} · ${s.team === 'good' ? '승무원' : '침투자'}</span>`).join(' ') + '</div>' : ''}`}
      </section>`;
    } else {
      roleCard = '<section class="card"><p class="hint">관전 중입니다. 다음 게임부터 참가할 수 있습니다.</p></section>';
    }

    // --- 임무 보드 ---
    const missions = g.sizes.map((s, i) => {
      const r = g.results[i];
      const cls = r ? (r.success ? 'ok' : 'fail') : (i === g.mission && !ended ? 'cur' : '');
      return `<div class="ms ${cls}">
        <div class="mnum">임무 ${i + 1}</div>
        <div class="msize">${r ? (r.success ? '성공' : '실패') : s + '명'}</div>
        ${r ? `<div class="mfails">사보타주 ${r.fails}장</div>` : (g.needed[i] > 1 ? '<div class="mneed">사보타주 2장 필요</div>' : '')}
      </div>`;
    }).join('');
    const track = Array.from({ length: g.max_rejects }, (_, i) =>
      `<span class="rj ${i < g.rejects ? 'on' : ''} ${i === g.max_rejects - 1 ? 'last' : ''}">${i + 1}</span>`).join('');
    const board = `
      <section class="card">
        <div class="board">${missions}</div>
        <div class="track"><span class="hint">연속 부결</span>${track}<span class="hint">5번째 부결 시 침투자 승리</span></div>
        <details class="deckinfo"><summary>이번 게임 역할 구성</summary>${deckSummary(g.deck)}</details>
      </section>`;

    // --- 플레이어 ---
    const cards = g.order.map((pid, idx) => {
      const tags = [];
      if (pid === g.leader && !ended) tags.push('<span class="tag lead">지휘관</span>');
      if (g.scanner && pid === g.scanner_holder && !ended) tags.push('<span class="tag scan">스캐너</span>');
      if (pid === you) tags.push('<span class="tag me">나</span>');
      if (me && !state.hideRole && me.knowledge[pid]) {
        const k = me.knowledge[pid];
        tags.push(`<span class="tag ${k.includes('통신관') ? 'goodk' : 'evilk'}">${esc(k)}</span>`);
      }
      if (me && !state.hideRole) {
        me.scans.filter(s => s.target === pid).forEach(s =>
          tags.push(`<span class="tag ${s.team === 'good' ? 'goodk' : 'evilk'}">스캔: ${s.team === 'good' ? '승무원' : '침투자'}</span>`));
      }
      if (g.phase === 'vote' && g.voted.includes(pid)) tags.push('<span class="tag done">투표 완료</span>');
      if (g.phase === 'mission' && g.team.includes(pid)) tags.push(`<span class="tag ${g.submitted.includes(pid) ? 'done' : 'wait'}">${g.submitted.includes(pid) ? '제출 완료' : '임무 중'}</span>`);
      if (ended && g.roles) tags.push(chip(g.roles[pid]));
      if (ended && g.assassin_target === pid) tags.push('<span class="tag evilk">저격당함</span>');

      const inTeam = (g.phase === 'team' || g.phase === 'vote') ? g.proposal.includes(pid) : g.phase === 'mission' ? g.team.includes(pid) : false;
      const can = clickable(g, you, pid);
      const sel = state.sel === pid && (g.phase === 'scan' || g.phase === 'assassin');
      const endCls = ended && g.roles ? 'end-' + roleTeam(g.roles[pid]) : '';
      const lv = g.last_vote && !ended && g.phase !== 'vote' ? g.last_vote.votes[pid] : undefined;
      return `<div class="pcard ${inTeam ? 'inteam' : ''} ${sel ? 'sel' : ''} ${can ? 'click' : ''} ${isOnline(pid) ? '' : 'off'} ${endCls} ${pid === g.leader && !ended ? 'turn' : ''}" data-p="${esc(pid)}"
          ${can ? `data-act="tr-pick" data-pid="${esc(pid)}" role="button" tabindex="0"` : ''}>
        <div class="seat">${idx + 1}</div>
        <div class="pname"><span class="dot"></span>${nameOf(pid)}${lv !== undefined ? `<span class="lv ${lv ? 'y' : 'n'}" title="직전 투표">${lv ? '찬' : '반'}</span>` : ''}</div>
        <div class="tags">${tags.join('')}</div>
      </div>`;
    }).join('');
    const players = `<section class="card"><div class="card-head"><h3>플레이어 (좌석 순서)</h3><span class="hint">이름 옆 '찬/반'은 직전 투표</span></div><div class="pgrid">${cards}</div></section>`;

    // --- 최근 결과 ---
    let recent = '';
    if (g.last_vote) {
      const v = g.last_vote;
      const yes = g.order.filter(p => v.votes[p]);
      const no = g.order.filter(p => !v.votes[p]);
      recent += `<div class="recent"><b>최근 투표</b> · 임무 ${v.mission + 1} ${v.attempt}번째 제안 · 지휘관 ${nameOf(v.leader)} · 팀 ${teamNames(v.team)} →
        <span class="${v.approved ? 'good-t' : 'evil-t'}">${v.approved ? '가결' : '부결'}</span><br>
        찬성: ${teamNames(yes)} / 반대: ${teamNames(no)}</div>`;
    }
    if (g.results.length) {
      const r = g.results[g.results.length - 1];
      recent += `<div class="recent"><b>최근 임무</b> · 임무 ${g.results.length} <span class="${r.success ? 'good-t' : 'evil-t'}">${r.success ? '성공' : '실패'}</span> · 팀 ${teamNames(r.team)} · 사보타주 ${r.fails}장</div>`;
    }
    if (recent) recent = `<section class="card">${recent}</section>`;

    // --- 투표 기록 ---
    let hist = '';
    if (g.vote_history.length) {
      const head = g.order.map(p => `<th>${nameOf(p)}</th>`).join('');
      const rows = g.vote_history.map(v => `<tr>
        <td>${v.mission + 1}-${v.attempt}</td><td>${nameOf(v.leader)}</td><td class="tl">${teamNames(v.team)}</td>
        <td class="${v.approved ? 'good-t' : 'evil-t'}">${v.approved ? '가결' : '부결'}</td>
        ${g.order.map(p => `<td class="${v.votes[p] ? 'y' : 'n'}">${v.votes[p] ? '○' : '×'}</td>`).join('')}
      </tr>`).join('');
      hist = `<section class="card"><details ${ended ? 'open' : ''}><summary><b>전체 투표 기록</b> (${g.vote_history.length}회)</summary>
        <div class="tablewrap"><table class="hist"><thead><tr><th>임무-시도</th><th>지휘관</th><th>팀</th><th>결과</th>${head}</tr></thead><tbody>${rows}</tbody></table></div>
      </details></section>`;
    }

    return banner + roleCard + board + players + recent + hist;
  }

  /** 움직임: 투표·카드 제출 표시가 튀어나오고, 투표 결과와 임무 결과는 뒤집히며 나온다 (fx.js) */
  function fx(g, old) {
    const out = [], added = k => g[k].filter(p => !old[k].includes(p));
    if (g.phase === old.phase) {
      if (g.phase === 'vote') added('voted').forEach(p => out.push({ do: 'pop', at: `${FX.who(p)} .tag.done` }, { do: 'glow', at: FX.who(p), tone: 'ok' }));
      if (g.phase === 'mission') added('submitted').forEach(p => out.push({ do: 'pop', at: `${FX.who(p)} .tag.done` }, { do: 'glow', at: FX.who(p), tone: 'ok' }));
      if (g.phase === 'team') added('proposal').forEach(p => out.push({ do: 'glow', at: FX.who(p), tone: 'info' }));
    }
    if (g.vote_history.length > old.vote_history.length) {
      const yes = g.last_vote.approved;
      out.push({ do: 'note', text: yes ? '🗳️ 투표 결과: 가결!' : '🗳️ 투표 결과: 부결…', tone: yes ? 'ok' : 'bad' }, { do: 'flip', at: '.lv', gap: 90 });
      if (!yes) out.push({ do: 'pop', at: `.rj:nth-of-type(${g.rejects + 1}).on`, wait: 500 });
    }
    if (g.results.length > old.results.length) {
      const i = g.results.length - 1, ok = g.results[i].success;
      out.push({ do: 'note', text: `임무 ${i + 1} ${ok ? '성공! ✅' : '실패… 💥'}`, tone: ok ? 'ok' : 'bad' }, { do: 'flip', at: `.board .ms:nth-child(${i + 1})` });
    }
    if (g.scans.length > old.scans.length) out.push({ do: 'glow', at: FX.who(g.scans[g.scans.length - 1].target), tone: 'warn' });
    return out;
  }

  function turnOf(S) {
    const g = S.game, mine = myTurn(S), round = `${g.mission}:${g.vote_history.length}`;
    switch (g.phase) {
      case 'team': return { key: `team:${round}`, mine, text: mine ? '내가 지휘관!' : `지휘관: ${nameOf(g.leader)}님` };
      case 'vote': return { key: `vote:${round}`, mine, text: '팀 구성 투표!' };
      case 'mission': return { key: `mission:${round}`, mine, text: mine ? '임무 카드를 내세요!' : `임무 ${g.mission + 1} 시작!` };
      case 'scan': return { key: `scan:${round}`, mine, text: mine ? '스캐너를 쓰세요!' : `${nameOf(g.scanner_holder)}님이 스캐너 사용` };
      case 'assassin': return { key: 'assassin', mine, text: '🎯 추적자의 저격!' };
      default: return null;
    }
  }

  window.GAMES = window.GAMES || {};
  window.GAMES[ID] = {
    state,
    rulesHtml,
    renderSettings,
    renderGame,
    myTurn,
    fx,
    turnOf,
    reset() { state.sel = null; },
    actions: {
      propose: () => act('propose'),
      vote: b => act('vote', { approve: b.dataset.v === '1' }),
      card: b => act('card', { success: b.dataset.v === '1' }),
      'tr-pick': el => {
        const pid = el.dataset.pid;
        if (S.game.phase === 'team') return act('toggle', { target: pid });
        state.sel = state.sel === pid ? null : pid;
        render(true);
      },
      'tr-scan': () => { const t = state.sel; state.sel = null; return act('scan', { target: t }); },
      'tr-assassin': () => {
        if (!confirm(`${nameOf(state.sel)}님을 통신관으로 지목할까요? 되돌릴 수 없습니다.`)) return;
        const t = state.sel; state.sel = null; return act('assassinate', { target: t });
      },
      'tr-hide': () => { state.hideRole = !state.hideRole; render(true); },
    },
  };
})();
