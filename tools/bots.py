"""혼자 테스트할 때 쓰는 봇. 방에 봇을 넣고, 봇 차례가 오면 무작위로 행동한다.

사용법:  python tools/bots.py 방코드 봇수 [--url http://127.0.0.1:8000] [--minutes 20]
예)      python tools/bots.py 1234 6
지원 게임: 궤도의 배신자(traitors), 숫자 암호(cipher), 그림 릴레이(relay), 딱 다섯(bell), 비밀 금고(vault),
          빈틈없이(puzzle), 유령 탈출(ghost), 짝꿍 그림(spot), 주사위 카지노(casino), 허풍 주사위(bluff),
          개미굴 스파이(tunnel), 뜨거운 감자(potato), 뻥튀기 장수(puffed), 보물 지도(treasure),
          쉿! 고양이(hush), 여우 구슬(fox)
          (보물 지도는 팀 고르기 화면에서 방장이 '이 팀으로 시작'을 눌러야 봇이 움직인다)
"""
import argparse
import json
import math
import os
import random
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from games import puzzle, vault  # noqa: E402  (금고 봇은 규칙 카드 정의, 퍼즐 봇은 퍼즐 풀이를 씀)


def call(base, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read() or b"{}")


def play_traitors(act, pid, g):
    me = g["me"]
    ph = g["phase"]
    if ph == "team" and g["leader"] == pid:
        need = g["team_size"] - len(g["proposal"])
        for p in random.sample([p for p in g["order"] if p not in g["proposal"]], max(0, need)):
            act(type="toggle", target=p)
        act(type="propose")
    elif ph == "vote" and pid not in g["voted"]:
        act(type="vote", approve=random.random() < 0.65)
    elif ph == "mission" and pid in g["team"] and not me["card"]:
        act(type="card", success=me["team"] == "good" or random.random() < 0.6)
    elif ph == "scan" and g["scanner_holder"] == pid:
        act(type="scan", target=random.choice([p for p in g["order"] if p not in g["scanner_past"] and p != pid]))
    elif ph == "assassin" and me["role"] == "hunter":
        act(type="assassinate", target=random.choice([p for p in g["order"] if p != pid]))


def play_cipher(act, pid, g):
    ph = g["phase"]
    if g["turn"] != pid:
        return
    if ph in ("setup_place", "place"):
        act(type="place", slot=random.choice(g["slots"]))
    elif ph in ("setup_draw", "draw"):
        colors = [c for c in g["colors"] if g["pool"][c]]
        act(type="draw", color=random.choice(colors))
    elif ph == "guess":
        targets = [(p, i, t) for p in g["order"] if p != pid and p not in g["out"]
                   for i, t in enumerate(g["hands"][p]) if not t["revealed"]]
        p, i, t = random.choice(targets)
        seen = {x.get("num") for h in g["hands"].values() for x in h if x["color"] == t["color"]}
        values = [v for v in range(g["max_num"] + 1) if v not in seen] + (["J"] if g["jokers"] else [])
        act(type="guess", target=p, idx=i, value=random.choice(values or [0]))
    elif ph == "continue":
        act(type="decide", again=random.random() < 0.4)
    elif ph == "reveal":
        act(type="reveal", idx=random.choice([i for i, t in enumerate(g["hands"][pid]) if not t["revealed"]]))


BOT_GUESSES = ["고양이", "비행기", "피자", "로봇", "우산", "공룡", "모자", "케이크", "달팽이", "자전거",
               "외계인", "선인장", "눈사람", "해파리", "열기구", "춤추는 문어", "화난 구름"]


def doodle():
    """봇이 대충 그리는 그림: 동그라미 · 네모 · 지그재그 몇 개"""
    strokes = []
    for _ in range(random.randint(2, 5)):
        tool = random.choice([1, 1, 2])
        cx, cy = random.randint(150, 650), random.randint(120, 480)
        shape = random.choice(["circle", "box", "zigzag"])
        pts = []
        if shape == "circle":
            r = random.randint(30, 110)
            for k in range(41):
                a = k / 40 * 2 * math.pi
                pts += [cx + r * math.cos(a), cy + r * math.sin(a)]
        elif shape == "box":
            w, h = random.randint(40, 200), random.randint(40, 160)
            for x, y in [(-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1)]:
                pts += [cx + x * w / 2, cy + y * h / 2]
        else:
            for k in range(8):
                pts += [cx - 140 + k * 40, cy + (30 if k % 2 else -30)]
        strokes.append([tool] + [min(800, max(0, round(v))) for v in pts])
    return strokes


def play_relay(act, pid, g):
    t = g.get("task")
    if not t or t.get("mine") or random.random() < 0.5:   # 사람처럼 조금씩 늦게 냄
        return
    if g["phase"] == "word":
        opts = t["suggest"]
        if any(o.get("wild") for o in opts):
            act(type="submit", text=random.choice(["춤추는 봇", "고장 난 로봇", "봇의 하루"]))   # '아무거나' 카드
        else:
            act(type="submit", text=random.choice([o["word"] for o in opts]))
    elif g["phase"] == "draw":
        act(type="submit", strokes=doodle())
    elif g["phase"] == "guess":
        act(type="submit", text=random.choice(BOT_GUESSES))


def play_bell(act, pid, g):
    if g["phase"] != "play" or pid in g["out"]:
        return
    total = {}
    for pl in g["piles"].values():
        if pl["top"]:
            f, k = pl["top"]
            total[f] = total.get(f, 0) + k
    rang = g["judge"] and pid in g["judge"]["hits"]
    if not rang and (5 in total.values() and random.random() < 0.7 or random.random() < 0.01):   # 가끔 실수도 함
        act(type="ring", seq=g["seq"], rt=random.randint(450, 1400))
    elif g["turn"] == pid and g["flip_in"] == 0 and random.random() < 0.7:
        act(type="flip")


def play_vault(act, pid, g):
    """자기 검사 결과만으로 정답 후보를 좁히고, 하나만 남으면 도전한다. 한 번에 한 가지씩 천천히."""
    if g["phase"] != "play" or g["status"][pid]["state"] != "play" or random.random() < 0.4:
        return
    ids = [s["id"] for s in g["sensors"]]
    hist = g["mine"]["history"]
    obs = [(tuple(h["code"]), s, ok) for h in hist if h["code"] for s, ok in h["checks"]]
    cand = sorted(vault.possible_answers(ids, obs))
    cur = hist[-1]
    if len(cand) == 1:
        act(type="guess", code=list(cand[0]))
    elif len(cur["checks"]) < vault.TESTS_PER_ROUND:
        left = [i for i in range(g["k"]) if all(c[0] != i for c in cur["checks"])]
        act(type="test", code=cur["code"] or list(random.choice(cand)), sensor=random.choice(left))
    else:
        act(type="finish")


def play_puzzle(act, pid, g):
    """시작하고 몇 초 지나면 가끔씩 완성한다 (진짜로 풀어서 보냄)."""
    st = g["status"][pid]
    if g["phase"] != "play" or st["done"] or st["passed"] or g["elapsed"] < 6 or random.random() > 0.12:
        return
    P = g["puzzle"]
    act(type="solve", cells=puzzle.solve(P["board"], [p["id"] for p in P["pieces"]]), ms=int(g["elapsed"] * 1000))


def play_ghost(act, pid, g):
    """배치는 무작위. 착한 유령이 출구에 있으면 탈출, 아니면 가끔 잡고 대체로 앞으로 간다."""
    if g["phase"] == "setup":
        if not g["ready"][pid]:
            act(type="setup", goods=random.sample(range(8), 4))
        return
    if g["phase"] != "play" or g["turn"] != pid or random.random() < 0.3:
        return
    mine = {(p["r"], p["c"]): p for p in g["board"] if p["owner"] == pid}
    foes = {(p["r"], p["c"]) for p in g["board"] if p["owner"] != pid}
    for cell in g["exits"][pid]:
        if tuple(cell) in mine and mine[tuple(cell)]["good"]:
            act(type="escape", at=cell)
            return
    fwd = -1 if g["side"][pid] == 0 else 1
    moves = [((r, c), (r + dr, c + dc)) for (r, c) in mine for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1))
             if 0 <= r + dr < 6 and 0 <= c + dc < 6 and (r + dr, c + dc) not in mine]
    if not moves:
        return
    caps = [m for m in moves if m[1] in foes]
    ahead = [m for m in moves if m[1][0] - m[0][0] == fwd]
    pick = random.choice(caps if caps and random.random() < 0.5 else ahead if ahead and random.random() < 0.6 else moves)
    act(type="move", **{"from": list(pick[0]), "to": list(pick[1])})


def play_spot(act, pid, g):
    """카드가 보이면 가끔씩 짝꿍 그림을 찾는다 (반응 시간은 1.2~4.5초쯤). 아주 가끔 틀림."""
    if g["phase"] != "play" or g["hidden"] or g["frozen_in"] or not g["piles"][pid]["count"]:
        return
    if g["judge"] and pid in g["judge"]["hits"]:
        return
    mine, mid = g["piles"][pid]["top"]["s"], g["center"]["card"]["s"]
    r = random.random()
    if r < 0.03:
        act(type="claim", seq=g["seq"], sym=random.choice([s for s in mine if s not in mid]), rt=900)
    elif r < 0.25:
        act(type="claim", seq=g["seq"], sym=next(s for s in mine if s in mid), rt=random.randint(1200, 4500))


def play_casino(act, pid, g):
    """굴리고, 대체로 가장 많이 나온 눈을 놓는다 (가끔은 아무거나)."""
    if g["phase"] != "play" or g["turn"] != pid or random.random() < 0.3:
        return
    if g["rolled"] is None:
        act(type="roll")
        return
    counts = {}
    for d in g["rolled"]:
        counts[d["v"]] = counts.get(d["v"], 0) + (0 if d["w"] else 1)
    v = random.choice(list(counts)) if random.random() < 0.3 else max(counts, key=lambda x: (counts[x], x))
    act(type="place", v=v)


def play_bluff(act, pid, g):
    """내 주사위와 확률로 예상 개수를 계산해, 부른 게 예상보다 많으면 의심하고 아니면 가장 안전하게 올린다."""
    if g["phase"] != "bid" or g["turn"] != pid or random.random() < 0.3:
        return
    mine, wild = g["mine"], g["wild"]
    unknown = g["total"] - len(mine)

    def expect(f):
        own = sum(1 for d in mine if d == f or (wild and f != 1 and d == 1))
        return own + unknown * (1 / 3 if wild and f != 1 else 1 / 6)

    bid = g["bid"]
    if bid:
        e = expect(bid["f"])
        if g["rules"]["exact"] and abs(e - bid["q"]) < 0.4 and random.random() < 0.15:
            act(type="exact")
            return
        if bid["q"] > e + 0.5 + random.random():
            act(type="doubt")
            return
    options = [(expect(int(f)) - q + random.random() * 0.8, int(f), q) for f, q in g["mins"].items() if q is not None]
    if not options:
        act(type="doubt")
        return
    _, f, q = max(options)
    q = max(q, min(g["total"], int(expect(f) - 0.7 + random.random())))   # 최소로만 부르지 않고 예상 개수 근처까지
    act(type="bid", q=q, f=f)


def play_tunnel(act, pid, g):
    """일개미는 목표 쪽으로 굴을 잇고 다친 곳을 치료, 스파이는 막힌 굴·다침·무너뜨리기로 방해.
    카드를 낸 뒤에는 대부분 바로 '카드 뽑기'를 누르지만 가끔 깜빡한다."""
    if g["phase"] != "play":
        return
    if g["draw_wait"] == pid:
        if random.random() < 0.85:
            act(type="draw")
        return
    if g["turn"] != pid or random.random() < 0.3:
        return
    hand, spy, broken = g["hand"], g["role"] == "spy", g["broken"][pid]
    others = [p for p in g["order"] if p != pid]

    def dist(x, y):
        return min(abs(8 - x) + abs(gy - y) for gy in (-2, 0, 2))

    def done(res):
        if g["draw_button"] and g["deck"] and random.random() < 0.85 and "error" not in res:
            act(type="draw")

    for c in hand:                                   # 다친 곳 치료 (스파이는 가끔만)
        if c["type"] == "fix" and (not spy or random.random() < 0.3):
            for p in [pid] + random.sample(others, len(others)):
                t = next((t for t in c["tools"] if t in g["broken"][p]), None)
                if t and (p == pid or not spy):
                    return done(act(type="play", card=c["id"], target=p, tool=t))
    choices = []
    for c in hand:
        if c["type"] != "path":
            continue
        for x, y, r in g["spots"].get(str(c["id"]), []):
            d = dist(x, y)
            if spy:
                score = (5 if c["dead"] else 0) - d + random.random() * 2
            else:
                score = (-20 if c["dead"] else 0) - d + random.random() * 1.5
            choices.append((score, c["id"], x, y, r))
    if choices and not broken and (not spy or random.random() < 0.7):
        _, cid, x, y, r = max(choices)
        return done(act(type="play", card=cid, x=x, y=y, rot=r))
    for c in hand:
        if c["type"] == "break" and random.random() < (0.8 if spy else 0.3):
            ts = [p for p in others if c["tool"] not in g["broken"][p]]
            if ts:
                return done(act(type="play", card=c["id"], target=random.choice(ts)))
        if c["type"] == "scout" and not spy:
            hidden = [b["goal"] for b in g["board"] if b["kind"] == "goal" and b.get("hidden")
                      and str(b["goal"]) not in g["peeks"]]
            if hidden:
                return done(act(type="play", card=c["id"], goal=random.choice(hidden)))
        if c["type"] == "cavein" and spy:
            near = [b for b in g["board"] if b["kind"] == "path" and not b["dead"] and b["x"] >= 4]
            if near:
                b = random.choice(near)
                return done(act(type="play", card=c["id"], x=b["x"], y=b["y"]))
    done(act(type="discard", card=random.choice(hand)["id"]))


def play_potato(act, pid, g):
    """감자 위 얼음이 감자 숫자의 1/3을 넘거나, 내 감자와 이어지면 가져간다."""
    if g["phase"] != "play" or g["turn"] != pid or random.random() < 0.3:
        return
    chips, card, pot = g["chips"][pid], g["card"], g["pot"]
    joins = any(abs(card - c) == 1 for c in g["cards"][pid])
    take = chips == 0 or pot * 3 >= card or (joins and pot >= 1) or (joins and card - pot < 12)
    if random.random() < 0.08:
        take = not take or chips == 0
    act(type="take" if take else "pass")


def play_puffed(act, pid, g):
    """되도록 솔직하게 내고, 숫자가 클수록 더 자주 의심한다."""
    hand = g["hand"]
    if g["can_doubt"]:
        top = g["stack"][-1]
        seen = sum(1 for c in hand if c["s"] == top["s"] and c["n"] == top["n"])
        chance = 0.02 + 0.012 * top["n"] + 0.1 * seen + (0.15 if g["phase"] == "last" else 0)
        if random.random() < chance:
            act(type="doubt", trait=random.choice("nns"), seq=top["seq"])
            return
        if g["phase"] == "last" and random.random() < 0.5:
            act(type="trust", seq=top["seq"])
            return
    if g["phase"] != "play" or g["turn"] != pid or g["open_in"] or random.random() < 0.3:
        return
    suits, nums = g["legal"]["suits"], g["legal"]["nums"]
    true = [c for c in hand if (c["s"] in suits or c["s"] == "*") and (c["n"] in nums or c["n"] == "*")]
    if not true and random.random() < 0.35:
        act(type="pass")
        return
    c = min(true, key=lambda c: c["n"]) if true else random.choice(hand)
    s = c["s"] if c["s"] in suits else random.choice(suits)
    n = c["n"] if c["n"] in nums else random.choice(nums[:3])
    act(type="play", card=c["id"], s=s, n=n)


TREASURE_CLUES = ("모험", "항해", "황금", "번쩍", "여름", "놀이", "부엌", "동그라미", "빨강", "시끌벅적", "겨울잠", "반짝이")


def play_treasure(act, pid, g):
    """선장은 아무 힌트나 주고(우리 보물 쪽 숫자), 선원은 반쯤은 이름표를 붙였다가 무작위로 판다."""
    ph, team, role = g["phase"], g["team"].get(pid), g["role"].get(pid)
    if random.random() < 0.3:
        return
    if ph == "clue" and team == g["turn_team"] and role == "captain":
        words = {c["w"] for c in g["board"] if not c["open"]}
        word = random.choice([w for w in TREASURE_CLUES if not any(w in b or b in w for b in words if len(b) >= 2)
                              and w not in words] or ["보물찾기"])
        act(type="clue", word=word, num=random.choice([1, 1, 2, 2, 3, 0, "inf"]))
    elif ph == "guess" and team == g["turn_team"] and role == "crew":
        closed = [i for i, c in enumerate(g["board"]) if not c["open"]]
        if g["dug"] and random.random() < 0.3:
            act(type="stop")
            return
        i = random.choice(closed)
        if g["marks"].get(pid) != i and random.random() < 0.5:
            act(type="mark", idx=i)
            return
        act(type="dig", idx=g["marks"].get(pid, i))
    elif ph == "cover" and role == "captain":
        ai = "blue" if g["first"] == "red" else "red"
        act(type="cover", idx=random.choice([i for i, c in enumerate(g["board"]) if not c["open"] and g["key"][i] == ai]))


def play_hush(act, pid, g):
    """생쥐는 솔직하게, 첩자는 반쯤 거짓으로 말한다. 치즈가 많다고 말한 사람의 상자를 더 자주 연다."""
    if g["phase"] != "play":
        return
    if pid not in g["claims"]:
        cheese, cat = g["dealt"]["cheese"], bool(g["dealt"]["cat"])
        if g["role"] == "spy" and random.random() < 0.6:
            cheese, cat = random.randint(0, min(2, g["hand"])), False
        act(type="claim", cheese=cheese, cat=cat)
        return
    if g["turn"] != pid or random.random() < 0.3:
        return
    weights = []
    for p in g["order"]:
        said = g["claims"].get(p, {"cheese": 0, "cat": False})
        closed = [i for i, b in enumerate(g["boxes"][p]) if not b["open"]]
        if p != pid and closed:
            weights.append((p, random.choice(closed), 0.1 if said["cat"] else 0.5 + said["cheese"]))
    p, i, _ = random.choices(weights, [w for _, _, w in weights])[0]
    act(type="open", target=p, idx=i, seq=g["seq"])


def play_fox(act, pid, g):
    """먼저 놓을 때는 아무거나, 받을 때는 상대가 놓은 색에서 아직 남았을 만한 숫자를 가늠해 조금 큰 것으로 받거나 버린다."""
    if g["phase"] == "duel":
        if pid not in g["ready"]:
            act(type="next")
        return
    if g["phase"] != "play" or g["turn"] != pid or random.random() < 0.3:
        return
    hand, n = g["hand"], random.choice(g["hand"])
    if g["placed"] and random.random() < 0.7:
        seen = next(iter(g["placed"].values()))["c"]
        guess = random.choice([1, 3, 5, 7, 9] if seen == "w" else [2, 4, 6, 8])
        over = [x for x in hand if x > guess or (g["one9"] and (x, guess) == (1, 9))]
        n = min(over) if over else min(hand)
    act(type="place", n=n, seq=g["seq"])


PLAYERS = {"traitors": play_traitors, "cipher": play_cipher, "relay": play_relay, "bell": play_bell,
           "vault": play_vault, "puzzle": play_puzzle, "ghost": play_ghost, "spot": play_spot,
           "casino": play_casino, "bluff": play_bluff, "tunnel": play_tunnel, "potato": play_potato,
           "puffed": play_puffed, "treasure": play_treasure, "hush": play_hush,
           "fox": play_fox}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("room")
    ap.add_argument("count", type=int)
    # Windows에서 localhost는 IPv6를 먼저 시도해 요청마다 2초씩 지연될 수 있어 127.0.0.1 사용
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--minutes", type=float, default=20)
    a = ap.parse_args()
    room = a.room.upper()
    bots = []
    num = 0
    while len(bots) < a.count and num < a.count + 20:
        num += 1
        res = call(a.url, "/api/join", {"room": room, "name": f"봇{num}"})
        if "error" in res:
            if "이름" in res["error"]:
                continue  # 같은 이름의 봇이 이미 있으면 다음 번호로
            print("참가 실패:", res["error"], flush=True)
            break
        bots.append(res["pid"])
    print(f"봇 {len(bots)}명 참가. {a.minutes}분 동안 자동으로 플레이합니다.", flush=True)

    end = time.time() + a.minutes * 60
    while time.time() < end:
        for pid in bots:
            st = call(a.url, f"/api/state?room={room}&pid={pid}")
            g = st.get("game")
            if not g or not g.get("me") or g["phase"] == "end":
                continue
            time.sleep(0.25)

            def act(**kw):
                return call(a.url, "/api/action", {"room": room, "pid": pid, **kw})
            PLAYERS[st["game_type"]](act, pid, g)
        time.sleep(0.6)


if __name__ == "__main__":
    main()
