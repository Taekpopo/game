"""개미굴 스파이 — 굴을 이어 꿀단지를 찾는 일개미들과, 몰래 섞여 방해하는 흰개미 스파이의 3~10인 정체 숨김 길 잇기 게임.

규칙 요약
  - 라운드마다 역할 카드를 몰래 받는다. 대부분 일개미이고 흰개미 스파이가 몇 명 섞여 있다.
    (역할 카드 한 장은 아무도 안 받고 남겨 두므로 스파이가 정확히 몇 명인지는 모른다)
  - 판 왼쪽에 개미집(출발), 오른쪽에 뒤집힌 목표 카드 3장. 그중 하나만 꿀단지, 나머지 둘은 돌덩이.
  - 내 차례에는 카드 한 장을 낸다: 굴 카드 놓기 · 행동 카드 쓰기 · 아무 카드나 1장 버리기.
      굴 카드   이미 놓인 카드 옆에, 맞닿는 면이 모두 맞게(굴은 굴끼리, 흙은 흙끼리) 놓고 개미집에서 굴이 이어져야 한다.
                180도 돌려 놓을 수 있다. 막힌 굴 카드는 길을 잇지 못한다. 다친 곳이 하나라도 있으면 굴을 팔 수 없다.
      다침      (턱·더듬이·다리) 다른 사람 앞에 놓아 굴을 못 파게 한다. 같은 곳은 한 번만 다친다.
      치료      나 또는 다른 사람의 다친 곳 하나를 고친다. (두 곳이 적힌 카드는 둘 중 하나)
      정찰      목표 카드 하나를 나만 몰래 본다.
      무너뜨리기 판의 굴 카드 하나를 없앤다. (개미집·목표 카드는 안 됨)
  - 뽑기 버튼 규칙(설정, 기본 켬): 카드를 낸 뒤 '카드 뽑기'를 직접 눌러야 한 장을 가져간다.
    다음 사람이 카드를 내기 전에 누르지 않으면 기회가 사라지고, 손패가 한 장 줄어든 채로 계속한다.
    끄면 카드를 내자마자 자동으로 뽑는다.
  - 개미집에서 이어진 굴이 꿀단지에 닿으면 일개미 승리. 모두의 손패가 떨어질 때까지 못 닿으면 스파이 승리.
  - 점수는 꿀 카드(꿀 1개 16장 · 2개 8장 · 3개 4장, 모두 28장. 게임 내내 한 더미를 씀)로 받는다.
      일개미 승리 → 일개미 수만큼 꿀 카드를 뒤집어, 꿀단지에 닿게 한 일개미부터 오른쪽(차례 반대 방향)으로
                    돌아가며 한 장씩 가장 큰 것을 가져간다. 스파이가 닿게 했으면 그 오른쪽 첫 일개미부터. 스파이는 0.
      스파이 승리 → 스파이가 1명이면 꿀 4개, 2~3명이면 3개씩, 4명이면 2개씩 꿀 카드로 받는다.
  - 정한 라운드(1~3)가 끝나면 꿀이 가장 많은 사람이 승리.

카드 구성은 원작 길 잇기 정체 숨김 카드 게임과 같은 수: 굴 카드 40장(이어진 굴 31 · 막힌 굴 9) + 개미집 1 + 목표 3,
행동 카드 27장(다침 9 · 치료 9 · 정찰 6 · 무너뜨리기 3), 역할 카드 11장(스파이 4 · 일개미 7), 꿀 카드 28장.
"""
import random
import time

from .common import GameError

INFO = {
    "id": "tunnel",
    "title": "개미굴 스파이",
    "icon": "🐜",
    "tagline": "굴을 이어 꿀단지를 찾아라! 그런데 일개미 사이에 흰개미 스파이가 숨어 있다",
    "min": 3,
    "max": 10,
    "time": "30~45분",
}

N, E, S, W = 1, 2, 4, 8
SIDES = (N, E, S, W)
DELTA = {N: (0, -1), E: (1, 0), S: (0, 1), W: (-1, 0)}
OPP = {N: S, E: W, S: N, W: E}
ALL = N | E | S | W

X0, X1, Y0, Y1 = -1, 9, -4, 4          # 판 크기 (가로 11칸 × 세로 9칸)
START = (0, 0)
GOALS = [(8, -2), (8, 0), (8, 2)]      # 위 · 가운데 · 아래
GOAL_NAMES = ("위", "가운데", "아래")
STONES = (W | N, W | S)                # 돌덩이 목표의 굴 모양 (뒤집힐 때 닿은 쪽에 맞게 돌린다)

PATHS = [  # (출구, 막힘, 장수) — 40장 (180도 돌리면 같은 카드)
    # 이어진 굴 31장: 십자 5 · ㅏ자 5 · ㅜ자 5 · 세로 4 · 가로 3 · ┐자 5 · ┌자 4
    (ALL, False, 5), (N | E | S, False, 5), (E | S | W, False, 5), (N | S, False, 4), (E | W, False, 3),
    (W | S, False, 5), (E | S, False, 4),
    # 막힌 굴 9장: 모양마다 1장 + 한쪽만 뚫린 것 2장
    (ALL, True, 1), (N | E | S, True, 1), (E | S | W, True, 1), (E | W, True, 1), (N | S, True, 1),
    (W | S, True, 1), (E | S, True, 1), (S, True, 1), (E, True, 1),
]
TOOLS = ("jaw", "feel", "leg")
TOOL_NAMES = {"jaw": "턱", "feel": "더듬이", "leg": "다리"}
ACTIONS = ([("break", (t,), 3) for t in TOOLS] + [("fix", (t,), 2) for t in TOOLS]
           + [("fix", ("jaw", "feel"), 1), ("fix", ("jaw", "leg"), 1), ("fix", ("feel", "leg"), 1)]
           + [("scout", (), 6), ("cavein", (), 3)])                      # 27장
ROLES = {3: (1, 3), 4: (1, 4), 5: (2, 4), 6: (2, 5), 7: (3, 5), 8: (3, 6), 9: (3, 7), 10: (4, 7)}  # (스파이, 일개미) 카드
HAND = {3: 6, 4: 6, 5: 6, 6: 5, 7: 5, 8: 4, 9: 4, 10: 4}
SPY_POINTS = {1: 4, 2: 3, 3: 3, 4: 2}  # 스파이 수 → 한 명이 받는 꿀
GOLD = ((3, 4), (2, 8), (1, 16))        # 꿀 카드 (꿀 개수, 장수) — 28장, 꿀 44개
ROUND_OPTIONS = (1, 2, 3)
TURN_OPTIONS = (0, 30, 60, 90)          # 차례 제한 시간(초). 0 = 없음
RESULT_SECS = 25.0                      # 라운드 결과를 보여 주는 시간


def rot180(bits):
    return ((bits << 2) | (bits >> 2)) & ALL


def make_deck(rng):
    deck = []
    for exits, dead, k in PATHS:
        deck += [{"type": "path", "exits": exits, "dead": dead} for _ in range(k)]
    for kind, tools, k in ACTIONS:
        for _ in range(k):
            c = {"type": kind}
            if kind == "break":
                c["tool"] = tools[0]
            elif kind == "fix":
                c["tools"] = list(tools)
            deck.append(c)
    for i, c in enumerate(deck):
        c["id"] = i
    rng.shuffle(deck)
    return deck


DECK_SIZE = len(make_deck(random.Random(0)))


def make_gold(rng):
    pile = [v for v, k in GOLD for _ in range(k)]
    rng.shuffle(pile)
    return pile


GOLD_CARDS = sum(k for _, k in GOLD)
GOLD_TOTAL = sum(v * k for v, k in GOLD)


def obj(word):
    """받침이 있으면 '을', 없으면 '를' (턱을 · 다리를 · 더듬이를)"""
    code = ord(word[-1]) - 0xAC00
    return word + ("을" if 0 <= code and code % 28 else "를")


def validate(n):
    if n < INFO["min"]:
        return [f"최소 {INFO['min']}명이 필요합니다. (현재 {n}명)"]
    if n > INFO["max"]:
        return [f"최대 {INFO['max']}명까지 가능합니다."]
    return []


# ---------------------------------------------------------------------------
# 모듈 인터페이스
# ---------------------------------------------------------------------------

def client_meta():
    return {
        "bounds": [X0, X1, Y0, Y1], "goals": GOALS, "goal_names": GOAL_NAMES,
        "tools": TOOL_NAMES, "rounds": ROUND_OPTIONS, "turn_times": TURN_OPTIONS,
        "roles": {str(k): v for k, v in ROLES.items()}, "hand": {str(k): v for k, v in HAND.items()},
        "spy_points": {str(k): v for k, v in SPY_POINTS.items()}, "gold": GOLD, "gold_cards": GOLD_CARDS,
    }


def default_settings():
    return {"rounds": 3, "draw_button": True, "turn_time": 0}


def update_settings(settings, data, n):
    if "draw_button" in data:
        settings["draw_button"] = data["draw_button"] is True
    for key, allowed in (("rounds", ROUND_OPTIONS), ("turn_time", TURN_OPTIONS)):
        if key in data:
            try:
                v = int(data[key])
            except (TypeError, ValueError):
                raise GameError("잘못된 값입니다.")
            if v not in allowed:
                raise GameError("고를 수 없는 값입니다.")
            settings[key] = v
    return settings


def lobby_view(settings, n):
    m = max(INFO["min"], min(INFO["max"], n))
    spies, ants = ROLES[m]
    return {"rounds": settings["rounds"], "draw_button": settings["draw_button"], "turn_time": settings["turn_time"],
            "preview_n": m, "spies": spies, "ants": ants, "hand": HAND[m], "errors": validate(n)}


def create(players, settings, rng=None, clock=None):
    return TunnelGame(players, settings, rng=rng, clock=clock)


# ---------------------------------------------------------------------------
# 게임
# ---------------------------------------------------------------------------

class TunnelGame:
    """단계(phase): play (차례대로 카드 내기) → result (라운드 결과) → play … → end

    board      {(x, y): 칸}  칸 = {"kind": start|goal|path, "exits", "dead", ...}. 목표는 "hidden"이면 아무 면과도 맞음
    hands      각자 손패 (본인에게만 보임)
    roles      이번 라운드 역할 {pid: "ant" | "spy"} (라운드가 끝나야 공개)
    broken     다친 곳 {pid: ["jaw", ...]}
    draw_wait  카드를 내고 아직 안 뽑은 사람 (다음 사람이 카드를 내면 기회가 사라짐)
    lost       이번 라운드에 뽑기를 놓친 횟수
    """

    def __init__(self, players, settings, rng=None, clock=None):
        self.rng = rng or random.Random()
        self.clock = clock or time.time
        self.n = len(players)
        errors = validate(self.n)
        if errors:
            raise GameError(errors[0])
        self.order = [p for p, _ in players]
        self.names = dict(players)
        self.rounds = int(settings.get("rounds", 3))
        self.turn_time = int(settings.get("turn_time", 0))
        if self.rounds not in ROUND_OPTIONS or self.turn_time not in TURN_OPTIONS:
            raise GameError("잘못된 설정입니다.")
        self.draw_button = settings.get("draw_button", True) is not False
        self.score = {p: 0 for p in self.order}
        self.gold = make_gold(self.rng)             # 꿀 카드 더미 (라운드가 바뀌어도 그대로)
        self.history = []
        self.round = 0
        self.log = []
        self.result = None
        self.ranking = None
        self.winners = None
        self.reason = ""
        self.next_at = None
        self.next_starter = None
        self.deadline = None
        spies, ants = ROLES[self.n]
        self._log(f"게임 시작! {self.n}명 · {self.rounds}라운드 · 역할 카드 스파이 {spies}장 + 일개미 {ants}장 중 "
                  f"{self.n}장을 나눠 줌 · 손패 {HAND[self.n]}장"
                  + (" · 뽑기 버튼 규칙" if self.draw_button else ""))
        self._start_round(self.rng.choice(self.order))

    # ---------- helpers ----------
    def _log(self, text):
        self.log.append(text)

    def _set_turn(self, p):
        self.turn = p
        self.deadline = self.clock() + self.turn_time if self.turn_time else None

    def _start_round(self, starter):
        self.round += 1
        self.phase = "play"
        spies, ants = ROLES[self.n]
        pool = ["spy"] * spies + ["ant"] * ants
        self.rng.shuffle(pool)
        self.roles = dict(zip(self.order, pool))         # 남는 한 장은 아무도 모른다
        self.deck = make_deck(self.rng)
        self.hands = {p: [self.deck.pop() for _ in range(HAND[self.n])] for p in self.order}
        gold = self.rng.randrange(len(GOALS))
        stones = list(STONES)
        self.rng.shuffle(stones)
        self.board = {START: {"kind": "start", "exits": ALL, "dead": False}}
        for i, pos in enumerate(GOALS):
            self.board[pos] = {"kind": "goal", "goal": i, "hidden": True, "gold": i == gold,
                               "exits": ALL if i == gold else stones.pop(), "dead": False}
        self.broken = {p: [] for p in self.order}
        self.lost = {p: 0 for p in self.order}
        self.peeks = {p: {} for p in self.order}
        self.discards = 0
        self.draw_wait = None
        self.last = None
        self.next_at = None
        self._log(f"— 라운드 {self.round}/{self.rounds} · {self.names[starter]}님부터")
        self._set_turn(starter)

    def reached(self):
        """개미집에서 굴이 이어진 칸들 (막힌 굴 카드와 아직 뒤집히지 않은 목표는 길을 잇지 못함)"""
        seen = {START}
        todo = [START]
        while todo:
            x, y = todo.pop()
            c = self.board[(x, y)]
            for s in SIDES:
                if not c["exits"] & s:
                    continue
                nb = (x + DELTA[s][0], y + DELTA[s][1])
                n = self.board.get(nb)
                if n is None or nb in seen or n.get("hidden") or n["dead"] or not n["exits"] & OPP[s]:
                    continue
                seen.add(nb)
                todo.append(nb)
        return seen

    def can_place(self, exits, x, y, reached=None):
        if not (X0 <= x <= X1 and Y0 <= y <= Y1) or (x, y) in self.board:
            return False
        reached = self.reached() if reached is None else reached
        linked = False
        for s in SIDES:
            nb = (x + DELTA[s][0], y + DELTA[s][1])
            n = self.board.get(nb)
            if n is None or n.get("hidden"):
                continue
            mine, theirs = bool(exits & s), bool(n["exits"] & OPP[s])
            if mine != theirs:
                return False
            if mine and nb in reached:
                linked = True
        return linked

    def spots(self, pid):
        """내 손의 굴 카드마다 놓을 수 있는 곳 {카드 id: [[x, y, 돌림], ...]}"""
        if self.phase != "play" or self.turn != pid or self.broken.get(pid):
            return {}
        reached = self.reached()
        cand = sorted({(x + DELTA[s][0], y + DELTA[s][1]) for x, y in reached for s in SIDES
                       if self.board[(x, y)]["exits"] & s})
        out = {}
        for c in self.hands[pid]:
            if c["type"] != "path":
                continue
            out[c["id"]] = [[x, y, rot] for rot in (0, 1) for x, y in cand
                            if self.can_place(rot180(c["exits"]) if rot else c["exits"], x, y, reached)]
        return out

    def _next(self, p):
        i = self.order.index(p)
        return self.order[(i + 1) % self.n]

    def _prev(self, p):
        """오른쪽 사람 (차례 반대 방향)"""
        i = self.order.index(p)
        return self.order[(i - 1) % self.n]

    def _ants_from(self, finder):
        """꿀 카드를 고르는 순서: 꿀단지에 닿게 한 일개미부터(스파이였으면 그 오른쪽 첫 일개미부터) 오른쪽으로"""
        p = finder if self.roles[finder] == "ant" else self._prev(finder)
        seq = []
        for _ in range(self.n):
            if self.roles[p] == "ant":
                seq.append(p)
            p = self._prev(p)
        return seq

    def _take_gold(self, amount):
        """꿀 카드 더미에서 합이 amount가 되게 큰 카드부터 가져온다 (스파이 몫)"""
        got = []
        while amount > 0:
            fit = [v for v in self.gold if v <= amount]
            if not fit:
                break
            v = max(fit)
            self.gold.remove(v)
            got.append(v)
            amount -= v
        return got

    def _card(self, pid, cid):
        try:
            cid = int(cid)
        except (TypeError, ValueError):
            raise GameError("카드를 골라 주세요.")
        for c in self.hands[pid]:
            if c["id"] == cid:
                return c
        raise GameError("손에 없는 카드예요.")

    def _target(self, data):
        t = data.get("target")
        if t not in self.names:
            raise GameError("대상을 골라 주세요.")
        return t

    def _check_turn(self, pid):
        if pid not in self.names:
            raise GameError("이 게임의 참가자가 아닙니다.")
        if self.phase != "play":
            raise GameError("지금은 할 수 없습니다.")
        if pid != self.turn:
            raise GameError("내 차례가 아닙니다.")

    def _give(self, p):
        self.hands[p].append(self.deck.pop())

    def _use(self, pid, card):
        """카드를 낸다. 앞사람이 아직 안 뽑았으면 그 기회는 여기서 사라진다."""
        w = self.draw_wait
        if w is not None:
            self.draw_wait = None
            self.lost[w] += 1
            self._log(f"🙊 {self.names[w]}님이 카드를 안 뽑았어요 — 손패 1장 줄어든 채로 계속!")
        self.hands[pid].remove(card)

    def _after(self, pid):
        """카드를 낸 뒤: 뽑기(버튼 또는 자동) → 다음 차례"""
        if self.deck:
            if self.draw_button:
                self.draw_wait = pid
            else:
                self._give(pid)
        self._advance(pid)

    def _advance(self, after):
        """손패가 있는 다음 사람에게 차례. 아무도 못 내면 스파이 승리."""
        p = after
        for _ in range(self.n):
            p = self._next(p)
            if p == self.draw_wait and self.deck:
                # 다른 사람이 모두 손패가 없어 차례가 돌아옴 → 뽑을 기회를 놓친 게 아니므로 대신 뽑아 줌
                self.draw_wait = None
                self._give(p)
            if self.hands[p]:
                self._set_turn(p)
                return
        self._end_round("spy", None, after)

    # ---------- actions ----------
    def play(self, pid, data):
        self._check_turn(pid)
        card = self._card(pid, data.get("card"))
        kind = card["type"]
        if kind == "path":
            return self._play_path(pid, card, data)
        name = self.names[pid]
        if kind == "break":
            target = self._target(data)
            if target == pid:
                raise GameError("다침 카드는 다른 사람에게만 쓸 수 있어요.")
            tool = card["tool"]
            if tool in self.broken[target]:
                raise GameError(f"{self.names[target]}님은 이미 {obj(TOOL_NAMES[tool])} 다쳤어요.")
            self._use(pid, card)
            self.broken[target].append(tool)
            self._log(f"🤕 {name} → {self.names[target]}: {TOOL_NAMES[tool]} 다침!")
        elif kind == "fix":
            target = self._target(data)
            tool = data.get("tool")
            if tool is None:
                tool = next((t for t in card["tools"] if t in self.broken[target]), None)
            if tool not in card["tools"] or tool not in self.broken[target]:
                raise GameError("이 카드로 고칠 수 있는 다친 곳이 없어요.")
            self._use(pid, card)
            self.broken[target].remove(tool)
            who = "자기" if target == pid else f"{self.names[target]}님의"
            self._log(f"💊 {name}: {who} {TOOL_NAMES[tool]} 치료")
        elif kind == "scout":
            try:
                goal = int(data.get("goal"))
            except (TypeError, ValueError):
                raise GameError("볼 목표를 골라 주세요.")
            if not 0 <= goal < len(GOALS) or not self.board[GOALS[goal]]["hidden"]:
                raise GameError("이미 뒤집힌 목표예요.")
            self._use(pid, card)
            self.peeks[pid][goal] = "gold" if self.board[GOALS[goal]]["gold"] else "stone"
            self._log(f"🔍 {name}님이 {GOAL_NAMES[goal]} 목표를 몰래 봤어요.")
        elif kind == "cavein":
            try:
                x, y = int(data.get("x")), int(data.get("y"))
            except (TypeError, ValueError):
                raise GameError("없앨 굴을 골라 주세요.")
            c = self.board.get((x, y))
            if not c or c["kind"] != "path":
                raise GameError("굴 카드만 무너뜨릴 수 있어요. (개미집·목표는 안 됨)")
            self._use(pid, card)
            del self.board[(x, y)]
            self.discards += 1                  # 없앤 굴 카드도 버린 더미로
            self._log(f"💥 {name}님이 굴 하나를 무너뜨렸어요.")
        self.discards += 1                      # 쓴 행동 카드
        self.last = {"pid": pid, "kind": kind}
        if kind == "cavein":
            self.last.update(x=x, y=y)
        self._after(pid)

    def _play_path(self, pid, card, data):
        if self.broken[pid]:
            raise GameError("다친 곳이 있어서 굴을 팔 수 없어요. 먼저 치료를 받으세요.")
        try:
            x, y = int(data.get("x")), int(data.get("y"))
        except (TypeError, ValueError):
            raise GameError("놓을 곳을 골라 주세요.")
        exits = rot180(card["exits"]) if data.get("rot") else card["exits"]
        if not self.can_place(exits, x, y):
            raise GameError("거기에는 놓을 수 없어요. 맞닿는 면이 모두 맞고, 개미집에서 굴이 이어져야 해요.")
        self._use(pid, card)
        self.board[(x, y)] = {"kind": "path", "exits": exits, "dead": card["dead"], "by": pid}
        self.last = {"pid": pid, "kind": "path", "x": x, "y": y}
        self._log(f"⛏️ {self.names[pid]}님이 {'막힌 굴' if card['dead'] else '굴'}을 놓았어요.")
        if self._reveal():
            self._end_round("ant", pid, pid)
            return
        self._after(pid)

    def _reveal(self):
        """개미집에서 이어진 굴이 닿은 목표를 뒤집는다. 꿀단지면 True"""
        found = False
        changed = True
        while changed:
            changed = False
            reached = self.reached()
            for i, pos in enumerate(GOALS):
                g = self.board[pos]
                if not g["hidden"]:
                    continue
                for s in SIDES:
                    nb = (pos[0] + DELTA[s][0], pos[1] + DELTA[s][1])
                    if nb in reached and self.board[nb]["exits"] & OPP[s]:
                        g["hidden"] = False
                        if not g["exits"] & s:
                            g["exits"] = rot180(g["exits"])
                        if g["gold"]:
                            found = True
                            self._log(f"🍯 {GOAL_NAMES[i]} 목표는 꿀단지!")
                        else:
                            self._log(f"🪨 {GOAL_NAMES[i]} 목표는 돌덩이…")
                        changed = True
                        break
        return found

    def discard(self, pid, data):
        self._check_turn(pid)
        card = self._card(pid, data.get("card"))
        self._use(pid, card)
        self.discards += 1
        self.last = {"pid": pid, "kind": "discard"}
        self._log(f"🗑️ {self.names[pid]}님이 카드 1장을 버렸어요.")
        self._after(pid)

    def draw(self, pid):
        if pid not in self.names:
            raise GameError("이 게임의 참가자가 아닙니다.")
        if self.phase != "play" or self.draw_wait != pid or not self.deck:
            raise GameError("지금은 카드를 뽑을 수 없어요.")
        self.draw_wait = None
        self._give(pid)

    def skip(self, pid, is_host):
        if not is_host:
            raise GameError("방장만 할 수 있습니다.")
        if self.phase != "result":
            raise GameError("지금은 건너뛸 수 없습니다.")
        self._start_round(self.next_starter)

    def act(self, pid, kind, data):
        self.tick()
        if kind == "play":
            self.play(pid, data)
        elif kind == "discard":
            self.discard(pid, data)
        elif kind == "draw":
            self.draw(pid)
        elif kind == "skip":
            self.skip(pid, bool(data.get("is_host")))
        else:
            raise GameError("알 수 없는 요청입니다.")

    # ---------- flow ----------
    def tick(self):
        now = self.clock()
        if self.phase == "play" and self.deadline is not None and now >= self.deadline:
            p = self.turn
            self._log(f"⏰ {self.names[p]}님 시간 초과 — 카드 1장을 버립니다.")
            self.discard(p, {"card": self.rng.choice(self.hands[p])["id"]})
        elif self.phase == "result" and self.next_at is not None and now >= self.next_at:
            self._start_round(self.next_starter)

    def _end_round(self, team, finder, last):
        for pos in GOALS:
            self.board[pos]["hidden"] = False
        spies = [p for p in self.order if self.roles[p] == "spy"]
        cards = {p: [] for p in self.order}
        pickers = []
        if team == "ant":
            pickers = self._ants_from(finder)
            drawn = sorted((self.gold.pop() for _ in range(min(len(pickers), len(self.gold)))), reverse=True)
            for p, v in zip(pickers, drawn):     # 차례대로 남은 것 중 가장 큰 카드를 고른다
                cards[p].append(v)
        else:
            for p in spies:
                cards[p] = self._take_gold(SPY_POINTS[len(spies)])
        gain = {p: sum(cards[p]) for p in self.order}
        for p in self.order:
            self.score[p] += gain[p]
        gold = next(i for i, pos in enumerate(GOALS) if self.board[pos]["gold"])
        self.result = {"round": self.round, "team": team, "finder": finder, "roles": dict(self.roles),
                       "gain": gain, "cards": cards, "pickers": pickers, "gold": gold, "spies": len(spies)}
        self.history.append({"round": self.round, "team": team, "gain": gain})
        if team == "ant":
            self._log(f"🎉 일개미 승리! {self.names[finder]}님이 꿀단지까지 굴을 이었어요."
                      + (" (그런데 스파이였어요!)" if self.roles[finder] == "spy" else ""))
        else:
            self._log("🕵️ 아무도 꿀단지에 닿지 못했어요 — 흰개미 스파이 승리!"
                      + ("" if spies else " (그런데 이번 라운드엔 스파이가 없었어요)"))
        self._log("정체 공개: " + ", ".join(f"{self.names[p]} {'스파이' if self.roles[p] == 'spy' else '일개미'}"
                                         for p in self.order))
        got = [p for p in (pickers or spies) if cards[p]]
        if got:
            self._log("🍯 꿀 카드: " + " · ".join(f"{self.names[p]} {'+'.join(map(str, cards[p]))}" for p in got)
                      + f" (남은 꿀 카드 {len(self.gold)}장)")
        self.turn = None
        self.deadline = None
        self.draw_wait = None
        self.next_starter = self._next(last)
        if self.round >= self.rounds:
            self._end()
            return
        self.phase = "result"
        self.next_at = self.clock() + RESULT_SECS

    def _end(self):
        self.phase = "end"
        self.next_at = None
        order = sorted(self.order, key=lambda p: -self.score[p])
        self.ranking = []
        for i, p in enumerate(order):
            place = i + 1 if i == 0 or self.score[p] != self.score[order[i - 1]] else self.ranking[-1]["place"]
            self.ranking.append({"pid": p, "place": place, "score": self.score[p]})
        self.winners = [r["pid"] for r in self.ranking if r["place"] == 1]
        top = self.score[self.winners[0]]
        self.reason = (", ".join(self.names[p] for p in self.winners) + f"님 승리! ({top}점)")
        self._log("🏆 " + self.reason)

    # ---------- information ----------
    def view_for(self, pid):
        now = self.clock()
        me = pid if pid in self.names else None
        board = []
        for (x, y), c in self.board.items():
            cell = {"x": x, "y": y, "kind": c["kind"]}
            if c["kind"] == "goal":
                cell["goal"] = c["goal"]
                if c["hidden"]:
                    cell["hidden"] = True
                else:
                    cell.update(exits=c["exits"], gold=c["gold"])
            else:
                cell.update(exits=c["exits"], dead=c["dead"])
            board.append(cell)
        playing = self.phase == "play"
        return {
            "phase": self.phase,
            "order": self.order,
            "names": self.names,
            "me": me,
            "round": self.round,
            "rounds": self.rounds,
            "role": self.roles.get(me) if me else None,
            "board": board,
            "hand": list(self.hands[me]) if me and playing else [],
            "spots": self.spots(me) if me else {},
            "counts": {p: len(self.hands[p]) for p in self.order},
            "broken": self.broken,
            "lost": self.lost,
            "deck": len(self.deck),
            "discards": self.discards,
            "gold_left": len(self.gold),
            "turn": self.turn,
            "turn_time": self.turn_time,
            "turn_left": None if self.deadline is None or not playing else round(max(0.0, self.deadline - now), 2),
            "draw_button": self.draw_button,
            "draw_wait": self.draw_wait,
            "peeks": self.peeks[me] if me else {},
            "last": self.last,
            "score": self.score,
            "history": self.history,
            "result": self.result,
            "next_in": None if self.phase != "result" else round(max(0.0, self.next_at - now), 2),
            "ranking": self.ranking,
            "winners": self.winners,
            "reason": self.reason,
            "log": self.log[-80:],
        }
