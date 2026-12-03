"""주사위 카지노 — 주사위를 카지노에 나눠 걸고, 가장 많이 건 사람이 큰돈을 가져가는 2~6인 게임.

규칙 요약
  - 카지노 6곳(1~6번). 라운드마다 카지노별로 지폐를 뽑아 합이 5만 원 이상이 될 때까지 깐다.
  - 각자 주사위 8개. 내 차례에 남은 주사위를 모두 굴리고, 나온 눈 하나를 골라
    그 눈이 나온 주사위를 '모두' 같은 번호 카지노에 놓는다.
  - 모두 주사위를 다 놓으면 라운드 끝. 카지노마다 주사위가 많은 순서대로 큰 지폐부터 가져간다.
    단, 주사위 수가 같은 사람끼리는 모두 무효(아무것도 못 받음)이고, 다음 사람에게 기회가 넘어간다.
  - 흰 주사위(설정): 각자 흰 주사위를 더 받아 함께 굴린다. 흰 주사위는 '아무도 아닌 사람'으로 계산되어
    돈은 못 받지만, 순위와 동점에는 끼어든다.
  - 정해진 라운드가 끝나면 돈이 가장 많은 사람이 승리.
"""
import random
import time

from .common import GameError

INFO = {
    "id": "casino",
    "title": "주사위 카지노",
    "icon": "🎰",
    "tagline": "주사위를 카지노에 걸어라! 가장 많이 건 사람이 큰돈을, 동점이면 모두 꽝",
    "min": 2,
    "max": 6,
    "time": "20~30분",
}

DICE = 8
CASINOS = 6
MIN_PER_CASINO = 5                 # 카지노마다 깔리는 돈의 최소 합 (만 원)
BILLS = {1: 6, 2: 8, 3: 8, 4: 6, 5: 6, 6: 5, 7: 5, 8: 5, 9: 5}   # 지폐(만 원): 장수 — 라운드마다 새로 섞음
COLORS = ["#ff6b6b", "#4fa3ff", "#3ccf91", "#ffbf47", "#b48cff", "#ff9a4d"]
NEUTRAL = "neutral"                # 흰 주사위 주인
ROUND_OPTIONS = (2, 3, 4)
TURN_OPTIONS = (0, 20, 40)         # 차례 제한 시간(초). 0 = 없음. 넘기면 자동으로 굴리고 가장 많은 눈을 놓음
RESULT_SECS = 12.0                 # 라운드 결과를 보여 주는 시간


def neutral_each(n):
    return 4 if n == 2 else 2


def deal_bills(rng):
    """카지노 6곳에 지폐 깔기: 합이 5만 이상이 될 때까지 뽑고 큰 지폐부터 정렬"""
    deck = [v for v, k in BILLS.items() for _ in range(k)]
    rng.shuffle(deck)
    out = []
    for _ in range(CASINOS):
        got = []
        while sum(got) < MIN_PER_CASINO:
            got.append(deck.pop())
        out.append(sorted(got, reverse=True))
    return out


def payout(bills, placed):
    """placed = {주인: 주사위 수}. 동점인 주인은 모두 빠지고, 남은 주인이 많은 순서대로 큰 지폐부터.
    반환: (받은 목록 [(주인, 주사위 수, 지폐)], 동점으로 빠진 주인 목록)"""
    counts = {}
    for owner, k in placed.items():
        if k > 0:
            counts.setdefault(k, []).append(owner)
    alone = sorted(((k, ws[0]) for k, ws in counts.items() if len(ws) == 1), reverse=True)
    tied = sorted(o for k, ws in counts.items() if len(ws) > 1 for o in ws)
    got = [(owner, k, bill) for (k, owner), bill in zip(alone, bills)]
    return got, tied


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
    return {"dice": DICE, "colors": COLORS, "rounds": ROUND_OPTIONS, "turn_times": TURN_OPTIONS,
            "min_per_casino": MIN_PER_CASINO, "bills": BILLS}


def default_settings():
    return {"rounds": 4, "neutral": False, "turn_time": 0}


def update_settings(settings, data, n):
    if "neutral" in data:
        settings["neutral"] = bool(data["neutral"])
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
    return {"rounds": settings["rounds"], "neutral": settings["neutral"], "turn_time": settings["turn_time"],
            "neutral_each": neutral_each(m), "errors": validate(n)}


def create(players, settings, rng=None, clock=None):
    return CasinoGame(players, settings, rng=rng, clock=clock)


# ---------------------------------------------------------------------------
# 게임
# ---------------------------------------------------------------------------

class CasinoGame:
    """단계(phase): play (차례대로 굴리고 놓기) → payout (라운드 결과) → play … → end

    rolled   지금 차례인 사람이 굴린 결과 [{"v": 눈, "w": 흰 주사위인지}] 또는 None (아직 안 굴림)
    placed   카지노별 {주인: 주사위 수} (주인 = 플레이어 id 또는 "neutral")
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
        self.color = {p: COLORS[i] for i, p in enumerate(self.order)}
        self.rounds = int(settings.get("rounds", 4))
        self.neutral = bool(settings.get("neutral", False))
        self.turn_time = int(settings.get("turn_time", 0))
        if self.rounds not in ROUND_OPTIONS or self.turn_time not in TURN_OPTIONS:
            raise GameError("잘못된 설정입니다.")
        self.money = {p: [] for p in self.order}          # 받은 지폐 목록
        self.first = self.rng.randrange(self.n)
        self.round = 0
        self.log = []
        self.history = []                                  # 라운드별 결과
        self.ranking = None
        self.winners = []
        self.reason = ""
        self.next_at = None
        self._log(f"게임 시작! {self.n}명 · {self.rounds}라운드 · 주사위 {DICE}개씩"
                  + (f" + 흰 주사위 {neutral_each(self.n)}개" if self.neutral else ""))
        self._start_round()

    # ---------- helpers ----------
    def _log(self, text):
        self.log.append(text)

    def total(self, p):
        return sum(self.money[p])

    def has_dice(self, p):
        return self.left[p] > 0 or self.wleft[p] > 0

    def _start_round(self):
        self.round += 1
        self.phase = "play"
        self.bills = deal_bills(self.rng)
        self.placed = [{} for _ in range(CASINOS)]
        self.left = {p: DICE for p in self.order}
        self.wleft = {p: neutral_each(self.n) if self.neutral else 0 for p in self.order}
        self.rolled = None
        self.last = None                                   # 마지막 놓기 {pid, roll, v, own, white}
        self.next_at = None
        start = (self.first + self.round - 1) % self.n
        self._log(f"— 라운드 {self.round} 시작 · {self.names[self.order[start]]}님부터")
        self._set_turn(self.order[start])

    def _set_turn(self, p):
        self.turn = p
        self.rolled = None
        self.deadline = self.clock() + self.turn_time if self.turn_time else None

    def _next_turn(self):
        i = self.order.index(self.turn)
        for k in range(1, self.n + 1):
            p = self.order[(i + k) % self.n]
            if self.has_dice(p):
                self._set_turn(p)
                return
        self._end_round()

    def _check(self, pid):
        if pid not in self.color:
            raise GameError("이 게임의 참가자가 아닙니다.")
        if self.phase != "play":
            raise GameError("지금은 할 수 없습니다.")
        if pid != self.turn:
            raise GameError("내 차례가 아닙니다.")

    # ---------- actions ----------
    def roll(self, pid):
        self._check(pid)
        if self.rolled is not None:
            raise GameError("이미 굴렸어요. 놓을 눈을 고르세요.")
        dice = [{"v": self.rng.randint(1, 6), "w": False} for _ in range(self.left[pid])]
        dice += [{"v": self.rng.randint(1, 6), "w": True} for _ in range(self.wleft[pid])]
        dice.sort(key=lambda d: (d["v"], d["w"]))
        self.rolled = dice

    def place(self, pid, v):
        self._check(pid)
        if self.rolled is None:
            raise GameError("먼저 주사위를 굴리세요.")
        try:
            v = int(v)
        except (TypeError, ValueError):
            raise GameError("놓을 눈을 고르세요.")
        own = sum(1 for d in self.rolled if d["v"] == v and not d["w"])
        white = sum(1 for d in self.rolled if d["v"] == v and d["w"])
        if not own and not white:
            raise GameError("굴려서 나온 눈만 고를 수 있어요.")
        spot = self.placed[v - 1]
        if own:
            spot[pid] = spot.get(pid, 0) + own
        if white:
            spot[NEUTRAL] = spot.get(NEUTRAL, 0) + white
        self.left[pid] -= own
        self.wleft[pid] -= white
        self.last = {"pid": pid, "roll": self.rolled, "v": v, "own": own, "white": white}
        what = f"{own}개" + (f" + 흰 {white}개" if white else "") if own else f"흰 주사위 {white}개"
        faces = " ".join(str(d["v"]) + ("°" if d["w"] else "") for d in self.rolled)
        self._log(f"🎲 {self.names[pid]}: [{faces}] → {v}번 카지노에 {what}")
        self._next_turn()

    def skip(self, pid, is_host):
        """방장: 라운드 결과 화면을 건너뛰고 바로 다음 라운드"""
        if not is_host:
            raise GameError("방장만 할 수 있습니다.")
        if self.phase != "payout":
            raise GameError("지금은 건너뛸 수 없습니다.")
        self._start_round()

    def act(self, pid, kind, data):
        self.tick()
        if kind == "roll":
            self.roll(pid)
        elif kind == "place":
            self.place(pid, data.get("v"))
        elif kind == "skip":
            self.skip(pid, bool(data.get("is_host")))
        else:
            raise GameError("알 수 없는 요청입니다.")

    # ---------- flow ----------
    def tick(self):
        now = self.clock()
        if self.phase == "play" and self.deadline is not None and now >= self.deadline:
            p = self.turn
            self._log(f"⏰ {self.names[p]}님 시간 초과 — 자동으로 진행합니다.")
            if self.rolled is None:
                self.roll(p)
            counts = {}
            for d in self.rolled:
                if not d["w"]:
                    counts[d["v"]] = counts.get(d["v"], 0) + 1
            v = (max(counts, key=lambda x: (counts[x], x)) if counts else max(d["v"] for d in self.rolled))
            self.place(p, v)
        elif self.phase == "payout" and self.next_at is not None and now >= self.next_at:
            self._start_round()

    def _end_round(self):
        results = []
        gain = {p: 0 for p in self.order}
        for i in range(CASINOS):
            got, tied = payout(self.bills[i], self.placed[i])
            for owner, _, bill in got:
                if owner != NEUTRAL:
                    self.money[owner].append(bill)
                    gain[owner] += bill
            results.append({"v": i + 1, "bills": self.bills[i], "placed": dict(self.placed[i]),
                            "got": [{"owner": o, "dice": k, "bill": b} for o, k, b in got], "tied": tied})
        self.history.append({"round": self.round, "casinos": results, "gain": gain})
        line = " · ".join(f"{self.names[p]} +{gain[p]}만" for p in self.order if gain[p])
        self._log(f"💰 라운드 {self.round} 정산: " + (line or "아무도 못 받았어요"))
        self.rolled = None
        self.deadline = None
        self.turn = None
        if self.round >= self.rounds:
            self._end()
        else:
            self.phase = "payout"
            self.next_at = self.clock() + RESULT_SECS

    def _end(self):
        self.phase = "end"
        self.next_at = None
        key = {p: (self.total(p), len(self.money[p])) for p in self.order}
        ranking = []
        for p in sorted(self.order, key=lambda p: (-key[p][0], -key[p][1], self.order.index(p))):
            place = 1 + sum(1 for q in self.order if key[q] > key[p])
            ranking.append({"pid": p, "money": self.total(p), "bills": len(self.money[p]), "place": place})
        self.ranking = ranking
        self.winners = [r["pid"] for r in ranking if r["place"] == 1]
        who = ", ".join(self.names[p] for p in self.winners)
        self.reason = f"{who}님이 {self.total(self.winners[0])}만 원으로 " + ("공동 1등!" if len(self.winners) > 1 else "1등!")
        self._log("🏆 " + self.reason)

    # ---------- information ----------
    def view_for(self, pid):
        now = self.clock()

        def left(t):
            return None if t is None else round(max(0.0, t - now), 2)

        return {
            "phase": self.phase,
            "order": self.order,
            "names": self.names,
            "color": self.color,
            "me": pid if pid in self.color else None,
            "round": self.round,
            "rounds": self.rounds,
            "neutral": self.neutral,
            "turn": self.turn,
            "rolled": self.rolled,
            "casinos": [{"v": i + 1, "bills": self.bills[i], "placed": self.placed[i]} for i in range(CASINOS)],
            "left": self.left,
            "wleft": self.wleft,
            "money": {p: self.total(p) for p in self.order},
            "bills_won": {p: sorted(self.money[p], reverse=True) for p in self.order},
            "last": self.last,
            "result": self.history[-1] if self.history else None,
            "turn_time": self.turn_time,
            "turn_left": left(self.deadline) if self.phase == "play" else None,
            "next_in": left(self.next_at) if self.phase == "payout" else None,
            "ranking": self.ranking,
            "winners": self.winners,
            "reason": self.reason,
            "log": self.log[-80:],
        }
