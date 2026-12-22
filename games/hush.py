"""쉿! 고양이 — 한밤중 부엌에서 상자를 열어 치즈를 모두 찾는 4~8인 정체 숨김 게임.

규칙 요약
  - 배고픈 생쥐 편과, 몰래 섞인 고양이 편 첩자로 나뉜다. 내 정체는 나만 안다.
      4명: 생쥐 3 + 첩자 2 중 4장만 사용 · 5명: 3 + 2 · 6명: 4 + 2 · 7명: 5 + 3 중 7장만 사용 · 8명: 5 + 3
      (4명·7명은 한 장이 남아서 첩자가 몇 명인지 정확히 알 수 없다)
  - 상자는 한 사람당 5개. 치즈 = 사람 수만큼, 자는 고양이 = 1개, 나머지는 빈 상자.
  - 라운드마다 상자를 똑같이 나눠 받는다. 내 상자에 무엇이 몇 개 들었는지는 나만 보지만,
    상자를 섞어 놓기 때문에 어느 것이 무엇인지는 나도 모른다.
  - 차례인 사람은 '다른 사람'의 상자 하나를 고른다. 연 상자는 모두에게 보이고, 상자 주인이 다음 차례가 된다.
  - 사람 수만큼 열면 라운드 끝. 안 연 상자를 모두 모아 섞고 다시 나눈다. (5개 → 4개 → 3개 → 2개, 모두 4라운드)
    마지막으로 열린 상자의 주인이 다음 라운드를 시작한다.
  - 치즈를 모두 찾으면 생쥐 편 승리. 고양이를 깨우거나, 4라운드가 끝날 때까지 치즈를 다 못 찾으면 고양이 편 승리.
  - 말하기: 내 상자에 치즈가 몇 개, 고양이가 있는지 없는지 말할 수 있다. 거짓말도 된다. (라운드마다 새로)
  - 첩자끼리 알기(설정, 기본 끔): 켜면 첩자는 서로가 누구인지 안다.
"""
import random
import time

from .common import GameError

INFO = {
    "id": "hush",
    "title": "쉿! 고양이",
    "icon": "🧀",
    "tagline": "치즈를 모두 찾아라, 고양이는 깨우지 말고! 우리 중에 고양이 편이 숨어 있다",
    "min": 4,
    "max": 8,
    "time": "10~20분",
}

ROUNDS = 4
FIRST_HAND = 5
TURN_OPTIONS = (0, 30, 60, 90)          # 차례 제한 시간(초). 0 = 없음
SUM_SECS = 10.0                         # 라운드가 끝나고 다음 라운드까지 쉬는 시간
ROLE_POOL = {4: (3, 2), 5: (3, 2), 6: (4, 2), 7: (5, 3), 8: (5, 3)}      # 인원: (생쥐 카드, 첩자 카드)
KIND_NAME = {"cheese": "치즈", "empty": "빈 상자", "cat": "고양이"}


def hand_size(round_no):
    return FIRST_HAND + 1 - round_no


def box_counts(n):
    return {"cheese": n, "cat": 1, "empty": FIRST_HAND * n - n - 1}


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
    return {"turn_times": TURN_OPTIONS, "rounds": ROUNDS}


def default_settings():
    return {"turn_time": 0, "know": False}


def update_settings(settings, data, n):
    if "know" in data:
        settings["know"] = data["know"] is True
    if "turn_time" in data:
        try:
            v = int(data["turn_time"])
        except (TypeError, ValueError):
            raise GameError("잘못된 값입니다.")
        if v not in TURN_OPTIONS:
            raise GameError("고를 수 없는 값입니다.")
        settings["turn_time"] = v
    return settings


def lobby_view(settings, n):
    m = max(INFO["min"], min(INFO["max"], n))
    mice, spies = ROLE_POOL[m]
    return {"turn_time": settings["turn_time"], "know": settings["know"], "preview_n": m,
            "mice": mice, "spies": spies, "boxes": box_counts(m), "errors": validate(n)}


def create(players, settings, rng=None, clock=None):
    return HushGame(players, settings, rng=rng, clock=clock)


# ---------------------------------------------------------------------------
# 게임
# ---------------------------------------------------------------------------

class HushGame:
    """단계(phase): play (돌아가며 상자 열기) → sum (라운드 정리) → play … → end

    boxes    {pid: [{"k": "cheese"|"empty"|"cat", "open": bool}, ...]} 지금 앞에 놓인 상자.
             k는 열린 상자만 모두에게 보인다. 주인도 자리는 모르고 개수만 안다.
    history  라운드별 [{"round", "hand", "claims", "opens", "deal"}]. deal(실제 내용)은 게임이 끝나야 공개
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
        self.turn_time = int(settings.get("turn_time", 0))
        if self.turn_time not in TURN_OPTIONS:
            raise GameError("잘못된 설정입니다.")
        self.know = settings.get("know") is True

        mice, spies = ROLE_POOL[self.n]
        pool = ["mouse"] * mice + ["spy"] * spies
        self.rng.shuffle(pool)
        self.roles = dict(zip(self.order, pool))
        self.spare = pool[self.n:]                  # 쓰지 않은 역할 카드 (끝나야 공개)

        self.found = 0
        self.history = []
        self.log = []
        self.last = None                            # 마지막으로 연 상자 {"by", "target", "idx", "k", "seq"}
        self.seq = 0
        self.next_at = None
        self.winner = None                          # "mouse" | "spy"
        self.reason = ""
        self.round = 0
        self.turn = None
        self.deadline = None
        self._log(f"게임 시작! {self.n}명 · 치즈 {self.n}개 · 고양이 1마리" + (" · 첩자끼리 알기" if self.know else ""))
        counts = box_counts(self.n)
        self._deal([k for k, c in counts.items() for _ in range(c)], self.rng.choice(self.order))

    # ---------- helpers ----------
    def _log(self, text):
        self.log.append(text)

    @property
    def cur(self):
        return self.history[-1]

    @property
    def opens_left(self):
        return self.n - len(self.cur["opens"])

    def _set_turn(self, p):
        self.turn = p
        self.deadline = self.clock() + self.turn_time if self.turn_time else None

    def _deal(self, kinds, starter):
        self.round += 1
        size = hand_size(self.round)
        assert len(kinds) == size * self.n
        self.rng.shuffle(kinds)
        self.boxes = {p: [{"k": k, "open": False} for k in kinds[i * size:(i + 1) * size]]
                      for i, p in enumerate(self.order)}
        self.history.append({"round": self.round, "hand": size, "claims": {}, "opens": [],
                             "deal": {p: self._count(p) for p in self.order}})
        self.phase = "play"
        self.next_at = None
        self._log(f"— 라운드 {self.round}/{ROUNDS} · 상자 {size}개씩 · {self.names[starter]}님부터")
        self._set_turn(starter)

    def _count(self, p, closed_only=False):
        out = {"cheese": 0, "cat": 0, "empty": 0}
        for b in self.boxes[p]:
            if not (closed_only and b["open"]):
                out[b["k"]] += 1
        return out

    def _check_player(self, pid):
        if pid not in self.names:
            raise GameError("이 게임의 참가자가 아닙니다.")
        if self.phase == "end":
            raise GameError("게임이 끝났습니다.")
        if self.phase != "play":
            raise GameError("라운드를 정리하는 중이에요. 잠시만 기다려 주세요.")

    # ---------- actions ----------
    def open(self, pid, target, idx):
        self._check_player(pid)
        if pid != self.turn:
            raise GameError("내 차례가 아닙니다.")
        if target not in self.names:
            raise GameError("상자를 골라 주세요.")
        if target == pid:
            raise GameError("내 상자는 열 수 없어요. 다른 사람의 상자를 골라 주세요.")
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            raise GameError("상자를 골라 주세요.")
        if not 0 <= idx < len(self.boxes[target]):
            raise GameError("없는 상자입니다.")
        box = self.boxes[target][idx]
        if box["open"]:
            raise GameError("이미 열린 상자예요.")
        box["open"] = True
        self.seq += 1
        self.last = {"by": pid, "target": target, "idx": idx, "k": box["k"], "seq": self.seq}
        self.cur["opens"].append({"by": pid, "target": target, "k": box["k"]})
        who = f"{self.names[pid]} → {self.names[target]}님의 상자"
        if box["k"] == "cat":
            self._log(f"🐱 {who}: 고양이가 깼다!")
            self._end("spy", f"{self.names[pid]}님이 {self.names[target]}님의 상자를 열어 고양이를 깨웠어요!")
            return
        if box["k"] == "cheese":
            self.found += 1
            self._log(f"🧀 {who}: 치즈! ({self.found}/{self.n})")
            if self.found == self.n:
                self._end("mouse", f"치즈 {self.n}개를 모두 찾았어요!")
                return
        else:
            self._log(f"📦 {who}: 텅 비었다")
        if self.opens_left > 0:
            self._set_turn(target)
            return
        if self.round == ROUNDS:
            self._end("spy", f"날이 밝았어요! 치즈를 {self.n - self.found}개 못 찾았어요.")
            return
        self.phase = "sum"
        self.turn = None
        self.deadline = None
        self.next_at = self.clock() + SUM_SECS

    def claim(self, pid, cheese, cat):
        self._check_player(pid)
        try:
            cheese = int(cheese)
        except (TypeError, ValueError):
            raise GameError("치즈가 몇 개인지 골라 주세요.")
        if not 0 <= cheese <= self.cur["hand"]:
            raise GameError("상자 수보다 많이 말할 수 없어요.")
        if not isinstance(cat, bool):
            raise GameError("고양이가 있는지 없는지 골라 주세요.")
        if cheese + cat > self.cur["hand"]:
            raise GameError("상자 수보다 많이 말할 수 없어요.")
        said = {"cheese": cheese, "cat": cat}
        if self.cur["claims"].get(pid) == said:
            return
        self.cur["claims"][pid] = said
        self._log(f"💬 {self.names[pid]}: 치즈 {cheese}개, 고양이 {'있어요' if cat else '없어요'}")

    def skip(self, is_host):
        """방장: 라운드 정리 화면을 건너뛰고 바로 다음 라운드"""
        if not is_host:
            raise GameError("방장만 할 수 있습니다.")
        if self.phase != "sum":
            raise GameError("지금은 건너뛸 수 없습니다.")
        self._next_round()

    def act(self, pid, kind, data):
        self.tick()
        if kind == "open":
            # 화면을 보고 누른 뒤 라운드가 바뀌었으면(시간 초과 등) 엉뚱한 상자가 열리지 않게 막는다
            if data.get("seq") is not None and data.get("seq") != self.seq:
                raise GameError("그 사이에 상황이 바뀌었어요. 다시 골라 주세요.")
            self.open(pid, data.get("target"), data.get("idx"))
        elif kind == "claim":
            self.claim(pid, data.get("cheese"), data.get("cat"))
        elif kind == "skip":
            self.skip(bool(data.get("is_host")))
        else:
            raise GameError("알 수 없는 요청입니다.")

    # ---------- flow ----------
    def tick(self):
        now = self.clock()
        if self.phase == "play" and self.deadline is not None and now >= self.deadline:
            p = self.turn
            self._log(f"⏰ {self.names[p]}님 시간 초과 — 아무 상자나 엽니다.")
            self.open(p, *self.rng.choice([(q, i) for q in self.order if q != p
                                           for i, b in enumerate(self.boxes[q]) if not b["open"]]))
        elif self.phase == "sum" and self.next_at is not None and now >= self.next_at:
            self._next_round()

    def _next_round(self):
        rest = [b["k"] for p in self.order for b in self.boxes[p] if not b["open"]]
        self._deal(rest, self.last["target"])

    def _end(self, winner, reason):
        self.phase = "end"
        self.turn = None
        self.deadline = None
        self.next_at = None
        self.winner = winner
        self.reason = reason
        side = "🐭 생쥐 편" if winner == "mouse" else "🕵️ 고양이 편"
        self._log(f"🏁 {reason}")
        self._log(f"🏆 {side} 승리! 고양이 편은 " + (", ".join(self.names[p] for p in self.order if self.roles[p] == "spy")) + "님")

    # ---------- information ----------
    def view_for(self, pid):
        me = pid if pid in self.names else None
        ended = self.phase == "end"
        now = self.clock()

        def left(t):
            return None if t is None else round(max(0.0, t - now), 2)

        mates = None
        if me and self.know and self.roles[me] == "spy":
            mates = [p for p in self.order if p != me and self.roles[p] == "spy"]
        mice, spies = ROLE_POOL[self.n]
        return {
            "phase": self.phase,
            "order": self.order,
            "names": self.names,
            "me": me,
            "round": self.round,
            "rounds": ROUNDS,
            "hand": self.cur["hand"],
            "found": self.found,
            "cheese": self.n,
            "opens_left": self.opens_left,
            "pool": {"mice": mice, "spies": spies},
            "know": self.know,
            "role": self.roles[me] if me else None,
            "mates": mates,
            "dealt": self.cur["deal"][me] if me else None,              # 이번 라운드에 받은 내 상자 내용 (개수만)
            "left": self._count(me, closed_only=True) if me else None,   # 그중 아직 안 열린 것
            "boxes": {p: [{"k": b["k"] if b["open"] or ended else None, "open": b["open"]} for b in self.boxes[p]]
                      for p in self.order},
            "claims": self.cur["claims"],
            "turn": self.turn,
            "turn_time": self.turn_time,
            "turn_left": left(self.deadline),
            "next_in": left(self.next_at),
            "next_starter": self.last["target"] if self.phase == "sum" else None,
            "last": self.last,
            "seq": self.seq,
            "history": [{k: v for k, v in h.items() if ended or k != "deal"} for h in self.history],
            "roles": self.roles if ended else None,
            "spare": self.spare if ended else None,
            "winner": self.winner,
            "reason": self.reason,
            "log": self.log[-80:],
        }
