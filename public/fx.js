'use strict';
/*
 * 움직임 효과: 카드를 내거나 차례가 바뀐 것을 눈으로 알아볼 수 있게 한다.
 *
 * 화면은 바뀔 때마다 통째로 다시 그려진다(app.js의 render). 그래서 게임 모듈은 '방금 무슨 일이 있었는지'만
 * 알려 주고, 움직임은 새로 그린 화면 위에 여기서 얹는다. 도중에 화면이 다시 그려져도 이어서 움직이고,
 * 새로고침해서 들어온 사람에게는 지난 일을 다시 보여 주지 않는다.
 *
 * 게임 화면 모듈이 줄 수 있는 것 (둘 다 선택)
 *   fx(g, old, S)  방금 일어난 일 목록 [{ do: '움직임', at: '선택자', ... }]. g = 지금 게임, old = 바로 전 상태
 *   turnOf(S)      지금 누구 차례인지 { key, pid } 또는 { key, text, mine }. key가 바뀌면 알림이 뜬다.
 *                  quiet: true면 글자 없이 테두리만 반짝인다. null이면 알림 없음. 안 주면 g.turn을 쓴다
 *
 * 움직임(do)
 *   drop 위에서 떨어짐(from: 높이) · pop 톡 튀어나옴 · flip 옆으로 뒤집힘 · fall 앞으로 쓰러지며 앞면이 보임(back: 뒷면 글자)
 *   shake 흔들림 · glow 테두리 반짝 · roll 주사위 굴림 · slide 다른 칸에서 미끄러져 옴(from: 선택자)
 *   float 위로 떠오르는 글자(text) · burst 커졌다 사라지는 그림(text) · note 화면 위쪽 알림(text)
 * 옵션: wait 기다렸다 시작(ms) · gap 여러 개일 때 하나씩 늦추기(ms) · tone 색(ok, bad, warn, info)
 */
(function () {
  const calm = window.matchMedia ? matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
  const RGB = { ok: '60, 207, 145', bad: '255, 93, 108', warn: '255, 191, 71', info: '122, 162, 255' };
  const ring = (tone, width, alpha) => `0 0 0 ${width}px rgba(${RGB[tone] || RGB.warn}, ${alpha})`;
  const main = () => document.getElementById('main');
  const find = at => (at ? [...main().querySelectorAll(at)] : []);

  let last = null;     // 바로 전에 그린 상태 { room, g, turn }
  let live = [];       // 지금 움직이는 중인 것 { e, t0, end }
  let turnSign = null; // 지금 떠 있는 차례 알림 (차례가 또 바뀌면 바로 치운다)

  // ------------------------------------------------------------ 화면 요소의 움직임: [요소, 장면들, 시간(ms)] 목록
  const MOVES = {
    drop: (el, e) => [[el, [
      { offset: 0, translate: `0 ${-(e.from || 110)}px`, opacity: 0, easing: 'cubic-bezier(.45, 0, .8, .6)' },
      { offset: .14, opacity: 1 },
      { offset: .55, translate: '0 0', easing: 'ease-out' },
      { offset: .74, translate: '0 -11px', easing: 'ease-in' },
      { offset: .92, translate: '0 0' },
    ], 760]],

    pop: el => [[el, [
      { offset: 0, scale: .35, opacity: 0, easing: 'ease-out' },
      { offset: .6, scale: 1.16, opacity: 1, easing: 'ease-in-out' },
      { offset: 1, scale: 1 },
    ], 430]],

    flip: el => [[el, [
      { offset: 0, transform: 'perspective(500px) rotateY(92deg) scale(1.15)', easing: 'ease-out' },
      { offset: .7, transform: 'perspective(500px) rotateY(-14deg) scale(1.06)', easing: 'ease-in-out' },
      { offset: 1, transform: 'perspective(500px) rotateY(0deg) scale(1)' },
    ], 560]],

    /** 자리 뒤쪽에 똑바로 섰다가 앞으로 쓰러져서, 원래 자리에 눕는 순간 앞면(숫자)이 보인다 */
    fall(el, e) {
      const up = el.offsetHeight, ms = 1300, half = .6;     // half: 옆면만 보이는 순간 = 뒷면과 앞면이 바뀌는 때
      const at = (y, deg) => `translateY(${y}px) perspective(190px) rotateX(${deg}deg)`;
      const stand = { transformOrigin: '50% 100%', zIndex: 5 }, lie = { transformOrigin: '50% 0%', zIndex: 5 };
      const out = [[el, [
        { offset: 0, ...stand, transform: at(0, 0), filter: 'brightness(1)', easing: 'ease-out' },
        { offset: .16, ...stand, transform: at(-up, 0), easing: 'ease-in-out' },
        { offset: .27, ...stand, transform: at(-up, 14), filter: 'brightness(1)', easing: 'cubic-bezier(.45, 0, .85, .75)' },
        { offset: half, ...stand, transform: at(-up, -90), filter: 'brightness(.55)' },
        { offset: half, ...lie, transform: at(0, 90), filter: 'brightness(.55)', easing: 'cubic-bezier(.25, .4, .7, 1)' },
        { offset: .77, ...lie, transform: at(0, 0), filter: 'brightness(1)', easing: 'ease-out' },
        { offset: .87, ...lie, transform: at(0, 16), easing: 'ease-in' },
        { offset: 1, ...lie, transform: at(0, 0), filter: 'brightness(1)' },
      ], ms]];
      if (e.back) {
        [...el.children].forEach(c => out.push([c, [{ offset: 0, opacity: 0 }, { offset: half, opacity: 0, easing: 'step-start' }], ms]));
        const b = document.createElement('span');
        b.className = 'fx-back';
        b.textContent = e.back;
        el.append(b);
        out.push([b, [{ offset: 0, opacity: 1 }, { offset: half, opacity: 1, easing: 'step-start' }], ms]);
      }
      return out;
    },

    shake: (el, e) => [[el, [
      { offset: 0, translate: '0 0', boxShadow: ring(e.tone || 'bad', 0, .9) },
      { offset: .15, translate: '-7px 0', boxShadow: ring(e.tone || 'bad', 4, .9) },
      { offset: .35, translate: '6px 0' },
      { offset: .55, translate: '-5px 0' },
      { offset: .75, translate: '3px 0', boxShadow: ring(e.tone || 'bad', 4, .7) },
      { offset: 1, translate: '0 0' },
    ], 600]],

    glow: (el, e) => [[el, [
      { offset: 0, boxShadow: ring(e.tone, 0, .95), easing: 'ease-out' },
      { offset: .3, boxShadow: ring(e.tone, 6, .6), easing: 'ease-in-out' },
      { offset: .65, boxShadow: ring(e.tone, 5, .45) },
      { offset: 1, boxShadow: ring(e.tone, 12, 0) },
    ], 1000]],

    roll: (el, e, i) => [[el, [
      { offset: 0, translate: `${i % 2 ? 26 : -26}px -54px`, rotate: `${i % 2 ? 300 : -260}deg`, opacity: 0, easing: 'ease-in' },
      { offset: .5, translate: '0 0', rotate: `${i % 2 ? 60 : -50}deg`, opacity: 1, easing: 'ease-out' },
      { offset: .72, translate: '0 -8px', rotate: `${i % 2 ? -14 : 12}deg`, easing: 'ease-in' },
      { offset: 1, translate: '0 0', rotate: '0deg' },
    ], 700]],

    slide(el, e) {
      const from = find(e.from)[0];
      if (!from) return [];
      const a = from.getBoundingClientRect(), b = el.parentElement.getBoundingClientRect();
      return [[el, [
        { offset: 0, translate: `${a.left - b.left}px ${a.top - b.top}px`, scale: 1.08, zIndex: 5, easing: 'cubic-bezier(.4, 0, .2, 1)' },
        { offset: 1, translate: '0 0', scale: 1, zIndex: 5 },
      ], 430]];
    },
  };
  /** 기기에서 '동작 줄이기'를 켠 사람에게는 흐려졌다 나타나기만 한다 */
  const FADE = el => [[el, [{ opacity: .15 }, { opacity: 1 }], 600]];

  // ------------------------------------------------------------ 화면 위에 따로 띄우는 것 (다시 그려도 사라지지 않음)
  function holder(id) {
    let box = document.getElementById(id);
    if (!box) {
      box = document.createElement('div');
      box.id = id;
      box.setAttribute('aria-hidden', 'true');
      document.body.append(box);
    }
    return box;
  }

  function show(node, frames, ms, wait) {
    const a = node.animate(frames, { duration: ms, delay: wait || 0, fill: 'both' });
    const gone = () => node.remove();
    a.finished.then(gone, gone);
  }

  const OVER = {
    float: ['fx-float', [
      { offset: 0, opacity: 0, translate: '0 8px', scale: .8, easing: 'ease-out' },
      { offset: .18, opacity: 1, translate: '0 -8px', scale: 1 },
      { offset: .7, opacity: 1, translate: '0 -20px' },
      { offset: 1, opacity: 0, translate: '0 -34px' },
    ], 1500],
    burst: ['fx-burst', [
      { offset: 0, opacity: 0, scale: .3, easing: 'ease-out' },
      { offset: .3, opacity: 1, scale: 1.5 },
      { offset: .6, opacity: 1, scale: 1.3 },
      { offset: 1, opacity: 0, scale: 2 },
    ], 1000],
  };
  const OVER_CALM = [{ offset: 0, opacity: 0 }, { offset: .15, opacity: 1 }, { offset: .8, opacity: 1 }, { offset: 1, opacity: 0 }];

  /** 글자를 가리키는 것 위에 맞춰 놓는다. 화면을 다시 그려서 자리가 바뀌면 다시 부르고, 없어졌으면 치운다 */
  function stick(node, e) {
    const el = find(e.at)[0];
    if (!el) { node.remove(); return false; }
    const r = el.getBoundingClientRect(), w = node.offsetWidth, h = node.offsetHeight;
    const room = document.documentElement.clientWidth - w - 6;        // 화면 옆으로 삐져나가지 않게
    node.style.left = `${Math.max(6, Math.min(room, r.left + r.width / 2 - w / 2)) + window.scrollX}px`;
    node.style.top = `${r.top + window.scrollY + (e.do === 'float' ? -h / 2 : r.height / 2 - h / 2)}px`;
    return true;
  }

  function overlay(e) {
    const [cls, frames, ms] = OVER[e.do];
    const node = document.createElement('span');
    node.className = `${cls} ${e.tone || ''}`;
    node.textContent = e.text;
    node.fx = e;
    holder('fx-over').append(node);
    if (stick(node, e)) show(node, calm.matches ? OVER_CALM : frames, ms, e.wait);
  }

  /** 화면 위쪽(머리줄 바로 아래)에 잠깐 뜨는 알림. 누르는 것을 막지 않는다 */
  function announce(html, cls, wait) {
    const box = holder('fx-top');
    box.style.top = `${Math.max(0, document.getElementById('top').getBoundingClientRect().bottom) + 10}px`;
    const node = document.createElement('div');
    node.className = `fx-say ${cls}`;
    node.innerHTML = html;
    box.append(node);
    show(node, calm.matches ? OVER_CALM : [
      { offset: 0, opacity: 0, translate: '0 -26px', scale: .85, easing: 'cubic-bezier(.2, 1.4, .5, 1)' },
      { offset: .2, opacity: 1, translate: '0 0', scale: 1 },
      { offset: .82, opacity: 1, translate: '0 0', easing: 'ease-in' },
      { offset: 1, opacity: 0, translate: '0 -16px' },
    ], cls === 'mine' ? 1900 : 1500, wait);
    return node;
  }

  // ------------------------------------------------------------ 실행
  function move(e, passed) {
    let end = 0;
    find(e.at).forEach((el, i) => {
      const wait = (e.wait || 0) + i * (e.gap || 0);
      const parts = calm.matches && e.do !== 'glow' ? FADE(el) : MOVES[e.do](el, e, i);
      parts.forEach(([node, frames, ms]) => {
        const a = node.animate(frames, { duration: ms, delay: wait, fill: 'backwards' });
        if (passed) a.currentTime = passed;
        end = Math.max(end, wait + ms);
      });
    });
    return end;
  }

  function begin(e) {
    if (e.do === 'note') announce(e.text, e.tone || '', e.wait);
    else if (OVER[e.do]) overlay(e);
    else live.push({ e, t0: performance.now(), end: move(e) });
  }

  function turnNow(S, m) {
    const g = S.game;
    if (g.phase === 'end') return null;
    if (m.turnOf) return m.turnOf(S);
    return g.turn ? { key: g.turn, pid: g.turn } : null;
  }

  function announceTurn(S, t, wait) {
    const mine = t.pid ? t.pid === S.you : !!t.mine;
    begin({ do: 'glow', at: '.turn', tone: mine ? 'info' : 'warn', wait });
    if (!t.quiet) turnSign = announce(t.text || (mine ? '내 차례!' : `${nameOf(t.pid)}님 차례`), mine ? 'mine' : '', wait);
  }

  window.FX = {
    /** 그 사람의 줄을 가리키는 선택자 (줄에 data-p="아이디"가 있어야 함) */
    who: pid => `[data-p="${CSS.escape(pid)}"]`,

    /** app.js가 화면을 그린 뒤 부른다. full = 이번에 화면을 새로 그렸는지 */
    run(S, m, full) {
      if (!Element.prototype.animate) return;
      if (!S || !S.game) {
        if (turnSign) turnSign.remove();
        holder('fx-over').textContent = '';
        last = S ? { room: S.room, g: null, turn: '' } : null;
        live = [];
        return;
      }
      const g = S.game, old = last && last.room === S.room ? last : null;
      const same = old && old.g && !(old.g.phase === 'end' && g.phase !== 'end');   // 아니면 새 판이 시작된 것
      const t = turnNow(S, m), key = t ? String(t.key) : '';
      last = { room: S.room, g, turn: key };

      const now = performance.now();
      live = same ? live.filter(x => now - x.t0 < x.end) : [];
      if (full) {
        [...holder('fx-over').children].forEach(node => stick(node, node.fx));
        live.forEach(x => move(x.e, now - x.t0));
      }

      let list = [];
      if (same && old.g !== g && m.fx) {
        try { list = m.fx(g, old.g, S).filter(Boolean); } catch (err) { console.error('움직임 효과 오류', err); }
      }
      list.forEach(begin);
      if (old && key !== old.turn) {
        if (turnSign) turnSign.remove();
        if (t) announceTurn(S, t, list.length ? 550 : 0);
      }
    },
  };
})();
