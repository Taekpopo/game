"""규칙 엔진 + 서버 API 시뮬레이션 테스트.

실행:  python tests/test_game.py
5~10명 × 가능한 모든 역할 조합 × 스캐너 on/off 로 무작위 게임을 끝까지 돌리며 규칙을 검증한다.
"""
import itertools
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import server  # noqa: E402
from game import (EVIL, GOOD, MISSION_SIZES, OPTIONAL_ROLES, ROLE_INFO, TEAM_COUNTS,  # noqa: E402
                  Game, GameError, fails_needed, validate_setup)

GAMES_PER_SETUP = 25


def players(n):
    return [(f"p{i}", f"P{i}") for i in range(n)]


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


def play_random(n, roles, scanner, rng):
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
        # 진행 중에는 다른 사람 역할이 새면 안 됨
        for p in g.order:
            v = g.view_for(p)
            assert v["roles"] is None
            json.dumps(v)
        if g.phase == "team":
            size = MISSION_SIZES[n][g.mission]
            assert g.team_size == size
            # 지휘관이 아닌 사람은 고를 수 없음
            other = g.order[(g.leader + 1) % n]
            try:
                g.toggle_member(other, other)
                raise AssertionError("지휘관이 아닌데 팀 선택됨")
            except GameError:
                pass
            pick = rng.sample(g.order, size)
            for p in pick:
                g.toggle_member(g.leader_id, p)
            try:
                g.toggle_member(g.leader_id, next(p for p in g.order if p not in pick))
                raise AssertionError("인원 초과 선택됨")
            except GameError:
                pass
            g.propose(g.leader_id)
        elif g.phase == "vote":
            before = (g.mission, g.rejects)
            yes_rate = rng.choice([0.2, 0.6, 0.9])
            for p in g.order:
                g.vote(p, rng.random() < yes_rate)
            rec = g.vote_history[-1]
            yes = sum(rec["votes"].values())
            assert rec["approved"] == (yes > n / 2)
            if not rec["approved"]:
                assert g.rejects == before[1] + 1 or g.phase == "end"
        elif g.phase == "mission":
            m = g.mission
            fails = 0
            for p in g.team:
                if g.team_of(p) == GOOD:
                    try:
                        g.play_card(p, False)
                        raise AssertionError("승무원이 사보타주함")
                    except GameError:
                        pass
                    g.play_card(p, True)
                else:
                    s = rng.random() < 0.5
                    fails += 0 if s else 1
                    g.play_card(p, s)
            res = g.results[m]
            assert res["fails"] == fails
            assert res["success"] == (fails < fails_needed(n, m))
            assert res["needed"] == (2 if n >= 7 and m == 3 else 1)
        elif g.phase == "scan":
            scans_at.append(len(g.results))
            holder = g.scanner_holder
            for past in g.scanner_past:
                if past != holder:
                    try:
                        g.scan(holder, past)
                        raise AssertionError("이전 스캐너 보유자를 스캔함")
                    except GameError:
                        pass
            target = rng.choice([p for p in g.order if p not in g.scanner_past])
            g.scan(holder, target)
            assert g.scans[-1]["team"] == g.team_of(target)
            assert g.scanner_holder == target
        elif g.phase == "assassin":
            hunter = next(p for p in g.order if g.roles[p] == "hunter")
            target = rng.choice([p for p in g.order if p != hunter])
            g.assassinate(hunter, target)
            assert g.winner == (EVIL if g.roles[target] == "signal" else GOOD)
        else:
            raise AssertionError(g.phase)

    wins = sum(1 for r in g.results if r["success"])
    losses = len(g.results) - wins
    if g.winner == GOOD:
        assert wins == 3
    else:
        assert losses == 3 or g.rejects == 5 or (wins == 3 and g.assassin_target)
    if wins == 3 and g.winner:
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


def test_all_setups():
    rng = random.Random(42)
    total = 0
    outcomes = {}
    for n in range(5, 11):
        sets = list(valid_role_sets(n))
        for roles in sets:
            for scanner in (False, True):
                for _ in range(GAMES_PER_SETUP):
                    g = play_random(n, roles, scanner, rng)
                    key = g.reason.split("(")[0].strip()
                    outcomes[key] = outcomes.get(key, 0) + 1
                    total += 1
        print(f"  {n}명: 유효한 역할 조합 {len(sets)}개 × 스캐너 on/off × {GAMES_PER_SETUP}판 통과")
    print(f"  총 {total}판 완료. 종료 사유 분포:")
    for k, v in sorted(outcomes.items(), key=lambda x: -x[1]):
        print(f"    {v:6d}  {k}")


def test_invalid_setups():
    assert validate_setup(4, ["signal"])
    assert validate_setup(11, [])
    assert validate_setup(5, ["hunter"])                    # 통신관 없이 추적자
    assert validate_setup(5, ["signal", "mimic"])           # 경호관 없이 위장자
    assert validate_setup(5, ["signal", "guardian", "hunter", "mimic", "phantom"])  # 5명에 특수 침투자 3
    assert not validate_setup(10, ["signal", "guardian", "hunter", "mimic", "phantom", "rogue"])
    print("  잘못된 구성 거부 확인")


def test_five_rejects():
    g = Game(players(6), ["signal", "hunter"], False, rng=random.Random(1))
    for _ in range(5):
        for p in g.order[:2]:
            g.toggle_member(g.leader_id, p)
        g.propose(g.leader_id)
        for p in g.order:
            g.vote(p, False)
    assert g.phase == "end" and g.winner == EVIL
    print("  5연속 부결 → 침투자 승리 확인")


def test_tie_vote_rejects():
    g = Game(players(6), [], False, rng=random.Random(2))
    for p in g.order[:2]:
        g.toggle_member(g.leader_id, p)
    g.propose(g.leader_id)
    for i, p in enumerate(g.order):
        g.vote(p, i < 3)
    assert not g.vote_history[-1]["approved"]
    print("  찬반 동수 → 부결 확인")


def test_two_fail_rule():
    for n in (7, 8, 9, 10):
        g = Game(players(n), ["signal", "hunter"], False, rng=random.Random(n))
        evil = [p for p in g.order if g.team_of(p) == EVIL]
        good = [p for p in g.order if g.team_of(p) == GOOD]
        # 임무 1~3: 1·2 성공, 3 실패 → 4번째 임무까지 진행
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
        assert g.results[3]["success"] is True and g.results[3]["fails"] == 1, g.results[3]
    print("  7명 이상 4번째 임무: 사보타주 1장이면 성공 확인")


def test_server_flow():
    server.ROOMS.clear()
    res = server.api_create({"name": "방장"})
    code, host = res["room"], res["pid"]
    pids = [host]
    for i in range(6):
        pids.append(server.api_join({"room": code, "name": f"친구{i}"})["pid"])
    try:
        server.api_join({"room": code, "name": "친구0"})
        raise AssertionError("중복 이름 허용됨")
    except GameError:
        pass
    room = server.ROOMS[code]
    v = server.api_state(code, host)
    assert v["lobby"]["auto"] and "phantom" in v["lobby"]["roles"] and v["lobby"]["scanner"]
    # 수동 설정: 통신관을 끄면 의존 역할도 함께 꺼져야 함
    server.api_action({"room": code, "pid": host, "type": "settings", "auto": False})
    server.api_action({"room": code, "pid": host, "type": "settings", "role": "signal"})
    assert room.roles == [], room.roles
    for r in ["signal", "guardian", "mimic", "hunter", "rogue"]:
        server.api_action({"room": code, "pid": host, "type": "settings", "role": r})
    try:
        server.api_action({"room": code, "pid": pids[1], "type": "start"})
        raise AssertionError("방장 아닌데 시작됨")
    except GameError:
        pass
    server.api_action({"room": code, "pid": host, "type": "start"})
    g = room.game
    # 진행 중 신규 참가 불가, 오프라인 재접속은 가능
    try:
        server.api_join({"room": code, "name": "새사람"})
        raise AssertionError("게임 중 신규 참가됨")
    except GameError:
        pass
    room.players[3]["seen"] = 0
    assert server.api_join({"room": code, "name": room.players[3]["name"]})["pid"] == room.players[3]["id"]
    # 다른 사람 역할이 응답에 섞이지 않는지
    for p in pids:
        st = server.api_state(code, p)
        assert st["game"]["roles"] is None
        blob = json.dumps(st["game"]["me"]["knowledge"])
        assert all(ROLE_INFO[r]["name"] not in blob for r in ("hunter", "rogue"))
    rng = random.Random(7)
    while g.phase != "end":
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
    assert server.api_state(code, host)["game"]["roles"]
    # 끝난 뒤 같은 멤버로 재시작
    server.api_action({"room": code, "pid": host, "type": "start"})
    assert room.game is not g and room.game.phase == "team"
    server.api_action({"room": code, "pid": host, "type": "abort"})
    assert room.game is None
    print("  서버 API 흐름 (생성·참가·설정·시작·재접속·진행·재시작·중단) 확인")


if __name__ == "__main__":
    test_invalid_setups()
    test_five_rejects()
    test_tie_vote_rejects()
    test_two_fail_rule()
    test_server_flow()
    test_all_setups()
    print("모든 테스트 통과")
