"""규칙 엔진 + 서버 API 시뮬레이션 테스트.

실행:  python tests/test_game.py
  - 궤도의 배신자: 5~10명 × 가능한 모든 역할 조합 × 스캐너 on/off
  - 숫자 암호:    2~4명 × 조커 on/off
무작위 게임을 끝까지 돌리며 규칙과 정보 공개 범위를 검증한다.
"""
import itertools
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import server  # noqa: E402
from games import GAMES, GameError  # noqa: E402
from games import cipher  # noqa: E402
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
    print("  [서버] 게임 목록 · 방 생성(게임별) · 참가 · 설정 · 시작 · 재접속 · 진행 · 재시작 · 중단 확인")


if __name__ == "__main__":
    test_traitors_rules()
    test_cipher_rules()
    test_server_flow()
    test_cipher_all_setups()
    test_traitors_all_setups()
    print("모든 테스트 통과")
