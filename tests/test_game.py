"""규칙 엔진 + 서버 API 시뮬레이션 테스트.

실행:  python tests/test_game.py
  - 궤도의 배신자: 5~10명 × 가능한 모든 역할 조합 × 스캐너 on/off
  - 숫자 암호:    2~4명 × 조커 on/off
  - 그림 릴레이:  3~12명 × 제한 시간 on/off (+ 실제 HTTP로 큰 그림 주고받기)
  - 딱 다섯:      2~8명 × 자동 뒤집기 on/off × 게임 시간 on/off
무작위 게임을 끝까지 돌리며 규칙과 정보 공개 범위를 검증한다.
"""
import itertools
import json
import os
import random
import sys
import threading
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import server  # noqa: E402
from games import GAMES, GameError  # noqa: E402
from games import bell, cipher, relay  # noqa: E402
from games.traitors import (EVIL, GOOD, MISSION_SIZES, OPTIONAL_ROLES, ROLE_INFO,  # noqa: E402
                            TEAM_COUNTS, Game, fails_needed, validate_setup)

GAMES_PER_SETUP = 25
CIPHER_GAMES = 400


def players(n):
    return [(f"p{i}", f"P{i}") for i in range(n)]


def expect_error(fn, msg):
    try:
        fn()
    except GameError:
        return
    raise AssertionError(msg)


# ===========================================================================
# 궤도의 배신자
# ===========================================================================

def check_knowledge(g):
    evil = {p for p in g.order if g.team_of(p) == EVIL}
    for p in g.order:
        r = g.roles[p]
        k = set(g.knowledge(p))
        if r == "signal":
            assert k == {o for o in evil if g.roles[o] != "phantom"}, "통신관 정보 오류"
        elif r == "guardian":
            assert k == {o for o in g.order if g.roles[o] in ("signal", "mimic")}, "경호관 정보 오류"
        elif r == "rogue":
            assert k == set(), "이탈자는 아무도 몰라야 함"
        elif g.team_of(p) == EVIL:
            assert k == {o for o in evil if o != p and g.roles[o] != "rogue"}, "침투자 정보 오류"
        else:
            assert k == set(), "일반 승무원은 정보 없음"


def play_traitors(n, roles, scanner, rng):
    g = Game(players(n), roles, scanner, rng=random.Random(rng.random()))
    good, evil = TEAM_COUNTS[n]
    assert sum(1 for p in g.order if g.team_of(p) == GOOD) == good
    assert sum(1 for p in g.order if g.team_of(p) == EVIL) == evil
    for r in roles:
        assert list(g.roles.values()).count(r) == 1, f"{r} 배정 안 됨"
    check_knowledge(g)
    if scanner:
        assert g.scanner_holder == g.order[(g.leader - 1) % n]

    scans_at = []
    steps = 0
    while g.phase != "end":
        steps += 1
        assert steps < 500, "게임이 끝나지 않음"
        for p in g.order:
            v = g.view_for(p)
            assert v["roles"] is None
            json.dumps(v)
        if g.phase == "team":
            size = MISSION_SIZES[n][g.mission]
            assert g.team_size == size
            other = g.order[(g.leader + 1) % n]
            expect_error(lambda: g.act(other, "toggle", {"target": other}), "지휘관이 아닌데 팀 선택됨")
            pick = rng.sample(g.order, size)
            for p in pick:
                g.act(g.leader_id, "toggle", {"target": p})
            extra = next(p for p in g.order if p not in pick)
            expect_error(lambda: g.toggle_member(g.leader_id, extra), "인원 초과 선택됨")
            g.act(g.leader_id, "propose", {})
        elif g.phase == "vote":
            before = g.rejects
            yes_rate = rng.choice([0.2, 0.6, 0.9])
            for p in g.order:
                g.act(p, "vote", {"approve": rng.random() < yes_rate})
            rec = g.vote_history[-1]
            yes = sum(rec["votes"].values())
            assert rec["approved"] == (yes > n / 2)
            if not rec["approved"]:
                assert g.rejects == before + 1 or g.phase == "end"
        elif g.phase == "mission":
            m = g.mission
            fails = 0
            for p in g.team:
                if g.team_of(p) == GOOD:
                    expect_error(lambda: g.play_card(p, False), "승무원이 사보타주함")
                    g.act(p, "card", {"success": True})
                else:
                    s = rng.random() < 0.5
                    fails += 0 if s else 1
                    g.act(p, "card", {"success": s})
            res = g.results[m]
            assert res["fails"] == fails
            assert res["success"] == (fails < fails_needed(n, m))
            assert res["needed"] == (2 if n >= 7 and m == 3 else 1)
        elif g.phase == "scan":
            scans_at.append(len(g.results))
            holder = g.scanner_holder
            for past in g.scanner_past:
                if past != holder:
                    expect_error(lambda: g.scan(holder, past), "이전 스캐너 보유자를 스캔함")
            target = rng.choice([p for p in g.order if p not in g.scanner_past])
            g.act(holder, "scan", {"target": target})
            assert g.scans[-1]["team"] == g.team_of(target)
            assert g.scanner_holder == target
        elif g.phase == "assassin":
            hunter = next(p for p in g.order if g.roles[p] == "hunter")
            target = rng.choice([p for p in g.order if p != hunter])
            g.act(hunter, "assassinate", {"target": target})
            assert g.winner == (EVIL if g.roles[target] == "signal" else GOOD)
        else:
            raise AssertionError(g.phase)

    wins = sum(1 for r in g.results if r["success"])
    losses = len(g.results) - wins
    if g.winner == GOOD:
        assert wins == 3
    else:
        assert losses == 3 or g.rejects == 5 or (wins == 3 and g.assassin_target)
    if wins == 3:
        assert ("hunter" in roles) == (g.assassin_target is not None)
    assert all(m in (2, 3, 4) for m in scans_at), scans_at
    if not scanner:
        assert not scans_at
    assert g.view_for(g.order[0])["roles"] == g.roles
    return g


def valid_role_sets(n):
    for k in range(len(OPTIONAL_ROLES) + 1):
        for combo in itertools.combinations(OPTIONAL_ROLES, k):
            if not validate_setup(n, list(combo)):
                yield list(combo)


def test_traitors_all_setups():
    rng = random.Random(42)
    total = 0
    for n in range(5, 11):
        sets = list(valid_role_sets(n))
        for roles in sets:
            for scanner in (False, True):
                for _ in range(GAMES_PER_SETUP):
                    play_traitors(n, roles, scanner, rng)
                    total += 1
        print(f"  [배신자] {n}명: 역할 조합 {len(sets)}개 × 스캐너 on/off × {GAMES_PER_SETUP}판 통과")
    print(f"  [배신자] 총 {total}판 완료")


def test_traitors_rules():
    assert validate_setup(4, ["signal"])
    assert validate_setup(11, [])
    assert validate_setup(5, ["hunter"])
    assert validate_setup(5, ["signal", "mimic"])
    assert validate_setup(5, ["signal", "guardian", "hunter", "mimic", "phantom"])
    assert not validate_setup(10, ["signal", "guardian", "hunter", "mimic", "phantom", "rogue"])

    g = Game(players(6), ["signal", "hunter"], False, rng=random.Random(1))
    for _ in range(5):
        for p in g.order[:2]:
            g.toggle_member(g.leader_id, p)
        g.propose(g.leader_id)
        for p in g.order:
            g.vote(p, False)
    assert g.phase == "end" and g.winner == EVIL

    g = Game(players(6), [], False, rng=random.Random(2))
    for p in g.order[:2]:
        g.toggle_member(g.leader_id, p)
    g.propose(g.leader_id)
    for i, p in enumerate(g.order):
        g.vote(p, i < 3)
    assert not g.vote_history[-1]["approved"]

    for n in (7, 8, 9, 10):
        g = Game(players(n), ["signal", "hunter"], False, rng=random.Random(n))
        evil = [p for p in g.order if g.team_of(p) == EVIL]
        good = [p for p in g.order if g.team_of(p) == GOOD]
        for m in range(4):
            size = MISSION_SIZES[n][m]
            team = ([evil[0]] + good)[:size] if m in (2, 3) else good[:size]
            for p in team:
                g.toggle_member(g.leader_id, p)
            g.propose(g.leader_id)
            for p in g.order:
                g.vote(p, True)
            for p in team:
                g.play_card(p, p not in evil)
        assert g.results[2]["success"] is False
        assert g.results[3]["success"] is True and g.results[3]["fails"] == 1
    print("  [배신자] 잘못된 구성 거부 · 5연속 부결 · 동수 부결 · 4번째 임무 2장 규칙 확인")


# ===========================================================================
# 숫자 암호
# ===========================================================================

def cipher_check_invariants(g):
    tiles = [t for h in g.hands.values() for t in h] + list(g.pool) + list(g.jokers_waiting)
    if g.drawn:
        tiles.append(g.drawn)
    ids = [t["id"] for t in tiles]
    assert len(ids) == len(set(ids)) == g.total_tiles, "타일 개수가 맞지 않음"
    for p, hand in g.hands.items():
        nums = [cipher.sort_key(t) for t in hand if t["num"] is not None]
        assert nums == sorted(nums), f"{p}의 타일 순서가 틀림: {nums}"
    # 정보 공개 범위: 남의 숨은 타일 숫자는 보이면 안 됨
    if g.phase != "end":
        for viewer in g.order:
            v = g.view_for(viewer)
            json.dumps(v)
            for owner, hand in v["hands"].items():
                for real, shown in zip(g.hands[owner], hand):
                    if owner != viewer and not real["revealed"]:
                        assert "num" not in shown, "남의 숨은 숫자가 보임"
                    else:
                        assert "num" in shown
            if g.drawn and viewer != g.current and not g.drawn["revealed"]:
                assert "num" not in v["drawn"], "남이 뽑은 타일 숫자가 보임"
            if viewer != g.current:
                assert v["slots"] is None, "남에게 놓을 자리 정보가 보임"


def check_place(g, rng):
    """놓을 수 있는 자리 = 놓은 뒤 숫자 순서가 지켜지는 자리 (모든 자리를 직접 시험)."""
    cur = g.current
    hand = g.hands[cur]
    ok = cipher.valid_slots(hand, g.drawn)
    assert ok, "놓을 자리가 없음"
    for s in range(len(hand) + 1):
        trial = hand[:s] + [g.drawn] + hand[s:]
        keys = [cipher.sort_key(t) for t in trial if t["num"] is not None]
        assert (keys == sorted(keys)) == (s in ok), (s, keys, ok)
    bad = [s for s in range(len(hand) + 2) if s not in ok]
    expect_error(lambda: g.act(cur, "place", {"slot": rng.choice(bad)}), "잘못된 자리에 놓기 허용")
    return rng.choice(ok)


JOKER_DRAWS = [0]


def play_cipher(n, jokers, rng):
    g = cipher.create(players(n), {"jokers": jokers}, rng=random.Random(rng.random()))
    assert g.phase == "setup_draw" and all(not h for h in g.hands.values())
    hs = cipher.hand_size(n)
    setup_order = []
    steps = 0
    while g.phase != "end":
        steps += 1
        assert steps < 3000, "게임이 끝나지 않음"
        cipher_check_invariants(g)
        cur = g.current
        if g.phase == "setup_draw":
            assert not any(t["num"] is None for t in g.pool), "시작 더미에 조커가 있음"
            other = next(p for p in g.order if p != cur)
            expect_error(lambda: g.act(other, "draw", {"color": "b"}), "남의 차례에 뽑음")
            setup_order.append(cur)
            colors = [c for c in "bw" if any(t["color"] == c for t in g.pool)]
            g.act(cur, "draw", {"color": rng.choice(colors)})
            assert g.phase == "setup_place"
        elif g.phase in ("setup_place", "place"):
            was_setup = g.phase == "setup_place"
            g.act(cur, "place", {"slot": check_place(g, rng)})
            if was_setup and g.phase not in ("setup_draw", "setup_place"):
                # 시작 타일 배분 끝
                assert all(len(h) == hs for h in g.hands.values())
                assert not any(t["num"] is None for h in g.hands.values() for t in h), "시작 타일에 조커"
                assert sum(1 for t in g.pool if t["num"] is None) == (2 if jokers else 0)
                # 돌아가면서 한 장씩
                assert setup_order == [g.order[(g.first + i) % n] for i in range(n * hs)], setup_order
        elif g.phase == "draw":
            other = next(p for p in g.order if p != cur)
            expect_error(lambda: g.act(other, "draw", {"color": "b"}), "남의 차례에 뽑음")
            colors = [c for c in "bw" if any(t["color"] == c for t in g.pool)]
            g.act(cur, "draw", {"color": rng.choice(colors)})
            assert g.phase == "guess"
            if g.drawn["num"] is None:
                JOKER_DRAWS[0] += 1
        elif g.phase == "guess":
            targets = [(p, i) for p in g.order if p != cur and p not in g.out
                       for i, t in enumerate(g.hands[p]) if not t["revealed"]]
            p, i = rng.choice(targets)
            t = g.hands[p][i]
            real = "J" if t["num"] is None else t["num"]
            if rng.random() < 0.45:
                value = real
            else:
                value = rng.choice([v for v in list(range(12)) + (["J"] if jokers else []) if v != real])
            had_drawn = g.drawn
            g.act(cur, "guess", {"target": p, "idx": i, "value": value})
            if value == real:
                assert t["revealed"]
                assert g.phase in ("continue", "end")
            else:
                assert not t["revealed"]
                if had_drawn:
                    assert had_drawn["revealed"], "틀렸는데 뽑은 타일이 공개되지 않음"
                    assert g.phase == "place" and g.drawn is had_drawn, "틀린 뒤 직접 놓는 단계가 아님"
                else:
                    assert g.phase == "reveal"
        elif g.phase == "continue":
            drawn = g.drawn
            again = rng.random() < 0.5
            g.act(cur, "decide", {"again": again})
            if not again and drawn:
                assert not drawn["revealed"]
                assert g.phase == "place", "멈춘 뒤 직접 놓는 단계가 아님"
        elif g.phase == "reveal":
            hidden = [i for i, t in enumerate(g.hands[cur]) if not t["revealed"]]
            g.act(cur, "reveal", {"idx": rng.choice(hidden)})
        else:
            raise AssertionError(g.phase)
    cipher_check_invariants(g)
    alive = [p for p in g.order if p not in g.out]
    assert alive == [g.winner], (alive, g.winner)
    assert all(g.hidden_count(p) == 0 for p in g.out)
    assert g.hidden_count(g.winner) > 0 or g.drawn is None
    return g


def test_cipher_all_setups():
    rng = random.Random(7)
    for n in (2, 3, 4):
        for jokers in (False, True):
            for _ in range(CIPHER_GAMES):
                play_cipher(n, jokers, rng)
        print(f"  [숫자 암호] {n}명: 조커 on/off × {CIPHER_GAMES}판 통과")
    assert JOKER_DRAWS[0] > 0, "게임 중에 조커가 한 번도 안 나옴"
    print(f"  [숫자 암호] 게임 중 더미에서 조커가 나온 횟수: {JOKER_DRAWS[0]}회")


def finish_setup(g, colors="bw"):
    i = 0
    while g.phase.startswith("setup"):
        cur = g.current
        if g.phase == "setup_draw":
            c = colors[i % len(colors)]
            if not any(t["color"] == c for t in g.pool):
                c = "w" if c == "b" else "b"
            g.act(cur, "draw", {"color": c})
            i += 1
        else:
            g.act(cur, "place", {"slot": cipher.valid_slots(g.hands[cur], g.drawn)[0]})


def test_cipher_rules():
    expect_error(lambda: cipher.create(players(1), {"jokers": False}), "1명 허용")
    expect_error(lambda: cipher.create(players(5), {"jokers": False}), "5명 허용")
    assert cipher.default_settings()["jokers"] is True

    g = cipher.create(players(3), {"jokers": True}, rng=random.Random(3))
    assert g.phase == "setup_draw" and all(not h for h in g.hands.values())
    cur = g.current
    g.act(cur, "draw", {"color": "w"})
    assert g.drawn["color"] == "w" and g.phase == "setup_place"
    expect_error(lambda: g.act(cur, "draw", {"color": "w"}), "놓기 전에 또 뽑음")
    g.act(cur, "place", {"slot": 0})
    assert g.current != cur, "시작 타일을 놓은 뒤 다음 사람으로 넘어가지 않음"
    finish_setup(g, colors="b")   # 검정만 고르면 검정이 바닥난 뒤엔 흰색만 가능
    assert all(len(h) == 4 for h in g.hands.values())
    assert sum(1 for t in g.pool if t["num"] is None) == 2

    g4 = cipher.create(players(4), {"jokers": False}, rng=random.Random(3))
    finish_setup(g4)
    assert all(len(h) == 3 for h in g4.hands.values())
    cur = g4.current
    g4.act(cur, "draw", {"color": "w"})
    other = next(p for p in g4.order if p != cur)
    expect_error(lambda: g4.act(cur, "guess", {"target": other, "idx": 0, "value": "J"}), "조커 없는 게임에서 조커 추측 허용")
    expect_error(lambda: g4.act(cur, "guess", {"target": cur, "idx": 0, "value": 1}), "자기 타일 추측 허용")

    # 놓을 수 있는 자리
    T = lambda c, n: {"color": c, "num": n, "revealed": False}
    J = lambda c: {"color": c, "num": None, "revealed": False}
    assert cipher.valid_slots([T("b", 5)], T("w", 5)) == [1]            # 같은 수면 검정이 왼쪽
    assert cipher.valid_slots([T("w", 5)], T("b", 5)) == [0]
    assert cipher.valid_slots([T("b", 2), T("w", 9)], T("b", 4)) == [1]
    assert cipher.valid_slots([T("b", 2), J("w"), T("w", 9)], T("b", 4)) == [1, 2]   # 조커 양옆 모두 가능
    assert cipher.valid_slots([T("b", 2), T("w", 9)], J("b")) == [0, 1, 2]           # 조커는 어디든
    print("  [숫자 암호] 인원 제한 · 돌아가며 시작 타일 뽑기 · 조커는 시작 뒤 섞기 · 놓을 자리 규칙 확인")


# ===========================================================================
# 그림 릴레이
# ===========================================================================

RELAY_GAMES = 20


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def relay_strokes(rng):
    out = []
    for _ in range(rng.randint(0, 4)):
        st = [rng.choice([1, 2, 3])]
        for _ in range(rng.randint(1, 6)):
            st += [rng.randint(0, 800), rng.randint(0, 600)]
        out.append(st)
    return out


def relay_submit(g, p, rng):
    if g.phase == "draw":
        g.act(p, "submit", {"strokes": relay_strokes(rng)})
    elif g.phase == "word":
        opts = g.view_for(p)["task"]["suggest"]
        if any(o.get("wild") for o in opts) and rng.random() < 0.6:
            g.act(p, "submit", {"text": f"직접[{p}]"})          # '아무거나' 카드 → 직접 쓰기
        else:
            g.act(p, "submit", {"text": rng.choice([o["word"] for o in opts if not o.get("wild")])})
    else:
        g.act(p, "submit", {"text": f"추측[{g.step}/{p}]"})


def relay_can_see(g, p, ref):
    try:
        g.blob(p, ref)
        return True
    except GameError:
        return False


def relay_check_step(g):
    """이번 단계: 모두 스케치북을 하나씩 맡고, 바로 앞 장만 볼 수 있다."""
    s = g.step
    chains = []
    for p in g.order:
        v = g.view_for(p)
        t = v["task"]
        assert t["kind"] == g.phase == relay.step_kind(s)
        chains.append(t["chain"])
        assert g.performer(t["chain"], s) == p
        if s == 0:
            assert t["prev"] is None and len(t["suggest"]) == relay.SUGGEST
            cats = [o["cat"] for o in t["suggest"]]
            assert len(set(cats)) == len(cats), "추천 카드는 서로 다른 카테고리"
            assert sum(1 for o in t["suggest"] if o.get("wild")) <= 1
            assert t["suggest"][0].get("wild") is None, "'아무거나'만 있는 묶음이 생김"
        else:
            prev = g.chains[t["chain"]][s - 1]
            assert t["prev"]["by"] == prev["by"] and t["prev"]["kind"] == prev["kind"]
            if prev["kind"] == "text":
                assert t["prev"]["text"] == prev["text"]
        blob = json.dumps(v, ensure_ascii=False)
        assert "strokes" not in blob, "1초마다 오는 상태에 그림 데이터가 들어감"
        for i, chain in enumerate(g.chains):
            for k, e in enumerate(chain[:s]):
                visible = e["by"] == p or (i == t["chain"] and k == s - 1)
                if e["kind"] == "draw":
                    assert relay_can_see(g, p, f"{i}.{k}.{e['v']}") == visible, (p, i, k)
                elif e["text"].startswith("추측") and not visible:
                    assert e["text"] not in blob, "볼 수 없는 장의 글이 보임"
    assert sorted(chains) == list(range(g.n)), "한 단계에 스케치북이 한 사람에게 하나씩 가야 함"


def relay_check_end(g):
    for i, chain in enumerate(g.chains):
        assert len(chain) == g.steps
        assert chain[0]["by"] == g.order[i], "첫 장은 주인이 씀"
        assert chain[-1]["kind"] == "text", "항상 맞히기로 끝남"
        count = {}
        for s, e in enumerate(chain):
            assert e["kind"] == ("draw" if s % 2 else "text")
            assert e["by"] == g.performer(i, s)
            count[e["by"]] = count.get(e["by"], 0) + 1
        assert len(count) == g.n, "모든 사람이 모든 스케치북에 참여"
        if g.n % 2:
            assert set(count.values()) == {1}
        else:
            assert count[g.order[i]] == 2 and sum(count.values()) == g.steps


def relay_run_review(g, rng):
    host = g.order[0]
    rv = g.view_for(g.order[1])["review"]
    assert [len(c["entries"]) for c in rv["chains"]] == [1] + [0] * (g.n - 1), "처음엔 첫 장만 공개"
    presses = 0
    while not g.review["all"]:
        c, k = g.review["chain"], g.review["step"]
        owner = g.order[c]
        others = [p for p in g.order if p not in (host, owner)]
        expect_error(lambda: g.act(rng.choice(others), "rv_next", {"is_host": False}), "아무나 넘김")
        shown = [len(ch["entries"]) for ch in g.view_for(rng.choice(g.order))["review"]["chains"]]
        assert shown == [g.steps if i < c else (k + 1 if i == c else 0) for i in range(g.n)]
        for i, chain in enumerate(g.chains):
            for s, e in enumerate(chain):
                if e["kind"] == "draw":
                    p = rng.choice(g.order)
                    assert relay_can_see(g, p, f"{i}.{s}.{e['v']}") == (g.revealed(i, s) or e["by"] == p)
        r = rng.random()
        if r < 0.03:
            expect_error(lambda: g.act(owner if owner != host else others[0], "rv_all", {"is_host": False}), "방장 아닌데 전부 공개")
            g.act(host, "rv_all", {"is_host": True})
        else:
            who = host if r < 0.5 else owner
            g.act(who, "rv_rest" if r > 0.85 else "rv_next", {"is_host": who == host})
        presses += 1
        assert presses < 1000
    expect_error(lambda: g.act(host, "rv_next", {"is_host": True}), "다 공개한 뒤에도 넘겨짐")
    for p in g.order:
        assert all(len(ch["entries"]) == g.steps for ch in g.view_for(p)["review"]["chains"])
        for i, chain in enumerate(g.chains):
            for s, e in enumerate(chain):
                if e["kind"] == "draw":
                    assert relay_can_see(g, p, f"{i}.{s}.{e['v']}")


def play_relay(n, rng, timed):
    clock = FakeClock()
    settings = {"draw_time": 60, "guess_time": 30} if timed else {"draw_time": 0, "guess_time": 0}
    g = relay.create(players(n), settings, rng=rng, clock=clock)
    host = g.order[0]
    assert g.steps == relay.chain_length(n) and g.steps % 2 == 1 and g.steps >= n
    stats = {"timeouts": 0, "forces": 0, "edits": 0, "late": 0}
    while g.phase != "end":
        s = g.step
        relay_check_step(g)
        if g.phase == "word":
            for p in g.order:
                while g.rerolls[p] and rng.random() < 0.3:
                    old = {o["word"] for o in g.suggest[p]}
                    g.act(p, "reroll", {})
                    assert not old & {o["word"] for o in g.suggest[p] if not o.get("wild")}, "다른 제시어인데 같은 단어"
                if not g.rerolls[p]:
                    expect_error(lambda: g.act(p, "reroll", {}), "다른 제시어 횟수 제한 없음")
        todo = g.order[:]
        rng.shuffle(todo)
        lag = set(rng.sample(todo, rng.randint(1, 2))) if rng.random() < 0.4 else set()
        for p in todo:
            if p in lag:
                continue
            relay_submit(g, p, rng)
            if g.step != s or g.phase == "end":
                break
            expect_error(lambda: relay_submit(g, p, rng), "두 번 냄")
            if rng.random() < 0.15:
                g.act(p, "unsubmit", {})
                stats["edits"] += 1
                relay_submit(g, p, rng)
                if g.step != s or g.phase == "end":
                    break
        if g.step == s and g.phase != "end":
            assert g.missing()
            if timed and g.deadline is not None and rng.random() < 0.6:
                clock.t = g.deadline + 1
                g.tick()
                assert g.step == s, "유예 시간 안에 넘어감"
                done = [p for p in g.order if g.submitted(p)]
                if done:
                    expect_error(lambda: g.act(done[0], "unsubmit", {}), "시간이 끝난 뒤 고침")
                if rng.random() < 0.3:
                    stats["late"] += 1
                    relay_submit(g, g.missing()[0], rng)     # 유예 시간 안의 자동 제출은 받아 줌
                if g.step == s and g.phase != "end":
                    missing = g.missing()
                    clock.t = g.deadline + relay.GRACE
                    g.tick()
                    stats["timeouts"] += 1
                    for p in missing:
                        i = (g.seat[p] - relay.offset(n, s)) % n
                        assert g.chains[i][s]["skipped"] and g.chains[i][s]["by"] == p
            else:
                expect_error(lambda: g.act(g.order[1], "force", {"is_host": False}), "방장 아닌데 넘김")
                was = g.phase
                missing = g.missing()
                g.act(host, "force", {"is_host": True})
                stats["forces"] += 1
                for p in missing:
                    e = g.chains[(g.seat[p] - relay.offset(n, s)) % n][s]
                    assert e.get("auto") if was == "word" else e["skipped"]
            assert g.step == s + 1 or g.phase == "end"
    relay_check_end(g)
    relay_run_review(g, rng)
    return stats


def test_relay_all_setups():
    rng = random.Random(2024)
    total = {"timeouts": 0, "forces": 0, "edits": 0, "late": 0}
    games = 0
    for n in range(relay.INFO["min"], relay.INFO["max"] + 1):
        for timed in (False, True):
            for _ in range(RELAY_GAMES):
                st = play_relay(n, rng, timed)
                for k in total:
                    total[k] += st[k]
                games += 1
    assert all(total.values()), total
    print(f"  [그림 릴레이] {games}판 (3~12명 × 시간 제한 있음/없음): 시간 초과 {total['timeouts']}번 · "
          f"방장 넘기기 {total['forces']}번 · 고치기 {total['edits']}번 · 유예 중 제출 {total['late']}번")


def test_relay_rules():
    expect_error(lambda: relay.create(players(2), relay.default_settings()), "2명으로 시작됨")
    expect_error(lambda: relay.create(players(13), relay.default_settings()), "13명으로 시작됨")
    assert [relay.chain_length(n) for n in range(3, 13)] == [3, 5, 5, 7, 7, 9, 9, 11, 11, 13]

    # 그림 데이터 검사
    assert relay.clean_strokes([[1, 10.4, 20.6], [3, -5, 9999, 400, 300]]) == [[1, 10, 21], [3, 0, 600, 400, 300]]
    for bad in ["x", [1, 2], [[9, 1, 1]], [[1, 1]], [[1, 1, 2, 3]], [["1", 1, 1]], [[True, 1, 1]],
                [[1, float("nan"), 1]], [[1, float("inf"), 1]], [[1, None, 1]], [[1, "5", 5]]]:
        expect_error(lambda: relay.clean_strokes(bad), f"잘못된 그림 통과: {bad}")
    expect_error(lambda: relay.clean_strokes([[1] + [5, 5] * (relay.MAX_POINTS + 1)]), "점 개수 제한 없음")
    expect_error(lambda: relay.clean_strokes([[1, 1, 1]] * (relay.MAX_STROKES + 1)), "선 개수 제한 없음")

    # 설정
    s = relay.default_settings()
    relay.update_settings(s, {"draw_time": "60", "guess_time": 30}, 4)
    assert s == {"draw_time": 60, "guess_time": 30}
    expect_error(lambda: relay.update_settings(s, {"draw_time": 61}, 4), "없는 시간 허용")
    expect_error(lambda: relay.update_settings(s, {"guess_time": "abc"}, 4), "글자 시간 허용")
    assert relay.lobby_view(s, 4)["steps"] == 5 and relay.lobby_view(s, 4)["even"]
    assert relay.lobby_view(s, 2)["errors"] and not relay.lobby_view(s, 3)["errors"]

    # 제시어 목록: 카테고리별, 중복 없음, 길이 제한
    words = [w for _, w in relay.WORDS]
    assert len(set(words)) == len(words) > 400, [w for w in words if words.count(w) > 1]
    assert all(0 < len(w) <= relay.MAX_WORD and "\n" not in w for w in words)
    assert relay.WILD not in words and len(relay.CATEGORIES) >= relay.SUGGEST
    for cat in ("영화", "드라마·예능", "책·동화"):
        assert len(relay.CATEGORIES[cat]) >= 40, cat
    assert len(relay.CATEGORIES["동물·음식·물건"]) >= 200

    # 추천 카드: 12명이 모두 다른 단어, 다른 제시어는 3번까지, 많이 돌려도 겹치지 않음
    wild_sets = 0
    for seed in range(200):
        g = relay.create(players(12), relay.default_settings(), rng=random.Random(seed))
        for p in g.order:
            for _ in range(relay.REROLLS):
                g.act(p, "reroll", {})
            expect_error(lambda: g.act(p, "reroll", {}), "다른 제시어 4번째 허용")
        shown = [o["word"] for p in g.order for o in g.suggest[p] if not o.get("wild")]
        assert len(shown) == len(set(shown)), "추천 단어가 사람끼리 겹침"
        wild_sets += sum(1 for p in g.order if any(o.get("wild") for o in g.suggest[p]))
    assert 0.1 < wild_sets / (200 * 12) < 0.3, wild_sets

    # 고를 수 있는 것: 추천 카드의 단어, 또는 '아무거나' 카드가 있을 때만 직접 쓴 단어
    g = relay.create(players(3), relay.default_settings(), rng=random.Random(3))
    g.suggest["p0"] = [{"word": "기생충", "cat": "영화"}, {"word": "타짜", "cat": "영화"},
                       {"word": "귀가 얇다", "cat": "속담·관용구"}, {"word": "피자", "cat": "음식"}]
    expect_error(lambda: g.act("p0", "submit", {"text": "   "}), "빈 제시어")
    expect_error(lambda: g.act("p0", "submit", {"text": "내 마음대로"}), "'아무거나' 없이 직접 쓰기 허용")
    g.act("p0", "submit", {"text": " 귀가   얇다 "})
    assert g.chains[0][0]["text"] == "귀가 얇다" and g.chains[0][0]["cat"] == "속담·관용구"
    assert g.view_for("p0")["task"]["mine"]["cat"] == "속담·관용구"
    expect_error(lambda: g.act("p0", "reroll", {}), "낸 뒤 제시어 바뀜")
    g.suggest["p1"] = [{"word": "괴물", "cat": "영화"}, {"word": relay.WILD, "cat": relay.WILD_CAT, "wild": True}]
    expect_error(lambda: g.act("p1", "submit", {"text": relay.WILD}), "'아무거나'를 그대로 냄")
    g.act("p1", "submit", {"text": "가" * 100})
    e = g.chains[1][0]
    assert e["text"] == "가" * relay.MAX_WORD and e["free"] and e["cat"] == relay.WILD_CAT
    g.act("p1", "unsubmit", {})
    g.act("p1", "submit", {"text": "괴물"})
    assert not g.chains[1][0].get("free")
    g.suggest["p2"] = [{"word": relay.WILD, "cat": relay.WILD_CAT, "wild": True}, {"word": "명량", "cat": "영화"}]
    g.act("p0", "force", {"is_host": True})
    assert g.chains[2][0]["text"] == "명량" and g.chains[2][0]["auto"], "자동 선택이 '아무거나'를 고름"
    assert g.phase == "draw" and g.view_for("p0")["task"]["prev"]["cat"] in ("영화", "속담·관용구", "음식")

    g = relay.create(players(12), relay.default_settings(), rng=random.Random(1))
    expect_error(lambda: g.act("p0", "rv_next", {"is_host": True}), "게임 중 리뷰")
    expect_error(lambda: g.act("p0", "fly", {}), "알 수 없는 요청")
    expect_error(lambda: g.act("nobody", "submit", {"text": "x"}), "참가자가 아닌데 냄")
    assert g.view_for("nobody")["task"] is None

    # 그림 고치기 · 그림 주소 · 시간 제한
    clock = FakeClock()
    g = relay.create(players(3), {"draw_time": 60, "guess_time": 0}, rng=random.Random(2), clock=clock)
    assert g.deadline is None
    first = {}
    for p in g.order:
        first[p] = next(o["word"] for o in g.suggest[p] if not o.get("wild"))
        g.act(p, "submit", {"text": first[p]})
    assert g.phase == "draw" and g.deadline == clock.t + 60
    assert g.view_for("p0")["left"] == 60
    g.act("p0", "submit", {"strokes": [[1, 1, 1, 50, 50]]})
    ref1 = g.view_for("p0")["task"]["mine"]["ref"]
    assert g.blob("p0", ref1)["strokes"] == [[1, 1, 1, 50, 50]]
    expect_error(lambda: g.blob("p1", ref1), "다른 사람이 그리는 중인 그림을 봄")
    g.act("p0", "unsubmit", {})
    expect_error(lambda: g.blob("p0", ref1), "지운 그림이 보임")
    g.act("p0", "submit", {"strokes": [[2, 5, 5]]})
    ref2 = g.view_for("p0")["task"]["mine"]["ref"]
    assert ref2 != ref1 and g.blob("p0", ref2)["strokes"] == [[2, 5, 5]]
    for bad in ["", "a.b.c", "1.2", "9.1.1", "0.5.1", "0.0.1", "-1.1.1", None]:
        expect_error(lambda: g.blob("p0", bad), f"이상한 그림 주소 통과: {bad}")
    clock.t += 60
    assert g.view_for("p1")["left"] == 0
    expect_error(lambda: g.act("p0", "unsubmit", {}), "시간이 끝난 뒤 고침")
    g.act("p1", "submit", {"strokes": [], "auto": True})
    assert g.chains[g.chain_of("p1")][1]["skipped"]
    g.tick()
    assert g.phase == "draw", "유예 시간 전에 넘어감"
    clock.t += relay.GRACE
    g.tick()
    assert g.phase == "guess" and g.deadline is None
    e = g.chains[g.chain_of("p0")][1]
    assert e["by"] == "p2" and e["skipped"] and e["strokes"] == []
    assert "시간 종료" in g.log[-2]
    g.act("p0", "submit", {"text": "", "auto": True})
    assert g.chains[g.chain_of("p0")][2]["skipped"]
    expect_error(lambda: g.act("p1", "submit", {"text": ""}), "빈 답이 통과")
    g.act("p1", "submit", {"text": "  사   과 "})
    assert g.chains[g.chain_of("p1")][2]["text"] == "사 과"
    g.act("p2", "submit", {"text": "배"})
    assert g.phase == "end" and g.review == {"chain": 0, "step": 0, "all": False}
    v = g.view_for("p1")
    assert "task" not in v and v["review"]["chains"][0]["entries"][0]["text"] == first["p0"]
    print("  [그림 릴레이] 그림 검사 · 설정 · 추천 제시어 · 고치기 · 그림 공개 범위 · 시간 제한 확인")


def test_http_big_drawing():
    """실제 HTTP로: 64KB가 넘는 큰 그림 제출, /api/blob 공개 범위, 너무 큰 요청 거절"""
    server.ROOMS.clear()
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def call(path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    try:
        _, res = call("/api/create", {"name": "가", "game": "relay"})
        code, a = res["room"], res["pid"]
        b = call("/api/join", {"room": code, "name": "나"})[1]["pid"]
        c = call("/api/join", {"room": code, "name": "다"})[1]["pid"]
        assert call("/api/action", {"room": code, "pid": a, "type": "start"})[0] == 200
        for p in (a, b, c):
            _, st = call(f"/api/state?room={code}&pid={p}")
            w = next(o["word"] for o in st["game"]["task"]["suggest"] if not o.get("wild"))
            assert call("/api/action", {"room": code, "pid": p, "type": "submit", "text": w})[0] == 200
        rng = random.Random(5)
        big = [[1] + [rng.randint(0, 800) if i % 2 == 0 else rng.randint(0, 600) for i in range(4000)] for _ in range(12)]
        assert len(json.dumps(big)) > 64 * 1024
        status, out = call("/api/action", {"room": code, "pid": a, "type": "submit", "strokes": big})
        assert status == 200, out
        _, st = call(f"/api/state?room={code}&pid={a}")
        ref = st["game"]["task"]["mine"]["ref"]
        status, blob = call(f"/api/blob?room={code}&pid={a}&ref={ref}")
        assert status == 200 and blob["strokes"] == big
        status, err = call(f"/api/blob?room={code}&pid={b}&ref={ref}")
        assert status == 400 and "error" in err
        status, err = call("/api/action", {"room": code, "pid": b, "type": "submit", "strokes": big + big + big})
        assert status == 400 and "복잡" in err["error"], err
        try:
            status, _ = call("/api/action", {"room": code, "pid": c, "type": "submit", "strokes": [[1] + [1, 1] * 300000]})
            assert status == 413
        except (ConnectionError, urllib.error.URLError):
            pass   # 서버가 큰 요청을 읽지 않고 끊은 경우도 거절로 본다
        for p in (b, c):
            _, st = call(f"/api/state?room={code}&pid={p}")
            assert st["game"]["task"]["mine"] is None and st["game"]["phase"] == "draw"
    finally:
        httpd.shutdown()
        httpd.server_close()
    print("  [HTTP] 큰 그림(64KB 초과) 제출 · 그림 따로 받기 · 공개 범위 · 너무 큰 요청 거절 확인")


# ===========================================================================
# 딱 다섯
# ===========================================================================

BELL_GAMES = 15


def bell_game(n=3, flip_time=0, minutes=0, seed=1):
    clock = FakeClock()
    g = bell.create(players(n), {"flip_time": flip_time, "minutes": minutes}, rng=random.Random(seed), clock=clock)
    return g, clock


def bell_set(g, down, up, turn=None):
    """테스트용으로 더미를 직접 정한다. down/up = {pid: [카드, ...]} (마지막이 맨 위)"""
    for p in g.order:
        g.down[p] = list(down.get(p, []))
        g.up[p] = list(up.get(p, []))
    g.total = sum(g.cards(p) for p in g.order)
    g.seq += 1
    g.by_flip = False
    if turn:
        g.turn = g.cursor = turn


def bell_ring(g, p, seq=None, rt=400):
    g.act(p, "ring", {"seq": g.seq if seq is None else seq, "rt": rt})


def bell_check(g, full=True):
    assert sum(g.cards(p) for p in g.order) == g.total, "카드 수가 달라짐"
    for p in g.out:
        assert not g.down[p], "탈락했는데 뒷면 카드가 남음"
    if g.phase == "play":
        if g.turn is not None:
            assert g.can_flip(g.turn), "뒤집을 수 없는 사람의 차례"
        else:
            assert not any(g.can_flip(p) for p in g.order), "뒤집을 사람이 있는데 차례가 없음"
    if not full:
        return
    v = g.view_for(g.order[0])
    json.dumps(v)
    for pl in v["piles"].values():
        assert set(pl) == {"down", "up", "top"} and isinstance(pl["down"], int), "뒷면 카드 정보가 새어 나감"
    if v["judge"]:
        assert set(v["judge"]) == {"hits"}, "판정 전에 반응 시간이 공개됨"


def play_bell(n, rng, flip_time, minutes):
    g, clock = bell_game(n, flip_time, minutes, seed=rng.random())
    steps = 0
    while g.phase != "end":
        steps += 1
        if steps > 3000 and g.ends_at is None:
            g.ends_at = clock.t      # 끝나지 않는 무작위 게임은 시간 제한으로 마무리
        assert steps < 4000, "게임이 끝나지 않음"
        clock.t += rng.choice([0.05, 0.1, 0.3, 0.7, 1.0, 2.0])
        g.tick()
        bell_check(g, full=steps % 10 == 0)
        if g.phase == "end":
            break
        alive = g.alive()
        r = rng.random()
        if g.fives() and r < 0.6:
            for p in rng.sample(alive, rng.randint(1, len(alive))):
                try:
                    bell_ring(g, p, rt=rng.randint(150, 1500))
                except GameError:
                    pass
        elif r < 0.04:
            try:
                bell_ring(g, rng.choice(alive), seq=g.seq - rng.randint(0, 1), rt=rng.randint(100, 900))
            except GameError:
                pass
        elif g.turn and not g.judge and clock.t >= g.ready_at and rng.random() < 0.8:
            g.act(g.turn, "flip", {})
        bell_check(g, full=False)
    assert {r["pid"] for r in g.ranking} == set(g.order)
    places = [r["place"] for r in g.ranking]
    assert places == sorted(places) and places[0] == 1 and g.winners
    assert all(not r["out"] for r in g.ranking[:len(g.alive())])
    expect_error(lambda: bell_ring(g, g.winners[0]), "끝난 뒤 종")
    json.dumps(g.view_for(g.order[0]))
    return g


def test_bell_all_setups():
    rng = random.Random(11)
    count = 0
    ends = {"last": 0, "time": 0, "stall": 0}
    for n in range(2, 9):
        for flip_time in (0, 3):
            for minutes in (0, 3):
                for _ in range(BELL_GAMES):
                    g = play_bell(n, rng, flip_time, minutes)
                    ends[g.end_why] += 1
                    count += 1
    print(f"  [딱 다섯] 2~8명 × 자동 뒤집기 × 게임 시간, {count}게임 끝까지 진행 — 카드 수 보존·차례·순위 확인 "
          f"(한 명 남음 {ends['last']} · 시간 끝 {ends['time']} · 카드 소진 {ends['stall']})")


def test_bell_rules():
    deck = bell.make_deck()
    assert len(deck) == bell.DECK_SIZE == 56
    for f in bell.FRUIT_IDS:
        assert sorted(k for ff, k in deck if ff == f) == [1] * 5 + [2] * 3 + [3] * 3 + [4] * 2 + [5]
    for n in range(2, 9):
        g, _ = bell_game(n)
        assert all(len(g.down[p]) == bell.cards_each(n) for p in g.order)
        assert g.total == bell.cards_each(n) * n and g.decks == (1 if n <= 4 else 2)
    assert bell.fives([("lemon", 2), ("lemon", 3), ("grape", 5)]) == ["grape", "lemon"]
    assert bell.fives([("lemon", 2), ("lemon", 4)]) == []
    expect_error(lambda: bell.create(players(1), {}), "1명 시작")
    expect_error(lambda: bell.create(players(9), {}), "9명 시작")
    s = bell.default_settings()
    expect_error(lambda: bell.update_settings(s, {"flip_time": 4}, 3), "없는 자동 뒤집기 값")
    expect_error(lambda: bell.update_settings(s, {"minutes": "x"}, 3), "잘못된 게임 시간")
    assert bell.update_settings(s, {"flip_time": "3", "minutes": 10}, 3) == {"flip_time": 3, "minutes": 10}

    K = ("kiwi", 1)

    # --- 뒤집기: 내 차례에만, 간격 지키기, 뒤집을 카드가 없는 사람은 건너뜀 ---
    g, clock = bell_game(3)
    a, b, c = g.order
    bell_set(g, {a: [K] * 3, c: [K] * 3}, {b: [("grape", 1)]}, turn=a)
    expect_error(lambda: g.act(a, "flip", {}), "준비 시간 전에 뒤집음")
    clock.t += bell.FIRST_DELAY
    expect_error(lambda: g.act(c, "flip", {}), "남의 차례에 뒤집음")
    g.act(a, "flip", {})
    assert g.up[a] == [K] and g.turn == c, "뒤집을 카드가 없는 사람을 건너뛰어야 함"
    expect_error(lambda: g.act(c, "flip", {}), "간격을 무시하고 뒤집음")
    clock.t += bell.GAP
    g.act(c, "flip", {})
    assert g.turn == a and g.seq == 3

    # --- 맞게 친 종: 반응 시간이 가장 짧은 사람이 펼친 카드를 모두 가져감 ---
    g, clock = bell_game(3)
    a, b, c = g.order
    clock.t += 5
    bell_set(g, {a: [K] * 4, b: [K] * 4, c: [K] * 4},
             {a: [("grape", 4), ("lemon", 2)], b: [("lemon", 3)], c: [("melon", 1)]}, turn=a)
    assert g.fives() == ["lemon"]
    bell_ring(g, a, rt=520)          # 먼저 도착했지만 반응은 더 느림
    expect_error(lambda: g.act(a, "flip", {}), "판정 중에 뒤집음")
    bell_ring(g, b, rt=310)
    bell_ring(g, b, rt=10)           # 두 번 쳐도 처음 것만
    assert g.judge and g.last is None
    assert g.view_for(c)["judge"] == {"hits": [a, b]}
    clock.t += bell.WINDOW
    g.tick()
    r = g.last
    assert g.judge is None and r["ok"] and r["by"] == b and r["rt"] == 310 and r["gain"] == 4 and r["fruits"] == ["lemon"]
    assert all(not g.up[p] for p in g.order) and len(g.down[b]) == 8 and g.turn == b
    assert g.stats[b] == {"wins": 1, "wrong": 0, "best": 310} and g.stats[a]["wrong"] == 0
    expect_error(lambda: bell_ring(g, c), "결과를 보는 중에 종")
    expect_error(lambda: g.act(b, "flip", {}), "결과를 보는 중에 뒤집음")
    clock.t += bell.PAUSE_OK
    expect_error(lambda: bell_ring(g, c, seq=g.seq - 1), "카드를 가져가기 전 화면을 보고 친 종")
    g.act(b, "flip", {})

    # --- 모두 치면 기다리지 않고 바로 판정 ---
    g, clock = bell_game(2)
    a, b = g.order
    clock.t += 5
    bell_set(g, {a: [K] * 2, b: [K] * 2}, {a: [("melon", 5)], b: [("grape", 2)]}, turn=a)
    bell_ring(g, b, rt=900)
    bell_ring(g, a, rt=200)
    assert g.judge is None and g.last["by"] == a and g.cards(a) == 4 and g.phase == "play"

    # --- 틀린 종: 다른 사람에게 1장씩 (받는 사람 더미 맨 밑으로) ---
    g, clock = bell_game(3)
    a, b, c = g.order
    clock.t += 5
    bell_set(g, {a: [K] * 5, b: [("kiwi", 2)], c: [K] * 5},
             {a: [("grape", 3)], b: [("lemon", 4)], c: [("grape", 1)]}, turn=a)
    bell_ring(g, a)
    clock.t += bell.WINDOW
    g.tick()
    assert not g.last["ok"] and g.last["wrong"] == [a] and g.out == []
    assert len(g.down[a]) == 3 and len(g.down[b]) == 2 and len(g.down[c]) == 6
    assert g.down[b][0] == K and g.down[b][-1] == ("kiwi", 2), "벌칙 카드는 받는 사람 더미 맨 밑으로"
    assert g.stats[a]["wrong"] == 1 and g.turn == a

    # --- 줄 카드가 모자라면 탈락. 탈락한 사람의 펼친 카드는 가져가기 전까지 계속 보임 ---
    g, clock = bell_game(3)
    a, b, c = g.order
    clock.t += 5
    bell_set(g, {a: [K] * 3, b: [("kiwi", 2)], c: [K] * 3}, {b: [("lemon", 4)], c: [("lemon", 1)]}, turn=b)
    bell_ring(g, b, seq=g.seq)
    g.judge["hits"][b]["ok"] = False      # (레몬 4+1 = 5지만) 틀린 종으로 처리해 벌칙 확인
    clock.t += bell.WINDOW
    g.tick()
    assert g.out == [b] and len(g.down[c]) == 4 and len(g.down[a]) == 3, (g.out, g.down)
    assert g.turn == c and g.fives() == ["lemon"], "탈락한 사람의 펼친 카드도 보여야 함"
    expect_error(lambda: bell_ring(g, b), "탈락했는데 종")
    clock.t += bell.PAUSE_BAD
    bell_ring(g, a, rt=300)
    clock.t += bell.WINDOW
    g.tick()
    assert g.last["by"] == a and g.last["gain"] == 2 and g.phase == "play" and g.turn == a

    # --- 카드가 바뀐 직후 도착한 종은 직전 화면 기준으로 인정, 너무 늦으면 거절 ---
    g, clock = bell_game(2)
    a, b = g.order
    clock.t += 5
    bell_set(g, {a: [("grape", 1), K], b: [K] * 3}, {a: [("lemon", 2)], b: [("lemon", 3)]}, turn=a)
    old = g.seq
    g.act(a, "flip", {})                 # 키위 1장이 레몬 2를 덮음 → 이제 딱 5 없음
    assert not g.fives() and g.prev_five
    clock.t += bell.LATE / 2
    bell_ring(g, b, seq=old, rt=350)     # 덮이기 전 화면을 보고 친 종
    clock.t += bell.WINDOW
    g.tick()
    assert g.last["ok"] and g.last["by"] == b and g.last["fruits"] == []

    g, clock = bell_game(2)
    a, b = g.order
    clock.t += 5
    bell_set(g, {a: [K] * 2, b: [K] * 2}, {a: [("lemon", 2)], b: [("lemon", 3)]}, turn=a)
    old = g.seq
    g.act(a, "flip", {})
    clock.t += bell.LATE + 0.01
    expect_error(lambda: bell_ring(g, b, seq=old), "너무 늦게 도착한 종")
    expect_error(lambda: bell_ring(g, b, seq=old - 1), "아주 오래된 화면")
    expect_error(lambda: bell_ring(g, b, seq=old + 5), "없는 화면")

    # --- 자동 뒤집기 (판정 중·결과 보는 중에는 멈춤) ---
    g, clock = bell_game(3, flip_time=3)
    first = g.turn
    clock.t += bell.FIRST_DELAY + 2.9
    g.tick()
    assert g.seq == 0
    clock.t += 0.2
    g.tick()
    assert g.seq == 1 and len(g.up[first]) == 1 and g.turn != first
    t0 = g.flipped_at
    clock.t = t0 + bell.GAP + 2.95
    bell_ring(g, g.turn, rt=100)
    clock.t = t0 + bell.GAP + 3.1
    g.tick()
    assert g.seq == 1 and g.judge, "판정 중에 자동으로 뒤집힘"
    clock.t += bell.WINDOW
    g.tick()
    assert g.judge is None and g.auto_at() >= g.pause_until + 3

    # --- 게임 시간이 끝나면 카드가 가장 많은 사람 승리, 동점은 공동 1등 ---
    g, clock = bell_game(3, minutes=3)
    a, b, c = g.order
    bell_set(g, {a: [K] * 5, b: [K] * 5, c: [K] * 2}, {})
    clock.t += 179
    g.tick()
    assert g.phase == "play" and g.view_for(a)["time_left"] == 1
    clock.t += 1.1
    g.tick()
    assert g.phase == "end" and set(g.winners) == {a, b} and [r["place"] for r in g.ranking] == [1, 1, 3]
    expect_error(lambda: bell_ring(g, a), "끝난 뒤 종")
    expect_error(lambda: g.act(a, "flip", {}), "끝난 뒤 뒤집기")

    # --- 아무도 뒤집을 카드가 없으면 잠깐 기다렸다가 끝 ---
    g, clock = bell_game(2)
    a, b = g.order
    clock.t += 5
    bell_set(g, {a: [K]}, {b: [("grape", 2)]}, turn=a)
    g.act(a, "flip", {})
    assert g.turn is None and g.view_for(a)["stall_in"] == bell.STALL
    clock.t += bell.STALL - 0.1
    g.tick()
    assert g.phase == "play"
    clock.t += 0.2
    g.tick()
    assert g.phase == "end" and g.reason.startswith("모두") and set(g.winners) == {a, b}

    # 기다리는 동안 틀리게 치면 줄 카드가 없으니 탈락
    g, clock = bell_game(2)
    a, b = g.order
    clock.t += 5
    bell_set(g, {a: [K], b: [K]}, {b: [("grape", 2)]}, turn=a)
    g.act(a, "flip", {})
    clock.t += bell.GAP
    g.act(b, "flip", {})
    assert g.turn is None
    bell_ring(g, b)
    clock.t += bell.WINDOW
    g.tick()
    assert g.out == [b] and g.phase == "end" and g.winners == [a], "줄 카드가 없는데 틀리면 탈락"

    # --- 마지막 한 명이 남으면 끝 ---
    g, clock = bell_game(2)
    a, b = g.order
    clock.t += 5
    bell_set(g, {a: [K] * 3}, {a: [("melon", 3)], b: [("melon", 2)]}, turn=a)
    bell_ring(g, a, rt=250)
    clock.t += bell.WINDOW
    g.tick()
    assert g.out == [b] and g.phase == "end" and g.winners == [a] and g.ranking[1]["out"]
    assert "끝까지" in g.reason

    # --- 이상한 요청 ---
    g, clock = bell_game(2)
    expect_error(lambda: g.act("nobody", "ring", {"seq": 0, "rt": 1}), "참가자가 아닌데 종")
    expect_error(lambda: g.act(g.order[0], "ring", {"seq": "x", "rt": 1}), "이상한 화면 번호")
    expect_error(lambda: g.act(g.order[0], "ring", {"seq": 0, "rt": None}), "반응 시간 없음")
    expect_error(lambda: g.act(g.order[0], "dance", {}), "없는 행동")
    clock.t += 5
    g.act(g.order[0], "ring", {"seq": 0, "rt": float("nan")})
    assert g.judge["hits"][g.order[0]]["rt"] == bell.MAX_RT
    g.act(g.order[1], "ring", {"seq": 0, "rt": -50})
    assert g.judge is None and g.last["hits"][0] == {"pid": g.order[1], "rt": 0, "ok": False}
    print("  [딱 다섯] 카드 구성 · 뒤집기 차례/간격 · 반응 시간 판정 · 늦게 도착한 종 · 벌칙/탈락 · 자동 뒤집기 · 시간 종료 · 순위 확인")


# ===========================================================================
# 서버
# ===========================================================================

def run_server_game(code, room, rng):
    g = room.game
    steps = 0
    while g.phase != "end":
        steps += 1
        assert steps < 3000
        if room.game_type == "traitors":
            if g.phase == "team":
                for p in rng.sample(g.order, g.team_size):
                    server.api_action({"room": code, "pid": g.leader_id, "type": "toggle", "target": p})
                server.api_action({"room": code, "pid": g.leader_id, "type": "propose"})
            elif g.phase == "vote":
                for p in g.order:
                    server.api_action({"room": code, "pid": p, "type": "vote", "approve": rng.random() < 0.7})
            elif g.phase == "mission":
                for p in list(g.team):
                    server.api_action({"room": code, "pid": p, "type": "card", "success": g.team_of(p) == GOOD or rng.random() < 0.5})
            elif g.phase == "scan":
                t = rng.choice([p for p in g.order if p not in g.scanner_past])
                server.api_action({"room": code, "pid": g.scanner_holder, "type": "scan", "target": t})
            elif g.phase == "assassin":
                h = next(p for p in g.order if g.roles[p] == "hunter")
                server.api_action({"room": code, "pid": h, "type": "assassinate", "target": next(p for p in g.order if p != h)})
        else:
            cur = g.current
            if g.phase in ("setup_place", "place"):
                slot = cipher.valid_slots(g.hands[cur], g.drawn)[-1]
                server.api_action({"room": code, "pid": cur, "type": "place", "slot": slot})
            elif g.phase in ("setup_draw", "draw"):
                c = rng.choice([c for c in "bw" if any(t["color"] == c for t in g.pool)])
                server.api_action({"room": code, "pid": cur, "type": "draw", "color": c})
            elif g.phase == "guess":
                p, i = next((p, i) for p in g.order if p != cur and p not in g.out
                            for i, t in enumerate(g.hands[p]) if not t["revealed"])
                t = g.hands[p][i]
                v = ("J" if t["num"] is None else t["num"]) if rng.random() < 0.5 else 99
                try:
                    server.api_action({"room": code, "pid": cur, "type": "guess", "target": p, "idx": i, "value": v})
                except GameError:
                    server.api_action({"room": code, "pid": cur, "type": "guess", "target": p, "idx": i,
                                       "value": (t["num"] + 1) % 12 if t["num"] is not None else 0})
            elif g.phase == "continue":
                server.api_action({"room": code, "pid": cur, "type": "decide", "again": rng.random() < 0.5})
            elif g.phase == "reveal":
                i = next(i for i, t in enumerate(g.hands[cur]) if not t["revealed"])
                server.api_action({"room": code, "pid": cur, "type": "reveal", "idx": i})


def test_server_flow():
    server.ROOMS.clear()
    meta = server.api_meta()
    assert [g["id"] for g in meta["games"]] == list(GAMES)
    expect_error(lambda: server.api_create({"name": "x", "game": "없는게임"}), "없는 게임으로 방 생성")

    # --- 궤도의 배신자 방 ---
    res = server.api_create({"name": "방장", "game": "traitors"})
    code, host = res["room"], res["pid"]
    pids = [host] + [server.api_join({"room": code, "name": f"친구{i}"})["pid"] for i in range(6)]
    expect_error(lambda: server.api_join({"room": code, "name": "친구0"}), "중복 이름 허용됨")
    room = server.ROOMS[code]
    v = server.api_state(code, host)
    assert v["game_type"] == "traitors"
    assert v["lobby"]["auto"] and "phantom" in v["lobby"]["roles"] and v["lobby"]["scanner"]
    server.api_action({"room": code, "pid": host, "type": "settings", "auto": False})
    server.api_action({"room": code, "pid": host, "type": "settings", "role": "signal"})
    assert room.settings["roles"] == [], room.settings
    for r in ["signal", "guardian", "mimic", "hunter", "rogue"]:
        server.api_action({"room": code, "pid": host, "type": "settings", "role": r})
    expect_error(lambda: server.api_action({"room": code, "pid": pids[1], "type": "start"}), "방장 아닌데 시작됨")
    server.api_action({"room": code, "pid": host, "type": "start"})
    expect_error(lambda: server.api_join({"room": code, "name": "새사람"}), "게임 중 신규 참가됨")
    room.players[3]["seen"] = 0
    assert server.api_join({"room": code, "name": room.players[3]["name"]})["pid"] == room.players[3]["id"]
    for p in pids:
        st = server.api_state(code, p)
        assert st["game"]["roles"] is None
        blob = json.dumps(st["game"]["me"]["knowledge"], ensure_ascii=False)
        assert all(ROLE_INFO[r]["name"] not in blob for r in ("hunter", "rogue"))
    rng = random.Random(7)
    run_server_game(code, room, rng)
    assert server.api_state(code, host)["game"]["roles"]
    old = room.game
    server.api_action({"room": code, "pid": host, "type": "start"})
    assert room.game is not old and room.game.phase == "team"
    server.api_action({"room": code, "pid": host, "type": "abort"})
    assert room.game is None

    # --- 숫자 암호 방 ---
    res = server.api_create({"name": "철수", "game": "cipher"})
    code2, host2 = res["room"], res["pid"]
    room2 = server.ROOMS[code2]
    assert server.api_state(code2, host2)["lobby"]["errors"], "1명인데 시작 가능"
    for i in range(3):
        server.api_join({"room": code2, "name": f"영희{i}"})
    expect_error(lambda: server.api_join({"room": code2, "name": "다섯째"}), "숫자 암호 5명 허용")
    server.api_action({"room": code2, "pid": host2, "type": "settings", "jokers": True})
    assert room2.settings["jokers"] is True
    server.api_action({"room": code2, "pid": host2, "type": "start"})
    assert room2.game.jokers
    for _ in range(5):
        run_server_game(code2, room2, rng)
        server.api_action({"room": code2, "pid": host2, "type": "start"})

    # --- 그림 릴레이 방 ---
    res = server.api_create({"name": "민수", "game": "relay"})
    code3, host3 = res["room"], res["pid"]
    room3 = server.ROOMS[code3]
    others = [server.api_join({"room": code3, "name": f"친구{i}"})["pid"] for i in range(3)]
    pids3 = [host3] + others
    server.api_action({"room": code3, "pid": host3, "type": "settings", "draw_time": "45"})
    assert room3.settings["draw_time"] == 45
    expect_error(lambda: server.api_action({"room": code3, "pid": host3, "type": "settings", "draw_time": 7}), "없는 시간 설정")
    expect_error(lambda: server.api_action({"room": code3, "pid": others[0], "type": "settings", "draw_time": 60}), "방장 아닌데 설정")
    server.api_action({"room": code3, "pid": host3, "type": "start"})
    g = room3.game
    clock = FakeClock()
    g.clock = clock
    expect_error(lambda: server.api_blob(code3, host3, "0.1.1"), "없는 그림")
    for p in pids3:
        w = next(o["word"] for o in server.api_state(code3, p)["game"]["task"]["suggest"] if not o.get("wild"))
        server.api_action({"room": code3, "pid": p, "type": "submit", "text": w})
    assert g.phase == "draw" and g.deadline == clock.t + 45
    # 클라이언트가 is_host를 보내도 서버가 덮어씀
    expect_error(lambda: server.api_action({"room": code3, "pid": others[0], "type": "force", "is_host": True}), "방장 사칭")
    server.api_action({"room": code3, "pid": others[0], "type": "submit", "strokes": [[1, 0, 0, 100, 100]]})
    clock.t = g.deadline + relay.GRACE
    st = server.api_state(code3, others[1])      # 상태 요청만으로도 시간 종료 처리
    assert st["game"]["phase"] == "guess"
    ref = st["game"]["task"]["prev"]["ref"]
    assert server.api_blob(code3, others[1], ref)["strokes"] == [[1, 0, 0, 100, 100]]
    expect_error(lambda: server.api_blob(code3, others[2], ref), "남이 받은 그림을 봄")
    expect_error(lambda: server.api_join({"room": code3, "name": "새사람"}), "게임 중 신규 참가")
    while g.phase != "end":
        server.api_action({"room": code3, "pid": host3, "type": "force"})
    expect_error(lambda: server.api_action({"room": code3, "pid": others[1], "type": "rv_all"}), "방장 아닌데 전부 공개")
    server.api_action({"room": code3, "pid": host3, "type": "rv_all"})
    for p in pids3:
        chains = server.api_state(code3, p)["game"]["review"]["chains"]
        assert all(len(c["entries"]) == g.steps for c in chains)

    # --- 게임이 끝난 뒤: 각자 대기실로 가기 (모든 게임 공통) ---
    late = server.api_join({"room": code3, "name": "늦게온사람"})["pid"]   # 끝난 뒤 들어온 사람은 대기실에서 시작
    st = server.api_state(code3, late)
    assert st["game"] is None and st["last_game"]
    watching = {p["id"]: p["watching"] for p in st["players"]}
    assert all(watching[p] for p in pids3) and not watching[late]
    server.api_action({"room": code3, "pid": others[0], "type": "to_lobby"})
    st = server.api_state(code3, others[0])
    assert st["game"] is None and st["last_game"]
    assert server.api_state(code3, others[1])["game"]["phase"] == "end", "다른 사람까지 대기실로 감"
    server.api_action({"room": code3, "pid": others[0], "type": "to_result"})          # 결과 다시 보기
    assert server.api_state(code3, others[0])["game"]["review"]["all"]
    server.api_action({"room": code3, "pid": others[0], "type": "to_lobby"})
    server.api_action({"room": code3, "pid": host3, "type": "to_lobby"})
    server.api_action({"room": code3, "pid": host3, "type": "settings", "draw_time": 60})   # 결과가 남아 있어도 설정 가능
    assert room3.settings["draw_time"] == 60 and room3.game is g
    for p in others[1:]:
        server.api_action({"room": code3, "pid": p, "type": "to_lobby"})
    assert room3.game is None and not room3.back, "모두 대기실로 갔는데 끝난 게임이 남음"
    assert not server.api_state(code3, host3)["last_game"]
    expect_error(lambda: server.api_action({"room": code3, "pid": host3, "type": "to_result"}), "결과가 없는데 다시 보기")
    server.api_action({"room": code3, "pid": host3, "type": "to_lobby"})               # 이미 대기실이면 그대로

    server.api_action({"room": code3, "pid": host3, "type": "start"})
    g2 = room3.game
    assert g2.n == 5 and g2.gid != g.gid
    expect_error(lambda: server.api_action({"room": code3, "pid": others[0], "type": "to_lobby"}), "게임 중에 대기실로 감")
    while g2.phase != "end":
        server.api_action({"room": code3, "pid": host3, "type": "force"})
    server.api_action({"room": code3, "pid": others[0], "type": "to_lobby"})
    server.api_action({"room": code3, "pid": host3, "type": "start"})                   # 결과를 보던 사람도, 대기실 사람도
    assert all(server.api_state(code3, p)["game"]["phase"] == "word" for p in pids3 + [late])
    g3 = room3.game
    while g3.phase != "end":
        server.api_action({"room": code3, "pid": host3, "type": "force"})
    for p in pids3 + [late]:
        if p != others[2]:
            server.api_action({"room": code3, "pid": p, "type": "to_lobby"})
    assert room3.game is g3
    server.api_action({"room": code3, "pid": others[2], "type": "leave"})              # 마지막으로 결과 보던 사람이 나감
    assert room3.game is None

    # --- 딱 다섯 방 ---
    res = server.api_create({"name": "종지기", "game": "bell"})
    code4, host4 = res["room"], res["pid"]
    room4 = server.ROOMS[code4]
    pids4 = [host4] + [server.api_join({"room": code4, "name": f"손님{i}"})["pid"] for i in range(2)]
    server.api_action({"room": code4, "pid": host4, "type": "settings", "flip_time": "3", "minutes": 5})
    assert room4.settings == {"flip_time": 3, "minutes": 5}
    expect_error(lambda: server.api_action({"room": code4, "pid": host4, "type": "settings", "minutes": 7}), "없는 게임 시간")
    expect_error(lambda: server.api_action({"room": code4, "pid": pids4[1], "type": "settings", "minutes": 3}), "방장 아닌데 설정")
    lb = server.api_state(code4, host4)["lobby"]
    assert lb["cards"] == 18 and lb["decks"] == 1 and not lb["errors"]
    server.api_action({"room": code4, "pid": host4, "type": "start"})
    g4 = room4.game
    clock = FakeClock()
    clock.t = g4.ready_at
    g4.clock = clock
    first = g4.turn
    st = server.api_state(code4, first)
    assert st["game"]["turn"] == first and st["game"]["flip_in"] == 0 and st["game"]["auto_in"] == 3
    other = next(p for p in pids4 if p != first)
    expect_error(lambda: server.api_action({"room": code4, "pid": other, "type": "flip"}), "남의 차례에 뒤집음")
    server.api_action({"room": code4, "pid": first, "type": "flip"})
    assert server.api_state(code4, other)["game"]["piles"][first]["top"] is not None
    server.api_action({"room": code4, "pid": other, "type": "ring", "seq": g4.seq, "rt": 420})
    assert server.api_state(code4, host4)["game"]["judge"] == {"hits": [other]}
    clock.t += bell.WINDOW
    st = server.api_state(code4, host4)          # 상태 요청만으로도 판정
    assert st["game"]["judge"] is None and st["game"]["last"]["id"] == 1
    seq = g4.seq
    clock.t += 10
    server.api_state(code4, host4)               # 자동 뒤집기도 상태 요청 때 처리
    assert g4.seq == seq + 1
    clock.t += 5 * 60
    st = server.api_state(code4, host4)
    assert st["game"]["phase"] == "end" and st["game"]["ranking"]
    server.api_action({"room": code4, "pid": host4, "type": "start"})
    assert room4.game is not g4 and room4.game.phase == "play"
    print("  [서버] 게임 목록 · 방 생성(게임별) · 참가 · 설정 · 시작 · 재접속 · 진행 · 재시작 · 중단 · 그림 받기 · 시간 종료 · 각자 대기실로 · 종 판정 확인")


if __name__ == "__main__":
    test_traitors_rules()
    test_cipher_rules()
    test_relay_rules()
    test_bell_rules()
    test_server_flow()
    test_http_big_drawing()
    test_bell_all_setups()
    test_relay_all_setups()
    test_cipher_all_setups()
    test_traitors_all_setups()
    print("모든 테스트 통과")
