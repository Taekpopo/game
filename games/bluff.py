"""허풍 주사위 — 컵 속 내 주사위만 보고 '모두의 주사위 중 이 눈이 몇 개 이상'이라고 부르는 2~8인 허풍 게임.

규칙 요약
  - 모두 주사위 5개(설정 3~5)를 컵 안에서 굴린다. 내 주사위만 볼 수 있다.
  - 시작하는 사람부터 돌아가며 '모두의 주사위 중 ○이 □개 이상 있다'고 부른다.
    다음 사람은 더 높게 부르거나(개수를 늘리거나, 같은 개수에 더 큰 눈), '의심!'을 외친다.
  - 1은 만능(설정): 1은 어떤 눈으로도 센다. 1로 바꿔 부를 때는 개수를 절반(올림)까지 낮출 수 있고,
    1에서 다른 눈으로 돌아갈 때는 두 배 + 1개 이상을 불러야 한다. 첫 부르기는 1로 할 수 없다.
  - 의심하면 모두 공개. 부른 개수 이상 있으면 의심한 사람이, 모자라면 부른 사람이 주사위 1개를 잃는다.
  - 딱 맞아!(설정): 차례인 사람이 '정확히 그 개수'라고 외칠 수 있다.
    맞으면 주사위 1개를 되찾고(처음 개수까지), 틀리면 1개를 잃는다.
  - 주사위를 잃은 사람(딱 맞아는 외친 사람)이 다음 라운드를 시작한다. 주사위를 모두 잃으면 탈락.
  - 벼랑 끝 라운드(설정): 누군가 처음으로 주사위가 1개가 되면, 다음 한 라운드는 1이 만능이 아니고
    첫 부르기 뒤로는 눈을 바꿀 수 없다(개수만 올림). 주사위가 1개인 사람만 눈을 바꿀 수 있다.
  - 마지막까지 남은 한 명이 승리.
  - 확률 도우미(설정): 켜면 화면에 '예상 약 몇 개'(내 주사위 + 남의 주사위 평균)를 보여 주고,
    내 차례에 가장 안전해 보이는 부르기를 미리 골라 둔다. 끄면 계산 없이 감으로 한다.
"""
import random
import time

from .common import GameError

INFO = {
    "id": "bluff",
    "title": "허풍 주사위",
    "icon": "🎲",
    "tagline": "컵 속 주사위를 몰래 보고 허풍을 쳐라! 더 크게 부를까, 의심할까",
    "min": 2,
    "max": 8,
    "time": "15~30분",
}

DICE_OPTIONS = (3, 4, 5)
TURN_OPTIONS = (0, 30, 60)          # 차례 제한 시간(초). 0 = 없음
REVEAL_SECS = 10.0                  # 공개 결과를 보여 주는 시간
COLORS = ["#ff6b6b", "#4fa3ff", "#3ccf91", "#ffbf47", "#b48cff", "#ff9a4d", "#4dd8e0", "#ff7fc8"]
FLAGS = ("wild", "exact", "cliff", "hints")  # 1은 만능 · 딱 맞아 · 벼랑 끝 라운드 · 확률 도우미
JOSA = {1: "이", 2: "가", 3: "이", 4: "가", 5: "가", 6: "이"}   # 일이 · 이가 · 삼이 · 사가 · 오가 · 육이


def say(q, f):
    return f"{f}{JOSA[f]} {q}개"


def min_raise(prev, face, wild):
    """직전 부르기 prev=(개수, 눈) 다음에 face 눈으로 부를 수 있는 가장 작은 개수"""
    pq, pf = prev
    if not wild or (pf != 1 and face != 1):
        return pq if face > pf else pq + 1
    if face == 1 and pf != 1:
        return (pq + 1) // 2          # 1로 바꾸면 절반(올림)
    if face == 1:
        return pq + 1                 # 1 → 1
    return pq * 2 + 1                 # 1 → 다른 눈은 두 배 + 1


def count_face(dice, face, wild):
    """모든 주사위 중 face 눈의 개수 (1이 만능이면 1도 함께 셈)"""
    return sum(1 for ds in dice.values() for d in ds if d == face or (wild and face != 1 and d == 1))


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
    return {"dice_options": DICE_OPTIONS, "turn_times": TURN_OPTIONS, "colors": COLORS}


def default_settings():
    return {"dice": 5, "wild": True, "exact": True, "cliff": True, "hints": True, "turn_time": 0}


def update_settings(settings, data, n):
    for key in FLAGS:
        if key in data:
            settings[key] = bool(data[key])
    for key, allowed in (("dice", DICE_OPTIONS), ("turn_time", TURN_OPTIONS)):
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
    return {"dice": settings["dice"], "wild": settings["wild"], "exact": settings["exact"],
            "cliff": settings["cliff"], "hints": settings.get("hints", True), "turn_time": settings["turn_time"],
            "errors": validate(n)}


def create(players, settings, rng=None, clock=None):
    return BluffGame(players, settings, rng=rng, clock=clock)


# ---------------------------------------------------------------------------
# 게임
# ---------------------------------------------------------------------------

class BluffGame:
    """단계(phase): bid (돌아가며 부르기) → reveal (의심·딱 맞아 결과 공개) → bid … → end

    dice   이번 라운드 각자의 주사위 {pid: [눈, ...]} — 본인에게만 보임 (공개 때는 모두)
    bids   이번 라운드 부르기 기록 [{"pid", "q", "f"}]
    cliff  벼랑 끝 라운드를 만든 사람 (아니면 None)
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
        self.start_dice = int(settings.get("dice", 5))
        self.turn_time = int(settings.get("turn_time", 0))
        if self.start_dice not in DICE_OPTIONS or self.turn_time not in TURN_OPTIONS:
            raise GameError("잘못된 설정입니다.")
        self.rules = {k: bool(settings.get(k, True)) for k in FLAGS}
        self.count = {p: self.start_dice for p in self.order}
        self.cliff_used = set()
        self.out = []                     # 탈락한 순서
        self.round = 0
        self.log = []
        self.result = None                # 마지막 공개 결과
        self.ranking = None
        self.winner = None
        self.reason = ""
        self.next_at = None
        self.pending = None               # 공개가 끝나면 시작할 (시작하는 사람, 벼랑 끝 사람)
        rules = [name for key, name in (("wild", "1은 만능"), ("exact", "딱 맞아"), ("cliff", "벼랑 끝 라운드"),
                                        ("hints", "확률 도우미")) if self.rules[key]]
        self._log(f"게임 시작! {self.n}명 · 주사위 {self.start_dice}개씩" + "".join(f" · {r}" for r in rules))
        self._start_round(self.rng.choice(self.order), None)

    # ---------- helpers ----------
    def _log(self, text):
        self.log.append(text)

    def alive(self):
        return [p for p in self.order if self.count[p] > 0]

    def total(self):
        return sum(self.count.values())

    @property
    def wild(self):
        return self.rules["wild"] and self.cliff is None

    def _next_alive(self, p):
        i = self.order.index(p)
        for k in range(1, self.n + 1):
            q = self.order[(i + k) % self.n]
            if self.count[q] > 0:
                return q
        return None

    def _set_turn(self, p):
        self.turn = p
        self.deadline = self.clock() + self.turn_time if self.turn_time else None

    def _start_round(self, starter, cliff):
        self.round += 1
        self.phase = "bid"
        self.cliff = cliff
        self.dice = {p: sorted(self.rng.randint(1, 6) for _ in range(self.count[p])) for p in self.alive()}
        self.bids = []
        self.next_at = None
        self.pending = None
        msg = f"— 라운드 {self.round} · {self.names[starter]}님부터 (전체 주사위 {self.total()}개)"
        if cliff:
            msg += f" · 🧗 벼랑 끝 라운드! ({self.names[cliff]}님 주사위 1개)"
        self._log(msg)
        self._set_turn(starter)

    def mins(self, p):
        """p가 지금 눈마다 부를 수 있는 가장 작은 개수 {눈: 개수 또는 None(부를 수 없음)}"""
        prev = (self.bids[-1]["q"], self.bids[-1]["f"]) if self.bids else None
        locked = self.cliff is not None and prev is not None and self.count[p] > 1
        total = self.total()
        out = {}
        for f in range(1, 7):
            if prev is None:
                q = None if (f == 1 and self.wild) else 1
            elif locked and f != prev[1]:
                q = None
            else:
                q = min_raise(prev, f, self.wild)
            out[f] = q if q is not None and q <= total else None
        return out

    def _check(self, pid):
        if pid not in self.color:
            raise GameError("이 게임의 참가자가 아닙니다.")
        if self.phase != "bid":
            raise GameError("지금은 할 수 없습니다.")
        if self.count[pid] == 0:
            raise GameError("탈락해서 구경만 할 수 있어요.")
        if pid != self.turn:
            raise GameError("내 차례가 아닙니다.")

    # ---------- actions ----------
    def bid(self, pid, q, f):
        self._check(pid)
        try:
            q, f = int(q), int(f)
        except (TypeError, ValueError):
            raise GameError("개수와 눈을 골라 주세요.")
        if not 1 <= f <= 6:
            raise GameError("눈은 1~6 중에서 골라요.")
        if q < 1:
            raise GameError("1개 이상 불러야 해요.")
        if q > self.total():
            raise GameError(f"전체 주사위({self.total()}개)보다 많이 부를 수 없어요.")
        m = self.mins(pid)[f]
        if m is None:
            if not self.bids:
                raise GameError("첫 부르기는 1로 할 수 없어요. (1은 만능)")
            if self.cliff is not None and self.count[pid] > 1:
                raise GameError("벼랑 끝 라운드에는 눈을 바꿀 수 없어요. 개수만 올리세요.")
            raise GameError("그 눈으로는 더 높게 부를 수 없어요. 의심해 보세요!")
        if q < m:
            raise GameError(f"{f}로 부르려면 {m}개 이상이어야 해요.")
        self.bids.append({"pid": pid, "q": q, "f": f})
        self._log(f"🗣️ {self.names[pid]}: {say(q, f)} 이상!")
        self._set_turn(self._next_alive(pid))

    def doubt(self, pid):
        self._check(pid)
        if not self.bids:
            raise GameError("아직 아무도 부르지 않았어요. 먼저 불러 주세요.")
        self._resolve(pid, "doubt")

    def exact(self, pid):
        self._check(pid)
        if not self.rules["exact"]:
            raise GameError("이 방에서는 '딱 맞아'를 쓰지 않아요.")
        if not self.bids:
            raise GameError("아직 아무도 부르지 않았어요. 먼저 불러 주세요.")
        self._resolve(pid, "exact")

    def skip(self, pid, is_host):
        """방장: 공개 화면을 건너뛰고 바로 다음 라운드"""
        if not is_host:
            raise GameError("방장만 할 수 있습니다.")
        if self.phase != "reveal":
            raise GameError("지금은 건너뛸 수 없습니다.")
        self._start_round(*self.pending)

    def act(self, pid, kind, data):
        self.tick()
        if kind == "bid":
            self.bid(pid, data.get("q"), data.get("f"))
        elif kind == "doubt":
            self.doubt(pid)
        elif kind == "exact":
            self.exact(pid)
        elif kind == "skip":
            self.skip(pid, bool(data.get("is_host")))
        else:
            raise GameError("알 수 없는 요청입니다.")

    # ---------- flow ----------
    def auto_open(self, p):
        """시간 초과로 첫 부르기를 대신할 때: 내 주사위에 가장 많은 눈을 그 개수만큼"""
        best = None
        for f, m in self.mins(p).items():
            if m is None:
                continue
            own = sum(1 for d in self.dice[p] if d == f or (self.wild and f != 1 and d == 1))
            if best is None or (own, f) > best:
                best = (own, f)
        return max(1, best[0]), best[1]

    def tick(self):
        now = self.clock()
        if self.phase == "bid" and self.deadline is not None and now >= self.deadline:
            p = self.turn
            self._log(f"⏰ {self.names[p]}님 시간 초과 — 자동으로 진행합니다.")
            if self.bids:
                self._resolve(p, "doubt")
            else:
                self.bid(p, *self.auto_open(p))
        elif self.phase == "reveal" and self.next_at is not None and now >= self.next_at:
            self._start_round(*self.pending)

    def _resolve(self, caller, kind):
        last = self.bids[-1]
        bidder, q, f = last["pid"], last["q"], last["f"]
        wild = self.wild
        actual = count_face(self.dice, f, wild)
        loser = gainer = None
        ok = None
        if kind == "doubt":
            loser = caller if actual >= q else bidder
            self._log(f"🔍 {self.names[caller]}님 의심! {say(q, f)} 이상? → 실제 {actual}개 → "
                      f"{'의심 실패' if loser == caller else '허풍 들킴'}, {self.names[loser]}님 주사위 -1")
        else:
            ok = actual == q
            if ok and self.count[caller] < self.start_dice:
                gainer = caller
            elif not ok:
                loser = caller
            tail = ("성공! 주사위 +1" if gainer else "성공! (이미 처음 개수라 그대로)") if ok else "실패, 주사위 -1"
            self._log(f"🎯 {self.names[caller]}님 딱 맞아! {say(q, f)}? → 실제 {actual}개 → {tail}")
        out_now = None
        if loser:
            self.count[loser] -= 1
            if self.count[loser] == 0:
                self.out.append(loser)
                out_now = loser
                self._log(f"💀 {self.names[loser]}님 탈락!")
        if gainer:
            self.count[gainer] += 1
        base = loser if kind == "doubt" else caller
        starter = base if self.count[base] > 0 else self._next_alive(base)
        cliff = None
        if self.rules["cliff"] and loser and self.count[loser] == 1 and loser not in self.cliff_used:
            cliff = loser
            self.cliff_used.add(loser)
        self.result = {"round": self.round, "kind": kind, "caller": caller, "bidder": bidder, "q": q, "f": f,
                       "wild": wild, "actual": actual, "ok": ok, "loser": loser, "gainer": gainer, "out": out_now,
                       "dice": {p: list(ds) for p, ds in self.dice.items()}, "bids": list(self.bids),
                       "next": starter, "cliff_next": cliff}
        self.turn = None
        self.deadline = None
        if len(self.alive()) == 1:
            self._end()
            return
        self.phase = "reveal"
        self.pending = (starter, cliff)
        self.next_at = self.clock() + REVEAL_SECS

    def _end(self):
        self.phase = "end"
        self.next_at = None
        self.pending = None
        self.winner = self.alive()[0]
        self.ranking = [{"pid": self.winner, "place": 1, "dice": self.count[self.winner]}]
        for i, p in enumerate(reversed(self.out)):
            self.ranking.append({"pid": p, "place": i + 2, "dice": 0})
        self.reason = f"{self.names[self.winner]}님이 마지막까지 살아남았어요! (주사위 {self.count[self.winner]}개 남음)"
        self._log("🏆 " + self.reason)

    # ---------- information ----------
    def view_for(self, pid):
        now = self.clock()

        def left(t):
            return None if t is None else round(max(0.0, t - now), 2)

        mine = self.dice.get(pid) if pid in self.color else None
        return {
            "phase": self.phase,
            "order": self.order,
            "names": self.names,
            "color": self.color,
            "me": pid if pid in self.color else None,
            "round": self.round,
            "start_dice": self.start_dice,
            "rules": self.rules,
            "count": self.count,
            "out": self.out,
            "total": self.total(),
            "wild": self.wild,
            "cliff": self.cliff,
            "turn": self.turn,
            "bids": self.bids,
            "bid": self.bids[-1] if self.bids else None,
            "mins": self.mins(self.turn) if self.phase == "bid" else None,
            "mine": list(mine) if mine is not None else None,     # 내 주사위만 (남의 것은 공개 때 result로)
            "turn_time": self.turn_time,
            "turn_left": left(self.deadline) if self.phase == "bid" else None,
            "next_in": left(self.next_at) if self.phase == "reveal" else None,
            "result": self.result,
            "ranking": self.ranking,
            "winner": self.winner,
            "reason": self.reason,
            "log": self.log[-80:],
        }
