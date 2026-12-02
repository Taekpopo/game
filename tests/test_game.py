"""규칙 엔진 + 서버 API 시뮬레이션 테스트.

실행:  python tests/test_game.py
  - 궤도의 배신자: 5~10명 × 가능한 모든 역할 조합 × 스캐너 on/off
  - 숫자 암호:    2~4명 × 조커 on/off
  - 그림 릴레이:  3~12명 × 제한 시간 on/off (+ 실제 HTTP로 큰 그림 주고받기)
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
from games import cipher, relay  # noqa: E402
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
        t = g.view_for(p)["task"]
        g.act(p, "submit", {"text": rng.choice(t["suggest"]) if rng.random() < 0.7 else f"직접[{p}]"})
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
        if g.phase == "word" and rng.random() < 0.3:
            p = rng.choice(g.order)
            old = list(g.suggest[p])
            g.act(p, "reroll", {})
            assert g.suggest[p] != old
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

    # 제시어 목록 · 추천은 서로 겹치지 않음
    assert len(set(relay.WORDS)) == len(relay.WORDS) > 200
    assert all(0 < len(w) <= relay.MAX_WORD and "\n" not in w for w in relay.WORDS)
    g = relay.create(players(12), relay.default_settings(), rng=random.Random(1))
    words = [w for p in g.order for w in g.suggest[p]]
    assert len(words) == len(set(words)) == 36
    for _ in range(300):
        g.act("p0", "reroll", {})
        now = [w for p in g.order for w in g.suggest[p]]
        assert len(set(now)) == 36
    expect_error(lambda: g.act("p0", "submit", {"text": "   "}), "빈 제시어")
    g.act("p0", "submit", {"text": "가" * 100})
    assert g.chains[0][0]["text"] == "가" * relay.MAX_WORD
    expect_error(lambda: g.act("p0", "reroll", {}), "낸 뒤 제시어 바뀜")
    expect_error(lambda: g.act("p0", "rv_next", {"is_host": True}), "게임 중 리뷰")
    expect_error(lambda: g.act("p0", "fly", {}), "알 수 없는 요청")
    expect_error(lambda: g.act("nobody", "submit", {"text": "x"}), "참가자가 아닌데 냄")
    assert g.view_for("nobody")["task"] is None

    # 그림 고치기 · 그림 주소 · 시간 제한
    clock = FakeClock()
    g = relay.create(players(3), {"draw_time": 60, "guess_time": 0}, rng=random.Random(2), clock=clock)
    assert g.deadline is None
    for p in g.order:
        g.act(p, "submit", {"text": "사과"})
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
    assert "task" not in v and v["review"]["chains"][0]["entries"][0]["text"] == "사과"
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
            call("/api/action", {"room": code, "pid": p, "type": "submit", "text": "고양이"})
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
        server.api_action({"room": code3, "pid": p, "type": "submit", "text": "고양이"})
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
    server.api_join({"room": code3, "name": "늦게온사람"})     # 리뷰 중에는 들어올 수 있음
    server.api_action({"room": code3, "pid": host3, "type": "start"})
    assert room3.game is not g and room3.game.phase == "word" and room3.game.n == 5
    assert room3.game.gid != g.gid
    print("  [서버] 게임 목록 · 방 생성(게임별) · 참가 · 설정 · 시작 · 재접속 · 진행 · 재시작 · 중단 · 그림 받기 · 시간 종료 확인")


if __name__ == "__main__":
    test_traitors_rules()
    test_cipher_rules()
    test_relay_rules()
    test_server_flow()
    test_http_big_drawing()
    test_relay_all_setups()
    test_cipher_all_setups()
    test_traitors_all_setups()
    print("모든 테스트 통과")
