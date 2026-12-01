"""혼자 테스트할 때 쓰는 봇. 방에 봇을 넣고, 봇 차례가 오면 무작위로 행동한다.

사용법:  python tools/bots.py 방코드 봇수 [--url http://127.0.0.1:8000] [--minutes 20]
예)      python tools/bots.py ABCD 6
지원 게임: 궤도의 배신자(traitors), 숫자 암호(cipher)
"""
import argparse
import json
import random
import time
import urllib.error
import urllib.request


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
    if ph == "setup":
        if g["my_pending"]:
            act(type="place", slot=random.randint(0, len(g["hands"][pid])))
        return
    if g["turn"] != pid:
        return
    if ph == "draw":
        colors = [c for c in "bw" if g["pool"][c]]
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
    elif ph == "place":
        act(type="place", slot=random.randint(0, len(g["hands"][pid])))


PLAYERS = {"traitors": play_traitors, "cipher": play_cipher}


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
