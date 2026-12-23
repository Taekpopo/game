"""규칙 엔진 + 서버 API 시뮬레이션 테스트.

실행:  python tests/test_game.py
  - 궤도의 배신자: 5~10명 × 가능한 모든 역할 조합 × 스캐너 on/off
  - 숫자 암호:    2~4명 × 조커 on/off
  - 그림 릴레이:  3~12명 × 제한 시간 on/off × 제시어 분류 무작위 (+ 실제 HTTP로 큰 그림 주고받기)
  - 딱 다섯:      2~8명 × 자동 뒤집기 on/off × 게임 시간 on/off
  - 비밀 금고:    난이도 3가지 × 감지기 4~6개 × 1~8명 (후보를 직접 좁혀 가며 푸는 가상 플레이어)
  - 빈틈없이:     난이도 3가지 × 1~8명 × 제한 시간 있음/없음 (퍼즐을 실제로 풀어서 제출)
  - 유령 탈출:    무작위 배치·이동으로 600게임 (잡기·탈출·정보 공개 범위)
  - 짝꿍 그림:    모으기/털어내기 × 카드 수 3가지 × 1~8명 (정답·오답·반응 시간 판정)
  - 개미굴 스파이: 3~10명 × 뽑기 버튼 규칙 on/off × 1~3라운드 (굴 잇기·다침·정찰·무너뜨리기·뽑기 놓침)
  - 뜨거운 감자:  2~7명 × 빼는 감자 수 × 얼음 숨기기 on/off
  - 뻥튀기 장수:  2~6명 × 게임 길이 × 의심할 시간 × 차례 제한 시간
  - 보물 지도:    2~12명 × 팀 고르기 무작위 × 대결/협동 × 차례 제한 시간 (선장 지도는 선장에게만)
  - 쉿! 고양이:   4~8명 × 첩자끼리 알기 on/off × 차례 제한 시간 (닫힌 상자·정체는 끝나야 공개)
  - 휴대폰 앱:    홈 화면 앱 설정·아이콘, 안드로이드 앱 파일과 내려받기 주소가 서로 맞는지
무작위 게임을 끝까지 돌리며 규칙과 정보 공개 범위를 검증한다.
"""
import collections
import contextlib
import io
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
from games import (bell, bluff, casino, cipher, fox, ghost, hush, potato, puffed, puzzle, relay, spot,  # noqa: E402
                   treasure, tunnel, vault)
from games.treasure_words import WORDS as TREASURE_WORDS  # noqa: E402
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
    tiles = [t for h in g.hands.values() for t in h] + list(g.pool)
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
            for m in v["fx"].values():      # 움직임 정보에는 누구의 몇 번째 타일인지만 있어야 함
                assert set(m) == {"n", "pid", "idx"}, f"움직임 정보에 다른 내용이 있음: {m}"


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
SETUP_JOKERS = [0]


def play_cipher(n, jokers, rng, ncolors=2):
    g = cipher.create(players(n), {"jokers": jokers, "colors": ncolors}, rng=random.Random(rng.random()))
    assert g.phase == "setup_draw" and all(not h for h in g.hands.values())
    palette = cipher.PALETTES[ncolors]
    assert g.colors == palette
    assert g.total_tiles == ncolors * 12 + (ncolors if jokers else 0) == cipher.tile_count(palette, jokers)
    # 조커는 처음부터 더미에 섞여 있음
    assert sum(1 for t in g.pool if t["num"] is None) == (ncolors if jokers else 0), "시작 더미의 조커 수가 틀림"
    hs = cipher.hand_size(n)
    setup_order = []
    steps = 0
    while g.phase != "end":
        steps += 1
        assert steps < 3000, "게임이 끝나지 않음"
        cipher_check_invariants(g)
        cur = g.current
        if g.phase == "setup_draw":
            other = next(p for p in g.order if p != cur)
            expect_error(lambda: g.act(other, "draw", {"color": palette[0]}), "남의 차례에 뽑음")
            setup_order.append(cur)
            colors = [c for c in palette if any(t["color"] == c for t in g.pool)]
            g.act(cur, "draw", {"color": rng.choice(colors)})
            assert g.phase == "setup_place"
        elif g.phase in ("setup_place", "place"):
            was_setup = g.phase == "setup_place"
            held, before = g.drawn, g.moves
            g.act(cur, "place", {"slot": check_place(g, rng)})
            m = g.fx["place"]
            assert m["n"] == g.moves == before + 1 and g.hands[m["pid"]][m["idx"]] is held and m["pid"] == cur, "방금 놓은 타일 표시가 틀림"
            if was_setup and g.phase not in ("setup_draw", "setup_place"):
                # 시작 타일 배분 끝
                assert all(len(h) == hs for h in g.hands.values())
                in_hands = sum(1 for h in g.hands.values() for t in h if t["num"] is None)
                SETUP_JOKERS[0] += in_hands
                assert in_hands + sum(1 for t in g.pool if t["num"] is None) == (ncolors if jokers else 0)
                # 돌아가면서 한 장씩
                assert setup_order == [g.order[(g.first + i) % n] for i in range(n * hs)], setup_order
        elif g.phase == "draw":
            other = next(p for p in g.order if p != cur)
            expect_error(lambda: g.act(other, "draw", {"color": palette[0]}), "남의 차례에 뽑음")
            colors = [c for c in palette if any(t["color"] == c for t in g.pool)]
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
            assert g.fx["guess"] == {"n": g.moves, "pid": p, "idx": i}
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
            m = g.fx["reveal"]
            assert m["n"] == g.moves and m["pid"] == cur and g.hands[cur][m["idx"]]["revealed"], "방금 공개한 타일 표시가 틀림"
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
    for ncolors in (2, 3):
        for n in (2, 3, 4):
            for jokers in (False, True):
                for _ in range(CIPHER_GAMES // 2):
                    play_cipher(n, jokers, rng, ncolors)
            print(f"  [숫자 암호] {ncolors}색 {n}명: 조커 on/off × {CIPHER_GAMES // 2}판 통과")
    assert JOKER_DRAWS[0] > 0, "게임 중에 조커가 한 번도 안 나옴"
    assert SETUP_JOKERS[0] > 0, "시작 타일로 조커가 한 번도 안 나옴"
    print(f"  [숫자 암호] 조커가 시작 타일로 나온 횟수: {SETUP_JOKERS[0]}회 · 게임 중 더미에서 나온 횟수: {JOKER_DRAWS[0]}회")


def finish_setup(g, colors="bw"):
    i = 0
    while g.phase.startswith("setup"):
        cur = g.current
        if g.phase == "setup_draw":
            c = colors[i % len(colors)]
            if not any(t["color"] == c for t in g.pool):
                c = next(x for x in g.colors if any(t["color"] == x for t in g.pool))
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
    assert sum(1 for t in g.pool + [t for h in g.hands.values() for t in h] if t["num"] is None) == 2
    assert g.colors == ("b", "w"), "색 설정이 없으면 기본 2색이어야 함"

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
    assert cipher.valid_slots([T("r", 5), T("u", 5)], T("y", 5)) == [1]   # 3색: 같은 수면 빨강 → 노랑 → 파랑
    assert cipher.valid_slots([T("y", 5)], T("r", 5)) == [0]
    assert cipher.valid_slots([T("y", 5)], T("u", 5)) == [1]
    assert cipher.valid_slots([T("u", 4), T("r", 6)], T("r", 5)) == [1]

    # 3색 설정
    s = cipher.default_settings()
    assert s == {"jokers": True, "colors": 2}
    cipher.update_settings(s, {"colors": "3"}, 3)
    assert s["colors"] == 3
    expect_error(lambda: cipher.update_settings(s, {"colors": 4}, 3), "4색 허용")
    expect_error(lambda: cipher.update_settings(s, {"colors": "x"}, 3), "이상한 색 수 허용")
    assert s["colors"] == 3
    lv = cipher.lobby_view(s, 3)
    assert lv["colors"] == 3 and lv["tiles"] == 39 and lv["palette"] == ["r", "y", "u"], lv
    assert cipher.lobby_view({"jokers": False, "colors": 3}, 2)["tiles"] == 36
    assert cipher.lobby_view({"jokers": True, "colors": 2}, 2)["tiles"] == 26
    assert cipher.lobby_view({"jokers": True}, 2)["colors"] == 2
    g3 = cipher.create(players(2), s, rng=random.Random(5))
    assert {t["color"] for t in g3.pool} == {"r", "y", "u"} and len(g3.pool) == 39
    cur = g3.current
    expect_error(lambda: g3.act(cur, "draw", {"color": "b"}), "3색 게임에서 검정 뽑기 허용")
    v = g3.view_for(cur)
    assert v["colors"] == ["r", "y", "u"] and set(v["pool"]) == {"r", "y", "u"} and sum(v["pool"].values()) == 39
    finish_setup(g3, colors="ryu")
    assert all(len(h) == 4 for h in g3.hands.values())
    # 어떤 숫자든 부를 수 있음: 이미 보이는 숫자(내 같은 색 타일)를 불러도 받아 주고 틀림 처리
    cur = g3.current
    g3.act(cur, "draw", {"color": "y"})
    other = next(p for p in g3.order if p != cur)
    i, t = next((i, t) for i, t in enumerate(g3.hands[other]) if t["num"] is not None)
    mine = [x["num"] for x in g3.hands[cur] + [g3.drawn] if x["color"] == t["color"] and x["num"] is not None]
    value = mine[0] if mine else (t["num"] + 1) % 12
    assert value != t["num"]
    g3.act(cur, "guess", {"target": other, "idx": i, "value": value})
    assert g3.phase == "place" and g3.drawn["revealed"]
    expect_error(lambda: g3.act(cur, "place", {"slot": next(s for s in range(len(g3.hands[cur]) + 2)
                                                              if s not in cipher.valid_slots(g3.hands[cur], g3.drawn))}),
                 "3색 잘못된 자리 허용")
    print("  [숫자 암호] 인원 제한 · 돌아가며 시작 타일 뽑기 · 조커는 처음부터 섞기 · 놓을 자리 규칙 · 3색 모드 확인")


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
            assert t["prev"] is None and len(t["suggest"]) == relay.SUGGEST == 3
            assert "rerolls" not in t, "제시어 바꾸기가 남아 있음"
            cats = [o["cat"] for o in t["suggest"] if not o.get("wild")]
            assert all(c in g.cats for c in cats), "고르지 않은 분류의 카드가 나옴"
            if len(g.cats) >= relay.SUGGEST:
                assert len(set(cats)) == len(cats), "분류가 3개 이상인데 같은 분류 카드가 나옴"
            words = [o["word"] for o in t["suggest"]]
            assert len(set(words)) == len(words), "한 묶음에 같은 단어"
            assert sum(1 for o in t["suggest"] if o.get("wild")) <= (1 if g.wild else 0)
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
    settings["cats"] = rng.sample(relay.CAT_NAMES, rng.randint(1, len(relay.CAT_NAMES)))
    settings["wild"] = rng.random() < 0.7
    g = relay.create(players(n), settings, rng=rng, clock=clock)
    host = g.order[0]
    assert g.steps == relay.chain_length(n) and g.steps % 2 == 1 and g.steps >= n
    stats = {"timeouts": 0, "forces": 0, "edits": 0, "late": 0}
    while g.phase != "end":
        s = g.step
        relay_check_step(g)
        if g.phase == "word":
            expect_error(lambda: g.act(g.order[0], "reroll", {}), "제시어 바꾸기가 됨")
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
    assert s == {"draw_time": 60, "guess_time": 30, "cats": relay.CAT_NAMES, "wild": True}
    expect_error(lambda: relay.update_settings(s, {"draw_time": 61}, 4), "없는 시간 허용")
    expect_error(lambda: relay.update_settings(s, {"guess_time": "abc"}, 4), "글자 시간 허용")
    assert relay.lobby_view(s, 4)["steps"] == 5 and relay.lobby_view(s, 4)["even"]
    assert relay.lobby_view(s, 2)["errors"] and not relay.lobby_view(s, 3)["errors"]

    # 제시어 분류: 여러 개 켜고 끄기, 모두 고르기/빼기, 하나도 없으면 시작 불가
    relay.update_settings(s, {"cats_all": False}, 4)
    assert s["cats"] == [] and relay.lobby_view(s, 4)["errors"] == ["제시어 분류를 하나 이상 골라 주세요."]
    expect_error(lambda: relay.create(players(4), s), "분류 없이 시작됨")
    relay.update_settings(s, {"cat": "속담·관용구"}, 4)
    relay.update_settings(s, {"cat": "영화"}, 4)
    assert s["cats"] == ["영화", "속담·관용구"], "원래 순서대로 정리되지 않음"
    relay.update_settings(s, {"cat": "영화"}, 4)
    assert s["cats"] == ["속담·관용구"]
    expect_error(lambda: relay.update_settings(s, {"cat": "없는분류"}, 4), "없는 분류 허용")
    lb = relay.lobby_view(s, 4)
    assert not lb["errors"] and lb["words"] == len(relay.CATEGORIES["속담·관용구"])
    relay.update_settings(s, {"wild": False}, 4)
    assert s["wild"] is False and relay.lobby_view(s, 4)["wild"] is False
    relay.update_settings(s, {"cats_all": True, "wild": True}, 4)
    assert s["cats"] == relay.CAT_NAMES and s["wild"] is True
    assert relay.create(players(3), {"draw_time": 0, "guess_time": 0}).cats == relay.CAT_NAMES   # 예전 설정도 동작

    # 제시어 목록: 카테고리별, 중복 없음, 길이 제한
    words = [w for _, w in relay.WORDS]
    assert len(set(words)) == len(words) > 400, [w for w in words if words.count(w) > 1]
    assert all(0 < len(w) <= relay.MAX_WORD and "\n" not in w for w in words)
    assert relay.WILD not in words and len(relay.CATEGORIES) >= relay.SUGGEST
    assert len(words) >= 2000 and len(relay.CATEGORIES) >= 15
    for cat, ws in relay.CATEGORIES.items():
        assert len(ws) >= 50, cat
    for cat in ("영화", "책·동화", "동물", "음식", "물건"):
        assert len(relay.CATEGORIES[cat]) >= 100, cat

    # 제시어 카드: 3장, 바꾸기 없음, 고른 분류에서만, 12명이 모두 다른 단어
    wild_sets = 0
    for seed in range(200):
        g = relay.create(players(12), relay.default_settings(), rng=random.Random(seed))
        expect_error(lambda: g.act("p0", "reroll", {}), "제시어 바꾸기가 됨")
        assert all(len(g.suggest[p]) == 3 for p in g.order)
        shown = [o["word"] for p in g.order for o in g.suggest[p] if not o.get("wild")]
        assert len(shown) == len(set(shown)), "추천 단어가 사람끼리 겹침"
        wild_sets += sum(1 for p in g.order if any(o.get("wild") for o in g.suggest[p]))
    assert 0.1 < wild_sets / (200 * 12) < 0.3, wild_sets
    for seed in range(100):
        rng = random.Random(seed)
        cats = rng.sample(relay.CAT_NAMES, rng.randint(1, 4))
        g = relay.create(players(12), {"draw_time": 0, "guess_time": 0, "cats": cats, "wild": False}, rng=rng)
        for p in g.order:
            opts = g.suggest[p]
            assert len(opts) == 3 and not any(o.get("wild") for o in opts), "'아무거나'를 껐는데 나옴"
            assert all(o["cat"] in cats and o["word"] in relay.CATEGORIES[o["cat"]] for o in opts)
            assert len({o["word"] for o in opts}) == 3, "한 묶음에 같은 단어"
            if len(cats) >= 3:
                assert len({o["cat"] for o in opts}) == 3, "분류가 3개 이상인데 같은 분류"
    # 분류 하나(단어 24개)로 12명(36장 필요)이어도 묶음 안에서는 겹치지 않음
    g = relay.create(players(12), {"draw_time": 0, "guess_time": 0, "cats": ["직업"]}, rng=random.Random(9))
    assert all({o["cat"] for o in g.suggest[p] if not o.get("wild")} == {"직업"} for p in g.order)

    # 정해진 제시어는 서버가 기록할 수 있게 알려 준다 (스케치북마다 한 번, 고치기 해도 한 번)
    got = []
    relay.on_words = got.append
    try:
        g = relay.create(players(4), relay.default_settings(), rng=random.Random(4))
        g.suggest["p0"] = [{"word": "기생충", "cat": "영화"}, {"word": "명량", "cat": "영화"},
                           {"word": "그림의 떡", "cat": "속담·관용구"}]
        g.suggest["p1"] = [{"word": "괴물", "cat": "영화"}, {"word": "타짜", "cat": "영화"},
                           {"word": relay.WILD, "cat": relay.WILD_CAT, "wild": True}]
        g.act("p0", "submit", {"text": "기생충"})
        g.act("p0", "unsubmit", {})
        g.act("p0", "submit", {"text": "명량"})
        g.act("p1", "submit", {"text": "로봇 청소기의 반란"})
        g.act("p2", "submit", {"text": next(o["word"] for o in g.suggest["p2"] if not o.get("wild"))})
        assert not got, "모두 정하기 전에 기록됨"
        g.act("p0", "force", {"is_host": True})            # p3은 자동 선택
        assert len(got) == 1 and len(got[0]) == 4 and g.phase == "draw"
        rec = {r["word"]: r for r in got[0]}
        assert rec["명량"] == {"word": "명량", "cat": "영화", "how": "pick"} and "기생충" not in rec
        assert rec["로봇 청소기의 반란"] == {"word": "로봇 청소기의 반란", "cat": relay.WILD_CAT, "how": "free"}
        assert sum(1 for r in got[0] if r["how"] == "auto") == 1
        while g.phase != "end":
            g.act("p0", "force", {"is_host": True})
        assert len(got) == 1, "제시어가 아닌 단계에서도 기록됨"
    finally:
        relay.on_words = None
    with contextlib.redirect_stdout(io.StringIO()) as buf:
        server.log_relay_words(got[0])
    lines = buf.getvalue().splitlines()
    assert len(lines) == 4 and all(x.startswith("[제시어] ") for x in lines)
    assert "[제시어] 아무거나 | 로봇 청소기의 반란 (직접 입력)" in lines

    # 고를 수 있는 것: 추천 카드의 단어, 또는 '아무거나' 카드가 있을 때만 직접 쓴 단어
    g = relay.create(players(3), relay.default_settings(), rng=random.Random(3))
    g.suggest["p0"] = [{"word": "기생충", "cat": "영화"}, {"word": "타짜", "cat": "영화"},
                       {"word": "귀가 얇다", "cat": "속담·관용구"}, {"word": "피자", "cat": "음식"}]
    expect_error(lambda: g.act("p0", "submit", {"text": "   "}), "빈 제시어")
    expect_error(lambda: g.act("p0", "submit", {"text": "내 마음대로"}), "'아무거나' 없이 직접 쓰기 허용")
    g.act("p0", "submit", {"text": " 귀가   얇다 "})
    assert g.chains[0][0]["text"] == "귀가 얇다" and g.chains[0][0]["cat"] == "속담·관용구"
    assert g.view_for("p0")["task"]["mine"]["cat"] == "속담·관용구"
    expect_error(lambda: g.act("p0", "reroll", {}), "제시어 바꾸기가 됨")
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


def test_app_files():
    """휴대폰 앱: 홈 화면 앱 설정 파일·아이콘을 실제 HTTP로 받고, 안드로이드 앱 파일과 내려받기 주소가 서로 맞는지"""
    import re
    import struct
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def get(path):
        with urllib.request.urlopen(base + path, timeout=10) as r:
            return r.headers.get("Content-Type", ""), r.read()

    try:
        ctype, body = get("/manifest.webmanifest")
        assert ctype.startswith("application/manifest+json"), ctype
        man = json.loads(body.decode("utf-8"))
        assert man["display"] == "standalone" and man["start_url"] == "/" and man["name"] == "보드게임 라운지"
        assert any(i.get("purpose") == "maskable" for i in man["icons"])
        for icon in man["icons"]:
            ctype, png = get(icon["src"])
            assert ctype == "image/png" and png[:8] == b"\x89PNG\r\n\x1a\n", icon
            w, h = struct.unpack(">II", png[16:24])
            assert f"{w}x{h}" == icon["sizes"], (icon, w, h)
        ctype, png = get("/icons/apple-touch-icon.png")
        assert png[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", png[16:24]) == (180, 180)
        ctype, body = get("/sw.js")
        assert ctype.startswith("application/javascript"), ctype
        assert "navigate" in body.decode("utf-8")
        _, html = get("/")
        html = html.decode("utf-8")
        for need in ('rel="manifest"', 'rel="apple-touch-icon"', 'name="theme-color"'):
            assert need in html, need
    finally:
        httpd.shutdown()
        httpd.server_close()

    def read(*parts):
        with open(os.path.join(root, *parts), encoding="utf-8") as f:
            return f.read()

    # 사이트의 '안드로이드 앱 받기' 주소 = GitHub가 앱을 올리는 곳
    # 화면 파일: index.html이 부르는 파일이 모두 있고, 움직임 효과(fx.js)는 app.js보다 먼저 불러야 함
    scripts = re.findall(r'<script src="([^"]+)"', read("public", "index.html"))
    for s in scripts:
        assert os.path.exists(os.path.join(root, "public", *s.split("/"))), f"없는 화면 파일: {s}"
    assert scripts.index("fx.js") < scripts.index("app.js")
    assert {f"games/{m}.js" for m in GAMES} <= set(scripts), "화면 파일이 빠진 게임이 있음"

    app_js = read("public", "app.js")
    workflow = read(".github", "workflows", "android-app.yml")
    apk_url = re.search(r"const APK_URL = '([^']+)'", app_js).group(1)
    tag, apk = re.search(r"/releases/download/([^/]+)/([^/]+)$", apk_url).groups()
    assert f"gh release upload {tag} {apk}" in workflow and f"gh release create {tag} {apk}" in workflow
    # 앱이 여는 주소, 앱이 넣어 주는 기능 이름이 사이트와 맞는지
    strings = read("android", "app", "src", "main", "res", "values", "strings.xml")
    site = re.search(r'<string name="site_url"[^>]*>([^<]+)</string>', strings).group(1)
    assert site.startswith("https://") and site.endswith("/")
    java = read("android", "app", "src", "main", "java", "io", "github", "taekpopo", "lounge", "MainActivity.java")
    assert 'addJavascriptInterface(new Bridge(), "BoardGameApp")' in java and "window.BoardGameApp" in app_js
    for fn in ("share", "keepAwake", "saveImage"):
        assert f"public void {fn}(" in java, fn
    assert "BoardGameApp.saveImage" in read("public", "games", "relay.js")
    for f in ("AndroidManifest.xml", os.path.join("res", "mipmap-anydpi-v26", "ic_launcher.xml"),
              os.path.join("res", "drawable", "ic_launcher_foreground.xml")):
        assert os.path.isfile(os.path.join(root, "android", "app", "src", "main", f)), f
    print("  [앱] 홈 화면 앱 설정 · 아이콘 크기 · 서비스 워커 · 안드로이드 앱 파일 · 내려받기 주소 · 앱 기능 이름 확인")


def test_http_live_updates():
    """실제 HTTP로: 기다리던 상태 요청이 바뀌는 즉시 답하는지 (렉 줄이기)"""
    import time
    server.ROOMS.clear()
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    threading.Thread(target=server.tick_loop, daemon=True).start()

    def call(path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def wait_in_background(code, pid, ver, ms):
        box = {}

        def run():
            t0 = time.monotonic()
            box["status"], box["st"] = call(f"/api/state?room={code}&pid={pid}&ver={ver}&wait={ms}")
            box["at"] = time.monotonic()
            box["took"] = box["at"] - t0
        th = threading.Thread(target=run)
        th.start()
        time.sleep(0.25)            # 서버에서 기다리는 중이 되도록
        return th, box

    try:
        _, res = call("/api/create", {"name": "가", "game": "bell"})
        code, a = res["room"], res["pid"]
        b = call("/api/join", {"room": code, "name": "나"})[1]["pid"]
        _, out = call("/api/action", {"room": code, "pid": a, "type": "start"})
        assert out["state"]["game"]["phase"] == "play" and out["state"]["ver"] == server.ROOMS[code].ver, out
        g = server.ROOMS[code].game
        clock = FakeClock()
        clock.t = g.ready_at          # 바로 뒤집을 수 있고, 자동 뒤집기는 아직
        g.clock = clock
        flipper = g.turn
        watcher = b if flipper == a else a
        _, st = call(f"/api/state?room={code}&pid={watcher}")
        v = st["ver"]

        # 1) 다른 사람이 뒤집으면 기다리던 요청이 곧바로 새 카드를 받는다
        th, box = wait_in_background(code, watcher, v, 4000)
        assert th.is_alive(), "바뀐 게 없는데 바로 답함"
        sent = time.monotonic()
        _, out = call("/api/action", {"room": code, "pid": flipper, "type": "flip"})
        assert out["state"]["game"]["piles"][flipper]["top"], "행동 응답에 새 화면이 없음"
        th.join(5)
        assert box["status"] == 200 and box["st"]["ver"] > v
        assert box["st"]["game"]["piles"][flipper]["top"] is not None
        assert box["at"] - sent < 0.5, f"뒤집은 카드가 늦게 옴: {box['at'] - sent:.2f}초"

        # 2) 바뀐 게 없으면 정해 준 시간만큼 기다렸다가 같은 번호로 답한다
        v = box["st"]["ver"]
        t0 = time.monotonic()
        _, st = call(f"/api/state?room={code}&pid={watcher}&ver={v}&wait=300")
        took = time.monotonic() - t0
        assert st["ver"] == v and 0.25 <= took < 1.5, took

        # 3) 시간이 지나 저절로 바뀌는 것(자동 뒤집기)도 요청 없이 바로 알려 준다
        seq = g.seq
        th, box = wait_in_background(code, watcher, v, 4000)
        sent = time.monotonic()
        clock.t += 10
        th.join(5)
        assert box["st"]["ver"] > v and box["st"]["game"]["seq"] == seq + 1
        assert box["at"] - sent < 0.5, f"자동 뒤집기가 늦게 옴: {box['at'] - sent:.2f}초"

        # 4) 채팅도 바로 간다
        v = box["st"]["ver"]
        th, box = wait_in_background(code, watcher, v, 4000)
        call("/api/action", {"room": code, "pid": flipper, "type": "chat", "text": "안녕"})
        th.join(5)
        assert box["st"]["chat"][-1]["text"] == "안녕"

        # 5) 기다리는 동안 내보내지면 '방에 없음'으로 바로 답한다
        call("/api/action", {"room": code, "pid": a, "type": "abort"})
        _, st = call(f"/api/state?room={code}&pid={b}")
        th, box = wait_in_background(code, b, st["ver"], 4000)
        call("/api/action", {"room": code, "pid": a, "type": "kick", "target": b})
        th.join(5)
        assert box["status"] == 404 and box["took"] < 1.5
    finally:
        httpd.shutdown()
        httpd.server_close()
    print("  [HTTP] 바뀐 상태 즉시 받기 (뒤집기 · 자동 뒤집기 · 채팅 · 내보내기) · 행동 응답에 새 화면 포함 확인")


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
# 비밀 금고
# ===========================================================================

VAULT_GAMES = 4      # 난이도 × 감지기 수 × 인원마다
VAULT_VIEW_KEYS = {"phase", "gid", "n", "order", "names", "me", "round", "level", "k", "sensors", "status", "out",
                   "mine", "winners", "ranking", "reason", "log"}


def vault_game(n=2, level="normal", k=5, seed=1):
    return vault.create(players(n), {"level": level, "sensors": k}, rng=random.Random(seed))


def vault_solutions(cards, active, skip=None):
    return [c for c in vault.CODES
            if all(vault.rule_holds(cards[i], active[i], c) for i in range(len(cards)) if i != skip)]


def vault_brute(card_ids):
    """valid_combos 를 가장 단순한 방법(모든 규칙 조합 × 번호 125개)으로 다시 계산"""
    out = []
    for choice in itertools.product(*[range(len(vault.CARD[c]["rules"])) for c in card_ids]):
        sols = vault_solutions(card_ids, choice)
        if len(sols) == 1 and all(len(vault_solutions(card_ids, choice, skip=j)) > 1 for j in range(len(card_ids))):
            out.append((choice, vault.CODE_INDEX[sols[0]]))
    return sorted(out)


def vault_check(g):
    """정답·숨은 규칙·남의 기록이 끝나기 전에 새어 나가지 않는지"""
    for p in g.order:
        v = g.view_for(p)
        json.dumps(v)
        if g.phase == "end":
            assert v["answer"] == list(g.answer) and v["active"] == g.active and set(v["all"]) == set(g.order)
            continue
        assert set(v) == VAULT_VIEW_KEYS, set(v) ^ VAULT_VIEW_KEYS
        assert v["mine"]["history"] == g.pl[p]["history"]
        for q, s in v["status"].items():
            assert set(s) == {"state", "used", "total"} and s["total"] == g.pl[q]["total"]
            if s["state"] != "out":
                assert s["used"] == len(g.pl[q]["history"][-1]["checks"]) <= vault.TESTS_PER_ROUND
                assert g.pl[q]["history"][-1]["round"] == g.round
        assert all(set(sn) == {"id", "title", "rules"} for sn in v["sensors"])


def play_vault(n, level, k, rng):
    """후보를 직접 좁혀 가며 푸는 사람(가끔 찍는 사람 포함)으로 끝까지 진행"""
    g = vault_game(n, level, k, seed=rng.random())
    combos = vault.valid_combos(g.cards)
    assert (tuple(g.active), vault.CODE_INDEX[g.answer]) in combos
    obs = {p: [] for p in g.order}
    reckless = {p: rng.random() < 0.3 for p in g.order}
    while g.phase == "play":
        assert g.round < 100, "게임이 끝나지 않음"
        for p in g.alive():
            if g.phase != "play":
                break
            if g.pl[p]["state"] != "play":
                continue
            cand = sorted(vault.possible_answers(g.cards, obs[p], combos))
            assert g.answer in cand, "정답이 후보에서 빠짐"
            if len(cand) == 1 or (reckless[p] and rng.random() < 0.1):
                g.act(p, "guess", {"code": list(rng.choice(cand))})
                continue
            code = rng.choice(vault.CODES) if rng.random() < 0.3 else rng.choice(cand)
            for s in rng.sample(range(g.k), rng.randint(0, vault.TESTS_PER_ROUND)):
                ok = g.test(p, list(code), s)
                assert ok == vault.rule_holds(g.cards[s], g.active[s], code)
                obs[p].append((code, s, ok))
            g.act(p, "finish", {})
        vault_check(g)
    vault_check(g)
    solved = [r["pid"] for r in g.ranking if r["result"] in ("win", "solved")]
    assert {r["pid"] for r in g.ranking} == set(g.order) and len(g.ranking) == n
    assert all(tuple(g.pl[p]["guess"]) == g.answer for p in solved)
    if g.winners:
        best = min(g.pl[p]["total"] for p in solved)
        assert set(g.winners) == {p for p in solved if g.pl[p]["total"] == best}
    else:
        assert not solved and set(g.out) == set(g.order)
    expect_error(lambda: g.act(g.order[0], "finish", {}), "끝난 뒤 행동")
    return g


def test_vault_all_setups():
    rng = random.Random(21)
    count, rounds, nobody = 0, [], 0
    for level in vault.LEVEL_IDS:
        for k in vault.SENSOR_COUNTS:
            for n in (1, 2, 4, 8):
                for _ in range(VAULT_GAMES):
                    g = play_vault(n, level, k, rng)
                    count += 1
                    rounds.append(g.round)
                    nobody += not g.winners
    print(f"  [비밀 금고] 난이도 3 × 감지기 4~6개 × 1~8명, {count}게임 끝까지 진행 — 정답 유일·감지기 필요·정보 공개 범위 확인 "
          f"(평균 {sum(rounds) / len(rounds):.1f}라운드, 모두 탈락 {nobody}게임)")


def test_vault_rules():
    # ---- 규칙 카드
    assert len(vault.CARDS) == len(vault.CARD) == 29
    for c in vault.CARDS:
        assert all(c["masks"]) and len(c["rules"]) == len(c["masks"]) >= 2, c["id"]
        assert c["partition"] == (c["tier"] < 3), c["id"]      # 기본 카드는 후보가 겹치지 않고 빈틈도 없음
        for t in c["rules"] + [c["title"]]:
            assert "@" not in vault.plain(t), t
    holds = vault.rule_holds
    assert holds("cmp3-0", 0, (2, 5, 5)) and not holds("cmp3-0", 0, (3, 1, 1)) and holds("cmp4-2", 1, (1, 1, 4))
    assert holds("vs-12", 2, (1, 4, 3)) and holds("vs-02", 1, (2, 5, 2)) and holds("sum-01", 1, (2, 4, 1))
    assert holds("evens", 3, (2, 4, 4)) and holds("same", 1, (2, 4, 4)) and holds("same", 2, (3, 3, 3))
    assert holds("order", 0, (1, 3, 5)) and holds("order", 1, (5, 2, 1)) and holds("order", 2, (1, 3, 3))
    assert holds("ones", 2, (1, 1, 1)) and holds("fives", 1, (5, 1, 2)) and holds("sum9", 1, (2, 3, 4))
    assert holds("spread", 0, (3, 4, 4)) and holds("spread", 3, (1, 5, 2)) and holds("sumpar", 0, (1, 1, 1))
    assert holds("max", 1, (1, 5, 3)) and not any(holds("max", i, (5, 5, 1)) for i in range(3))
    assert holds("min", 2, (4, 3, 2)) and holds("lt3", 0, (1, 4, 4)) and holds("even", 2, (1, 1, 4))
    assert holds("pair6", 2, (1, 2, 4)) and holds("pairEq", 1, (3, 1, 3))
    assert vault.code_text((3, 1, 5)) == "해3 달1 별5" and vault.plain("@0 < @2") == "해 < 별"
    # ---- 조합 계산이 단순 계산과 같은지
    rng = random.Random(5)
    for level in vault.LEVEL_IDS:
        for k in (4, 5):
            for _ in range(3):
                ids = vault._pick_cards(rng, level, k)
                assert sorted(vault.valid_combos(ids)) == vault_brute(ids), ids
    # ---- 문제 만들기: 정답 하나 · 모든 감지기 필요 · 난이도별 카드
    for level in vault.LEVEL_IDS:
        for k in vault.SENSOR_COUNTS:
            for seed in range(10):
                cards, active, ans = vault.generate(random.Random(seed), level, k)
                assert len(cards) == len(set(cards)) == len(active) == k
                tiers = [vault.CARD[c]["tier"] for c in cards]
                if level == "easy":
                    assert max(tiers) == 1
                elif level == "normal":
                    assert tiers.count(3) <= 1
                else:
                    assert tiers.count(3) >= 2
                assert vault_solutions(cards, active) == [ans]
                assert all(len(vault_solutions(cards, active, skip=j)) > 1 for j in range(k)), "쓸모없는 감지기"
                assert len(vault.possible_answers(cards, [])) >= vault.MIN_ANSWERS[level], "검사 없이 풀리는 문제"
    # ---- 설정
    s = vault.default_settings()
    assert s == {"level": "normal", "sensors": 5}
    vault.update_settings(s, {"level": "hard", "sensors": "6"}, 1)
    assert s == {"level": "hard", "sensors": 6}
    for bad in ({"level": "x"}, {"sensors": 7}, {"sensors": "a"}, {"sensors": None}):
        expect_error(lambda: vault.update_settings(s, bad, 1), f"잘못된 설정 허용 {bad}")
    assert not vault.lobby_view(s, 1)["errors"] and vault.lobby_view(s, 9)["errors"]
    expect_error(lambda: vault.create(players(9), s), "9명 시작")

    # ---- 진행: 검사 · 번호 고정 · 3번 제한 · 마치기/되돌리기 · 방장 건너뛰기
    g = vault_game(3, "normal", 5, seed=3)
    a, b, c = g.order
    wrong = next(x for x in vault.CODES if x != g.answer)
    other = next(x for x in vault.CODES if x not in (wrong, g.answer))
    g.act(a, "test", {"code": list(wrong), "sensor": 0})
    assert g.pl[a]["history"] == [{"round": 1, "code": list(wrong), "checks": [[0, holds(g.cards[0], g.active[0], wrong)]]}]
    expect_error(lambda: g.act(a, "test", {"code": list(other), "sensor": 1}), "라운드 중 번호 바꿈")
    expect_error(lambda: g.act(a, "test", {"code": list(wrong), "sensor": 0}), "같은 감지기 두 번")
    for bad in ([1, 2], [0, 1, 1], [1, 2, 6], "abc", None, [1, "x", 3], [1, 2, 3, 4]):
        expect_error(lambda: g.act(b, "test", {"code": bad, "sensor": 0}), f"잘못된 번호 {bad}")
    for bad in (-1, 5, "x", None):
        expect_error(lambda: g.act(b, "test", {"code": [1, 1, 1], "sensor": bad}), f"잘못된 감지기 {bad}")
    expect_error(lambda: g.act(a, "nope", {}), "없는 행동")
    expect_error(lambda: g.act("stranger", "finish", {}), "참가자 아님")
    g.act(a, "test", {"code": list(wrong), "sensor": 1})
    g.act(a, "test", {"code": list(wrong), "sensor": 2})
    expect_error(lambda: g.act(a, "test", {"code": list(wrong), "sensor": 3}), "한 라운드 4번 검사")
    v = g.view_for(b)
    assert v["status"][a] == {"state": "play", "used": 3, "total": 3} and v["mine"]["history"][-1]["checks"] == []
    vault_check(g)
    g.act(a, "finish", {})
    expect_error(lambda: g.act(a, "test", {"code": list(wrong), "sensor": 3}), "마친 뒤 검사")
    expect_error(lambda: g.act(a, "finish", {}), "두 번 마침")
    g.act(a, "resume", {})
    expect_error(lambda: g.act(a, "resume", {}), "진행 중인데 되돌리기")
    g.act(a, "finish", {})
    expect_error(lambda: g.act(b, "skip", {"is_host": False}), "방장 아닌데 건너뜀")
    expect_error(lambda: g.act(b, "skip", {"is_host": True}), "자기 라운드를 안 마치고 건너뜀")
    g.act(a, "skip", {"is_host": True})
    assert g.round == 2 and all(g.pl[p]["state"] == "play" for p in g.order)
    assert [h["round"] for h in g.pl[b]["history"]] == [1, 2] and g.pl[a]["total"] == 3
    expect_error(lambda: g.act(a, "skip", {"is_host": True}), "자기 라운드 중 건너뜀")
    # ---- 라운드 2: b 틀린 도전 → 라운드가 끝나면 탈락
    g.act(b, "guess", {"code": list(wrong)})
    assert g.view_for(a)["status"][b]["state"] == "guess" and g.out == []
    expect_error(lambda: g.act(b, "test", {"code": [1, 1, 1], "sensor": 0}), "도전 뒤 검사")
    expect_error(lambda: g.act(b, "resume", {}), "도전 취소")
    g.act(a, "finish", {})
    g.act(c, "finish", {})
    assert g.round == 3 and g.out == [b] and g.pl[b]["state"] == "out" and g.pl[b]["out_round"] == 2
    expect_error(lambda: g.act(b, "test", {"code": [1, 1, 1], "sensor": 0}), "탈락자 검사")
    expect_error(lambda: g.act(b, "guess", {"code": list(g.answer)}), "탈락자 도전")
    vault_check(g)
    # ---- 라운드 3: a 와 c 둘 다 맞힘 → 검사가 적은 c 승리
    g.act(c, "test", {"code": list(g.answer), "sensor": 4})
    assert g.pl[c]["history"][-1]["checks"] == [[4, True]], "정답은 모든 숨은 규칙에 맞아야 함"
    g.act(a, "guess", {"code": list(g.answer)})
    assert g.phase == "play"
    g.act(c, "guess", {"code": list(g.answer)})
    assert g.phase == "end" and g.winners == [c]
    assert [(r["pid"], r["place"], r["result"]) for r in g.ranking] == [(c, 1, "win"), (a, 2, "solved"), (b, None, "out")]
    v = g.view_for(b)
    assert v["answer"] == list(g.answer) and v["all"][a]["total"] == 3 and v["all"][b]["guess"] == list(wrong)
    expect_error(lambda: g.act(a, "finish", {}), "끝난 뒤 행동")
    vault_check(g)
    # ---- 공동 승리 · 모두 탈락 · 혼자 하기
    g = vault_game(2, "easy", 4, seed=4)
    a, b = g.order
    g.act(a, "guess", {"code": list(g.answer)})
    g.act(b, "guess", {"code": list(g.answer)})
    assert g.winners == [a, b] and [r["place"] for r in g.ranking] == [1, 1] and "똑같이" in g.reason
    g = vault_game(2, "hard", 6, seed=5)
    a, b = g.order
    wrong = next(x for x in vault.CODES if x != g.answer)
    g.act(a, "guess", {"code": list(wrong)})
    g.act(b, "guess", {"code": list(wrong)})
    assert g.phase == "end" and g.winners == [] and g.out == [a, b] and "실패" in g.reason
    assert [r["pid"] for r in g.ranking] == [b, a]
    g = vault_game(1, "easy", 4, seed=6)
    (p,) = g.order
    g.act(p, "finish", {})
    assert g.round == 2
    expect_error(lambda: g.act(p, "skip", {"is_host": True}), "혼자인데 건너뜀")
    g.act(p, "guess", {"code": list(g.answer)})
    assert g.phase == "end" and g.winners == [p]
    print("  [비밀 금고] 규칙 카드 29장 · 조합 계산 · 문제 생성(정답 하나·감지기 모두 필요) · 검사/번호 고정/3번 제한 · "
          "마치기·되돌리기·건너뛰기 · 도전/탈락 · 승자(검사 적은 순) 확인")


# ===========================================================================
# 빈틈없이
# ===========================================================================

PUZZLE_GAMES = 5     # 난이도 × 인원 × 제한 시간마다


def puzzle_game(n=3, level="normal", rounds=3, time_limit=120, seed=1):
    clock = FakeClock()
    g = puzzle.create(players(n), {"level": level, "rounds": rounds, "time": time_limit},
                      rng=random.Random(seed), clock=clock)
    return g, clock


def puzzle_start(g, clock):
    clock.t = max(clock.t, g.start_at)
    g.tick()
    assert g.phase == "play"


def puzzle_answer(g):
    return puzzle.solve(g.puzzle["board"], [p["id"] for p in g.puzzle["pieces"]])


def puzzle_connected(cells):
    cells = {tuple(x) for x in cells}
    start = next(iter(cells))
    seen, stack = {start}, [start]
    while stack:
        r, c = stack.pop()
        for dr, dc in puzzle.DIRS:
            nxt = (r + dr, c + dc)
            if nxt in cells and nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    return len(seen) == len(cells)


def puzzle_check(g):
    """퍼즐·정답이 정해진 때에만 공개되는지, 점수 합이 맞는지"""
    for p in g.order:
        v = g.view_for(p)
        json.dumps(v)
        if g.phase == "ready":
            assert v["puzzle"] is None and v["starts_in"] is not None, "카운트다운 중 퍼즐 공개"
        else:
            assert set(v["puzzle"]) == {"rows", "cols", "board", "pieces"}
        if g.phase in ("ready", "play"):
            assert v["solution"] is None, "푸는 중 정답 공개"
        else:
            assert v["solution"] == g.puzzle["solution"]
    for p in g.order:
        sc = g.scores[p]
        assert sc["solved"] <= g.round and sc["pts"] >= sc["solved"] and sc["pts"] <= 3 * sc["solved"]


def play_puzzle_game(n, level, time_limit, rng):
    g, clock = puzzle_game(n, level, rounds=rng.choice(puzzle.ROUND_OPTIONS), time_limit=time_limit, seed=rng.random())
    host = g.order[0]
    steps = 0
    while g.phase != "end":
        steps += 1
        assert steps < 3000, "게임이 끝나지 않음"
        clock.t += rng.choice([0.2, 1, 3, 8, 15])
        g.tick()
        if g.phase == "play":
            for p in g.order:
                st = g.status[p]
                if st["done"] or st["passed"] or g.phase != "play":
                    continue
                r = rng.random()
                if r < 0.25:
                    g.act(p, "solve", {"cells": puzzle_answer(g), "ms": rng.choice([0, 500, 10 ** 9, None, "x", -5]) if rng.random() < 0.2
                                       else (g._elapsed() - rng.random()) * 1000})
                    assert 0 <= g.status[p]["ms"] <= g._elapsed() * 1000 + 1 if g.phase == "play" else True
                elif r < 0.30:
                    wrong = puzzle_answer(g)
                    wrong[0] = wrong[-1]
                    expect_error(lambda: g.act(p, "solve", {"cells": wrong, "ms": 1}), "틀린 배치 인정")
                elif r < 0.33:
                    g.act(p, "pass", {})
            if g.phase == "play" and not time_limit and rng.random() < 0.05:
                g.act(host, "skip", {"is_host": True})
        elif g.phase == "result" and rng.random() < 0.3:
            g.act(host, "skip", {"is_host": True})
        if steps % 5 == 0 or g.phase == "end":
            puzzle_check(g)
    assert g.round == g.rounds
    assert [r["pid"] for r in g.ranking] and {r["pid"] for r in g.ranking} == set(g.order)
    places = [r["place"] for r in g.ranking]
    assert places == sorted(places) and places[0] == 1
    if g.winners:
        best = g.scores[g.winners[0]]["pts"]
        assert best > 0 and all(g.scores[p]["pts"] <= best for p in g.order)
    else:
        assert all(g.scores[p]["pts"] == 0 for p in g.order)
    expect_error(lambda: g.act(host, "skip", {"is_host": True}), "끝난 뒤 건너뛰기")
    return g


def test_puzzle_all_setups():
    rng = random.Random(31)
    count = rounds = 0
    for level in puzzle.LEVEL:
        for n in (1, 2, 5, 8):
            for time_limit in (0, 60):
                for _ in range(PUZZLE_GAMES):
                    g = play_puzzle_game(n, level, time_limit, rng)
                    count += 1
                    rounds += g.rounds
    print(f"  [빈틈없이] 난이도 3 × 1~8명 × 제한 시간 있음/없음, {count}게임({rounds}라운드) 끝까지 진행 — "
          f"퍼즐·정답 공개 시점 · 점수 · 순위 확인")


def test_puzzle_rules():
    # ---- 조각과 퍼즐
    assert {pid: len(o) for pid, o in puzzle.ORIENTS.items()} == {
        "I3": 2, "L3": 4, "I4": 2, "O4": 1, "T4": 4, "S4": 4, "L4": 8, "L5": 8, "P5": 8,
        "U5": 4, "V5": 4, "T5": 4, "N5": 8, "Y5": 8, "Z5": 4, "W5": 4, "F5": 8}
    assert len({p["color"] for p in puzzle.PIECES}) == len(puzzle.PIECES)
    assert puzzle.has_hole({(0, 0), (0, 1), (0, 2), (1, 0), (1, 2), (2, 0), (2, 1), (2, 2)})
    assert not puzzle.has_hole({(0, 0), (0, 1), (1, 0)})
    rng = random.Random(9)
    for level, lv in puzzle.LEVEL.items():
        for _ in range(40):
            P = puzzle.generate(rng, level)
            board = {tuple(x) for x in P["board"]}
            ids = [p["id"] for p in P["pieces"]]
            assert len(ids) == len(set(ids)) == lv["pieces"]
            assert lv["cells"][0] <= len(board) == sum(puzzle.SIZE[i] for i in ids) <= lv["cells"][1]
            assert (P["rows"], P["cols"]) == puzzle.dims(board) and min(P["rows"], P["cols"]) >= 3
            assert max(P["rows"], P["cols"]) <= lv["side"] and len(board) >= puzzle.MIN_FILL * P["rows"] * P["cols"]
            assert min(r for r, _ in board) == 0 and min(c for _, c in board) == 0
            assert puzzle_connected(board) and not puzzle.has_hole(board)
            for p in P["pieces"]:
                assert tuple(map(tuple, p["cells"])) in puzzle.ORIENTS[p["id"]]
            puzzle.check_solution(P, P["solution"])
            puzzle.check_solution(P, puzzle.solve(P["board"], ids))
    assert puzzle.solve([[0, 0], [0, 1], [0, 2], [1, 0]], ["O4"]) is None
    # ---- 배치 검사
    P = puzzle.generate(random.Random(3), "normal")
    good = P["solution"]
    bad_cases = {
        "조각 수": good[:-1],
        "조각 순서(모양 다름)": good[::-1],
        "겹침": [good[0], good[0]] + good[2:],
        "칸 중복": [good[0][:-1] + [good[0][0]]] + good[1:],
        "판 밖": [[[r + 50, c] for r, c in good[0]]] + good[1:],
        "숫자가 아님": [[["a", 0]] * len(good[0])] + good[1:],
        "형식": "abc",
    }
    for why, cells in bad_cases.items():
        expect_error(lambda: puzzle.check_solution(P, cells), f"잘못된 배치 인정: {why}")
    # ---- 설정
    s = puzzle.default_settings()
    assert s == {"level": "normal", "rounds": 5, "time": 120}
    puzzle.update_settings(s, {"level": "hard", "rounds": "7", "time": "0"}, 3)
    assert s == {"level": "hard", "rounds": 7, "time": 0}
    for bad in ({"level": "x"}, {"rounds": 4}, {"time": 30}, {"time": "a"}):
        expect_error(lambda: puzzle.update_settings(s, bad, 1), f"잘못된 설정 허용 {bad}")
    assert not puzzle.lobby_view(s, 1)["errors"] and puzzle.lobby_view(s, 9)["errors"]

    # ---- 진행: 카운트다운 → 풀기 → 결과 → 다음 라운드 → 시간 종료 → 끝
    g, clock = puzzle_game(3, "easy", rounds=2, time_limit=60)
    a, b, c = g.order
    assert g.phase == "ready" and g.view_for(a)["puzzle"] is None
    ans = puzzle_answer(g)
    expect_error(lambda: g.act(a, "solve", {"cells": ans, "ms": 1}), "카운트다운 중 완성")
    clock.t = g.start_at - 0.01
    g.tick()
    assert g.phase == "ready"
    puzzle_start(g, clock)
    puzzle_check(g)
    expect_error(lambda: g.act(a, "solve", {"cells": ans[::-1], "ms": 1}), "틀린 배치")
    expect_error(lambda: g.act("stranger", "solve", {"cells": ans, "ms": 1}), "참가자 아님")
    expect_error(lambda: g.act(a, "nope", {}), "없는 행동")
    clock.t += 10
    g.act(b, "solve", {"cells": ans, "ms": 9500})
    assert g.status[b] == {"done": True, "ms": 9500, "passed": False}
    clock.t += 5
    g.act(a, "solve", {"cells": ans, "ms": 100})               # 너무 짧게 보냄 → 서버 경과 15초 - 2초
    assert g.status[a]["ms"] == 13000
    expect_error(lambda: g.act(a, "solve", {"cells": ans, "ms": 1}), "두 번 완성")
    expect_error(lambda: g.act(a, "pass", {}), "완성 뒤 포기")
    assert g.view_for(c)["status"][b]["ms"] == 9500 and g.phase == "play"
    g.act(c, "solve", {"cells": ans, "ms": float("nan")})      # 이상한 값 → 서버 경과 시간
    assert g.status[c]["ms"] == 15000
    assert g.phase == "result" and g.next_at == clock.t + puzzle.RESULT_SECS
    assert [(r["pid"], r["place"], r["pts"]) for r in g.last["results"]] == [(b, 1, 3), (a, 2, 2), (c, 3, 1)]
    assert {p: g.scores[p]["pts"] for p in g.order} == {a: 2, b: 3, c: 1}
    puzzle_check(g)
    expect_error(lambda: g.act(a, "solve", {"cells": ans, "ms": 1}), "결과 중 완성")
    clock.t = g.next_at
    g.tick()
    assert g.round == 2 and g.phase == "ready" and not any(s["done"] for s in g.status.values())
    puzzle_start(g, clock)
    ans = puzzle_answer(g)
    clock.t = g.deadline + 0.5                                   # 시간이 끝난 직후 도착 → 인정
    g.tick()
    g.act(a, "solve", {"cells": ans, "ms": 70000})
    assert g.status[a]["ms"] == 60500
    clock.t = g.deadline + puzzle.GRACE
    g.tick()
    assert g.phase == "end" and g.last["why"] == "time" and g.last["missed"] == [b, c]
    assert {p: g.scores[p]["pts"] for p in g.order} == {a: 5, b: 3, c: 1}
    assert [(r["pid"], r["place"]) for r in g.ranking] == [(a, 1), (b, 2), (c, 3)] and g.winners == [a]
    expect_error(lambda: g.act(a, "solve", {"cells": ans, "ms": 1}), "끝난 뒤 완성")
    expect_error(lambda: g.act(a, "skip", {"is_host": True}), "끝난 뒤 건너뛰기")
    puzzle_check(g)
    # ---- 같은 시간이면 같은 등수 · 포기 · 방장 건너뛰기 · 제한 시간 없음
    g, clock = puzzle_game(3, "hard", rounds=3, time_limit=0, seed=2)
    a, b, c = g.order
    puzzle_start(g, clock)
    ans = puzzle_answer(g)
    clock.t += 5000                                              # 제한 시간이 없으면 계속 진행 중
    g.tick()
    assert g.phase == "play" and g.view_for(a)["time_left"] is None
    g.act(a, "solve", {"cells": ans, "ms": 4000000})
    g.act(b, "solve", {"cells": ans, "ms": 4000000})
    g.act(c, "pass", {})
    assert [(r["place"], r["pts"]) for r in g.last["results"]] == [(1, 3), (1, 3)] and g.last["missed"] == [c]
    expect_error(lambda: g.act(b, "skip", {"is_host": False}), "방장 아닌데 건너뜀")
    g.act(a, "skip", {"is_host": True})                          # 결과 화면 → 바로 다음 라운드
    assert g.round == 2 and g.phase == "ready"
    g.act(a, "skip", {"is_host": True})                          # 카운트다운 중에도 라운드를 끝낼 수 있음
    assert g.phase == "result" and g.last["results"] == [] and g.last["why"] == "skip"
    g.act(a, "skip", {"is_host": True})
    puzzle_start(g, clock)
    g.act(c, "solve", {"cells": puzzle_answer(g), "ms": 1000})
    g.act(a, "skip", {"is_host": True})
    assert g.phase == "end" and g.scores[c]["pts"] == 3 and g.scores[a]["pts"] == g.scores[b]["pts"] == 3
    assert g.ranking[0]["pid"] == c and g.ranking[0]["place"] == 1   # 같은 점수 → 시간 합이 짧은 사람
    assert [r["place"] for r in g.ranking] == [1, 2, 2] and g.winners == [c]
    # ---- 아무도 못 풀면 승자 없음 · 혼자 하기
    g, clock = puzzle_game(2, "normal", rounds=3, time_limit=60, seed=4)
    for _ in range(3):
        puzzle_start(g, clock)
        for p in g.order:
            g.act(p, "pass", {})
        if g.phase == "result":
            clock.t = g.next_at
            g.tick()
    assert g.phase == "end" and g.winners == [] and "아무도" in g.reason
    g, clock = puzzle_game(1, "easy", rounds=3, time_limit=90, seed=5)
    (p,) = g.order
    for _ in range(3):
        puzzle_start(g, clock)
        clock.t += 7
        g.act(p, "solve", {"cells": puzzle_answer(g), "ms": 6800})
        if g.phase == "result":
            clock.t = g.next_at
            g.tick()
    assert g.phase == "end" and g.winners == [p] and g.scores[p] == {"pts": 9, "solved": 3, "total_ms": 20400, "best": 6800}
    print("  [빈틈없이] 조각 17종 방향 · 퍼즐 생성(빈틈·구멍·크기) · 풀이 · 배치 검사 · 카운트다운 · 시간 보정 · "
          "점수(3·2·1) · 같은 시간 · 포기 · 방장 건너뛰기 · 시간 종료 · 순위 확인")


# ===========================================================================
# 유령 탈출
# ===========================================================================

GHOST_GAMES = 600


def ghost_game(seed=1, goods=((0, 1, 2, 3), (4, 5, 6, 7))):
    g = ghost.create(players(2), ghost.default_settings(), rng=random.Random(seed))
    if goods:
        for p, gs in zip(g.order, goods):
            g.act(p, "setup", {"goods": list(gs)})
    return g


def ghost_put(g, spots):
    """판을 비우고 spots = {(r, c): (pid, good)} 대로 다시 놓는다 (테스트용)."""
    pool = {p: [x for x in g.pieces if x["owner"] == p] for p in g.order}
    for x in g.pieces:
        x["pos"] = None
    for cell, (p, good) in spots.items():
        x = next(x for x in pool[p] if x["pos"] is None and x["out"] is None and x["good"] == good)
        x["pos"] = cell


def ghost_check(g):
    cells = [x["pos"] for x in g.pieces if x["pos"]]
    assert len(cells) == len(set(cells)), "한 칸에 유령 둘"
    for p in g.order:
        mine = g.mine(p)
        assert len(mine) == 8
        if g.ready[p]:
            assert sum(1 for x in mine if x["good"]) == ghost.EACH
        for x in mine:
            assert (x["pos"] is None) == (x["out"] is not None)
    # 정보 공개 범위: 상대 유령(판 위·탈출)의 정체는 끝나기 전엔 안 보임. 잡힌 유령은 공개
    end = g.phase == "end"
    for viewer in g.order + ["zz"]:
        v = g.view_for(viewer)
        assert len(v["board"]) == len(cells)
        for b in v["board"]:
            assert ("good" in b) == (end or (b["owner"] == viewer and g.ready[viewer])), (viewer, b)
        for p, outs in v["out"].items():
            real = [x for x in g.mine(p) if x["out"]]
            if end or p == viewer:
                assert len(outs) == len(real)
            else:
                assert all(o["how"] == "caught" for o in outs)
                assert len(outs) == sum(1 for x in real if x["out"] == "caught")
        assert v["me"] == (viewer if viewer in g.order else None)


def play_ghost_game(rng):
    g = ghost.create(players(2), ghost.default_settings(), rng=random.Random(rng.random()))
    ghost_check(g)
    expect_error(lambda: g.act(g.current, "move", {"from": [4, 1], "to": [3, 1]}), "배치 전에 움직임")
    for p in g.order:
        g.act(p, "setup", {"goods": rng.sample(range(8), 4)})
        ghost_check(g)
    assert g.phase == "play"
    while g.phase == "play":
        p = g.current
        other = g.other(p)
        expect_error(lambda: g.act(other, "move", {"from": [0, 0], "to": [0, 1]}), "남의 차례에 움직임")
        esc_ = g.can_escape(p)
        moves = g.legal_moves(p)
        assert moves or esc_
        if esc_ and rng.random() < 0.7:
            g.act(p, "escape", {"at": list(esc_[0])})
            assert g.phase == "end" and g.winner == p and g.how == "escape"
            break
        if rng.random() < 0.05:   # 이상한 수
            x = next(x for x in g.mine(p) if x["pos"])
            r, c = x["pos"]
            expect_error(lambda: g.act(p, "move", {"from": [r, c], "to": [r + 1, c + 1]}), "대각선")
            expect_error(lambda: g.act(p, "move", {"from": [r, c], "to": [r, c]}), "제자리")
        bad_exit = [x["pos"] for x in g.mine(p) if x["pos"] in ghost.exit_cells(g.side[p]) and not x["good"]]
        if bad_exit:
            expect_error(lambda: g.act(p, "escape", {"at": list(bad_exit[0])}), "나쁜 유령 탈출")
        caps = [m for m in moves if g.at(m[1])]
        frm, to = rng.choice(caps if caps and rng.random() < 0.5 else moves)
        before = {q: (g.lost(q, True), g.lost(q, False)) for q in g.order}
        g.act(p, "move", {"from": list(frm), "to": list(to)})
        ghost_check(g)
        if g.phase == "end":
            if g.how == "good4":
                assert g.winner == p and g.lost(other, True) == 4 and before[other][0] == 3
            elif g.how == "bad4":
                assert g.winner == other and g.lost(other, False) == 4 and before[other][1] == 3
            else:
                assert g.how == "draw" and g.winner is None
    ghost_check(g)
    return g


def test_ghost_all_setups():
    rng = random.Random(4242)
    hows = {}
    for _ in range(GHOST_GAMES):
        g = play_ghost_game(rng)
        hows[g.how] = hows.get(g.how, 0) + 1
    print(f"  [유령 탈출] 무작위 {GHOST_GAMES}게임 끝까지 진행 → 이동·잡기·탈출·정보 공개 범위 확인 "
          f"(착한 4 잡기 {hows.get('good4', 0)} · 나쁜 4 잡힘 {hows.get('bad4', 0)} · 탈출 {hows.get('escape', 0)} · "
          f"무승부 {hows.get('draw', 0)})")


def test_ghost_rules():
    a, b = "p0", "p1"
    # ---- 판: 내 쪽 8칸 · 출구
    assert ghost.home_cells(0) == [(4, 1), (4, 2), (4, 3), (4, 4), (5, 1), (5, 2), (5, 3), (5, 4)]
    assert ghost.home_cells(1) == [(1, 1), (1, 2), (1, 3), (1, 4), (0, 1), (0, 2), (0, 3), (0, 4)]
    assert ghost.exit_cells(0) == [(0, 0), (0, 5)] and ghost.exit_cells(1) == [(5, 0), (5, 5)]
    # ---- 인원
    expect_error(lambda: ghost.create(players(1), {}), "1명 시작")
    expect_error(lambda: ghost.create(players(3), {}), "3명 시작")
    assert ghost.lobby_view({}, 1)["errors"] and not ghost.lobby_view({}, 2)["errors"] and ghost.lobby_view({}, 3)["errors"]
    assert ghost.update_settings({}, {"x": 1}, 2) == {}
    # ---- 배치: 착한 4 · 나쁜 4 · 다시 고치기 · 둘 다 준비되면 시작
    g = ghost_game(goods=None)
    for bad in ([0, 1, 2], [0, 1, 2, 3, 4], [0, 0, 1, 2], [0, 1, 2, 8], [-1, 0, 1, 2], ["x", 1, 2, 3], None):
        expect_error(lambda: g.act(a, "setup", {"goods": bad}), f"잘못된 배치 {bad}")
    expect_error(lambda: g.act(a, "unready", {}), "준비 전 다시 고치기")
    g.act(a, "setup", {"goods": [4, 5, 6, 7]})
    assert g.phase == "setup" and g.ready == {a: True, b: False}
    assert [x["good"] for x in g.mine(a)] == [False] * 4 + [True] * 4    # 앞줄 나쁜, 뒷줄 착한
    v = g.view_for(b)
    assert all("good" not in x for x in v["board"]), "상대 배치가 보임"
    g.act(a, "unready", {})
    assert g.ready[a] is False
    g.act(a, "setup", {"goods": [0, 1, 2, 3]})
    expect_error(lambda: g.act("zz", "setup", {"goods": [0, 1, 2, 3]}), "참가자 아님")
    g.act(b, "setup", {"goods": [0, 2, 5, 7]})
    assert g.phase == "play" and g.current in (a, b)
    expect_error(lambda: g.act(a, "setup", {"goods": [0, 1, 2, 3]}), "시작 뒤 배치")
    expect_error(lambda: g.act(a, "unready", {}), "시작 뒤 다시 고치기")
    ghost_check(g)
    # 먼저 두는 사람은 무작위 (둘 다 나옴)
    assert {ghost_game(seed=s).first for s in range(20)} == {0, 1}
    # ---- 움직이기: 한 칸 · 위아래양옆 · 내 유령 위로 못 감 · 판 밖 못 감 · 남의 유령 못 움직임
    g = ghost_game()
    g.turn = 0
    for frm, to in (([4, 1], [3, 2]), ([4, 1], [2, 1]), ([4, 1], [4, 2]), ([5, 1], [6, 1]), ([1, 1], [2, 1]),
                    ([3, 3], [2, 3]), ([4, 1], None), (None, [3, 1]), ([4, 1], [3, "x"])):
        expect_error(lambda: g.act(a, "move", {"from": frm, "to": to}), f"잘못된 이동 {frm}→{to}")
    expect_error(lambda: g.act(b, "move", {"from": [1, 1], "to": [2, 1]}), "남의 차례")
    g.act(a, "move", {"from": [4, 1], "to": [3, 1]})
    assert g.current == b and g.last == {"by": a, "from": [4, 1], "to": [3, 1], "caught": None, "escape": False}
    g.act(b, "move", {"from": [1, 1], "to": [2, 1]})
    # ---- 잡기: 잡힌 유령은 모두에게 공개 (b는 뒷줄이 착한 유령 → 앞줄 1,1 자리는 나쁜 유령)
    g.act(a, "move", {"from": [3, 1], "to": [2, 1]})
    assert g.last["caught"] == "bad" and g.lost(b, False) == 1 and g.lost(b, True) == 0
    for viewer in (a, b, "zz"):
        assert g.view_for(viewer)["out"][b] == [{"good": False, "how": "caught"}]
        assert g.view_for(viewer)["lost"][b] == {"good": 0, "bad": 1}
    ghost_check(g)
    # ---- 착한 유령 4마리를 모두 잡으면 승리
    g = ghost_game()
    ghost_put(g, {(2, 2): (a, True), (2, 3): (b, True), (5, 5): (b, False)})
    for x in [x for x in g.mine(b) if x["good"] and x["pos"] is None]:
        x["out"] = "caught"
    assert g.lost(b, True) == 3
    g.turn = 0
    g.act(a, "move", {"from": [2, 2], "to": [2, 3]})
    assert g.phase == "end" and g.winner == a and g.how == "good4"
    # ---- 내 나쁜 유령 4마리가 모두 잡히면 내가 승리 (잡은 사람이 짐)
    g = ghost_game()
    ghost_put(g, {(2, 2): (a, True), (2, 3): (b, False), (0, 2): (b, True)})
    for x in [x for x in g.mine(b) if not x["good"] and x["pos"] is None][:3]:
        x["out"] = "caught"
    g.turn = 0
    g.act(a, "move", {"from": [2, 2], "to": [2, 3]})
    assert g.phase == "end" and g.winner == b and g.how == "bad4"
    # ---- 탈출: 내 착한 유령이 상대 쪽 모서리에 있으면 탈출 → 승리. 나쁜 유령은 안 됨
    g = ghost_game()
    ghost_put(g, {(0, 0): (a, False), (0, 5): (a, True), (1, 1): (a, True), (3, 3): (b, True), (2, 2): (b, False)})
    g.turn = 0
    expect_error(lambda: g.act(a, "escape", {"at": [0, 0]}), "나쁜 유령 탈출")
    expect_error(lambda: g.act(a, "escape", {"at": [1, 1]}), "출구 아닌 곳에서 탈출")
    expect_error(lambda: g.act(a, "escape", {"at": [5, 0]}), "빈 칸에서 탈출")
    expect_error(lambda: g.act(b, "escape", {"at": [3, 3]}), "남의 차례에 탈출")
    assert g.can_escape(a) == [(0, 5)] and g.can_escape(b) == []
    g.act(a, "escape", {"at": [0, 5]})
    assert g.phase == "end" and g.winner == a and g.how == "escape"
    assert g.view_for(b)["out"][a] == [{"good": True, "how": "escaped"}]   # 끝나면 공개
    # 끝나기 전에는 상대가 탈출 시도를 볼 수 없음 (탈출하면 바로 끝나므로 확인만): 아래쪽 b의 출구
    g = ghost_game()
    ghost_put(g, {(5, 0): (b, True), (2, 2): (a, True)})
    g.turn = 1
    g.act(b, "escape", {"at": [5, 0]})
    assert g.winner == b
    # ---- 출구에 있는 유령을 상대가 먼저 잡을 수 있음
    g = ghost_game()
    ghost_put(g, {(0, 0): (a, True), (0, 1): (b, False), (4, 4): (a, False), (3, 3): (b, True)})
    g.turn = 1
    g.act(b, "move", {"from": [0, 1], "to": [0, 0]})
    assert g.phase == "play" and g.lost(a, True) == 1 and g.can_escape(a) == []
    # ---- 둘러싸여도 상대 유령은 잡으러 갈 수 있으니 움직일 수 있음
    g = ghost_game()
    ghost_put(g, {(0, 0): (b, False), (0, 1): (a, True), (1, 0): (a, False), (3, 3): (a, True)})
    assert sorted(g.legal_moves(b)) == [((0, 0), (0, 1)), ((0, 0), (1, 0))]
    # ---- 움직일 수 있는 유령이 없으면 차례를 넘김 · 둘 다 없으면 무승부 (실제로는 거의 안 생기는 안전장치)
    g = ghost_game()
    ghost_put(g, {(3, 3): (a, True)})
    g.turn = 0
    assert not g.legal_moves(b) and not g.can_escape(b)
    g.act(a, "move", {"from": [3, 3], "to": [3, 4]})
    assert g.current == a and "넘깁니다" in g.log[-1]
    ghost_put(g, {})
    g.turn = 1
    g._next_turn()
    assert g.phase == "end" and g.how == "draw" and g.winner is None
    # ---- 너무 오래 끝나지 않으면 무승부
    g = ghost_game()
    g.moves = ghost.MAX_MOVES - 1
    g.turn = 0
    g.act(a, "move", {"from": [4, 1], "to": [3, 1]})
    assert g.phase == "end" and g.how == "draw" and g.winner is None
    # ---- 기권 · 끝난 뒤에는 아무것도 못 함
    g = ghost_game()
    g.act(b, "resign", {})
    assert g.phase == "end" and g.winner == a and g.how == "resign"
    for kind, data in (("move", {"from": [4, 1], "to": [3, 1]}), ("resign", {}), ("setup", {"goods": [0, 1, 2, 3]}),
                       ("escape", {"at": [0, 0]}), ("dance", {})):
        expect_error(lambda: g.act(a, kind, data), f"끝난 뒤 {kind}")
    expect_error(lambda: ghost_game().act("zz", "resign", {}), "참가자 아닌데 기권")
    g2 = ghost_game(goods=None)
    g2.act(a, "resign", {})                                # 배치 중에도 기권 가능
    assert g2.winner == b
    v = g.view_for(b)
    assert all("good" in x for x in v["board"])           # 끝나면 모두 공개
    print("  [유령 탈출] 판·출구 · 인원 · 배치(4·4, 다시 고치기, 상대에게 안 보임) · 선 무작위 · 이동 규칙 · 잡기 공개 · "
          "착한 4 잡기 승리 · 나쁜 4 잡힘 승리 · 탈출(착한 유령만) · 출구 유령 잡기 · 차례 넘김 · 무승부 · 기권 확인")


# ===========================================================================
# 짝꿍 그림
# ===========================================================================

SPOT_GAMES = 4


def spot_game(n=3, mode="tower", cards=35, seed=1):
    clock = FakeClock()
    g = spot.create(players(n), {"mode": mode, "cards": cards}, rng=random.Random(seed), clock=clock)
    return g, clock


def spot_start(g, clock):
    clock.t = g.start_at
    g.tick()
    assert g.phase == "play"


def spot_claim(g, p, ok=True, rt=1000):
    sym = g.answer(p) if ok else next(s for s in spot.CARDS[g.top(p)] if s != g.answer(p))
    g.act(p, "claim", {"seq": g.seq, "sym": sym, "rt": rt})


def spot_after_pause(g, clock):
    clock.t = max(clock.t, g.pause_until)


def spot_check(g):
    held = g.center + [c for p in g.order for c in g.piles[p]]
    assert len(held) == len(set(held)) == g.total, "카드가 사라지거나 늘어남"
    for c in held:
        assert sorted(g.faces[c]) == sorted(spot.CARDS[c])
    for viewer in g.order + ["zz"]:
        v = g.view_for(viewer)
        assert v["center"]["left"] == len(g.center)
        assert {p: x["count"] for p, x in v["piles"].items()} == {p: len(g.piles[p]) for p in g.order}
        if v["hidden"]:
            assert v["center"]["card"] is None and all(x["top"] is None for x in v["piles"].values()), "가린 카드가 보임"
        elif g.phase != "ready":
            ct = g.center_top()
            assert (v["center"]["card"] or {}).get("id") == ct
            for p in g.order:
                assert (v["piles"][p]["top"] or {}).get("id") == g.top(p)
        if v["judge"]:
            assert set(v["judge"]) == {"hits"}, "판정 중 반응 시간이 보임"
        assert v["me"] == (viewer if viewer in g.order else None)
        if viewer == "zz":
            assert v["frozen_in"] is None


def play_spot_game(n, mode, cards, rng):
    g, clock = spot_game(n, mode, cards, seed=rng.random())
    first = {p: len(g.piles[p]) for p in g.order}
    spot_check(g)
    expect_error(lambda: g.act(g.order[0], "claim", {"seq": 0, "sym": 0, "rt": 1}), "시작 전에 누름")
    spot_start(g, clock)
    steps = 0
    while g.phase == "play":
        steps += 1
        assert steps < 20000, "끝나지 않음"
        if clock.t < g.pause_until:
            p = rng.choice(g.order)
            expect_error(lambda: g.act(p, "claim", {"seq": g.seq, "sym": 0, "rt": 1}), "결과 보는 중 누름")
            spot_after_pause(g, clock)
        for p in rng.sample(g.order, n):
            if g.phase != "play" or clock.t < g.pause_until:
                break
            r = rng.random()
            if clock.t < g.frozen[p]:
                if r < 0.2:
                    expect_error(lambda: spot_claim(g, p), "쉬는 중 누름")
                continue
            if g.judge and p in g.judge["hits"]:
                continue
            if r < 0.08:
                wrong = g.stats[p]["wrong"]
                spot_claim(g, p, ok=False)
                assert g.stats[p]["wrong"] == wrong + 1 and g.frozen[p] == clock.t + spot.FREEZE
            elif r < 0.5:
                seq = g.seq
                spot_claim(g, p, rt=rng.randint(300, 6000))
                if g.seq != seq:                     # 모두 맞혀서 기다리지 않고 바로 판정됨
                    assert len(g.last["others"]) == len([q for q in g.order if q != g.last["by"]
                                                         and (g.piles[q] or q == g.last["by"])]) or g.mode == "well"
        clock.t += rng.choice([0.1, 0.2, 0.4, 0.7])
        g.tick()
        spot_check(g)
    spot_check(g)
    wins = sum(s["wins"] for s in g.stats.values())
    if mode == "tower":
        assert not g.center and wins == g.total - n
        assert all(len(g.piles[p]) == 1 + g.stats[p]["wins"] for p in g.order)
        best = max(len(g.piles[p]) for p in g.order)
    else:
        assert wins == sum(first[p] - len(g.piles[p]) for p in g.order)
        assert sum(1 for p in g.order if not g.piles[p]) == 1
        best = min(len(g.piles[p]) for p in g.order)
    assert set(g.winners) == {p for p in g.order if len(g.piles[p]) == best}
    assert [r["place"] for r in g.ranking] == sorted(r["place"] for r in g.ranking)
    return g


def test_spot_all_setups():
    rng = random.Random(777)
    count = 0
    for mode in spot.MODES:
        for cards in spot.CARD_OPTIONS:
            for n in range(1, 9):
                for _ in range(SPOT_GAMES):
                    play_spot_game(n, mode, cards, rng)
                    count += 1
    print(f"  [짝꿍 그림] 방식 2 × 카드 수 3 × 1~8명, {count}게임 끝까지 진행 — 카드 보존 · 가림 · 판정 · 순위 확인")


def test_spot_rules():
    # ---- 카드: 57장 · 한 장에 그림 8개 · 어떤 두 장이든 같은 그림은 딱 하나
    C = spot.CARDS
    assert len(C) == spot.DECK_SIZE == 57 and all(len(set(c)) == 8 for c in C)
    assert all(len(set(a) & set(b)) == 1 for a, b in itertools.combinations(C, 2))
    assert sorted({s for c in C for s in c}) == list(range(57))
    assert len(spot.SYMBOLS) == 57 and len({e for e, _ in spot.SYMBOLS}) == 57 and len({x for _, x in spot.SYMBOLS}) == 57
    assert spot.common(C[0], C[1]) in C[0] and spot.common(C[0], C[0]) is None
    # ---- 설정
    s = spot.default_settings()
    assert s == {"mode": "tower", "cards": 35}
    spot.update_settings(s, {"mode": "well", "cards": "20"}, 3)
    assert s == {"mode": "well", "cards": 20}
    for bad in ({"mode": "x"}, {"cards": 21}, {"cards": "x"}):
        expect_error(lambda: spot.update_settings(s, bad, 3), f"잘못된 설정 허용 {bad}")
    assert spot.lobby_view({"mode": "tower", "cards": 35}, 3) == {"mode": "tower", "cards": 35, "each": 1, "center": 32, "errors": []}
    assert spot.lobby_view({"mode": "well", "cards": 35}, 3) == {"mode": "well", "cards": 35, "each": 11, "center": 2, "errors": []}
    assert spot.lobby_view({"mode": "well", "cards": 20}, 8)["each"] == 2 and spot.lobby_view({"mode": "well", "cards": 20}, 8)["center"] == 4
    assert spot.lobby_view(s, 0)["errors"] and spot.lobby_view(s, 9)["errors"] and not spot.lobby_view(s, 1)["errors"]
    expect_error(lambda: spot.create(players(9), spot.default_settings()), "9명 시작")
    expect_error(lambda: spot.create(players(2), {"mode": "x", "cards": 35}), "없는 방식")

    # ---- 시작 전: 카운트다운 동안 카드 가림
    g, clock = spot_game(3, "tower", 35, seed=2)
    a, b, c = g.order
    v = g.view_for(a)
    assert v["phase"] == "ready" and v["hidden"] and v["center"]["card"] is None and v["starts_in"] == spot.COUNTDOWN
    expect_error(lambda: g.act(a, "claim", {"seq": 0, "sym": 0, "rt": 1}), "시작 전 누름")
    assert [len(g.piles[p]) for p in g.order] == [1, 1, 1] and len(g.center) == 32
    clock.t = g.start_at
    v = g.view_for(a)                                    # 상태 요청만으로도 시작
    assert v["phase"] == "play" and not v["hidden"] and set(v["center"]["card"]["s"]) == set(C[g.center_top()])
    spot_check(g)
    # ---- 잘못된 요청
    expect_error(lambda: g.act(a, "claim", {"seq": 5, "sym": g.answer(a), "rt": 1}), "지난 화면")
    expect_error(lambda: g.act(a, "claim", {"seq": 0, "sym": 57, "rt": 1}), "없는 그림")
    expect_error(lambda: g.act(a, "claim", {"seq": 0, "sym": "x", "rt": 1}), "이상한 그림")
    expect_error(lambda: g.act("zz", "claim", {"seq": 0, "sym": 0, "rt": 1}), "참가자 아님")
    expect_error(lambda: g.act(a, "dance", {}), "없는 행동")
    # ---- 틀리면 2초 쉬기 (맞는 그림도 못 누름)
    spot_claim(g, a, ok=False)
    assert g.stats[a]["wrong"] == 1 and g.view_for(a)["frozen_in"] == spot.FREEZE and g.view_for(b)["frozen_in"] is None
    expect_error(lambda: spot_claim(g, a), "쉬는 중")
    assert g.judge is None and g.seq == 0
    # ---- 정답: 먼저 도착해도 반응 시간이 짧은 사람이 가져감
    spot_claim(g, b, rt=1500)
    assert g.judge and g.view_for(c)["judge"] == {"hits": [b]}
    spot_claim(g, b, rt=100)                              # 같은 화면에서 또 눌러도 무시
    assert g.judge["hits"][b]["rt"] == 1500
    clock.t += 0.3
    spot_claim(g, c, rt=1200)
    assert g.judge and g.seq == 0                         # a가 아직 안 맞혀서 창이 열려 있음
    mid, cs = g.center_top(), g.answer(c)
    clock.t += spot.WINDOW
    g.tick()
    assert g.judge is None and g.seq == 1 and g.piles[c] == [g.piles[c][0], mid] and len(g.center) == 31
    assert g.last["by"] == c and g.last["rt"] == 1200 and g.last["sym"] == cs and g.last["others"] == [{"pid": b, "rt": 1500}]
    assert g.last["cards"][1]["id"] == mid and g.stats[c] == {"wins": 1, "wrong": 0, "best": 1200, "sum": 1200}
    # 결과 보는 동안은 카드를 가리고 누를 수 없음
    v = g.view_for(b)
    assert v["hidden"] and v["center"]["card"] is None and v["pause_in"] == spot.PAUSE
    expect_error(lambda: spot_claim(g, b), "결과 보는 중")
    expect_error(lambda: g.act(b, "claim", {"seq": 0, "sym": 0, "rt": 1}), "지난 화면")
    spot_after_pause(g, clock)
    assert not g.view_for(b)["hidden"]
    spot_check(g)
    # ---- 모두 맞히면 기다리지 않고 바로 판정 · 반응 시간이 같으면 먼저 도착한 사람
    spot_after_pause(g, clock)
    clock.t = max(clock.t, g.frozen[a])
    spot_claim(g, a, rt=900)
    spot_claim(g, b, rt=900)
    spot_claim(g, c, rt=2000)
    assert g.judge is None and g.last["by"] == a and g.seq == 2
    # ---- 반응 시간 범위
    spot_after_pause(g, clock)
    spot_claim(g, b, rt=-50)
    assert g.judge["hits"][b]["rt"] == 0
    spot_claim(g, c, rt=float("inf"))
    assert g.judge["hits"][c]["rt"] == spot.MAX_RT
    spot_claim(g, a, rt=10 ** 9)
    assert g.last["by"] == b
    # ---- 끝까지: 가운데 더미가 떨어지면 끝, 많이 모은 사람 승리
    while g.phase == "play":
        spot_after_pause(g, clock)
        spot_claim(g, c, rt=500)
        clock.t += spot.WINDOW
        g.tick()
    assert not g.center and g.winners == [c] and g.ranking[0] == {"pid": c, "cards": len(g.piles[c]), "place": 1}
    assert "많이" in g.reason
    expect_error(lambda: spot_claim(g, a), "끝난 뒤 누름")
    spot_check(g)
    # ---- 같은 장수면 공동 순위
    g, clock = spot_game(2, "tower", 20, seed=3)
    a, b = g.order
    spot_start(g, clock)
    while g.phase == "play":
        spot_after_pause(g, clock)
        p = a if len(g.piles[a]) <= len(g.piles[b]) else b
        spot_claim(g, p)
        clock.t += spot.WINDOW
        g.tick()
    assert len(g.piles[a]) == len(g.piles[b]) == 10 and sorted(g.winners) == sorted([a, b])
    assert [r["place"] for r in g.ranking] == [1, 1]

    # ---- 털어내기: 맞히면 내 카드를 가운데에, 먼저 다 털어내면 승리
    g, clock = spot_game(2, "well", 20, seed=4)
    a, b = g.order
    assert len(g.piles[a]) == len(g.piles[b]) == 9 and len(g.center) == 2
    spot_start(g, clock)
    mine = g.top(b)
    spot_claim(g, b)
    clock.t += spot.WINDOW
    g.tick()
    assert g.center_top() == mine and len(g.piles[b]) == 8 and len(g.center) == 3
    while g.phase == "play":
        spot_after_pause(g, clock)
        spot_claim(g, b)
        clock.t += spot.WINDOW
        g.tick()
    assert g.piles[b] == [] and g.winners == [b] and g.ranking == [{"pid": b, "cards": 0, "place": 1},
                                                                     {"pid": a, "cards": 9, "place": 2}]
    assert "털어" in g.reason
    spot_check(g)
    # ---- 혼자 하기: 판정을 기다리지 않음
    for mode in spot.MODES:
        g, clock = spot_game(1, mode, 20, seed=5)
        p = g.order[0]
        spot_start(g, clock)
        rounds = 0
        while g.phase == "play":
            spot_after_pause(g, clock)
            spot_claim(g, p, rt=700)
            assert g.judge is None
            rounds += 1
        assert rounds == 19 and g.winners == [p] and g.stats[p]["wins"] == 19
    print("  [짝꿍 그림] 카드 57장(두 장마다 같은 그림 하나) · 설정 · 카운트다운 · 틀리면 쉬기 · 반응 시간 판정 · "
          "결과 중 가림 · 바로 판정 · 모으기/털어내기 · 공동 순위 · 혼자 하기 확인")


# ===========================================================================
# 주사위 카지노
# ===========================================================================

CASINO_GAMES = 30


def casino_game(n=3, rounds=4, neutral=False, turn_time=0, seed=1):
    clock = FakeClock()
    g = casino.create(players(n), {"rounds": rounds, "neutral": neutral, "turn_time": turn_time},
                      rng=random.Random(seed), clock=clock)
    return g, clock


def casino_check(g):
    if g.phase == "play":
        for p in g.order:
            on_board = sum(c.get(p, 0) for c in g.placed)
            assert on_board + g.left[p] == casino.DICE, "주사위가 사라지거나 늘어남"
        white = sum(c.get(casino.NEUTRAL, 0) for c in g.placed) + sum(g.wleft.values())
        assert white == (casino.neutral_each(g.n) * g.n if g.neutral else 0)
        assert g.has_dice(g.turn)
    for bills in g.bills:
        assert sum(bills) >= casino.MIN_PER_CASINO and bills == sorted(bills, reverse=True)
        assert sum(bills) - bills[0] < casino.MIN_PER_CASINO, "지폐를 너무 많이 깜"   # 마지막 한 장 전엔 5만 미만
    assert sum(g.total(p) for p in g.order) == sum(
        b["bill"] for h in g.history for c in h["casinos"] for b in c["got"] if b["owner"] != casino.NEUTRAL)
    for viewer in g.order + ["zz"]:
        v = g.view_for(viewer)
        assert v["me"] == (viewer if viewer in g.order else None)
        assert v["money"] == {p: g.total(p) for p in g.order}


def play_casino_game(n, neutral, rounds, rng):
    g, clock = casino_game(n, rounds, neutral, seed=rng.random())
    starts = []
    while g.phase != "end":
        casino_check(g)
        if g.phase == "payout":
            if rng.random() < 0.5:
                clock.t = g.next_at
                g.tick()
            else:
                g.act(g.order[0], "skip", {"is_host": True})
            continue
        if not starts or starts[-1][0] != g.round:
            starts.append((g.round, g.turn))
        p = g.turn
        other = next(q for q in g.order if q != p)
        expect_error(lambda: g.act(other, "roll", {}), "남의 차례에 굴림")
        expect_error(lambda: g.act(p, "place", {"v": 1}), "굴리기 전에 놓음")
        g.act(p, "roll", {})
        assert len(g.rolled) == g.left[p] + g.wleft[p]
        expect_error(lambda: g.act(p, "roll", {}), "두 번 굴림")
        faces = {d["v"] for d in g.rolled}
        missing = [v for v in range(1, 7) if v not in faces]
        if missing:
            expect_error(lambda: g.act(p, "place", {"v": missing[0]}), "안 나온 눈")
        v = rng.choice(sorted(faces))
        own = sum(1 for d in g.rolled if d["v"] == v and not d["w"])
        before = g.placed[v - 1].get(p, 0)
        rnd = g.round
        g.act(p, "place", {"v": v})
        if g.round == rnd and g.phase == "play":
            assert g.placed[v - 1].get(p, 0) == before + own
    casino_check(g)
    assert len(g.history) == rounds
    # 라운드마다 시작하는 사람이 한 칸씩 돈다
    firsts = [t for _, t in starts]
    assert all(firsts[i] == g.order[(g.first + i) % n] for i in range(len(firsts)))
    totals = sorted((g.total(p) for p in g.order), reverse=True)
    assert [r["money"] for r in g.ranking] == totals
    assert all(r["pid"] in g.winners for r in g.ranking if r["place"] == 1)
    return g


def test_casino_all_setups():
    rng = random.Random(99)
    count = 0
    for n in range(2, 7):
        for neutral in (False, True):
            for rounds in casino.ROUND_OPTIONS:
                for _ in range(CASINO_GAMES // 3):
                    play_casino_game(n, neutral, rounds, rng)
                    count += 1
    print(f"  [주사위 카지노] 2~6명 × 흰 주사위 on/off × 2~4라운드, {count}게임 끝까지 진행 — 주사위 수 보존 · 정산 · 순위 확인")


def test_casino_rules():
    pay = casino.payout
    # ---- 정산: 많은 순서대로 큰 지폐 · 동점은 모두 꽝 · 흰 주사위도 순위에 끼어듦
    assert pay([9, 3], {"a": 3, "b": 1}) == ([("a", 3, 9), ("b", 1, 3)], [])
    assert pay([9, 3], {"a": 3, "b": 3, "c": 2}) == ([("c", 2, 9)], ["a", "b"])
    assert pay([9, 3], {"a": 2, "b": 2, "c": 2}) == ([], ["a", "b", "c"])
    assert pay([6, 4, 2], {"a": 4, "neutral": 2, "b": 1}) == ([("a", 4, 6), ("neutral", 2, 4), ("b", 1, 2)], [])
    assert pay([5], {"a": 3, "b": 2, "c": 1}) == ([("a", 3, 5)], [])            # 지폐가 모자라면 거기까지
    assert pay([5], {"a": 0}) == ([], []) and pay([5], {}) == ([], [])
    # ---- 지폐 깔기: 카지노마다 5만 이상, 필요한 만큼만, 지폐 종류 수 안에서
    for seed in range(300):
        bills = casino.deal_bills(random.Random(seed))
        assert len(bills) == casino.CASINOS
        used = {}
        for b in bills:
            assert sum(b) >= 5 and sum(b) - b[0] < 5 and b == sorted(b, reverse=True)
            for x in b:
                used[x] = used.get(x, 0) + 1
        assert all(used[x] <= casino.BILLS[x] for x in used)
    # ---- 설정
    s = casino.default_settings()
    assert s == {"rounds": 4, "neutral": False, "turn_time": 0}
    casino.update_settings(s, {"rounds": "3", "neutral": 1, "turn_time": 20}, 3)
    assert s == {"rounds": 3, "neutral": True, "turn_time": 20}
    for bad in ({"rounds": 5}, {"turn_time": 15}, {"rounds": "x"}):
        expect_error(lambda: casino.update_settings(s, bad, 3), f"잘못된 설정 허용 {bad}")
    assert casino.lobby_view(s, 2)["neutral_each"] == 4 and casino.lobby_view(s, 4)["neutral_each"] == 2
    assert casino.lobby_view(s, 1)["errors"] and casino.lobby_view(s, 7)["errors"] and not casino.lobby_view(s, 6)["errors"]
    expect_error(lambda: casino.create(players(1), casino.default_settings()), "1명 시작")
    expect_error(lambda: casino.create(players(7), casino.default_settings()), "7명 시작")
    expect_error(lambda: casino.create(players(3), {"rounds": 9}), "없는 라운드 수")

    # ---- 진행: 굴리기 → 놓기 · 차례 · 잘못된 요청
    g, clock = casino_game(3, rounds=2, neutral=True, turn_time=20, seed=7)
    a, b, c = g.order[g.first:] + g.order[:g.first]           # 시작하는 사람부터
    assert g.turn == a and g.phase == "play" and g.round == 1
    assert g.left == {p: 8 for p in g.order} and g.wleft == {p: 2 for p in g.order}
    expect_error(lambda: g.act("zz", "roll", {}), "참가자 아님")
    expect_error(lambda: g.act(b, "roll", {}), "남의 차례")
    expect_error(lambda: g.act(a, "place", {"v": 3}), "굴리기 전 놓기")
    expect_error(lambda: g.act(a, "dance", {}), "없는 행동")
    g.act(a, "roll", {})
    assert len(g.rolled) == 10 and sum(1 for d in g.rolled if d["w"]) == 2
    assert g.view_for(b)["rolled"] == g.rolled                 # 굴린 결과는 모두에게 보임
    for bad in (0, 7, "x", None):
        expect_error(lambda: g.act(a, "place", {"v": bad}), f"잘못된 눈 {bad}")
    g.rolled = [{"v": 3, "w": False}] * 2 + [{"v": 3, "w": True}] + [{"v": 5, "w": False}] * 6 + [{"v": 1, "w": True}]
    g.act(a, "place", {"v": 3})
    assert g.placed[2] == {a: 2, "neutral": 1} and g.left[a] == 6 and g.wleft[a] == 1 and g.turn == b
    assert g.last == {"pid": a, "roll": g.last["roll"], "v": 3, "own": 2, "white": 1}
    # 흰 주사위만 나온 눈도 고를 수 있음
    g.act(b, "roll", {})
    g.rolled = [{"v": 2, "w": False}] * 8 + [{"v": 6, "w": True}] * 2
    g.act(b, "place", {"v": 6})
    assert g.placed[5] == {"neutral": 2} and g.left[b] == 8 and g.wleft[b] == 0
    # ---- 시간 초과: 자동으로 굴리고 내 주사위가 가장 많이 나온 눈을 놓음
    assert g.turn == c and g.view_for(c)["turn_left"] == 20
    clock.t += 20
    g.tick()
    assert g.turn == a and g.left[c] < 8 and "시간 초과" in g.log[-2]
    auto = g.last
    counts = {}
    for d in auto["roll"]:
        if not d["w"]:
            counts[d["v"]] = counts.get(d["v"], 0) + 1
    assert auto["v"] == max(counts, key=lambda x: (counts[x], x))
    casino_check(g)
    # ---- 주사위가 없는 사람은 건너뜀 → 모두 다 놓으면 정산
    g.left = {a: 1, b: 0, c: 0}
    g.wleft = {a: 0, b: 0, c: 0}
    g.placed = [{a: 3, b: 3}, {c: 2, a: 1}, {}, {}, {}, {}]
    g.bills = [[9, 3], [7], [5], [5], [5], [5]]
    g.act(a, "roll", {})
    g.rolled = [{"v": 4, "w": False}]
    g.act(a, "place", {"v": 4})
    assert g.phase == "payout" and g.turn is None and g.round == 1
    r = g.history[-1]
    assert r["casinos"][0]["got"] == [] and r["casinos"][0]["tied"] == sorted([a, b])
    assert r["casinos"][1]["got"] == [{"owner": c, "dice": 2, "bill": 7}]
    assert r["casinos"][3]["got"] == [{"owner": a, "dice": 1, "bill": 5}]
    assert r["gain"] == {a: 5, b: 0, c: 7} and g.money[c] == [7]
    v = g.view_for(b)
    assert v["phase"] == "payout" and v["result"] == r and v["next_in"] == casino.RESULT_SECS
    expect_error(lambda: g.act(a, "roll", {}), "정산 중 굴림")
    expect_error(lambda: g.act(b, "skip", {"is_host": False}), "방장 아닌데 건너뜀")
    clock.t = g.next_at
    g.tick()
    assert g.phase == "play" and g.round == 2 and g.turn == b      # 다음 라운드는 다음 사람부터
    assert g.left == {p: 8 for p in g.order} and all(not x for x in g.placed)
    # ---- 마지막 라운드가 끝나면 바로 결과. 돈이 같으면 지폐가 많은 사람
    g.left = {a: 0, b: 1, c: 0}
    g.wleft = {p: 0 for p in g.order}
    g.money = {a: [5, 5], b: [9], c: [7]}
    g.placed = [{}, {}, {}, {}, {}, {}]
    g.bills = [[4, 1]] + [[5]] * 5
    g.act(b, "roll", {})
    g.rolled = [{"v": 1, "w": False}]
    g.act(b, "place", {"v": 1})
    assert g.phase == "end" and g.money[b] == [9, 4]
    assert [(x["pid"], x["money"], x["place"]) for x in g.ranking] == [(b, 13, 1), (a, 10, 2), (c, 7, 3)]
    assert g.winners == [b] and "13만" in g.reason
    expect_error(lambda: g.act(a, "skip", {"is_host": True}), "끝난 뒤 건너뜀")
    # 완전히 같으면 공동 1등
    g, clock = casino_game(2, rounds=2, seed=8)
    a, b = g.order
    g.money = {a: [5, 4], b: [6, 3]}
    g._end()
    assert sorted(g.winners) == sorted([a, b]) and [x["place"] for x in g.ranking] == [1, 1]
    # 방장은 정산 화면을 건너뛸 수 있음
    g, clock = casino_game(2, rounds=2, seed=9)
    while g.phase == "play":
        g.act(g.turn, "roll", {})
        g.act(g.turn, "place", {"v": g.rolled[0]["v"]})
    assert g.phase == "payout"
    g.act(g.order[0], "skip", {"is_host": True})
    assert g.phase == "play" and g.round == 2
    print("  [주사위 카지노] 정산(동점 꽝·흰 주사위·지폐 부족) · 지폐 깔기 · 설정 · 굴리기/놓기 · 흰 주사위만 놓기 · "
          "시간 초과 자동 진행 · 건너뛰기 · 라운드 정산 · 다음 라운드 순서 · 최종 순위 · 공동 1등 확인")


# ===========================================================================
# 허풍 주사위
# ===========================================================================

BLUFF_GAMES = 2


def bluff_game(n=3, dice=5, wild=True, exact=True, cliff=True, turn_time=0, seed=1):
    clock = FakeClock()
    g = bluff.create(players(n), {"dice": dice, "wild": wild, "exact": exact, "cliff": cliff, "turn_time": turn_time},
                     rng=random.Random(seed), clock=clock)
    return g, clock


def bluff_order(g):
    """지금 차례부터 돌아가는 순서대로 살아 있는 사람"""
    out = [g.turn]
    while len(out) < len(g.alive()):
        out.append(g._next_alive(out[-1]))
    return out


def bluff_check(g):
    assert all(0 <= g.count[p] <= g.start_dice for p in g.order)
    assert sorted(g.out) == sorted(p for p in g.order if g.count[p] == 0) and len(set(g.out)) == len(g.out)
    if g.phase == "bid":
        assert set(g.dice) == set(g.alive()) and all(len(g.dice[p]) == g.count[p] for p in g.dice)
        assert g.count[g.turn] > 0
        assert g.wild == (g.rules["wild"] and g.cliff is None)
    for viewer in g.order + ["zz"]:
        v = g.view_for(viewer)
        json.dumps(v)
        assert v["mine"] == (g.dice.get(viewer) if viewer in g.order else None)
        if g.phase == "bid":
            assert v["result"] is None or v["result"]["round"] < g.round, "이번 라운드 주사위가 미리 보임"


def play_bluff_game(n, dice, wild, exact, cliff, rng):
    g, clock = bluff_game(n, dice, wild, exact, cliff, seed=rng.random())
    steps = 0
    cliffs = []
    while g.phase != "end":
        bluff_check(g)
        steps += 1
        assert steps < 20000, "게임이 끝나지 않음"
        if g.phase == "reveal":
            if rng.random() < 0.5:
                clock.t = g.next_at
                g.tick()
            else:
                g.act(g.order[0], "skip", {"is_host": True})
            if g.cliff:
                cliffs.append(g.cliff)
                assert g.count[g.cliff] == 1 and g.turn == g.cliff
            continue
        p = g.turn
        mins = g.mins(p)
        opts = [(f, q) for f, q in mins.items() if q is not None]
        if g.cliff is not None and g.bids and g.count[p] > 1:
            assert [f for f, _ in opts] in ([], [g.bids[-1]["f"]]), "벼랑 끝 라운드에 눈을 바꿀 수 있음"
        if not g.bids and g.wild:
            assert mins[1] is None
        bad = [f for f, q in mins.items() if q is None]
        if bad and rng.random() < 0.2:
            expect_error(lambda: g.act(p, "bid", {"q": 1, "f": bad[0]}), "부를 수 없는 눈")
        low = [(f, q) for f, q in opts if q > 1]
        if low and rng.random() < 0.2:
            f, q = low[0]
            expect_error(lambda: g.act(p, "bid", {"q": q - 1, "f": f}), "너무 낮게 부름")
        total = g.total()
        r = rng.random()
        if g.bids and (not opts or r < 0.25):
            last = g.bids[-1]
            actual = bluff.count_face(g.dice, last["f"], g.wild)
            g.act(p, "doubt", {})
            res = g.result
            assert res["actual"] == actual and res["loser"] == (p if actual >= last["q"] else last["pid"])
            assert g.total() == total - 1
        elif g.bids and exact and r < 0.32:
            last = g.bids[-1]
            actual = bluff.count_face(g.dice, last["f"], g.wild)
            had = g.count[p]
            g.act(p, "exact", {})
            assert g.count[p] == (min(had + 1, g.start_dice) if actual == last["q"] else had - 1)
        else:
            if not exact and g.bids and r < 0.32:
                expect_error(lambda: g.act(p, "exact", {}), "딱 맞아 꺼짐")
            f, q = rng.choice(opts)
            q = min(total, q + rng.choice([0, 0, 0, 1, 2]))
            g.act(p, "bid", {"q": q, "f": f})
            assert g.bids[-1] == {"pid": p, "q": q, "f": f} and g.turn == g._next_alive(p)
            continue
        res = g.result
        base = res["loser"] if res["kind"] == "doubt" else res["caller"]
        assert res["next"] == (base if g.count[base] > 0 else g._next_alive(base))
        if res["cliff_next"]:
            assert cliff and res["cliff_next"] == res["loser"] and g.count[res["loser"]] == 1
    bluff_check(g)
    assert len(cliffs) == len(set(cliffs)), "같은 사람이 벼랑 끝 라운드를 두 번 만듦"
    assert g.alive() == [g.winner]
    assert [x["pid"] for x in g.ranking] == [g.winner] + g.out[::-1]
    assert [x["place"] for x in g.ranking] == list(range(1, n + 1))
    return g


def test_bluff_all_setups():
    rng = random.Random(77)
    count = 0
    for n in range(2, 9):
        for dice in bluff.DICE_OPTIONS:
            for wild, exact, cliff in itertools.product((True, False), repeat=3):
                for _ in range(BLUFF_GAMES):
                    play_bluff_game(n, dice, wild, exact, cliff, rng)
                    count += 1
    print(f"  [허풍 주사위] 2~8명 × 주사위 3~5개 × 규칙 8가지, {count}게임 끝까지 진행 — 부르기 규칙 · 의심/딱 맞아 · "
          "벼랑 끝 · 탈락 · 주사위 가림 · 순위 확인")


def test_bluff_rules():
    mr = bluff.min_raise
    # ---- 더 높게 부르기: 1이 만능일 때
    assert mr((3, 4), 5, True) == 3 and mr((3, 4), 4, True) == 4 and mr((3, 4), 2, True) == 4
    assert mr((5, 4), 1, True) == 3 and mr((4, 6), 1, True) == 2 and mr((1, 3), 1, True) == 1   # 1로 바꾸면 절반(올림)
    assert mr((2, 1), 1, True) == 3 and mr((2, 1), 6, True) == 5 and mr((3, 1), 2, True) == 7   # 1에서 돌아가면 두 배+1
    # ---- 1이 만능이 아닐 때 (1은 가장 작은 눈)
    assert mr((3, 4), 1, False) == 4 and mr((3, 1), 2, False) == 3 and mr((3, 6), 6, False) == 4
    dice = {"a": [1, 3, 3], "b": [1, 1, 5], "c": [6]}
    assert bluff.count_face(dice, 3, True) == 5 and bluff.count_face(dice, 3, False) == 2
    assert bluff.count_face(dice, 1, True) == 3 and bluff.count_face(dice, 6, True) == 4
    assert bluff.say(4, 3) == "3이 4개" and bluff.say(2, 5) == "5가 2개"
    # ---- 설정
    s = bluff.default_settings()
    assert s == {"dice": 5, "wild": True, "exact": True, "cliff": True, "hints": True, "turn_time": 0}
    bluff.update_settings(s, {"dice": "3", "wild": False, "exact": 0, "turn_time": 30}, 3)
    assert s == {"dice": 3, "wild": False, "exact": False, "cliff": True, "hints": True, "turn_time": 30}
    # 확률 도우미: 끄면 로비 · 게임 화면의 rules 에 꺼짐으로 전달되고, 게임 규칙 자체는 그대로
    bluff.update_settings(s, {"hints": False}, 3)
    assert s["hints"] is False and bluff.lobby_view(s, 3)["hints"] is False
    gh = bluff.create(players(3), s, rng=random.Random(1), clock=FakeClock())
    assert gh.view_for(gh.order[0])["rules"]["hints"] is False and "확률 도우미" not in gh.log[0]
    gh = bluff.create(players(3), bluff.default_settings(), rng=random.Random(1), clock=FakeClock())
    assert gh.view_for(gh.order[0])["rules"]["hints"] is True and "확률 도우미" in gh.log[0]
    assert bluff.lobby_view({k: v for k, v in s.items() if k != "hints"}, 3)["hints"] is True, "예전 설정(키 없음)은 켬"
    bluff.update_settings(s, {"hints": True}, 3)
    for bad in ({"dice": 6}, {"turn_time": 20}, {"dice": "x"}):
        expect_error(lambda: bluff.update_settings(s, bad, 3), f"잘못된 설정 허용 {bad}")
    assert bluff.lobby_view(s, 1)["errors"] and bluff.lobby_view(s, 9)["errors"] and not bluff.lobby_view(s, 8)["errors"]
    expect_error(lambda: bluff.create(players(1), bluff.default_settings()), "1명 시작")
    expect_error(lambda: bluff.create(players(9), bluff.default_settings()), "9명 시작")
    expect_error(lambda: bluff.create(players(3), {"dice": 7}), "없는 주사위 수")

    # ---- 부르기 · 차례 · 남의 주사위 가림
    g, clock = bluff_game(3, seed=3)
    a, b, c = bluff_order(g)
    g.dice = {a: [1, 2, 2, 5, 6], b: [1, 3, 3, 3, 4], c: [2, 4, 5, 6, 6]}
    v = g.view_for(b)
    assert v["mine"] == [1, 3, 3, 3, 4] and v["bid"] is None and v["result"] is None and "dice" not in v
    assert v["mins"] == {1: None, 2: 1, 3: 1, 4: 1, 5: 1, 6: 1}                 # 첫 부르기는 1로 못 함
    expect_error(lambda: g.act(b, "bid", {"q": 1, "f": 2}), "남의 차례")
    expect_error(lambda: g.act(a, "doubt", {}), "부르기 전 의심")
    expect_error(lambda: g.act(a, "exact", {}), "부르기 전 딱 맞아")
    expect_error(lambda: g.act(a, "bid", {"q": 2, "f": 1}), "첫 부르기 1")
    expect_error(lambda: g.act(a, "bid", {"q": 16, "f": 3}), "전체보다 많이")
    expect_error(lambda: g.act(a, "bid", {"q": 0, "f": 3}), "0개")
    expect_error(lambda: g.act(a, "bid", {"q": 2, "f": 7}), "없는 눈")
    expect_error(lambda: g.act(a, "bid", {"q": "x", "f": 3}), "숫자 아님")
    expect_error(lambda: g.act(a, "dance", {}), "없는 행동")
    expect_error(lambda: g.act("zz", "bid", {"q": 2, "f": 3}), "참가자 아님")
    g.act(a, "bid", {"q": 3, "f": 3})
    assert g.turn == b and g.view_for(c)["bid"] == {"pid": a, "q": 3, "f": 3}
    assert g.mins(b) == {1: 2, 2: 4, 3: 4, 4: 3, 5: 3, 6: 3}
    expect_error(lambda: g.act(b, "bid", {"q": 3, "f": 2}), "같은 개수에 작은 눈")
    expect_error(lambda: g.act(b, "bid", {"q": 1, "f": 1}), "1로 바꿀 때 절반 미만")
    g.act(b, "bid", {"q": 2, "f": 1})
    assert g.mins(c)[1] == 3 and g.mins(c)[4] == 5
    expect_error(lambda: g.act(c, "bid", {"q": 4, "f": 4}), "1에서 돌아갈 때 두 배+1 미만")
    g.act(c, "bid", {"q": 5, "f": 4})
    # ---- 의심 성공: 4는 (1 포함) a 1 · b 2 · c 1 = 4개 < 5 → 부른 c가 잃음, c부터 다음 라운드
    g.act(a, "doubt", {})
    r = g.result
    assert g.phase == "reveal" and r["actual"] == 4 and r["loser"] == c and g.count[c] == 4 and r["next"] == c
    assert r["kind"] == "doubt" and r["caller"] == a and r["bidder"] == c and r["wild"] is True
    v = g.view_for(b)
    assert v["result"]["dice"][a] == [1, 2, 2, 5, 6] and v["next_in"] == bluff.REVEAL_SECS and v["mins"] is None
    expect_error(lambda: g.act(b, "bid", {"q": 6, "f": 4}), "공개 중 부르기")
    expect_error(lambda: g.act(b, "skip", {"is_host": False}), "방장 아닌데 건너뜀")
    clock.t = g.next_at
    g.tick()
    assert g.phase == "bid" and g.round == 2 and g.turn == c and len(g.dice[c]) == 4 and g.bids == []
    bluff_check(g)
    # ---- 의심 실패: 3은 a 3 · b 1 · c 2 = 6개 ≥ 5 → 의심한 a가 잃음
    g.dice = {a: [1, 2, 2, 3, 3], b: [3, 4, 5, 6, 6], c: [1, 1, 2, 2]}
    g.act(c, "bid", {"q": 5, "f": 3})
    g.act(a, "doubt", {})
    assert g.result["actual"] == 6 and g.result["loser"] == a and g.count[a] == 4 and g.result["next"] == a
    g.act(c, "skip", {"is_host": True})
    # ---- 딱 맞아 성공: 줄어든 사람은 하나 되찾음
    assert g.turn == a and g.count == {a: 4, b: 5, c: 4}
    g.dice = {a: [2, 2, 2, 5], b: [2, 3, 4, 5, 6], c: [1, 6, 6, 6]}
    g.act(a, "bid", {"q": 3, "f": 6})
    g.act(b, "bid", {"q": 5, "f": 2})                    # 2는 a 3 · b 1 · c 1 = 정확히 5개
    g.act(c, "exact", {})
    r = g.result
    assert r["kind"] == "exact" and r["ok"] and r["gainer"] == c and r["loser"] is None and g.count[c] == 5
    assert r["next"] == c and "성공" in g.log[-1]
    g.act(a, "skip", {"is_host": True})
    # ---- 딱 맞아 성공해도 처음 개수보다 늘지 않음 / 틀리면 하나 잃음
    g.dice = {a: [4, 4, 4, 4], b: [1, 2, 3, 5, 6], c: [2, 3, 3, 5, 6]}
    g.act(c, "bid", {"q": 5, "f": 4})                    # 4는 a 4 · b 1 = 5개
    g.act(a, "bid", {"q": 6, "f": 4})
    g.act(b, "exact", {})                                # 6개가 아니라 5개 → 실패
    assert g.result["ok"] is False and g.result["loser"] == b and g.count[b] == 4 and g.result["next"] == b
    g.act(a, "skip", {"is_host": True})
    g.dice = {a: [4, 4, 4, 4], b: [2, 2, 3, 5], c: [2, 3, 3, 5, 6]}
    g.act(b, "bid", {"q": 3, "f": 3})                    # 3은 b 1 · c 2 = 3개
    g.act(c, "exact", {})                                # c는 이미 5개
    assert g.result["ok"] and g.result["gainer"] is None and g.count[c] == 5 and "그대로" in g.log[-1]

    # ---- 벼랑 끝 라운드: 처음 1개가 되면 한 라운드 동안 1은 만능 아님 · 눈 바꾸기 금지 (1개인 사람만 가능)
    g, clock = bluff_game(3, dice=3, seed=5)
    a, b, c = bluff_order(g)
    g.count[b] = 2
    g.dice = {a: [2, 3, 4], b: [5, 5], c: [6, 6, 6]}
    g.act(a, "bid", {"q": 1, "f": 2})
    g.act(b, "bid", {"q": 4, "f": 5})                    # 5는 2개뿐
    g.act(c, "doubt", {})
    assert g.result["loser"] == b and g.count[b] == 1 and g.result["cliff_next"] == b and b in g.cliff_used
    g.act(a, "skip", {"is_host": True})
    v = g.view_for(c)
    assert g.cliff == b and g.turn == b and v["cliff"] == b and v["wild"] is False and "벼랑 끝" in g.log[-1]
    g.dice = {a: [1, 1, 4], b: [1], c: [2, 3, 6]}
    assert g.mins(b)[1] == 1                             # 벼랑 끝에는 첫 부르기를 1로 해도 됨
    g.act(b, "bid", {"q": 2, "f": 1})
    assert [f for f, q in g.mins(c).items() if q] == [1] and g.mins(c)[1] == 3
    expect_error(lambda: g.act(c, "bid", {"q": 3, "f": 2}), "벼랑 끝에 눈 바꾸기")
    g.act(c, "bid", {"q": 3, "f": 1})
    assert g.mins(b) == {1: 4, 2: 3, 3: 3, 4: 3, 5: 3, 6: 3}   # 1개 남은 b는 눈을 바꿀 수 있음
    g.act(a, "doubt", {})                                # 1은 a 2 · b 1 = 3개 (만능 아님)
    assert g.result["wild"] is False and g.result["actual"] == 3 and g.result["loser"] == a and g.count[a] == 2
    assert g.result["cliff_next"] is None
    g.act(a, "skip", {"is_host": True})
    assert g.cliff is None and g.wild is True
    # 같은 사람이 다시 1개가 되어도 벼랑 끝은 한 번뿐
    g.count = {a: 2, b: 2, c: 3}
    g.dice = {a: [5, 6], b: [2, 2], c: [3, 4, 4]}
    g.turn = b
    g.bids = []
    g.act(b, "bid", {"q": 6, "f": 6})
    g.act(c, "doubt", {})
    assert g.count[b] == 1 and g.result["cliff_next"] is None
    # 벼랑 끝 설정을 끄면 없음
    g, clock = bluff_game(2, dice=3, cliff=False, seed=5)
    p, q = bluff_order(g)
    g.count[p] = 2
    g.dice = {p: [2, 2], q: [3, 3, 3]}
    g.act(p, "bid", {"q": 5, "f": 6})
    g.act(q, "doubt", {})
    assert g.count[p] == 1 and g.result["cliff_next"] is None
    # 딱 맞아 설정을 끄면 못 외침
    g, clock = bluff_game(3, exact=False, seed=4)
    p = g.turn
    g.act(p, "bid", {"q": 1, "f": 3})
    expect_error(lambda: g.act(g.turn, "exact", {}), "딱 맞아 꺼짐")
    # 1이 만능 아님 설정이면 첫 부르기를 1로 해도 되고 1은 따로 셈
    g, clock = bluff_game(2, wild=False, seed=4)
    p, q = bluff_order(g)
    assert g.wild is False and g.mins(p)[1] == 1
    g.dice = {p: [1, 1, 3, 3, 3], q: [1, 3, 4, 5, 6]}
    g.act(p, "bid", {"q": 5, "f": 3})
    g.act(q, "doubt", {})
    assert g.result["actual"] == 4 and g.result["loser"] == p

    # ---- 시간 초과: 첫 부르기는 내 주사위에 가장 많은 눈으로, 그다음부터는 의심
    g, clock = bluff_game(3, turn_time=30, seed=6)
    a = g.turn
    assert g.view_for(a)["turn_left"] == 30
    clock.t += 30
    g.tick()
    assert len(g.bids) == 1 and g.bids[0]["pid"] == a and "시간 초과" in g.log[-2]
    f, q = g.bids[0]["f"], g.bids[0]["q"]
    own = {x: sum(1 for d in g.dice[a] if d == x or (x != 1 and d == 1)) for x in range(2, 7)}
    assert f != 1 and q == max(1, own[f]) and own[f] == max(own.values())
    b = g.turn
    clock.t += 30
    g.tick()
    assert g.phase == "reveal" and g.result["kind"] == "doubt" and g.result["caller"] == b

    # ---- 탈락 · 시작하는 사람 · 끝 · 순위
    g, clock = bluff_game(3, dice=3, seed=7)
    a, b, c = bluff_order(g)
    g.count = {a: 1, b: 1, c: 2}
    g.cliff_used = {a, b, c}
    g.dice = {a: [2], b: [3], c: [4, 4]}
    g.act(a, "bid", {"q": 2, "f": 5})
    g.act(b, "doubt", {})                                # a 탈락 → 다음 라운드는 a 다음 사람(b)부터
    assert g.out == [a] and g.result["out"] == a and g.result["next"] == b and g.phase == "reveal"
    g.act(c, "skip", {"is_host": True})
    assert g.turn == b and a not in g.dice and g.view_for(a)["mine"] is None
    expect_error(lambda: g.act(a, "bid", {"q": 1, "f": 2}), "탈락한 사람이 부름")
    g.dice = {b: [6], c: [1, 2]}
    g.act(b, "bid", {"q": 2, "f": 6})                    # 6은 b 1 · c 1(만능) = 2개
    assert g.turn == c                                   # 탈락한 a는 건너뜀
    g.act(c, "doubt", {})
    assert g.count[c] == 1 and g.result["loser"] == c and g.result["next"] == c
    g.act(c, "skip", {"is_host": True})
    g.dice = {b: [6], c: [2]}
    g.act(c, "bid", {"q": 2, "f": 2})
    g.act(b, "doubt", {})
    assert g.phase == "end" and g.winner == b and g.out == [a, c]
    assert [(x["pid"], x["place"]) for x in g.ranking] == [(b, 1), (c, 2), (a, 3)] and "살아남" in g.reason
    assert g.view_for(a)["result"]["dice"] == {b: [6], c: [2]}
    expect_error(lambda: g.act(b, "skip", {"is_host": True}), "끝난 뒤 건너뜀")
    expect_error(lambda: g.act(b, "bid", {"q": 1, "f": 2}), "끝난 뒤 부름")
    print("  [허풍 주사위] 더 높게 부르기(1로 바꾸기 절반·1에서 두 배+1) · 개수 세기 · 설정 · 차례 · 주사위 가림 · "
          "의심 성공/실패 · 딱 맞아(되찾기·한도·실패) · 벼랑 끝(한 번만·눈 고정·1개인 사람 예외) · 규칙 끄기 · "
          "시간 초과 · 탈락·건너뛰기 · 순위 확인")


# ===========================================================================
# 개미굴 스파이
# ===========================================================================

TN = tunnel
_tn_id = itertools.count(10000)


def tn_path(exits, dead=False):
    return {"id": next(_tn_id), "type": "path", "exits": exits, "dead": dead}


def tn_act(kind, *tools):
    c = {"id": next(_tn_id), "type": kind}
    if kind == "break":
        c["tool"] = tools[0]
    elif kind == "fix":
        c["tools"] = list(tools)
    return c


def tn_game(n=4, rounds=2, draw_button=True, turn_time=0, seed=1):
    clock = FakeClock()
    g = tunnel.create(players(n), {"rounds": rounds, "draw_button": draw_button, "turn_time": turn_time},
                      rng=random.Random(seed), clock=clock)
    return g, clock


def tn_seats(g):
    """지금 차례인 사람부터 순서대로"""
    i = g.order.index(g.turn)
    return g.order[i:] + g.order[:i]


def tn_cards_total(g):
    on_board = sum(1 for c in g.board.values() if c["kind"] == "path")
    return len(g.deck) + sum(len(h) for h in g.hands.values()) + on_board + g.discards


def tn_check(g):
    if g.phase == "play":
        assert g.hands[g.turn], "손패 없는 사람에게 차례"
        assert all(len(h) <= TN.HAND[g.n] for h in g.hands.values()), "손패가 처음보다 많음"
        assert g.draw_wait is None or (g.draw_button and g.deck), "뽑을 수 없는데 뽑기 기회"
        assert tn_cards_total(g) == TN.DECK_SIZE, "카드 수가 맞지 않음"
    for p in g.order:
        v = g.view_for(p)
        json.dumps(v)
        for c in v["board"]:
            if c.get("hidden"):
                assert "gold" not in c and "exits" not in c, "뒤집히지 않은 목표가 새어 나감"
        if g.phase == "play":
            assert v["hand"] == g.hands[p] and v["role"] == g.roles[p]
            assert v["result"] is None or v["result"]["round"] < g.round
            assert set(map(str, v["peeks"])) <= {"0", "1", "2"}
            assert (v["spots"] != {}) <= (p == g.turn), "내 차례가 아닌데 놓을 곳"
        assert "roles" not in v and "deck_cards" not in v


def tn_check_result(g):
    """라운드 끝 꿀 카드: 일개미 승리면 일개미마다 1장, 스파이 승리면 스파이마다 정해진 꿀만큼"""
    r = g.result
    ants = [p for p in g.order if r["roles"][p] == "ant"]
    spies = [p for p in g.order if r["roles"][p] == "spy"]
    if r["team"] == "ant":
        assert sorted(r["pickers"]) == sorted(ants) and all(len(r["cards"][p]) == 1 for p in ants)
        assert not any(r["cards"][p] for p in spies)
        got = [r["cards"][p][0] for p in r["pickers"]]
        assert got == sorted(got, reverse=True), "꿀 카드를 큰 것부터 고르지 않음"
        if r["roles"][r["finder"]] == "ant":
            assert r["pickers"][0] == r["finder"]
    else:
        assert all(sum(r["cards"][p]) == TN.SPY_POINTS[len(spies)] for p in spies) and not any(r["cards"][p] for p in ants)
    assert all(sum(r["cards"][p]) == r["gain"][p] for p in g.order)
    assert sum(g.gold) + sum(g.score.values()) == TN.GOLD_TOTAL, "꿀 카드 수가 맞지 않음"


def play_tunnel_game(n, rounds, draw_button, rng, stats):
    g, clock = tn_game(n, rounds, draw_button, seed=rng.random())
    steps = 0
    checked = 0
    while g.phase != "end":
        steps += 1
        assert steps < 4000, "끝나지 않음"
        if g.result and g.result["round"] > checked:
            tn_check_result(g)
            checked = g.result["round"]
        tn_check(g)
        if g.phase == "result":
            assert g.view_for(g.order[0])["result"]["round"] == g.round
            if rng.random() < 0.5:
                g.act(g.order[0], "skip", {"is_host": True})
            else:
                clock.t += TN.RESULT_SECS
                g.tick()
            continue
        if g.draw_wait is not None and rng.random() < 0.8:
            g.act(g.draw_wait, "draw", {})
            stats["draws"] += 1
        p = g.turn
        v = g.view_for(p)
        c = rng.choice(v["hand"])
        before = sum(g.lost.values())
        kind = c["type"]
        if kind == "path" and v["spots"].get(c["id"]):
            x, y, r = max(v["spots"][c["id"]], key=lambda s: s[0] + rng.random() * 4)
            g.act(p, "play", {"card": c["id"], "x": x, "y": y, "rot": r})
            stats["paths"] += 1
        elif kind == "break" and any(c["tool"] not in g.broken[q] for q in g.order if q != p):
            g.act(p, "play", {"card": c["id"], "target": rng.choice([q for q in g.order if q != p and c["tool"] not in g.broken[q]])})
        elif kind == "fix" and any(t in g.broken[q] for q in g.order for t in c["tools"]):
            g.act(p, "play", {"card": c["id"], "target": rng.choice([q for q in g.order if any(t in g.broken[q] for t in c["tools"])])})
        elif kind == "scout" and any(g.board[pos]["hidden"] for pos in TN.GOALS):
            goal = rng.choice([i for i, pos in enumerate(TN.GOALS) if g.board[pos]["hidden"]])
            g.act(p, "play", {"card": c["id"], "goal": goal})
            if g.phase == "play":
                assert g.view_for(p)["peeks"][goal] == ("gold" if g.board[TN.GOALS[goal]]["gold"] else "stone")
        elif kind == "cavein" and rng.random() < 0.4 and any(b["kind"] == "path" for b in g.board.values()):
            x, y = rng.choice([k for k, b in g.board.items() if b["kind"] == "path"])
            g.act(p, "play", {"card": c["id"], "x": x, "y": y})
            assert (x, y) not in g.board
        else:
            if kind == "path" and g.broken[p]:
                expect_error(lambda: g.act(p, "play", {"card": c["id"], "x": 1, "y": 0}), "다쳤는데 굴을 놓음")
            g.act(p, "discard", {"card": c["id"]})
        stats["missed"] += sum(g.lost.values()) - before if g.phase == "play" else 0
    assert len(g.history) == rounds and g.ranking and g.winners
    tn_check_result(g)
    assert sum(sum(h["gain"].values()) for h in g.history) == sum(g.score.values())
    for h in g.history:
        stats[h["team"]] += 1
    return g


def test_tunnel_all_setups():
    rng = random.Random(77)
    stats = {"ant": 0, "spy": 0, "paths": 0, "draws": 0, "missed": 0}
    games = 0
    for n in range(3, 11):
        for draw_button in (True, False):
            for _ in range(8):
                play_tunnel_game(n, rng.choice(TN.ROUND_OPTIONS), draw_button, rng, stats)
                games += 1
    assert stats["ant"] and stats["spy"] and stats["missed"]
    print(f"  [개미굴 스파이] {games}판 (3~10명 × 뽑기 버튼 on/off): 일개미 승 {stats['ant']} · 스파이 승 {stats['spy']} · "
          f"굴 {stats['paths']}장 · 뽑기 {stats['draws']}번 · 뽑기 놓침 {stats['missed']}번")


def test_tunnel_rules():
    N, E, S, W, ALL = TN.N, TN.E, TN.S, TN.W, TN.ALL
    assert TN.rot180(N | E) == S | W and TN.rot180(ALL) == ALL and TN.rot180(E | W) == E | W and TN.rot180(S) == N
    deck = TN.make_deck(random.Random(3))
    assert len(deck) == TN.DECK_SIZE == 67 and len({c["id"] for c in deck}) == 67
    assert sum(1 for c in deck if c["type"] == "path") == 40 and sum(1 for c in deck if c.get("dead")) == 9
    assert sum(1 for c in deck if c["type"] == "break") == 9 and sum(1 for c in deck if c["type"] == "fix") == 9
    assert sum(1 for c in deck if c["type"] == "scout") == 6 and sum(1 for c in deck if c["type"] == "cavein") == 3
    # 굴 모양별 장수 (180도 돌린 모양은 같은 카드로 친다)
    k = lambda b: min(b, TN.rot180(b))  # noqa: E731
    shape = collections.Counter((k(c["exits"]), c["dead"]) for c in deck if c["type"] == "path")
    assert shape[(ALL, False)] == 5 and shape[(k(N | E | S), False)] == 5 and shape[(k(E | S | W), False)] == 5
    assert shape[(N | S, False)] == 4 and shape[(E | W, False)] == 3
    assert shape[(k(W | S), False)] == 5 and shape[(k(E | S), False)] == 4
    assert sum(v for (_, dead), v in shape.items() if dead) == 9 and all(v == 1 for (_, dead), v in shape.items() if dead)
    assert sum(1 for c in deck if c["type"] == "fix" and len(c["tools"]) == 2) == 3
    assert sum(TN.ROLES[10]) == 11 and TN.ROLES[10] == (4, 7)

    # 설정
    s = TN.default_settings()
    assert s == {"rounds": 3, "draw_button": True, "turn_time": 0}
    TN.update_settings(s, {"rounds": "1", "draw_button": False, "turn_time": 60}, 4)
    assert s == {"rounds": 1, "draw_button": False, "turn_time": 60}
    for bad in ({"rounds": 4}, {"turn_time": 45}, {"rounds": "x"}):
        expect_error(lambda: TN.update_settings(s, bad, 4), f"잘못된 설정 허용 {bad}")
    TN.update_settings(s, {"draw_button": 1}, 4)
    assert s["draw_button"] is False, "True가 아닌 값으로 켜짐"
    for n in range(3, 11):
        lb = TN.lobby_view(TN.default_settings(), n)
        assert not lb["errors"] and (lb["spies"], lb["ants"]) == TN.ROLES[n] and lb["hand"] == TN.HAND[n]
        assert sum(TN.ROLES[n]) == n + 1, "역할 카드는 인원보다 한 장 많아야 함"
    assert TN.lobby_view(TN.default_settings(), 2)["errors"] and TN.lobby_view(TN.default_settings(), 11)["errors"]
    expect_error(lambda: TN.create(players(2), TN.default_settings()), "2명 시작")
    expect_error(lambda: TN.create(players(3), {"rounds": 5}), "없는 라운드 수")

    # 시작 상태 · 정보 공개 범위
    for seed in range(40):
        g, _ = tn_game(n=3 + seed % 8, seed=seed)
        assert all(len(h) == TN.HAND[g.n] for h in g.hands.values())
        spies = sum(1 for r in g.roles.values() if r == "spy")
        assert spies <= TN.ROLES[g.n][0] and g.n - spies <= TN.ROLES[g.n][1]
        assert sum(1 for pos in TN.GOALS if g.board[pos]["gold"]) == 1 and len(g.board) == 4
        assert tn_cards_total(g) == TN.DECK_SIZE
        tn_check(g)

    # 굴 놓기: 맞닿는 면 · 개미집과 이어짐 · 판 밖 · 돌리기 · 막힌 굴
    g, clock = tn_game(4, seed=2)
    a, b, c, d = tn_seats(g)
    for p in g.order:
        g.roles[p] = "ant"
    g.roles[d] = "spy"
    ew, ns, corner, dead_ew, ew2 = tn_path(E | W), tn_path(N | S), tn_path(W | S), tn_path(E | W, True), tn_path(E | W)
    g.hands[a] = [ew, ns, corner, dead_ew, ew2, tn_act("scout")]
    assert g.can_place(E | W, 1, 0) and g.can_place(N | S, 0, 1) and g.can_place(N | S, 0, -1) and g.can_place(E | W, -1, 0)
    assert not g.can_place(E | W, 0, 1), "흙과 굴이 맞닿음"
    assert not g.can_place(E | W, 2, 0), "떨어진 곳에 놓임"
    assert not g.can_place(E | W, 0, 0), "이미 있는 칸에 놓임"
    assert not g.can_place(ALL, 0, -5) and not g.can_place(N | S, 0, 5), "판 밖에 놓임"
    assert g.can_place(W | S, 1, 0) and not g.can_place(TN.rot180(W | S), 1, 0)
    v = g.view_for(a)
    assert [1, 0, 0] in v["spots"][corner["id"]] and [1, 0, 1] not in v["spots"][corner["id"]]
    assert [-1, 0, 1] in v["spots"][corner["id"]], "돌려서 놓을 곳이 없음"
    assert g.view_for(b)["spots"] == {}
    expect_error(lambda: g.act(a, "play", {"card": ew["id"], "x": 2, "y": 0}), "떨어진 곳에 놓음")
    expect_error(lambda: g.act(b, "play", {"card": ew["id"], "x": 1, "y": 0}), "남의 차례에 놓음")
    expect_error(lambda: g.act(a, "play", {"card": 99999, "x": 1, "y": 0}), "없는 카드")
    expect_error(lambda: g.act(a, "play", {"card": corner["id"], "x": 1, "y": 0, "rot": 1}), "돌려서 안 맞는데 놓임")
    g.act(a, "play", {"card": dead_ew["id"], "x": 1, "y": 0})
    assert g.board[(1, 0)]["dead"] and g.turn == b and g.draw_wait == a and len(g.hands[a]) == 5
    assert not g.can_place(E | W, 2, 0), "막힌 굴 너머로 이어짐"
    assert g.reached() == {(0, 0)}

    # 뽑기 버튼 규칙
    expect_error(lambda: g.act(b, "draw", {}), "남이 뽑기")
    g.act(a, "draw", {})
    assert len(g.hands[a]) == 6 and g.draw_wait is None
    expect_error(lambda: g.act(a, "draw", {}), "두 번 뽑기")
    g.hands[b] = [tn_path(N | S), tn_act("break", "jaw"), tn_act("fix", "jaw"), tn_act("cavein")]
    g.act(b, "play", {"card": g.hands[b][0]["id"], "x": 0, "y": 1})
    assert g.draw_wait == b and g.turn == c and len(g.hands[b]) == 3
    g.hands[c] = [tn_act("break", "jaw"), tn_act("break", "leg"), tn_act("fix", "jaw", "leg"), tn_act("scout")]
    g.act(c, "play", {"card": g.hands[c][0]["id"], "target": a})              # b는 안 뽑음 → 기회 사라짐
    assert g.lost[b] == 1 and len(g.hands[b]) == 3 and g.draw_wait == c and "안 뽑았어요" in g.log[-2]
    expect_error(lambda: g.act(b, "draw", {}), "놓친 뒤에 뽑기")
    assert g.view_for(a)["lost"][b] == 1 and g.view_for(a)["draw_wait"] == c

    # 다침 · 치료
    assert g.broken[a] == ["jaw"]
    g.act(c, "draw", {})
    g.hands[d] = [tn_act("break", "jaw"), tn_act("fix", "feel"), tn_act("fix", "jaw", "leg"), tn_path(E | W)]
    expect_error(lambda: g.act(d, "play", {"card": g.hands[d][0]["id"], "target": a}), "같은 곳 두 번 다침")
    expect_error(lambda: g.act(d, "play", {"card": g.hands[d][0]["id"], "target": d}), "자기에게 다침")
    expect_error(lambda: g.act(d, "play", {"card": g.hands[d][0]["id"]}), "대상 없이 다침")
    expect_error(lambda: g.act(d, "play", {"card": g.hands[d][1]["id"], "target": a}), "다치지 않은 곳 치료")
    g.act(d, "play", {"card": g.hands[d][0]["id"], "target": b})
    assert g.broken[b] == ["jaw"]
    expect_error(lambda: g.act(a, "play", {"card": ew2["id"], "x": -1, "y": 0}), "다쳤는데 굴을 놓음")
    assert g.view_for(a)["spots"] == {}
    g.hands[a].append(tn_act("fix", "jaw", "leg"))
    g.act(a, "play", {"card": g.hands[a][-1]["id"], "target": a})            # 두 곳 치료 카드 → 다친 턱
    assert g.broken[a] == [] and g.lost[d] == 1
    g.hands[b].append(tn_act("fix", "jaw"))
    g.act(b, "play", {"card": g.hands[b][-1]["id"], "target": b, "tool": "jaw"})
    assert g.broken[b] == []

    # 정찰: 본 사람만 안다
    sc = next(x for x in g.hands[c] if x["type"] == "scout")
    g.act(c, "play", {"card": sc["id"], "goal": 2})
    kind = "gold" if g.board[TN.GOALS[2]]["gold"] else "stone"
    assert g.view_for(c)["peeks"] == {2: kind} and g.view_for(a)["peeks"] == {} and "아래 목표를 몰래" in g.log[-1]

    # 무너뜨리기: 굴만, 개미집·목표는 안 됨
    g.hands[d].append(tn_act("cavein"))
    cv = g.hands[d][-1]
    expect_error(lambda: g.act(d, "play", {"card": cv["id"], "x": 0, "y": 0}), "개미집 무너뜨림")
    expect_error(lambda: g.act(d, "play", {"card": cv["id"], "x": 8, "y": 0}), "목표 무너뜨림")
    expect_error(lambda: g.act(d, "play", {"card": cv["id"], "x": 5, "y": 3}), "빈 칸 무너뜨림")
    g.act(d, "play", {"card": cv["id"], "x": 0, "y": 1})
    assert (0, 1) not in g.board and g.last == {"pid": d, "kind": "cavein", "x": 0, "y": 1}

    # 꿀단지 찾기: 돌덩이는 닿은 쪽에 맞게 돌아가고, 그 굴을 따라 꿀단지에 닿으면 일개미 승리
    g, clock = tn_game(4, rounds=2, seed=5)
    a, b, c, d = tn_seats(g)
    g.roles = {a: "ant", b: "ant", c: "spy", d: "ant"}
    top, mid, low = (g.board[pos] for pos in TN.GOALS)
    top.update(gold=True, exits=ALL)
    mid.update(gold=False, exits=E | S)
    low.update(gold=False, exits=W | N)
    for x in range(1, 7):
        g.board[(x, 0)] = {"kind": "path", "exits": E | W, "dead": False}
    last = tn_path(E | W)
    g.hands[a][0] = last
    g.gold = [1, 1, 2, 3, 1]                    # 위에서부터 1 · 3 · 2 를 뒤집게 된다
    g.act(a, "play", {"card": last["id"], "x": 7, "y": 0})
    assert not mid["hidden"] and mid["exits"] == W | N and g.phase == "play", "돌덩이가 닿은 쪽으로 안 돌아감"
    assert top["hidden"] and low["hidden"]
    vb = g.view_for(b)
    assert {"x": 8, "y": 0, "kind": "goal", "goal": 1, "exits": W | N, "gold": False} in vb["board"]
    g.act(a, "draw", {})
    g.hands[b][0] = tn_path(N | S)
    g.act(b, "play", {"card": g.hands[b][0]["id"], "x": 8, "y": -1})
    assert g.phase == "result" and g.result["team"] == "ant" and g.result["finder"] == b and g.result["gold"] == 0
    # 꿀 카드: 일개미 수(3)만큼 뒤집어 b부터 오른쪽(a → d, 스파이 c는 건너뜀)으로 큰 것부터
    assert g.result["pickers"] == [b, a, d] and g.result["cards"] == {a: [2], b: [3], c: [], d: [1]}
    assert g.result["gain"] == {a: 2, b: 3, c: 0, d: 1} and g.score == {a: 2, b: 3, c: 0, d: 1}
    assert g.gold == [1, 1] and g.view_for(c)["gold_left"] == 2 and "꿀 카드: " in g.log[-1]
    assert g.draw_wait is None and g.turn is None and all(not g.board[pos]["hidden"] for pos in TN.GOALS)
    assert g.view_for(c)["result"]["roles"] == g.roles and g.view_for(c)["next_in"] == TN.RESULT_SECS
    expect_error(lambda: g.act(a, "play", {"card": 1, "x": 1, "y": 1}), "결과 화면에서 카드 냄")
    expect_error(lambda: g.act(b, "skip", {}), "방장 아닌데 건너뜀")
    clock.t += TN.RESULT_SECS
    g.tick()
    assert g.phase == "play" and g.round == 2 and g.turn == c and len(g.board) == 4    # 마지막에 낸 b 다음 사람부터
    assert all(len(h) == TN.HAND[4] for h in g.hands.values()) and g.lost == {p: 0 for p in g.order}

    # 아무도 못 내면 스파이 승리 · 마지막 라운드 → 순위
    g.roles = {a: "spy", b: "ant", c: "spy", d: "ant"}
    g.deck = []
    g.gold = [1, 2, 1, 3, 1]
    for p in g.order:
        g.hands[p] = [tn_act("scout")]
    for p in tn_seats(g):
        g.act(p, "discard", {"card": g.hands[p][0]["id"]})
    assert g.phase == "end" and g.history[-1]["team"] == "spy" and g.history[-1]["gain"] == {a: 3, b: 0, c: 3, d: 0}
    assert g.result["cards"] == {a: [3], b: [], c: [2, 1], d: []} and sorted(g.gold) == [1, 1], "스파이 몫 꿀 카드"
    assert g.score == {a: 5, b: 3, c: 3, d: 1} and g.winners == [a]
    assert [r["place"] for r in g.ranking] == [1, 2, 2, 4] and "승리" in g.reason
    expect_error(lambda: g.act(a, "skip", {"is_host": True}), "끝난 뒤 건너뜀")

    # 스파이가 꿀단지에 닿게 해도 일개미 승리 → 그 스파이 오른쪽 첫 일개미부터 꿀 카드
    g, clock = tn_game(5, rounds=1, seed=6)
    a, b, c, d, e = tn_seats(g)
    g.roles = {a: "ant", b: "ant", c: "spy", d: "ant", e: "spy"}
    for pos in TN.GOALS:
        g.board[pos].update(gold=False, exits=W | N)
    g.board[TN.GOALS[1]].update(gold=True, exits=ALL)
    for x in range(1, 7):
        g.board[(x, 0)] = {"kind": "path", "exits": E | W, "dead": False}
    g.gold = [3, 1, 2]
    seat = c
    while g.turn != seat:
        g.act(g.turn, "discard", {"card": g.hands[g.turn][0]["id"]})
    g.hands[c][0] = tn_path(E | W)
    g.act(c, "play", {"card": g.hands[c][0]["id"], "x": 7, "y": 0})
    assert g.phase == "end" and g.result["team"] == "ant" and g.result["finder"] == c
    assert g.result["pickers"] == [b, a, d] and g.result["cards"] == {a: [2], b: [3], c: [], d: [1], e: []}
    assert "스파이였어요" in " ".join(g.log[-4:])
    assert TN.GOLD_CARDS == 28 and TN.GOLD_TOTAL == 44 and sorted(TN.make_gold(random.Random(1))).count(1) == 16

    # 다른 사람이 모두 손패가 없으면 차례가 돌아오고 대신 뽑아 줌
    g, clock = tn_game(3, rounds=1, seed=9)
    a, b, c = tn_seats(g)
    g.hands[b] = []
    g.hands[c] = []
    g.hands[a] = [tn_act("scout"), tn_act("scout")]
    g.act(a, "discard", {"card": g.hands[a][0]["id"]})
    assert g.turn == a and len(g.hands[a]) == 2 and g.draw_wait is None and g.lost[a] == 0

    # 뽑기 버튼 규칙 끔 → 자동으로 뽑음
    g, clock = tn_game(3, draw_button=False, seed=4)
    a, b, c = tn_seats(g)
    g.act(a, "discard", {"card": g.hands[a][0]["id"]})
    assert len(g.hands[a]) == TN.HAND[3] and g.draw_wait is None and g.turn == b
    expect_error(lambda: g.act(a, "draw", {}), "자동 뽑기인데 또 뽑음")

    # 차례 제한 시간 → 카드 1장 자동으로 버림
    g, clock = tn_game(3, turn_time=30, seed=6)
    a, b, c = tn_seats(g)
    assert g.view_for(a)["turn_left"] == 30
    clock.t += 31
    g.tick()
    assert g.turn == b and len(g.hands[a]) == TN.HAND[3] - 1 and "시간 초과" in g.log[-2] and g.draw_wait == a
    expect_error(lambda: g.act(a, "dance", {}), "없는 행동")
    print("  [개미굴 스파이] 카드 구성 · 설정 · 역할 수 · 굴 놓기(면 맞추기·이어짐·판 밖·돌리기·막힌 굴) · 뽑기 버튼 규칙(놓치면 -1) · "
          "다침·치료 · 정찰 공개 범위 · 무너뜨리기 · 돌덩이 방향 · 꿀단지 승리 점수 · 다음 라운드 · 스파이 승리 · 순위 · "
          "대신 뽑기 · 자동 뽑기 · 시간 초과 확인")


# ===========================================================================
# 뜨거운 감자
# ===========================================================================

def play_potato_game(n, remove, hide, rng):
    clock = FakeClock()
    g = potato.create(players(n), {"remove": remove, "hide": hide, "turn_time": 0}, rng=random.Random(rng.random()), clock=clock)
    total = sum(g.chips.values())
    assert len(g.deck) + 1 + len(g.removed) == 33 and g.card not in g.removed
    while g.phase != "end":
        assert sum(g.chips.values()) + g.pot == total, "얼음 개수가 맞지 않음"
        for p in g.order:
            v = g.view_for(p)
            for q in g.order:
                assert (v["chips"][q] is None) == (hide and q != p), "얼음 숨기기 오류"
            assert v["removed"] is None
        p = g.turn
        if g.chips[p] and rng.random() < 0.65:
            g.act(p, "pass", {})
        else:
            if not g.chips[p] and rng.random() < 0.5:
                expect_error(lambda: g.act(p, "pass", {}), "얼음 없이 넘김")
            g.act(p, "take", {})
            assert g.phase == "end" or g.turn == p, "가져간 사람이 다시 하지 않음"
    assert sum(g.chips.values()) == total and g.pot == 0
    got = sorted(c for cs in g.cards.values() for c in cs)
    assert sorted(got + g.removed) == list(range(3, 36))
    v = g.view_for(g.order[0])
    assert v["removed"] == g.removed and all(x is not None for x in v["chips"].values())
    scores = [r["score"] for r in g.ranking]
    assert scores == sorted(scores) and g.ranking[0]["place"] == 1
    for r in g.ranking:
        assert r["score"] == potato.card_points(g.cards[r["pid"]]) - g.chips[r["pid"]]
    return g


def test_potato_all_setups():
    rng = random.Random(5)
    games = 0
    for n in range(2, 8):
        for remove in potato.REMOVE_OPTIONS:
            for hide in (True, False):
                for _ in range(10):
                    play_potato_game(n, remove, hide, rng)
                    games += 1
    print(f"  [뜨거운 감자] {games}판 (2~7명 × 빼는 감자 3가지 × 얼음 숨기기 on/off) 끝까지 진행 · 얼음·감자 개수 · 점수 확인")


def test_potato_rules():
    assert potato.runs([12, 3, 5, 4, 9, 11]) == [[3, 4, 5], [9], [11, 12]]
    assert potato.card_points([3, 4, 5, 9, 11, 12]) == 3 + 9 + 11 and potato.card_points([]) == 0
    assert [potato.chips_for(n) for n in range(2, 8)] == [11, 11, 11, 11, 9, 7]
    s = potato.default_settings()
    assert s == {"remove": 9, "hide": True, "turn_time": 0}
    potato.update_settings(s, {"remove": "5", "hide": False, "turn_time": 15}, 3)
    assert s == {"remove": 5, "hide": False, "turn_time": 15}
    for bad in ({"remove": 7}, {"turn_time": 20}, {"remove": "x"}):
        expect_error(lambda: potato.update_settings(s, bad, 3), f"잘못된 설정 허용 {bad}")
    lb = potato.lobby_view(potato.default_settings(), 6)
    assert lb == {"remove": 9, "hide": True, "turn_time": 0, "chips": 9, "cards": 24, "errors": []}
    assert potato.lobby_view(s, 1)["errors"] and potato.lobby_view(s, 8)["errors"]
    expect_error(lambda: potato.create(players(1), potato.default_settings()), "1명 시작")
    expect_error(lambda: potato.create(players(3), {"remove": 3}), "없는 설정")

    clock = FakeClock()
    g = potato.create(players(3), {"remove": 9, "hide": True, "turn_time": 15}, rng=random.Random(2), clock=clock)
    i = g.order.index(g.turn)
    a, b, c = g.order[i:] + g.order[:i]
    assert g.chips == {a: 11, b: 11, c: 11} and len(g.deck) == 23 and g.pot == 0
    g.card, g.deck = 20, [30, 21, 19]
    expect_error(lambda: g.act(b, "pass", {}), "남의 차례에 넘김")
    expect_error(lambda: g.act(a, "dance", {}), "없는 행동")
    g.act(a, "pass", {})
    g.act(b, "pass", {})
    assert g.pot == 2 and g.chips[a] == 10 and g.turn == c
    va = g.view_for(a)
    assert va["chips"] == {a: 10, b: None, c: None} and va["score"][b] is None and va["points"][b] == 0
    g.act(c, "take", {})
    assert g.cards[c] == [20] and g.chips[c] == 13 and g.pot == 0 and g.card == 19 and g.turn == c
    assert g.last == {"pid": c, "kind": "take", "card": 20, "pot": 2}
    g.act(c, "take", {})
    assert g.cards[c] == [19, 20] and potato.card_points(g.cards[c]) == 19 and g.score(c) == 19 - 13
    g.chips[a] = 0
    g.act(c, "pass", {})
    expect_error(lambda: g.act(a, "pass", {}), "얼음 없이 넘김")
    clock.t += 16                                       # 시간 초과: 얼음이 없으면 가져감
    g.tick()
    assert g.cards[a] == [21] and g.chips[a] == 1 and g.turn == a and "시간 초과" in g.log[-2]
    clock.t += 16                                       # 얼음이 있으면 넘김
    g.tick()
    assert g.chips[a] == 0 and g.pot == 1 and g.turn == b
    g.act(b, "take", {})                                # 마지막 감자 → 끝
    assert g.phase == "end" and g.card is None and g.turn is None
    assert {r["pid"]: r["score"] for r in g.ranking} == {a: 21, b: 30 - 11, c: 19 - 12}
    assert [r["pid"] for r in g.ranking] == [c, b, a] and g.winners == [c]
    assert g.view_for(a)["chips"][b] == 11 and g.view_for(a)["removed"] == g.removed
    expect_error(lambda: g.act(c, "take", {}), "끝난 뒤 가져감")

    g = potato.create(players(2), {"remove": 5, "hide": False, "turn_time": 0}, rng=random.Random(3))
    p, q = g.order
    g.cards = {p: [10], q: [10]}
    g.chips = {p: 3, q: 3}
    g.deck = []
    g.turn = p
    g.act(p, "take", {})
    assert g.phase == "end"
    g2 = potato.create(players(2), {"remove": 5, "hide": False, "turn_time": 0}, rng=random.Random(3))
    g2.cards = {p: [7], q: [5]}
    g2.chips = {p: 0, q: 0}
    g2.card, g2.deck, g2.pot = 6, [], 2
    g2.turn = q
    g2.act(q, "take", {})                               # 5·6 줄줄이 → 5점, 얼음 2
    assert g2.ranking[0] == {"pid": q, "place": 1, "score": 3, "points": 5, "chips": 2}
    g3 = potato.create(players(3), {"remove": 5, "hide": True, "turn_time": 0}, rng=random.Random(3))
    x, y, z = g3.order
    g3.cards = {x: [10], y: [12], z: []}
    g3.chips = {x: 1, y: 3, z: 1}
    g3.card, g3.deck, g3.pot = 9, [], 0
    g3.turn = z
    g3.act(z, "take", {})                               # z 9−1=8 · x 10−1=9 · y 12−3=9 → x·y 공동 2위
    assert [(r["pid"], r["place"]) for r in g3.ranking] == [(z, 1), (x, 2), (y, 2)] and g3.winners == [z]
    print("  [뜨거운 감자] 줄줄이 묶기 · 얼음 수 · 설정 · 넘기기·가져가기 · 얼음 숨기기 · 얼음 없으면 못 넘김 · "
          "시간 초과 · 끝·점수·공동 순위 확인")


# ===========================================================================
# 뻥튀기 장수
# ===========================================================================

def card(i, s, n):
    return {"id": i, "s": s, "n": n}


def play_puffed_game(n, length, doubt_time, turn_time, rng):
    clock = FakeClock()
    g = puffed.create(players(n), {"length": length, "doubt_time": doubt_time, "turn_time": turn_time},
                      rng=random.Random(rng.random()), clock=clock)
    start = len(g.deck)
    assert start == puffed.draw_limit(n, length) and all(len(h) == 6 for h in g.hands.values())
    total = start + 6 * n
    turns = 0
    while g.phase != "end":
        turns += 1
        assert turns < 5000, "끝나지 않음"
        assert len(g.deck) + sum(map(len, g.hands.values())) + len(g.stack) + sum(g.won.values()) == total, "카드 수가 맞지 않음"
        ids = [c["id"] for h in g.hands.values() for c in h] + [c["id"] for c in g.deck] + [t["card"]["id"] for t in g.stack]
        assert len(ids) == len(set(ids)), "같은 카드가 두 곳에 있음"
        top = g.stack[-1] if g.stack else None
        for p in g.order:
            v = g.view_for(p)
            assert v["hand"] == g.hands[p]
            assert all(set(t) == {"pid", "s", "n", "seq"} for t in v["stack"]), "엎어 놓은 카드가 보임"
            assert (v["my_top"] is not None) == bool(top and top["pid"] == p)
        if g.phase == "reveal":
            clock.t += puffed.REVEAL_TIME + 0.1
            g.tick()
            assert g.phase == "play" and not g.stack and g.turn == g.result["loser"]
            continue
        if top:
            q = rng.choice([p for p in g.order if p != top["pid"]])
            if g.view_for(q)["can_doubt"] and rng.random() < 0.18:
                trait = rng.choice("ns")
                won, pile = dict(g.won), len(g.stack)
                true = puffed.matches(top["card"], trait, top[trait])
                g.act(q, "doubt", {"trait": trait, "seq": top["seq"]})
                assert g.result["honest"] == true and g.result["winner"] == (top["pid"] if true else q)
                assert g.won[g.result["winner"]] == won[g.result["winner"]] + pile
                continue
        if g.phase == "last":
            if rng.random() < 0.3:
                clock.t += puffed.LAST_WAIT + 0.1
                g.tick()
            else:
                q = next(p for p in g.order if p != top["pid"] and p not in g.trusted)
                g.act(q, "trust", {"seq": top["seq"]})
            continue
        p = g.turn
        if rng.random() < 0.2:
            if turn_time and rng.random() < 0.5:
                clock.t += turn_time + doubt_time + 0.1
                g.tick()
            else:
                g.act(p, "pass", {})
            continue
        lg = g.legal()
        move = {"card": rng.choice(g.hands[p])["id"], "s": rng.choice(lg["suits"]), "n": rng.choice(lg["nums"])}
        if g.open_at is not None and clock.t < g.open_at:
            expect_error(lambda: g.act(p, "play", move), "의심할 시간에 덮음")
            clock.t = g.open_at
        g.act(p, "play", move)
    assert g.ranking[0]["place"] == 1 and not (max(g.trophies.values()) >= 2) == (not g.instant)
    if not g.instant:
        assert [r["score"] for r in g.ranking] == sorted((r["score"] for r in g.ranking), reverse=True)
        assert sum(g.trophies.values()) == 3 or not g.deck
    for r in g.ranking:
        assert r["score"] == g.won[r["pid"]] + 10 * g.trophies[r["pid"]] - len(g.hands[r["pid"]])
    return g


def test_puffed_all_setups():
    rng = random.Random(8)
    games, ends = 0, {"deck": 0, "two": 0, "three": 0}
    for n in range(2, 7):
        for length in puffed.LENGTHS:
            for doubt_time in (0, 3):
                for turn_time in (0, 20):
                    for _ in range(10):
                        g = play_puffed_game(n, length, doubt_time, turn_time, rng)
                        games += 1
                        ends["two" if g.instant else "deck" if not g.deck else "three"] += 1
    assert all(ends.values()), f"나오지 않은 끝 조건이 있음 {ends}"
    print(f"  [뻥튀기 장수] {games}판 (2~6명 × 길이 3 × 의심할 시간 × 차례 시간) 끝까지 진행 · 카드 수 · 비밀 유지 · 점수 확인 "
          f"(장사 끝 {ends['deck']} · 황금 2개 {ends['two']} · 황금 3개 소진 {ends['three']})")


def test_puffed_rules():
    deck = puffed.make_deck()
    assert len(deck) == 100 and len({c["id"] for c in deck}) == 100
    assert all(sum(1 for c in deck if (c["s"], c["n"]) == (s, n)) == 3 for s in range(3) for n in range(1, 11))
    assert sum(c["n"] == "*" for c in deck) == 5 and sum(c["s"] == "*" for c in deck) == 5
    assert all(puffed.draw_limit(n, k) <= 100 - 6 * n for n in range(2, 7) for k in puffed.LENGTHS)
    wn, ws, c7 = card(1, None, "*"), card(2, "*", None), card(3, 0, 7)
    assert puffed.matches(wn, "n", 4) and not puffed.matches(wn, "s", 0)        # 숫자 만능
    assert puffed.matches(ws, "s", 2) and not puffed.matches(ws, "n", 4)        # 재료 만능
    assert puffed.matches(c7, "n", 7) and puffed.matches(c7, "s", 0) and not puffed.matches(c7, "s", 1)
    s = puffed.default_settings()
    assert s == {"length": "normal", "doubt_time": 3, "turn_time": 0}
    puffed.update_settings(s, {"length": "short", "doubt_time": "5", "turn_time": 40}, 3)
    assert s == {"length": "short", "doubt_time": 5, "turn_time": 40}
    for bad in ({"length": "x"}, {"length": []}, {"doubt_time": 4}, {"turn_time": "x"}):
        expect_error(lambda: puffed.update_settings(s, bad, 3), f"잘못된 설정 허용 {bad}")
    assert puffed.lobby_view(s, 1)["errors"] and puffed.lobby_view(s, 7)["errors"] and not puffed.lobby_view(s, 4)["errors"]
    expect_error(lambda: puffed.create(players(1), puffed.default_settings()), "1명 시작")
    expect_error(lambda: puffed.create(players(3), {"doubt_time": 2}), "없는 설정")

    def new(n=3, **kw):
        clock = FakeClock()
        g = puffed.create(players(n), {"length": "normal", "doubt_time": 3, "turn_time": 0, **kw}, rng=random.Random(4), clock=clock)
        i = g.order.index(g.turn)
        return g, clock, g.order[i:] + g.order[:i]

    # 부르기 순서, 의심할 시간, 남의 차례
    g, clock, (a, b, c) = new()
    g.hands[a] = [card(901, 0, 2), card(902, 1, 9), card(903, 2, 5)]
    g.hands[b] = [card(911, 0, 10), card(912, 1, 3)]
    g.hands[c] = [card(921, 2, 1), card(922, None, "*")]
    assert g.legal() == {"suits": [0, 1, 2], "nums": [1, 2, 3]}
    for bad in ({"card": 901, "s": 0, "n": 4}, {"card": 901, "s": 3, "n": 1}, {"card": 911, "s": 0, "n": 1},
                {"card": 901, "s": 0}, {"card": 901, "s": 0, "n": True}, {"card": 901, "s": [0], "n": 1}):
        expect_error(lambda: g.act(a, "play", bad), f"잘못된 내기 {bad}")
    expect_error(lambda: g.act(b, "play", {"card": 911, "s": 0, "n": 1}), "남의 차례에 냄")
    expect_error(lambda: g.act(b, "doubt", {"trait": "n", "seq": 0}), "빈 더미 의심")
    g.act(a, "play", {"card": 902, "s": 0, "n": 2})                # 쌀 9 를 '옥수수 2'로 거짓말
    assert g.turn == b and g.legal() == {"suits": [0], "nums": list(range(3, 11))}
    assert g.view_for(a)["my_top"]["id"] == 902 and g.view_for(b)["my_top"] is None and "쌀" not in g.log[-1]
    assert g.view_for(b)["open_in"] == 3 and not g.view_for(a)["can_doubt"] and g.view_for(c)["can_doubt"]
    expect_error(lambda: g.act(b, "play", {"card": 911, "s": 0, "n": 10}), "의심할 시간에 덮음")
    expect_error(lambda: g.act(a, "doubt", {"trait": "n", "seq": 1}), "자기 카드 의심")
    expect_error(lambda: g.act(c, "doubt", {"seq": 1}), "무엇을 의심하는지 안 고름")
    expect_error(lambda: g.act(c, "trust", {"seq": 1}), "마지막 카드가 아닌데 믿기")
    clock.t += 3
    expect_error(lambda: g.act(b, "play", {"card": 911, "s": 1, "n": 10}), "다른 재료로 부름")
    g.act(b, "play", {"card": 911, "s": 0, "n": 10})
    expect_error(lambda: g.act(c, "doubt", {"trait": "n", "seq": 1}), "이미 덮인 카드 의심")
    assert g.legal() == {"suits": [0], "nums": [1, 2, 3]}           # 10 다음에는 다시 1~3
    # 쉬어도 맨 위 카드는 계속 의심 가능, 쉬는 건 바로 가능
    before = len(g.deck)
    g.act(c, "pass", {})
    assert len(g.hands[c]) == 3 and len(g.deck) == before - 1 and g.turn == a and g.view_for(c)["can_doubt"]
    g.act(c, "doubt", {"trait": "n", "seq": 2})                     # 진짜 10 → 의심한 c가 짐
    r = g.result
    assert r["honest"] and r["winner"] == b and r["loser"] == c and r["pile"] == 2 and g.won[b] == 2
    assert len(g.hands[c]) == 5 and g.phase == "reveal" and g.turn == c and g.view_for(a)["result"]["card"]["id"] == 911
    expect_error(lambda: g.act(a, "doubt", {"trait": "n", "seq": 2}), "이미 끝난 의심")
    expect_error(lambda: g.act(a, "skip", {"is_host": False}), "방장 아닌데 넘김")
    g.act(a, "skip", {"is_host": True})
    assert g.phase == "play" and g.turn == c and g.legal()["nums"] == [1, 2, 3]

    # 뻥을 잡음: 고른 특징만 확인, 낸 사람이 2장 뽑고 다시 시작
    g.act(c, "play", {"card": 921, "s": 1, "n": 1})                 # 땅콩 1 을 '쌀 1'로
    g.act(a, "doubt", {"trait": "s", "seq": 3})                     # 차례인 사람도 의심 가능
    assert not g.result["honest"] and g.won[a] == 1 and g.turn == c and len(g.hands[c]) == 6
    g.act(a, "skip", {"is_host": True})
    g.act(c, "play", {"card": 922, "s": 1, "n": 3})                 # 숫자 만능: 숫자를 의심하면 진짜
    g.act(b, "doubt", {"trait": "n", "seq": 4})
    assert g.result["honest"] and g.won[c] == 1 and g.turn == b

    # 마지막 카드: 모두 믿으면 황금 뻥튀기 + 6장, 더미는 이어짐
    g, clock, (a, b, c) = new()
    g.hands[a] = [card(901, 0, 9)]
    g.act(a, "play", {"card": 901, "s": 2, "n": 3})
    assert g.phase == "last" and g.turn is None
    expect_error(lambda: g.act(b, "play", {"card": g.hands[b][0]["id"], "s": 2, "n": 4}), "대답 전에 덮음")
    expect_error(lambda: g.act(b, "pass", {}), "대답 전에 쉼")
    g.act(b, "trust", {"seq": 1})
    expect_error(lambda: g.act(b, "doubt", {"trait": "n", "seq": 1}), "믿은 뒤 의심")
    assert g.phase == "last" and g.trusted == [b] and not g.view_for(b)["can_doubt"]
    g.act(c, "trust", {"seq": 1})
    assert g.trophies[a] == 1 and len(g.hands[a]) == 6 and g.phase == "play" and g.turn == b and len(g.stack) == 1
    assert g.legal()["suits"] == [2] and g.score(a) == 10 - 6
    # 마지막 카드를 의심했는데 진짜 → 더미 + 황금 뻥튀기, 두 번째면 바로 승리
    g.turn, g.hands[a], g.open_at = a, [card(905, 2, 8)], None
    g.won[b] = 50
    g.act(a, "play", {"card": 905, "s": 2, "n": 8})
    g.act(c, "doubt", {"trait": "n", "seq": 2})
    assert g.phase == "end" and g.instant and g.winners == [a] and g.trophies[a] == 2 and g.won[a] == 2
    assert [r["pid"] for r in g.ranking] == [a, b, c] and g.ranking[0]["score"] == 22 and len(g.hands[c]) == 8
    expect_error(lambda: g.act(b, "pass", {}), "끝난 뒤 행동")

    # 마지막 카드가 뻥이면 황금 뻥튀기 없이 2장 뽑고 계속 / 시간이 지나면 믿은 것으로
    g, clock, (a, b, c) = new()
    g.hands[a] = [card(901, 0, 9)]
    g.act(a, "play", {"card": 901, "s": 2, "n": 3})
    g.act(b, "doubt", {"trait": "s", "seq": 1})
    assert g.trophies[a] == 0 and len(g.hands[a]) == 2 and g.turn == a and g.won[b] == 1 and not g.result["trophy"]
    clock.t += puffed.REVEAL_TIME
    g.tick()
    g.hands[a] = [card(902, 0, 1)]
    g.trophies[b] = g.trophies[c] = 1
    g.act(a, "play", {"card": 902, "s": 0, "n": 1})
    clock.t += puffed.LAST_WAIT
    g.tick()                                                         # 세 번째 황금 뻥튀기 → 끝
    assert g.phase == "end" and not g.instant and g.trophies[a] == 1 and g.winners == [a]   # a 10 · b 11−6 · c 10−6

    # '장사 끝': 뽑을 카드가 떨어지면 바로 끝. 동점이면 공동 승리
    g, clock, (a, b) = new(2, turn_time=20)
    g.deck = g.deck[:2]
    clock.t += 20
    g.tick()                                                         # 시간 초과 → 쉬기
    assert "시간 초과" in g.log[-2] and len(g.hands[a]) == 7 and g.turn == b
    g.act(b, "pass", {})
    assert g.phase == "end" and g.winners == sorted([a, b], key=g.order.index) and g.ranking[1]["place"] == 1
    g, clock, (a, b) = new(2)
    g.deck = g.deck[:1]
    g.act(a, "play", {"card": g.hands[a][0]["id"], "s": 0, "n": 1})
    g.act(b, "doubt", {"trait": "n", "seq": 1})
    assert g.phase == "end" and g.result["drawn"] == 1 and sum(g.won.values()) == 1 and "장사 끝" in g.view_for(a)["why"]
    print("  [뻥튀기 장수] 카드 100장 · 만능 · 설정 · 부르기 순서 · 의심할 시간 · 숫자/재료 의심 · 쉬기 · 덮인 카드 · "
          "마지막 카드 · 황금 뻥튀기 · 장사 끝 · 동점 확인")


# ===========================================================================
# 보물 지도
# ===========================================================================

def treasure_layout(g, first="red", words=None):
    """판을 정해 둔다: 0~8 먼저 팀 보물 · 9~16 나중 팀 보물 · 17~23 빈 땅 · 24 해골."""
    second = treasure.other(first)
    g.first = first
    g.board = list(words or []) + [f"W{i}" for i in range(len(words or []), 25)]
    g.key = [first] * 9 + [second] * 8 + ["sand"] * 7 + ["skull"]
    g.open = [False] * 25
    g.need = {first: 9, second: 8}
    g.turns = 0
    g._start_clue(first)


def treasure_new(n, layout=None, turn_time=0, coop=False):
    """n명 게임을 만들고 팀을 정해 시작한다.
    대결: p0 붉은 선장 · p1 붉은 선원 · p2 푸른 선장 · p3 푸른 선원 (그 뒤는 번갈아 선원). 협동: 모두 붉은 팀, p0 선장."""
    clock = FakeClock()
    g = treasure.create(players(n), {"turn_time": turn_time}, rng=random.Random(5), clock=clock)
    for i, p in enumerate(g.order):
        t = "red" if coop or i in (0, 1) or (i >= 4 and i % 2 == 0) else "blue"
        g.act(p, "pick", {"team": t, "role": "captain" if i == 0 or (i == 2 and not coop) else "crew"})
    g.act("p0", "begin", {"is_host": True})
    treasure_layout(g, "red", layout)
    return g, clock


def play_treasure_game(n, turn_time, rng):
    clock = FakeClock()
    g = treasure.create(players(n), {"turn_time": turn_time}, rng=random.Random(rng.random()), clock=clock)
    for _ in range(rng.randint(0, 8)):                                   # 각자 마음대로 팀 고르기
        g.act(rng.choice(g.order), "pick", {"team": rng.choice(treasure.TEAMS), "role": rng.choice(treasure.ROLES)})
    if g.setup_errors():
        expect_error(lambda: g.act(g.order[0], "begin", {"is_host": True}), "팀 구성이 잘못됐는데 시작")
        g.act(g.order[0], "shuffle", {"is_host": True})
    assert not g.setup_errors(), g.setup_errors()
    g.act(g.order[0], "begin", {"is_host": True})
    assert g.mode == ("versus" if len({g.team[p] for p in g.order}) == 2 else "coop")
    assert sorted(g.key) == sorted([g.first] * 9 + [treasure.other(g.first)] * 8 + ["sand"] * 7 + ["skull"])
    assert len(set(g.board)) == 25
    steps = 0
    while g.phase != "end":
        steps += 1
        assert steps < 1000, "끝나지 않음"
        for p in g.order:
            v = g.view_for(p)
            json.dumps(v)
            assert (v["key"] is not None) == (g.role[p] == "captain"), "선장이 아닌데 지도가 보임"
            assert all(c["open"] == (g.key[i] if g.open[i] else None) for i, c in enumerate(v["board"]))
        assert all(g.left_of(t) > 0 for t in treasure.TEAMS)
        t = g.turn_team
        cap = g.captain(g.first if g.phase == "cover" else t)
        crew = [p for p in g.order if g.team[p] == t and g.role[p] == "crew"]
        if turn_time and rng.random() < 0.05:
            before = (g.phase, g.turn_team)
            clock.t += turn_time
            g.tick()
            assert (g.phase, g.turn_team) != before or g.mode == "coop"
            continue
        if g.phase == "clue":
            for p in crew + [q for q in g.order if g.team[q] != t]:
                expect_error(lambda: g.act(p, "clue", {"word": "모험", "num": 1}), "선장이 아닌데 힌트")
            g.act(cap, "clue", {"word": f"힌트{rng.randint(0, 99)}", "num": rng.choice([0, 1, 2, 3, "inf", "2"])})
            assert g.phase == "guess"
        elif g.phase == "guess":
            expect_error(lambda: g.act(cap, "dig", {"idx": g.open.index(False)}), "선장이 팜")
            p = rng.choice(crew)
            if g.dug and rng.random() < 0.25:
                g.act(p, "stop", {})
                assert g.phase in ("clue", "cover") and (g.turn_team != t or g.mode == "coop")
                continue
            closed = [i for i in range(25) if not g.open[i]]
            own = [i for i in closed if g.key[i] == t]
            i = rng.choice(own) if own and rng.random() < 0.6 else rng.choice(closed)
            left, kind = g.left, g.key[i]
            if rng.random() < 0.3:
                g.act(p, "mark", {"idx": i})
                assert g.view_for(g.order[0])["marks"][p] == i
            g.act(p, "dig", {"idx": i})
            assert g.open[i] and g.marks.get(p) != i
            if g.phase == "end":
                continue
            if kind == t and (left is None or left > 1):
                assert g.phase == "guess" and g.left == (None if left is None else left - 1)
            else:
                assert g.phase in ("clue", "cover"), "틀렸거나 다 팠는데 차례가 안 끝남"
        elif g.phase == "cover":
            ai = treasure.other(g.first)
            g.act(cap, "cover", {"idx": rng.choice([i for i in range(25) if not g.open[i] and g.key[i] == ai])})
    if "해골" in g.why:
        skull_team = next(c["team"] for c in reversed(g.clues) if c["digs"] and c["digs"][-1]["kind"] == "skull")
        assert g.winner == treasure.other(skull_team)
    else:
        assert g.left_of(g.winner) == 0
    assert g.winners == [p for p in g.order if g.team[p] == g.winner]
    assert all(g.view_for(p)["key"] == g.key for p in g.order), "끝난 뒤 지도가 공개되지 않음"
    return g


def test_treasure_all_setups():
    rng = random.Random(9)
    games, ends = 0, collections.Counter()
    for n in range(2, 13):
        for turn_time in (0, 60):
            for _ in range(30):
                g = play_treasure_game(n, turn_time, rng)
                games += 1
                won = g.mode == "versus" or g.winner == g.first
                ends[(g.mode, "skull" if "해골" in g.why else "win" if won else "lose")] += 1
    for k in (("versus", "win"), ("versus", "skull"), ("coop", "win"), ("coop", "lose"), ("coop", "skull")):
        assert ends[k], f"나오지 않은 끝: {k} {dict(ends)}"
    print(f"  [보물 지도] {games}판 (2~12명 × 팀 고르기 무작위 × 차례 시간) 끝까지 진행 · 지도 비밀 · 파기 횟수 · 끝 조건 확인 "
          f"(대결 {ends[('versus', 'win')]}+해골 {ends[('versus', 'skull')]} · 협동 승 {ends[('coop', 'win')]}"
          f"/패 {ends[('coop', 'lose')] + ends[('coop', 'skull')]})")


def test_treasure_rules():
    assert len(TREASURE_WORDS) >= 400 and len(set(TREASURE_WORDS)) == len(TREASURE_WORDS), "낱말이 적거나 겹침"
    assert all(1 <= len(w) <= 4 and w.strip() == w and not any(c.isspace() or c.isdigit() for c in w) for w in TREASURE_WORDS)
    s = treasure.default_settings()
    assert s == {"turn_time": 0}
    treasure.update_settings(s, {"turn_time": "90"}, 4)
    assert s == {"turn_time": 90}
    for bad in ({"turn_time": 30}, {"turn_time": "x"}, {"turn_time": None}):
        expect_error(lambda: treasure.update_settings(s, bad, 4), f"잘못된 설정 허용 {bad}")
    assert treasure.lobby_view(s, 1)["errors"] and treasure.lobby_view(s, 13)["errors"]
    assert all(not treasure.lobby_view(s, n)["errors"] for n in range(2, 13))
    expect_error(lambda: treasure.create(players(1), treasure.default_settings()), "1명 시작")
    expect_error(lambda: treasure.create(players(4), {"turn_time": 7}), "없는 설정")

    # --- 팀 정하기: 기본은 무작위, 각자 고르기, 선장 바꾸기, 방장만 시작 ---
    mem = treasure.default_settings()
    g = treasure.create(players(5), mem, rng=random.Random(1))
    assert g.phase == "team" and not g.setup_errors() and g.view_for("p0")["board"] is None
    assert sorted(len(g._members(t)) for t in treasure.TEAMS) == [2, 3] and all(g.captain(t) for t in treasure.TEAMS)
    assert treasure.create(players(3), {}, rng=random.Random(1)).team == {"p0": "red", "p1": "red", "p2": "red"}
    for p in g.order:
        g.act(p, "pick", {"team": "red" if p in ("p0", "p1", "p4") else "blue", "role": "crew"})
    assert any("선장" in e for e in g.setup_errors())
    expect_error(lambda: g.act("p0", "begin", {"is_host": True}), "선장 없이 시작")
    g.act("p0", "pick", {"team": "red", "role": "captain"})
    g.act("p2", "pick", {"team": "blue", "role": "captain"})
    assert not g.setup_errors()
    g.act("p3", "pick", {"team": "red", "role": "crew"})                  # 푸른 팀에 선장만 남음
    assert any("선원" in e for e in g.setup_errors())
    g.act("p3", "pick", {"team": "blue", "role": "crew"})
    g.act("p1", "pick", {"team": "red", "role": "captain"})               # 선장을 빼앗으면 원래 선장은 선원
    assert g.role["p1"] == "captain" and g.role["p0"] == "crew"
    g.act("p0", "pick", {"team": "red", "role": "captain"})
    for bad in ({"team": "green", "role": "crew"}, {"team": "red", "role": "king"}, {}):
        expect_error(lambda: g.act("p1", "pick", bad), f"잘못된 팀 고르기 {bad}")
    expect_error(lambda: g.act("p1", "begin", {"is_host": False}), "방장 아닌데 시작")
    expect_error(lambda: g.act("p1", "shuffle", {"is_host": False}), "방장 아닌데 섞기")
    g.act("p0", "begin", {"is_host": True})
    assert g.phase == "clue" and g.mode == "versus" and g.turn_team == g.first
    assert g.view_for("p1")["left"] == {g.first: 9, treasure.other(g.first): 8} and len(g.view_for("p1")["board"]) == 25
    assert mem["teams"] == {"p0": ["red", "captain"], "p1": ["red", "crew"], "p2": ["blue", "captain"],
                            "p3": ["blue", "crew"], "p4": ["red", "crew"]}
    assert "teams" not in treasure.lobby_view(mem, 5)
    expect_error(lambda: g.act("p1", "pick", {"team": "blue", "role": "crew"}), "시작 뒤 팀 바꾸기")
    g2 = treasure.create(players(5), mem, rng=random.Random(2))           # 다음 판은 지난 팀 그대로
    assert {p: [g2.team[p], g2.role[p]] for p in g2.order} == mem["teams"]
    g3 = treasure.create(players(6), mem, rng=random.Random(2))           # 새로 온 사람은 적은 팀 선원으로
    assert g3.team["p5"] == "blue" and g3.role["p5"] == "crew" and not g3.setup_errors()

    # --- 힌트: 이번 차례 선장만, 한 단어, 판 낱말과 겹치지 않게, 숫자 0~9·∞ ---
    g, clock = treasure_new(4, ["바다", "눈", "고양이"])                    # p0·p2 선장, p1·p3 선원, 붉은 팀 먼저
    assert g.view_for("p1")["key"] is None and g.view_for("p0")["key"] == g.key and g.view_for("p2")["key"] == g.key
    assert g.view_for("p1")["board"][0] == {"w": "바다", "open": None}
    expect_error(lambda: g.act("p1", "clue", {"word": "물", "num": 1}), "선원이 힌트")
    expect_error(lambda: g.act("p2", "clue", {"word": "물", "num": 1}), "남의 차례에 힌트")
    expect_error(lambda: g.act("p1", "dig", {"idx": 0}), "힌트 전에 팜")
    for bad in ({"word": "", "num": 1}, {"word": "  ", "num": 1}, {"word": "푸른 물", "num": 1}, {"word": "가" * 13, "num": 1},
                {"word": "123", "num": 1}, {"word": "바다", "num": 1}, {"word": "푸른바다", "num": 1}, {"word": "고양", "num": 1},
                {"word": "눈", "num": 1}, {"word": "물", "num": 10}, {"word": "물", "num": -1}, {"word": "물", "num": True},
                {"word": "물", "num": "x"}, {"word": "물"}, {"word": ["물"], "num": 1}):
        expect_error(lambda: g.act("p0", "clue", bad), f"잘못된 힌트 허용 {bad}")
    assert g.clash("눈사람") is None and g.clash("바닷가") is None and g.clash("BADA") is None
    g.act("p0", "clue", {"word": " 바닷가 ", "num": "2"})
    v = g.view_for("p3")
    assert g.phase == "guess" and v["clue"] == {"word": "바닷가", "num": 2} and v["guesses_left"] == 3 and "바닷가" in g.log[-1]

    # --- 파기: 선원만, 이름표, N+1번, 빈 땅·상대 보물은 차례 끝 ---
    expect_error(lambda: g.act("p0", "dig", {"idx": 3}), "선장이 팜")
    expect_error(lambda: g.act("p3", "dig", {"idx": 3}), "상대 팀이 팜")
    expect_error(lambda: g.act("p1", "stop", {}), "한 번도 안 파고 멈춤")
    for bad in ({"idx": 25}, {"idx": "3"}, {"idx": True}, {}):
        expect_error(lambda: g.act("p1", "dig", bad), f"잘못된 칸 {bad}")
    g.act("p1", "mark", {"idx": 3})
    assert g.view_for("p2")["marks"] == {"p1": 3}
    g.act("p1", "mark", {"idx": None})
    assert g.marks == {}
    g.act("p1", "mark", {"idx": 4})
    expect_error(lambda: g.act("p3", "mark", {"idx": 4}), "상대 팀이 이름표")
    g.act("p1", "dig", {"idx": 3})
    assert g.phase == "guess" and g.left == 2 and g.marks == {"p1": 4} and g.left_of("red") == 8
    expect_error(lambda: g.act("p1", "dig", {"idx": 3}), "판 곳을 또 팜")
    g.act("p1", "dig", {"idx": 4})
    assert g.marks == {}
    g.act("p1", "dig", {"idx": 5})                                         # 2 → 3번째에서 끝
    assert g.phase == "clue" and g.turn_team == "blue" and len(g.clues[0]["digs"]) == 3
    assert g.view_for("p3")["clues"][0]["digs"][0] == {"idx": 3, "w": "W3", "kind": "red", "by": "p1"}
    g.act("p2", "clue", {"word": "물결", "num": 0})                        # 0 → 제한 없음
    assert g.left is None
    g.act("p3", "dig", {"idx": 9})
    assert g.phase == "guess" and g.left_of("blue") == 7
    g.act("p3", "dig", {"idx": 17})                                        # 빈 땅
    assert g.phase == "clue" and g.turn_team == "red"
    g.act("p0", "clue", {"word": "산", "num": "inf"})
    assert g.left is None and g.view_for("p1")["clue"]["num"] is None
    g.act("p1", "dig", {"idx": 10})                                        # 상대 보물: 상대 것으로, 차례 끝
    assert g.phase == "clue" and g.turn_team == "blue" and g.left_of("blue") == 6
    g.act("p2", "clue", {"word": "숲", "num": 1})
    g.act("p3", "dig", {"idx": 11})
    g.act("p3", "stop", {})
    assert g.phase == "clue" and g.turn_team == "red"

    # --- 끝: 해골 · 우리 보물 다 찾기 · 상대가 우리 마지막 보물을 파 줌 ---
    g, clock = treasure_new(4)
    g.act("p0", "clue", {"word": "물", "num": 1})
    g.act("p1", "dig", {"idx": 24})
    assert g.phase == "end" and g.winner == "blue" and g.winners == ["p2", "p3"] and "해골" in g.why
    assert g.view_for("p1")["key"] == g.key and g.view_for("p3")["reason"] == "푸른 해적단 승리!"
    expect_error(lambda: g.act("p0", "clue", {"word": "물", "num": 1}), "끝난 뒤 행동")
    g, clock = treasure_new(4)
    for i in range(8):
        g.open[i] = True
    g.act("p0", "clue", {"word": "물", "num": 1})
    g.act("p1", "dig", {"idx": 8})
    assert g.phase == "end" and g.winner == "red" and "모두 찾았" in g.why
    g, clock = treasure_new(4)
    for i in range(9, 16):
        g.open[i] = True
    g.act("p0", "clue", {"word": "물", "num": 1})
    g.act("p1", "dig", {"idx": 16})
    assert g.phase == "end" and g.winner == "blue" and "실수로" in g.why

    # --- 시간: 힌트·파기 시간이 지나면 차례가 넘어감, 방장 넘기기 ---
    g, clock = treasure_new(4, turn_time=60)
    assert g.view_for("p1")["turn_left"] == 60
    clock.t += 59
    g.tick()
    assert g.phase == "clue" and g.turn_team == "red"
    clock.t += 1
    g.tick()
    assert g.phase == "clue" and g.turn_team == "blue" and "시간" in g.log[-1]
    g.act("p2", "clue", {"word": "물", "num": 2})
    clock.t += 60
    g.tick()                                                               # 한 번도 안 팠어도 차례 끝
    assert g.phase == "clue" and g.turn_team == "red"
    expect_error(lambda: g.act("p1", "skip", {"is_host": False}), "방장 아닌데 넘김")
    g.act("p0", "skip", {"is_host": True})
    assert g.turn_team == "blue" and "방장" in g.log[-1]

    # --- 협동 모드: 차례가 끝나면 선장이 상대 보물을 치움 ---
    g, clock = treasure_new(3, coop=True, turn_time=60)
    assert g.mode == "coop" and g.need == {"red": 9, "blue": 8}
    g.act("p0", "clue", {"word": "물", "num": 1})
    g.act("p1", "dig", {"idx": 17})                                        # 빈 땅 → 상대 차례
    assert g.phase == "cover" and g.turn_team == "red" and g.view_for("p0")["turn_left"] == 60
    expect_error(lambda: g.act("p1", "cover", {"idx": 9}), "선원이 치움")
    expect_error(lambda: g.act("p0", "cover", {"idx": 0}), "우리 보물을 치움")
    expect_error(lambda: g.act("p0", "cover", {"idx": 17}), "판 곳을 치움")
    g.act("p0", "cover", {"idx": 9})
    assert g.phase == "clue" and g.open[9] and g.left_of("blue") == 7 and g.turns == 2
    g.act("p0", "clue", {"word": "물", "num": 1})
    g.act("p2", "dig", {"idx": 0})
    g.act("p2", "stop", {})
    clock.t += 60
    g.tick()                                                               # 치울 시간이 지나면 아무거나
    assert g.phase == "clue" and g.left_of("blue") == 6
    for i in range(10, 16):                                                # 상대 보물이 16번 하나만 남게
        g.open[i] = True
    g.act("p0", "clue", {"word": "물", "num": 1})
    g.act("p1", "dig", {"idx": 18})
    g.act("p0", "cover", {"idx": 16})                                      # 상대 보물이 다 치워짐 → 패배
    assert g.phase == "end" and g.winner == "blue" and g.winners == [] and g.reason == "아쉽게 졌어요." and g.score is None
    g, clock = treasure_new(2, coop=True)
    for i in range(8):
        g.open[i] = True
    g.open[9] = True
    g.act("p0", "clue", {"word": "물", "num": 1})
    g.act("p1", "dig", {"idx": 8})
    assert g.phase == "end" and g.winner == "red" and g.winners == ["p0", "p1"] and g.score == 7 and "7개" in g.reason
    print("  [보물 지도] 낱말 · 설정 · 팀 고르기 · 선장 바꾸기 · 지난 팀 이어 쓰기 · 힌트 검사 · 지도 비밀 · 이름표 · N+1번 · "
          "0·∞ · 빈 땅/상대 보물/해골 · 승리 조건 · 시간 초과 · 방장 넘기기 · 협동 모드 확인")


# ===========================================================================
# 쉿! 고양이
# ===========================================================================

HUSH_GAMES = 60


def hush_check(g):
    """상자 개수와 정보 공개 범위: 닫힌 상자·남의 정체·실제 내용은 끝나기 전에 새면 안 됨"""
    seen = sum(1 for h in g.history for o in h["opens"] if o["k"] == "cheese")
    assert g.found == seen
    past = sum(len(h["opens"]) for h in g.history[:-1])
    assert past + sum(len(b) for b in g.boxes.values()) == 5 * g.n, "상자 개수가 맞지 않음"
    ended = g.phase == "end"
    for viewer in g.order + ["구경꾼"]:
        v = g.view_for(viewer)
        json.dumps(v)
        me = viewer if viewer in g.names else None
        assert v["me"] == me and v["role"] == (g.roles[me] if me else None)
        for p in g.order:
            for real, shown in zip(g.boxes[p], v["boxes"][p]):
                assert shown == {"k": real["k"] if real["open"] or ended else None, "open": real["open"]}, "닫힌 상자가 보임"
        assert (v["roles"] is not None) == ended and (v["spare"] is not None) == ended, "정체가 미리 보임"
        assert all(("deal" in h) == ended for h in v["history"]), "실제 내용이 미리 보임"
        if me:
            assert v["dealt"] == g.history[-1]["deal"][me] and sum(v["dealt"].values()) == g.history[-1]["hand"]
            assert sum(v["left"].values()) == sum(1 for b in g.boxes[me] if not b["open"])
        else:
            assert v["dealt"] is None and v["left"] is None
        if me and g.know and g.roles[me] == "spy":
            assert set(v["mates"]) == {p for p in g.order if p != me and g.roles[p] == "spy"}
        else:
            assert v["mates"] is None, "첩자 명단이 엉뚱한 사람에게 보임"


def play_hush(n, know, turn_time, rng):
    clock = FakeClock()
    g = hush.create(players(n), {"know": know, "turn_time": turn_time}, rng=random.Random(rng.random()), clock=clock)
    mice, spies = hush.ROLE_POOL[n]
    assert sorted(list(g.roles.values()) + g.spare) == ["mouse"] * mice + ["spy"] * spies
    kinds = collections.Counter(b["k"] for p in g.order for b in g.boxes[p])
    assert kinds == {"cheese": n, "cat": 1, "empty": 4 * n - 1}
    while g.phase != "end":
        hush_check(g)
        if g.phase == "sum":
            assert g.opens_left == 0 and g.turn is None
            nxt, rnd = g.last["target"], g.round
            if rng.random() < 0.5:
                expect_error(lambda: g.act("p0", "skip", {}), "방장 아닌데 건너뜀")
                g.act("p0", "skip", {"is_host": True})
            else:
                clock.t += hush.SUM_SECS + 0.1
                g.tick()
            assert g.phase == "play" and g.round == rnd + 1 and g.turn == nxt, "마지막 상자 주인이 다음 라운드를 시작해야 함"
            assert all(len(b) == hush.hand_size(g.round) and not any(x["open"] for x in b) for b in g.boxes.values())
            continue
        cur = g.turn
        if rng.random() < 0.4:
            p = rng.choice(g.order)
            g.act(p, "claim", {"cheese": rng.randint(0, g.history[-1]["hand"] - 1), "cat": rng.random() < 0.3})
        left, rnd = g.opens_left, g.round
        if turn_time and rng.random() < 0.2:
            clock.t += turn_time + 0.1
            g.tick()
        else:
            choices = [(q, i) for q in g.order if q != cur for i, b in enumerate(g.boxes[q]) if not b["open"]]
            assert choices, "열 상자가 없음"
            q, i = rng.choice(choices)
            g.act(cur, "open", {"target": q, "idx": i, "seq": g.seq})
        assert g.last["by"] == cur and g.last["target"] != cur
        if g.phase == "play":
            assert g.turn == g.last["target"] and g.opens_left == left - 1 and g.round == rnd
    hush_check(g)
    k = g.last["k"]
    if g.winner == "mouse":
        assert g.found == n and k == "cheese"
        return "mouse"
    if k == "cat":
        return "cat"
    assert g.round == hush.ROUNDS and g.opens_left == 0 and g.found < n
    return "time"


def test_hush_all_setups():
    rng = random.Random(77)
    ends = collections.Counter()
    for n in range(4, 9):
        for know in (False, True):
            for turn_time in (0, 30):
                for _ in range(HUSH_GAMES):
                    ends[play_hush(n, know, turn_time, rng)] += 1
    assert ends["mouse"] and ends["cat"] and ends["time"], ends
    print(f"  [쉿! 고양이] {sum(ends.values())}판 (4~8명 × 첩자끼리 알기 on/off × 제한 시간) 끝까지 진행 · "
          f"치즈 다 찾음 {ends['mouse']} · 고양이 깸 {ends['cat']} · 날이 밝음 {ends['time']}")


def test_hush_rules():
    s = hush.default_settings()
    assert s == {"turn_time": 0, "know": False}
    hush.update_settings(s, {"turn_time": "60", "know": True}, 5)
    assert s == {"turn_time": 60, "know": True}
    for bad in ({"turn_time": 7}, {"turn_time": "x"}, {"turn_time": None}):
        expect_error(lambda: hush.update_settings(s, bad, 5), f"잘못된 설정 허용 {bad}")
    assert hush.lobby_view(s, 3)["errors"] and hush.lobby_view(s, 9)["errors"]
    assert all(not hush.lobby_view(s, n)["errors"] for n in range(4, 9))
    assert hush.lobby_view(s, 1)["preview_n"] == 4
    expect_error(lambda: hush.create(players(3), {}), "3명 시작")
    expect_error(lambda: hush.create(players(4), {"turn_time": 7}), "없는 설정")

    def setup(layout, turn="p0", turn_time=0):
        """상자 내용을 정해 놓은 4인 게임. layout: 각자 상자 (c 치즈, x 빈 상자, k 고양이)"""
        clock = FakeClock()
        g = hush.create(players(4), {"turn_time": turn_time}, rng=random.Random(1), clock=clock)
        names = {"c": "cheese", "x": "empty", "k": "cat"}
        g.boxes = {p: [{"k": names[ch], "open": False} for ch in row] for p, row in zip(g.order, layout)}
        g.history[-1]["deal"] = {p: g._count(p) for p in g.order}
        g._set_turn(turn)
        return g, clock

    # 차례 · 내 상자 · 이미 연 상자 · 없는 상자
    g, _ = setup(["xxxxx", "cxxxx", "ccxxx", "ckxxx"])
    expect_error(lambda: g.act("p1", "open", {"target": "p2", "idx": 0}), "남의 차례에 열기")
    expect_error(lambda: g.act("p0", "open", {"target": "p0", "idx": 0}), "내 상자 열기")
    expect_error(lambda: g.act("p0", "open", {"target": "누구", "idx": 0}), "없는 사람")
    for bad in (-1, 5, None, "x"):
        expect_error(lambda: g.act("p0", "open", {"target": "p1", "idx": bad}), f"없는 상자 {bad}")
    expect_error(lambda: g.act("구경꾼", "open", {"target": "p1", "idx": 0}), "구경꾼이 열기")
    expect_error(lambda: g.act("p0", "open", {"target": "p1", "idx": 0, "seq": 9}), "지난 화면에서 누른 상자가 열림")
    g.act("p0", "open", {"target": "p1", "idx": 0, "seq": 0})
    assert g.found == 1 and g.turn == "p1" and g.view_for("p1")["left"] == {"cheese": 0, "cat": 0, "empty": 4}
    g.act("p1", "open", {"target": "p2", "idx": 4})
    assert g.found == 1 and g.turn == "p2"
    expect_error(lambda: g.act("p2", "open", {"target": "p1", "idx": 0}), "이미 연 상자")

    # 말하기: 차례가 아니어도 되고, 바꿀 수 있고, 라운드가 바뀌면 지워짐
    g.act("p3", "claim", {"cheese": 2, "cat": False})
    assert g.view_for("p0")["claims"] == {"p3": {"cheese": 2, "cat": False}}
    lines = len(g.log)
    g.act("p3", "claim", {"cheese": 2, "cat": False})
    assert len(g.log) == lines, "같은 말을 또 기록함"
    g.act("p3", "claim", {"cheese": 1, "cat": True})
    assert g.view_for("p0")["claims"]["p3"] == {"cheese": 1, "cat": True} and len(g.log) == lines + 1
    for bad in ({"cheese": 6, "cat": False}, {"cheese": -1, "cat": False}, {"cheese": 5, "cat": True},
                {"cheese": None, "cat": False}, {"cheese": 1}, {"cheese": 1, "cat": "yes"}):
        expect_error(lambda: g.act("p3", "claim", bad), f"잘못된 말하기 {bad}")
    expect_error(lambda: g.act("구경꾼", "claim", {"cheese": 0, "cat": False}), "구경꾼이 말하기")
    expect_error(lambda: g.act("p0", "skip", {"is_host": True}), "진행 중 건너뛰기")
    g.act("p2", "open", {"target": "p0", "idx": 0})
    g.act("p0", "open", {"target": "p2", "idx": 0})
    assert g.phase == "sum" and g.found == 2 and g.view_for("p1")["next_starter"] == "p2"
    expect_error(lambda: g.act("p2", "open", {"target": "p0", "idx": 1}), "정리 중 열기")
    expect_error(lambda: g.act("p2", "claim", {"cheese": 0, "cat": False}), "정리 중 말하기")
    g.act("p0", "skip", {"is_host": True})
    assert g.round == 2 and g.turn == "p2" and g.view_for("p0")["claims"] == {}
    rest = collections.Counter(b["k"] for p in g.order for b in g.boxes[p])
    assert rest == {"cheese": 2, "cat": 1, "empty": 13}, "연 상자를 뺀 나머지만 다시 나눠야 함"

    # 고양이를 깨우면 바로 끝
    g, _ = setup(["xxxxx", "cxxxx", "ccxxx", "ckxxx"])
    g.act("p0", "open", {"target": "p3", "idx": 1})
    assert g.phase == "end" and g.winner == "spy" and g.view_for("p0")["roles"] == g.roles
    expect_error(lambda: g.act("p3", "open", {"target": "p0", "idx": 0}), "끝난 뒤 열기")

    # 치즈를 모두 찾으면 바로 끝
    g, _ = setup(["cxxxx", "cxxxx", "cxxxx", "ckxxx"])
    for by, to in (("p0", "p1"), ("p1", "p2"), ("p2", "p3"), ("p3", "p0")):
        assert g.phase == "play"
        g.act(by, "open", {"target": to, "idx": 0})
    assert g.phase == "end" and g.winner == "mouse" and g.found == 4

    # 시간 초과: 다른 사람의 상자가 자동으로 열림
    g, clock = setup(["xxxxx", "xxxxx", "xxxxx", "xxxxx"], turn_time=30)
    clock.t += 29
    g.tick()
    assert g.last is None and g.view_for("p0")["turn_left"] == 1
    clock.t += 2
    g.tick()
    assert g.last["by"] == "p0" and g.turn == g.last["target"] != "p0"
    print("  [쉿! 고양이] 설정 · 인원 · 차례와 상자 검사 · 말하기 · 라운드 정리와 다시 나누기 · 고양이/치즈 승리 · 시간 초과 확인")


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
                c = rng.choice([c for c in g.colors if any(t["color"] == c for t in g.pool)])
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


# ===========================================================================
# 여우 구슬
# ===========================================================================
FOX_GAMES = 60


def fox_check(g):
    """구슬 수와 정보 공개 범위: 상대 숫자는 그 대결이 끝나야 보인다"""
    a, b = g.order
    over = g.phase in ("duel", "end")
    for p in g.order:
        used = [r["n"][p] for r in g.rounds]
        if g.phase == "play" and p in g.placed:
            used.append(g.placed[p])
        assert sorted(used + g.hand[p]) == list(range(1, 10)), "구슬이 사라지거나 늘어남"
    for viewer in (a, b, "구경꾼"):
        v = g.view_for(viewer)
        json.dumps(v)
        me = viewer if viewer in g.names else None
        assert v["me"] == me and v["hand"] == (g.hand[me] if me else None)
        for i, d in enumerate(v["duels"]):
            shown = i < len(g.duels) - 1 or over
            assert d["over"] == shown and (d["rest"] is not None) == shown, "남은 숫자가 미리 보임"
            for r, real in zip(d["rounds"], g.duels[i]["rounds"]):
                for p in g.order:
                    n = real["n"][p]
                    assert r["o"][p] == ({"c": fox.color(n), "n": n} if shown or p == me else {"c": fox.color(n)}), "상대 숫자가 보임"
        for p, n in g.placed.items():
            assert v["placed"][p] == ({"c": fox.color(n), "n": n} if p == me else {"c": fox.color(n)}), "놓은 숫자가 보임"
        assert all(v["colors"][p] == {"w": sum(n % 2 for n in g.hand[p]), "b": sum(1 - n % 2 for n in g.hand[p])} for p in g.order)


def play_fox(win_to, turn_time, one9, rng):
    clock = FakeClock()
    g = fox.create(players(2), {"win_to": win_to, "turn_time": turn_time, "one9": one9}, rng=random.Random(rng.random()), clock=clock)
    a, b = g.order
    draws = early = 0
    while g.phase != "end":
        fox_check(g)
        if g.phase == "play":
            p, first = g.turn, g.first
            assert p == (g.other(first) if g.placed else first)
            if turn_time and rng.random() < 0.15:
                clock.t += turn_time + 0.1
                g.tick()
            else:
                g.act(p, "place", {"n": rng.choice(g.hand[p]), "seq": g.seq})
            if g.phase == "show":
                r = g.rounds[-1]
                assert r["first"] == first and g.first == (r["win"] or first), "이긴 사람이 다음에 먼저 놓아야 함"
        elif g.phase == "show":
            expect_error(lambda: g.act(a, "place", {"n": g.hand[a][0] if g.hand[a] else 1}), "결과 보는 중에 놓음")
            s, left, duel, wins = g.score(), 9 - len(g.rounds), len(g.duels), dict(g.wins)
            clock.t += fox.SHOW_SECS + 0.1
            g.tick()
            done = left == 0 or abs(s[a] - s[b]) > left
            assert (g.phase in ("duel", "end")) == done, "대결이 끝나는 때가 틀림"
            if done:
                early += left > 0
                w = a if s[a] > s[b] else b if s[b] > s[a] else None
                draws += w is None
                assert g.duels[-1]["win"] == w and g.wins == {p: wins[p] + (p == w) for p in g.order}
                assert (g.phase == "end") == (max(g.wins.values()) == win_to or duel == fox.MAX_DUELS)
        else:
            nxt, duel = g.first, len(g.duels)
            if rng.random() < 0.5:
                g.act(b, "next", {})
                assert g.phase == "duel"
                g.act(a, "next", {})
            else:
                clock.t += fox.NEXT_SECS + 0.1
                g.tick()
            assert g.phase == "play" and len(g.duels) == duel + 1 and g.turn == nxt and all(len(h) == 9 for h in g.hand.values())
    fox_check(g)
    if g.winner:
        assert g.wins[g.winner] > g.wins[g.other(g.winner)]
    else:
        assert g.wins[a] == g.wins[b]
    for p in g.order:
        expect_error(lambda: g.act(p, "place", {"n": 1}), "끝난 뒤 놓기")
    return draws, early


def test_fox_all_setups():
    rng = random.Random(909)
    total = draws = early = 0
    for win_to in fox.WIN_OPTIONS:
        for turn_time in (0, 20):
            for one9 in (True, False):
                for _ in range(FOX_GAMES):
                    d, e = play_fox(win_to, turn_time, one9, rng)
                    total, draws, early = total + 1, draws + d, early + e
    assert draws and early
    print(f"  [여우 구슬] {total}판 (먼저 1~3번 × 제한 시간 × 1이 9를 이김 on/off) 끝까지 진행 · 비긴 대결 {draws} · 일찍 끝난 대결 {early}")


def test_fox_rules():
    # ---- 색과 비교: 큰 숫자가 이기지만 1은 9를 이김 (끌 수 있음)
    assert [fox.color(n) for n in range(1, 10)] == list("wbwbwbwbw")
    for x in range(1, 10):
        for y in range(1, 10):
            plain = (x > y) - (x < y)
            assert fox.compare(x, y, False) == plain
            assert fox.compare(x, y) == ({(1, 9): 1, (9, 1): -1}.get((x, y), plain))
    # ---- 설정
    s = fox.default_settings()
    assert s == {"win_to": 2, "turn_time": 0, "one9": True}
    fox.update_settings(s, {"win_to": "3", "turn_time": "40", "one9": False}, 2)
    assert s == {"win_to": 3, "turn_time": 40, "one9": False}
    for bad in ({"win_to": 4}, {"win_to": 0}, {"win_to": "x"}, {"turn_time": 7}, {"turn_time": None}):
        expect_error(lambda: fox.update_settings(s, bad, 2), f"잘못된 설정 허용 {bad}")
    assert fox.lobby_view(s, 1)["errors"] and not fox.lobby_view(s, 2)["errors"] and fox.lobby_view(s, 3)["errors"]
    expect_error(lambda: fox.create(players(1), {}), "1명 시작")
    expect_error(lambda: fox.create(players(3), {}), "3명 시작")
    expect_error(lambda: fox.create(players(2), {"win_to": 9}), "없는 설정")
    assert {fox.create(players(2), {}, rng=random.Random(i)).first for i in range(20)} == {"p0", "p1"}, "첫 순서가 무작위가 아님"

    def setup(**kw):
        clock = FakeClock()
        g = fox.create(players(2), kw, rng=random.Random(1), clock=clock)
        g.first = "p0"
        g._new_round()
        return g, clock

    def rnd(g, clock, x, y):
        """한 라운드: p0이 x, p1이 y를 놓는다 (순서는 게임이 정한 대로)"""
        nums = {"p0": x, "p1": y}
        for _ in range(2):
            g.act(g.turn, "place", {"n": nums[g.turn]})
        clock.t += fox.SHOW_SECS + 0.1
        g.tick()

    # ---- 놓기: 차례 · 없는 구슬 · 쓴 구슬 · 지난 화면 · 구경꾼
    g, clock = setup()
    expect_error(lambda: g.act("p1", "place", {"n": 3}), "남의 차례")
    expect_error(lambda: g.act("구경꾼", "place", {"n": 3}), "구경꾼이 놓기")
    for bad in (0, 10, -1, None, "x"):
        expect_error(lambda: g.act("p0", "place", {"n": bad}), f"없는 구슬 {bad}")
    expect_error(lambda: g.act("p0", "place", {"n": 3, "seq": 5}), "지난 화면에서 놓기")
    expect_error(lambda: g.act("p0", "next", {}), "대결 중에 넘어가기")
    expect_error(lambda: g.act("p0", "없는행동", {}), "없는 행동")
    g.act("p0", "place", {"n": 8, "seq": 0})
    assert g.turn == "p1" and g.view_for("p1")["placed"] == {"p0": {"c": "b"}}
    expect_error(lambda: g.act("p0", "place", {"n": 7}), "두 번 놓기")
    g.act("p1", "place", {"n": 9, "seq": 1})
    assert g.phase == "show" and g.turn is None and g.rounds[-1]["win"] == "p1"
    clock.t += 1
    g.tick()
    assert g.phase == "show", "결과를 너무 일찍 치움"
    clock.t += fox.SHOW_SECS
    g.tick()
    assert g.phase == "play" and g.turn == "p1", "이긴 사람이 먼저 놓아야 함"
    expect_error(lambda: g.act("p1", "place", {"n": 9}), "쓴 구슬 다시 놓기")
    rnd(g, clock, 5, 5)
    assert g.rounds[-1]["win"] is None and g.turn == "p1", "비기면 순서가 그대로여야 함"

    # ---- 1이 9를 이김 / 설정을 끄면 9가 이김. 대결이 끝나기 전에는 누구에게도 티가 나지 않음
    for one9, win in ((True, "p0"), (False, "p1")):
        g, clock = setup(one9=one9)
        rnd(g, clock, 1, 9)
        assert g.rounds[-1]["win"] == win
    views = []
    for y in (3, 5):                         # 색과 승패가 같으면 상대 화면(기록 포함)도 완전히 같아야 한다
        g, clock = setup()
        rnd(g, clock, 8, y)
        views.append(json.dumps(g.view_for("p0"), sort_keys=True))
    assert views[0] == views[1], "승패와 색 말고 다른 정보가 새어 나감"

    # ---- 일찍 끝내기: 뒤집을 수 없게 되면 바로 끝. 딱 비길 수 있으면 계속
    g, clock = setup(win_to=1)
    for x, y in ((2, 1), (3, 2), (4, 3), (5, 4)):
        rnd(g, clock, x, y)
        assert g.phase == "play"
    rnd(g, clock, 6, 5)                      # 5:0, 남은 4라운드
    assert g.phase == "end" and g.winner == "p0" and g.wins == {"p0": 1, "p1": 0}
    assert g.view_for("p1")["duels"][0]["rest"] == {"p0": [1, 7, 8, 9], "p1": [6, 7, 8, 9]}
    g, clock = setup(win_to=1)
    for x, y in ((2, 1), (3, 2), (4, 3), (5, 4), (1, 5), (6, 6), (7, 7)):      # 4:1, 남은 2라운드 → 끝
        assert g.phase == "play"
        rnd(g, clock, x, y)
    assert g.phase == "end" and g.score() == {"p0": 4, "p1": 1}

    # ---- 비긴 대결: 아무도 승리를 못 얻고 한 번 더. 계속 비기면 마지막에 무승부
    g, clock = setup(win_to=1)
    for k in range(fox.MAX_DUELS):
        assert g.phase == "play" and len(g.duels) == k + 1
        for n in range(1, 10):
            rnd(g, clock, n, n)
        assert g.wins == {"p0": 0, "p1": 0}
        if k < fox.MAX_DUELS - 1:
            assert g.phase == "duel" and g.view_for("p0")["duels"][-1]["rounds"][0]["o"]["p1"] == {"c": "w", "n": 1}
            g.act("p0", "next", {})
            g.act("p0", "next", {})          # 한 사람이 두 번 눌러도 안 넘어감
            assert g.phase == "duel" and g.view_for("p1")["ready"] == ["p0"]
            g.act("p1", "next", {})
    assert g.phase == "end" and g.winner is None

    # ---- 제한 시간: 넘기면 내 구슬 중 하나가 놓이고, 늦게 누른 것은 다음 라운드에 놓이지 않음
    g, clock = setup(turn_time=20)
    assert g.view_for("p0")["turn_left"] == 20.0
    clock.t += 19
    g.tick()
    assert not g.placed
    clock.t += 1.1
    expect_error(lambda: g.act("p0", "place", {"n": 9, "seq": 0}), "시간이 지난 뒤 놓기")
    assert set(g.placed) == {"p0"} and g.turn == "p1" and len(g.hand["p0"]) == 8 and g.view_for("p1")["turn_left"] == 20.0
    print("  [여우 구슬] 색·비교 · 1이 9를 이김 · 순서 · 숫자 가림 · 일찍 끝내기 · 비긴 대결 · 제한 시간 확인")


def test_server_flow():
    server.ROOMS.clear()
    meta = server.api_meta()
    assert [g["id"] for g in meta["games"]] == list(GAMES)
    expect_error(lambda: server.api_create({"name": "x", "game": "없는게임"}), "없는 게임으로 방 생성")

    # --- 궤도의 배신자 방 ---
    res = server.api_create({"name": "방장", "game": "traitors"})
    code, host = res["room"], res["pid"]
    assert len(code) == 4 and code.isdigit() and code.isascii(), f"방 코드는 숫자 4자리여야 함: {code}"
    codes = {server.new_code() for _ in range(200)}
    assert all(len(c) == 4 and c.isdigit() and c.isascii() and c not in server.ROOMS for c in codes)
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
    server.api_action({"room": code2, "pid": host2, "type": "abort"})
    server.api_action({"room": code2, "pid": host2, "type": "settings", "colors": "3"})   # 대기실 select 값은 문자열
    assert room2.settings["colors"] == 3 and server.api_state(code2, host2)["lobby"]["tiles"] == 39
    server.api_action({"room": code2, "pid": host2, "type": "start"})
    assert room2.game.colors == ("r", "y", "u")
    for _ in range(3):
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

    # --- 비밀 금고 방 (혼자서도 시작 가능) ---
    res = server.api_create({"name": "탐정", "game": "vault"})
    code5, host5 = res["room"], res["pid"]
    room5 = server.ROOMS[code5]
    assert server.api_state(code5, host5)["lobby"] == {"level": "normal", "sensors": 5, "errors": []}
    server.api_action({"room": code5, "pid": host5, "type": "settings", "level": "easy", "sensors": "4"})
    assert room5.settings == {"level": "easy", "sensors": 4}
    expect_error(lambda: server.api_action({"room": code5, "pid": host5, "type": "settings", "level": "x"}), "없는 난이도")
    server.api_action({"room": code5, "pid": host5, "type": "start"})
    g5 = room5.game
    st = server.api_state(code5, host5)["game"]
    assert st["k"] == 4 and len(st["sensors"]) == 4 and "answer" not in st and st["status"][host5]["state"] == "play"
    server.api_action({"room": code5, "pid": host5, "type": "test", "code": list(g5.answer), "sensor": 2})
    assert server.api_state(code5, host5)["game"]["mine"]["history"][-1]["checks"] == [[2, True]]
    server.api_action({"room": code5, "pid": host5, "type": "guess", "code": list(g5.answer)})
    st = server.api_state(code5, host5)["game"]
    assert st["phase"] == "end" and st["winners"] == [host5] and st["answer"] == list(g5.answer)
    server.api_action({"room": code5, "pid": host5, "type": "start"})
    assert room5.game is not g5 and room5.game.phase == "play"

    # --- 빈틈없이 방 ---
    res = server.api_create({"name": "퍼즐왕", "game": "puzzle"})
    code6, host6 = res["room"], res["pid"]
    room6 = server.ROOMS[code6]
    guest6 = server.api_join({"room": code6, "name": "도전자"})["pid"]
    assert server.api_state(code6, host6)["lobby"] == {"level": "normal", "rounds": 5, "time": 120, "errors": []}
    server.api_action({"room": code6, "pid": host6, "type": "settings", "level": "easy", "rounds": "3", "time": 60})
    assert room6.settings == {"level": "easy", "rounds": 3, "time": 60}
    expect_error(lambda: server.api_action({"room": code6, "pid": guest6, "type": "settings", "rounds": 5}), "방장 아닌데 설정")
    server.api_action({"room": code6, "pid": host6, "type": "start"})
    g6 = room6.game
    clock = FakeClock()
    clock.t = g6.start_at - 1
    g6.clock = clock
    st = server.api_state(code6, guest6)["game"]
    assert st["phase"] == "ready" and st["puzzle"] is None
    clock.t = g6.start_at
    st = server.api_state(code6, guest6)["game"]                  # 상태 요청만으로도 시작
    assert st["phase"] == "play" and st["puzzle"] and st["solution"] is None
    ans6 = puzzle.solve(st["puzzle"]["board"], [p["id"] for p in st["puzzle"]["pieces"]])
    clock.t += 12
    server.api_action({"room": code6, "pid": guest6, "type": "solve", "cells": ans6, "ms": 11500})
    assert server.api_state(code6, host6)["game"]["status"][guest6] == {"done": True, "ms": 11500, "passed": False}
    clock.t = g6.deadline + puzzle.GRACE
    st = server.api_state(code6, host6)["game"]                   # 시간 종료도 상태 요청 때 처리
    assert st["phase"] == "result" and st["solution"] and st["scores"][guest6]["pts"] == 3
    expect_error(lambda: server.api_action({"room": code6, "pid": guest6, "type": "skip"}), "방장 아닌데 건너뜀")
    server.api_action({"room": code6, "pid": host6, "type": "skip", "is_host": False})   # is_host는 서버가 정함
    assert room6.game.round == 2
    server.api_action({"room": code6, "pid": host6, "type": "abort"})
    assert room6.game is None

    # --- 유령 탈출 방 (딱 2명) ---
    res = server.api_create({"name": "유령1", "game": "ghost"})
    code7, host7 = res["room"], res["pid"]
    room7 = server.ROOMS[code7]
    assert server.api_state(code7, host7)["lobby"]["errors"]                    # 혼자서는 시작 못 함
    expect_error(lambda: server.api_action({"room": code7, "pid": host7, "type": "start"}), "1명 시작")
    guest7 = server.api_join({"room": code7, "name": "유령2"})["pid"]
    expect_error(lambda: server.api_join({"room": code7, "name": "유령3"}), "3명째 참가")
    server.api_action({"room": code7, "pid": host7, "type": "start"})
    g7 = room7.game
    server.api_action({"room": code7, "pid": host7, "type": "setup", "goods": [0, 1, 2, 3]})
    st = server.api_state(code7, guest7)["game"]
    assert st["phase"] == "setup" and st["ready"] == {host7: True, guest7: False}
    assert all("good" not in x for x in st["board"] if x["owner"] == host7)     # 상대 배치는 안 보임
    server.api_action({"room": code7, "pid": guest7, "type": "setup", "goods": [4, 5, 6, 7]})
    st = server.api_state(code7, host7)["game"]
    assert st["phase"] == "play" and st["side"] == {host7: 0, guest7: 1}
    mover = st["turn"]
    frm, to = ([4, 1], [3, 1]) if mover == host7 else ([1, 1], [2, 1])
    server.api_action({"room": code7, "pid": mover, "type": "move", "from": frm, "to": to})
    assert g7.moves == 1 and server.api_state(code7, host7)["game"]["turn"] != mover
    server.api_action({"room": code7, "pid": guest7, "type": "resign"})
    st = server.api_state(code7, guest7)["game"]
    assert st["phase"] == "end" and st["winner"] == host7 and all("good" in x for x in st["board"])

    # --- 짝꿍 그림 방 ---
    res = server.api_create({"name": "눈썰미", "game": "spot"})
    code8, host8 = res["room"], res["pid"]
    room8 = server.ROOMS[code8]
    guest8 = server.api_join({"room": code8, "name": "매의눈"})["pid"]
    assert server.api_state(code8, host8)["lobby"] == {"mode": "tower", "cards": 35, "each": 1, "center": 33, "errors": []}
    server.api_action({"room": code8, "pid": host8, "type": "settings", "mode": "well", "cards": 20})
    assert room8.settings == {"mode": "well", "cards": 20}
    expect_error(lambda: server.api_action({"room": code8, "pid": guest8, "type": "settings", "cards": 57}), "방장 아닌데 설정")
    server.api_action({"room": code8, "pid": host8, "type": "start"})
    g8 = room8.game
    clock = FakeClock()
    clock.t = g8.start_at - 1
    g8.clock = clock
    st = server.api_state(code8, guest8)["game"]
    assert st["phase"] == "ready" and st["hidden"] and st["piles"][guest8]["count"] == 9
    clock.t = g8.start_at
    st = server.api_state(code8, guest8)["game"]                  # 상태 요청만으로도 시작
    assert st["phase"] == "play" and not st["hidden"]
    ans = spot.common(st["piles"][guest8]["top"]["s"], st["center"]["card"]["s"])
    server.api_action({"room": code8, "pid": guest8, "type": "claim", "seq": st["seq"], "sym": ans, "rt": 1800})
    assert server.api_state(code8, host8)["game"]["judge"] == {"hits": [guest8]}
    clock.t += spot.WINDOW
    st = server.api_state(code8, host8)["game"]                   # 판정도 상태 요청 때 처리
    assert st["last"]["by"] == guest8 and st["piles"][guest8]["count"] == 8 and st["hidden"]
    server.api_action({"room": code8, "pid": host8, "type": "abort"})
    assert room8.game is None

    # --- 주사위 카지노 방 ---
    res = server.api_create({"name": "주사위왕", "game": "casino"})
    code9, host9 = res["room"], res["pid"]
    room9 = server.ROOMS[code9]
    assert server.api_state(code9, host9)["lobby"]["errors"]                    # 혼자서는 시작 못 함
    guest9 = server.api_join({"room": code9, "name": "행운아"})["pid"]
    assert server.api_state(code9, host9)["lobby"] == {"rounds": 4, "neutral": False, "turn_time": 0,
                                                       "neutral_each": 4, "errors": []}
    server.api_action({"room": code9, "pid": host9, "type": "settings", "rounds": 2, "neutral": True})
    assert room9.settings == {"rounds": 2, "neutral": True, "turn_time": 0}
    expect_error(lambda: server.api_action({"room": code9, "pid": guest9, "type": "settings", "rounds": 3}), "방장 아닌데 설정")
    server.api_action({"room": code9, "pid": host9, "type": "start"})
    g9 = room9.game
    st = server.api_state(code9, guest9)["game"]
    assert st["phase"] == "play" and st["round"] == 1 and st["wleft"] == {host9: 4, guest9: 4}
    p9 = st["turn"]
    server.api_action({"room": code9, "pid": p9, "type": "roll"})
    st = server.api_state(code9, host9)["game"]
    assert len(st["rolled"]) == 12
    v9 = st["rolled"][0]["v"]
    server.api_action({"room": code9, "pid": p9, "type": "place", "v": v9})
    st = server.api_state(code9, host9)["game"]
    assert st["turn"] != p9 and st["last"]["v"] == v9 and st["rolled"] is None
    while g9.phase == "play":
        server.api_action({"room": code9, "pid": g9.turn, "type": "roll"})
        server.api_action({"room": code9, "pid": g9.turn, "type": "place", "v": g9.rolled[-1]["v"]})
    st = server.api_state(code9, guest9)["game"]
    assert st["phase"] == "payout" and st["result"]["round"] == 1
    expect_error(lambda: server.api_action({"room": code9, "pid": guest9, "type": "skip"}), "방장 아닌데 건너뜀")
    server.api_action({"room": code9, "pid": host9, "type": "skip", "is_host": False})   # is_host는 서버가 정함
    assert g9.round == 2 and g9.phase == "play"
    server.api_action({"room": code9, "pid": host9, "type": "abort"})
    assert room9.game is None

    # --- 허풍 주사위 방 ---
    res = server.api_create({"name": "허풍쟁이", "game": "bluff"})
    code10, host10 = res["room"], res["pid"]
    room10 = server.ROOMS[code10]
    assert server.api_state(code10, host10)["lobby"]["errors"]                  # 혼자서는 시작 못 함
    guest10 = server.api_join({"room": code10, "name": "의심왕"})["pid"]
    assert server.api_state(code10, host10)["lobby"] == {"dice": 5, "wild": True, "exact": True, "cliff": True,
                                                         "hints": True, "turn_time": 0, "errors": []}
    server.api_action({"room": code10, "pid": host10, "type": "settings", "dice": 3, "exact": False, "hints": False})
    assert room10.settings == {"dice": 3, "wild": True, "exact": False, "cliff": True, "hints": False, "turn_time": 0}
    expect_error(lambda: server.api_action({"room": code10, "pid": guest10, "type": "settings", "dice": 4}), "방장 아닌데 설정")
    server.api_action({"room": code10, "pid": host10, "type": "start"})
    g10 = room10.game
    assert server.api_state(code10, guest10)["game"]["rules"]["hints"] is False, "확률 도우미 끔이 전달 안 됨"
    for me, other in ((host10, guest10), (guest10, host10)):
        st = server.api_state(code10, me)["game"]
        assert st["phase"] == "bid" and st["mine"] == g10.dice[me] and len(st["mine"]) == 3
        assert st["count"] == {host10: 3, guest10: 3} and st["result"] is None             # 상대 주사위는 안 옴
    p10 = g10.turn
    o10 = guest10 if p10 == host10 else host10
    server.api_action({"room": code10, "pid": p10, "type": "bid", "q": 2, "f": 4})
    st = server.api_state(code10, o10)["game"]
    assert st["turn"] == o10 and st["bid"] == {"pid": p10, "q": 2, "f": 4} and st["mins"][4] == 3
    expect_error(lambda: server.api_action({"room": code10, "pid": o10, "type": "exact"}), "딱 맞아 꺼진 방")
    server.api_action({"room": code10, "pid": o10, "type": "doubt"})
    st = server.api_state(code10, host10)["game"]
    assert st["phase"] == "reveal" and set(st["result"]["dice"]) == {host10, guest10} and st["total"] == 5
    expect_error(lambda: server.api_action({"room": code10, "pid": guest10, "type": "skip"}), "방장 아닌데 건너뜀")
    server.api_action({"room": code10, "pid": host10, "type": "skip", "is_host": False})   # is_host는 서버가 정함
    assert g10.round == 2 and g10.phase == "bid"
    server.api_action({"room": code10, "pid": host10, "type": "abort"})
    assert room10.game is None

    # --- 개미굴 스파이 방 ---
    res = server.api_create({"name": "여왕개미", "game": "tunnel"})
    code11, host11 = res["room"], res["pid"]
    room11 = server.ROOMS[code11]
    g11p = [host11] + [server.api_join({"room": code11, "name": nm})["pid"] for nm in ("일개미", "흰개미")]
    assert server.api_state(code11, host11)["lobby"] == {"rounds": 3, "draw_button": True, "turn_time": 0, "preview_n": 3,
                                                         "spies": 1, "ants": 3, "hand": 6, "errors": []}
    server.api_action({"room": code11, "pid": host11, "type": "settings", "rounds": 1})
    expect_error(lambda: server.api_action({"room": code11, "pid": g11p[1], "type": "settings", "rounds": 2}), "방장 아닌데 설정")
    server.api_action({"room": code11, "pid": host11, "type": "start"})
    g11 = room11.game
    for p in g11p:
        st = server.api_state(code11, p)["game"]
        assert st["hand"] == g11.hands[p] and st["role"] == g11.roles[p] and len(st["hand"]) == 6
    t11 = g11.turn
    nxt = g11._next(t11)
    server.api_action({"room": code11, "pid": t11, "type": "discard", "card": g11.hands[t11][0]["id"]})
    st = server.api_state(code11, nxt)["game"]
    assert st["draw_wait"] == t11 and st["turn"] == nxt and st["spots"] is not None and st["hand"] == g11.hands[nxt]
    server.api_action({"room": code11, "pid": t11, "type": "draw"})
    assert len(g11.hands[t11]) == 6 and g11.draw_wait is None
    server.api_action({"room": code11, "pid": host11, "type": "abort"})
    assert room11.game is None

    # --- 뜨거운 감자 방 ---
    res = server.api_create({"name": "감자왕", "game": "potato"})
    code12, host12 = res["room"], res["pid"]
    room12 = server.ROOMS[code12]
    guest12 = server.api_join({"room": code12, "name": "얼음왕"})["pid"]
    assert server.api_state(code12, host12)["lobby"] == {"remove": 9, "hide": True, "turn_time": 0, "chips": 11,
                                                         "cards": 24, "errors": []}
    server.api_action({"room": code12, "pid": host12, "type": "settings", "hide": False, "remove": 12})
    assert room12.settings == {"remove": 12, "hide": False, "turn_time": 0}
    server.api_action({"room": code12, "pid": host12, "type": "start"})
    g12 = room12.game
    p12 = g12.turn
    server.api_action({"room": code12, "pid": p12, "type": "pass"})
    st = server.api_state(code12, host12)["game"]
    assert st["pot"] == 1 and st["turn"] != p12 and st["chips"][p12] == 10 and st["deck"] == 20
    server.api_action({"room": code12, "pid": st["turn"], "type": "take"})
    assert g12.cards[st["turn"]] and g12.chips[st["turn"]] == 12
    server.api_action({"room": code12, "pid": host12, "type": "abort"})
    assert room12.game is None

    # --- 뻥튀기 장수 방 ---
    res = server.api_create({"name": "장수", "game": "puffed"})
    code13, host13 = res["room"], res["pid"]
    room13 = server.ROOMS[code13]
    guest13 = server.api_join({"room": code13, "name": "손님"})["pid"]
    server.api_action({"room": code13, "pid": host13, "type": "settings", "length": "short", "doubt_time": 0})
    assert server.api_state(code13, guest13)["lobby"] == {"length": "short", "doubt_time": 0, "turn_time": 0, "draws": 20, "errors": []}
    server.api_action({"room": code13, "pid": host13, "type": "start"})
    g13 = room13.game
    p13 = g13.turn
    q13 = guest13 if p13 == host13 else host13
    server.api_action({"room": code13, "pid": p13, "type": "play", "card": g13.hands[p13][0]["id"], "s": 1, "n": 2})
    st = server.api_state(code13, q13)["game"]
    assert st["turn"] == q13 and st["can_doubt"] and st["stack"] == [{"pid": p13, "s": 1, "n": 2, "seq": 1}] and st["my_top"] is None
    server.api_action({"room": code13, "pid": q13, "type": "doubt", "trait": "s", "seq": 1})
    assert server.api_state(code13, p13)["game"]["phase"] == "reveal"
    server.api_action({"room": code13, "pid": host13, "type": "skip"})
    assert g13.phase == "play" and g13.turn == g13.result["loser"]
    server.api_action({"room": code13, "pid": host13, "type": "abort"})
    assert room13.game is None

    # --- 보물 지도 방 ---
    res = server.api_create({"name": "선장님", "game": "treasure"})
    code14, host14 = res["room"], res["pid"]
    room14 = server.ROOMS[code14]
    p14 = [host14] + [server.api_join({"room": code14, "name": nm})["pid"] for nm in ("갑판장", "항해사", "요리사")]
    server.api_action({"room": code14, "pid": host14, "type": "settings", "turn_time": "90"})
    assert server.api_state(code14, p14[1])["lobby"] == {"turn_time": 90, "errors": []}
    expect_error(lambda: server.api_action({"room": code14, "pid": p14[1], "type": "settings", "turn_time": 60}), "방장 아닌데 설정")
    server.api_action({"room": code14, "pid": host14, "type": "start"})
    g14 = room14.game
    assert server.api_state(code14, p14[2])["game"]["phase"] == "team"
    for p, t, r in zip(p14, ("red", "red", "blue", "blue"), ("captain", "crew", "captain", "crew")):
        server.api_action({"room": code14, "pid": p, "type": "pick", "team": t, "role": r})
    expect_error(lambda: server.api_action({"room": code14, "pid": p14[1], "type": "begin", "is_host": True}), "방장 사칭 시작")
    server.api_action({"room": code14, "pid": host14, "type": "begin"})
    for p in p14:
        st = server.api_state(code14, p)["game"]
        assert st["phase"] == "clue" and (st["key"] == g14.key if g14.role[p] == "captain" else st["key"] is None)
        assert "key" not in json.dumps(st["board"])
    t14 = g14.turn_team
    cap14 = g14.captain(t14)
    crew14 = next(p for p in p14 if g14.team[p] == t14 and p != cap14)
    server.api_action({"room": code14, "pid": cap14, "type": "clue", "word": "모험", "num": 1})
    own = g14.key.index(t14)
    server.api_action({"room": code14, "pid": crew14, "type": "mark", "idx": own})
    assert server.api_state(code14, host14)["game"]["marks"] == {crew14: own}
    server.api_action({"room": code14, "pid": crew14, "type": "dig", "idx": own})
    st = server.api_state(code14, p14[3])["game"]
    assert st["board"][own]["open"] == t14 and st["guesses_left"] == 1 and st["clues"][0]["digs"][0]["by"] == crew14
    server.api_action({"room": code14, "pid": host14, "type": "abort"})
    assert room14.game is None and set(room14.settings["teams"]) == set(p14)
    assert server.api_state(code14, host14)["lobby"] == {"turn_time": 90, "errors": []}
    server.api_action({"room": code14, "pid": host14, "type": "start"})          # 다음 판은 지난 팀 그대로
    assert {p: room14.game.team[p] for p in p14} == {p: g14.team[p] for p in p14} and not room14.game.setup_errors()
    server.api_action({"room": code14, "pid": host14, "type": "abort"})
    # --- 쉿! 고양이 방 ---
    res = server.api_create({"name": "찍찍이", "game": "hush"})
    code15, host15 = res["room"], res["pid"]
    room15 = server.ROOMS[code15]
    p15 = [host15] + [server.api_join({"room": code15, "name": nm})["pid"] for nm in ("치즈돌이", "수염이")]
    assert server.api_state(code15, host15)["lobby"]["errors"], "3명인데 시작 가능"
    p15.append(server.api_join({"room": code15, "name": "꼬리"})["pid"])
    server.api_action({"room": code15, "pid": host15, "type": "settings", "know": True, "turn_time": "30"})
    assert server.api_state(code15, p15[1])["lobby"] == {
        "turn_time": 30, "know": True, "preview_n": 4, "mice": 3, "spies": 2,
        "boxes": {"cheese": 4, "cat": 1, "empty": 15}, "errors": []}
    server.api_action({"room": code15, "pid": host15, "type": "start"})
    g15 = room15.game
    server.api_action({"room": code15, "pid": p15[2], "type": "claim", "cheese": 1, "cat": False})
    t15 = g15.turn
    o15 = next(p for p in p15 if p != t15)
    server.api_action({"room": code15, "pid": t15, "type": "open", "target": o15, "idx": 0, "seq": 0})
    st = server.api_state(code15, p15[3])["game"]
    assert st["boxes"][o15][0]["open"] and st["last"]["by"] == t15 and st["claims"][p15[2]] == {"cheese": 1, "cat": False}
    server.api_action({"room": code15, "pid": host15, "type": "abort"})
    assert room15.game is None

    # --- 여우 구슬 방 ---
    res = server.api_create({"name": "여우", "game": "fox"})
    code16, host16 = res["room"], res["pid"]
    guest16 = server.api_join({"room": code16, "name": "너구리"})["pid"]
    room16 = server.ROOMS[code16]
    server.api_action({"room": code16, "pid": host16, "type": "settings", "win_to": "1", "one9": False})
    assert server.api_state(code16, guest16)["lobby"]["win_to"] == 1 and room16.settings["one9"] is False
    server.api_action({"room": code16, "pid": host16, "type": "start"})
    t16 = room16.game.turn
    o16 = guest16 if t16 == host16 else host16
    server.api_action({"room": code16, "pid": t16, "type": "place", "n": 6, "seq": 0})
    st = server.api_state(code16, o16)["game"]
    assert st["placed"] == {t16: {"c": "b"}} and st["turn"] == o16
    server.api_action({"room": code16, "pid": o16, "type": "place", "n": 4, "seq": 1})
    st = server.api_state(code16, o16)["game"]
    assert st["phase"] == "show" and st["duels"][0]["rounds"][0]["win"] == t16
    server.api_action({"room": code16, "pid": host16, "type": "abort"})
    assert room16.game is None
    print("  [서버] 게임 목록 · 방 생성(게임별) · 참가 · 설정 · 시작 · 재접속 · 진행 · 재시작 · 중단 · 그림 받기 · 시간 종료 · "
          "각자 대기실로 · 종 판정 · 금고 · 퍼즐 · 유령 · 짝꿍 · 카지노 · 허풍 · 개미굴 · 감자 · 뻥튀기 · 보물 지도 · 고양이 · 여우 구슬 확인")


if __name__ == "__main__":
    test_traitors_rules()
    test_cipher_rules()
    test_relay_rules()
    test_bell_rules()
    test_vault_rules()
    test_puzzle_rules()
    test_ghost_rules()
    test_spot_rules()
    test_casino_rules()
    test_bluff_rules()
    test_tunnel_rules()
    test_potato_rules()
    test_puffed_rules()
    test_treasure_rules()
    test_hush_rules()
    test_fox_rules()
    test_server_flow()
    test_http_big_drawing()
    test_http_live_updates()
    test_app_files()
    test_vault_all_setups()
    test_puzzle_all_setups()
    test_ghost_all_setups()
    test_spot_all_setups()
    test_casino_all_setups()
    test_bluff_all_setups()
    test_tunnel_all_setups()
    test_potato_all_setups()
    test_puffed_all_setups()
    test_treasure_all_setups()
    test_hush_all_setups()
    test_fox_all_setups()
    test_bell_all_setups()
    test_relay_all_setups()
    test_cipher_all_setups()
    test_traitors_all_setups()
    print("모든 테스트 통과")
