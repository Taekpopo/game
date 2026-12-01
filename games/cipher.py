"""숫자 암호 — 상대의 숨은 숫자 타일을 추리해 맞히는 2~4인 게임.

규칙 요약
  - 검정/흰색 0~11 타일 24개 (+ 선택: 색깔별 조커 1개씩).
  - 2~3명은 4개, 4명은 3개씩 받는다. 타일은 항상 작은 수 → 큰 수, 같은 수면 검정이 왼쪽.
  - 내 차례: 남은 타일 더미에서 원하는 색을 1개 뽑고, 상대의 숨은 타일 하나를 골라 숫자를 말한다.
      맞히면 그 타일이 공개되고, 계속 추측하거나 멈출 수 있다(멈추면 뽑은 타일을 숨긴 채 내 줄에 넣음).
      틀리면 뽑은 타일을 공개한 채 내 줄에 넣고 차례가 끝난다.
      더미가 비었을 때 틀리면 내 숨은 타일 하나를 골라 공개해야 한다.
  - 조커는 어느 자리에나 직접 놓을 수 있다. 추측할 때는 '조커'라고 말해야 맞는다.
  - 타일이 모두 공개된 사람은 탈락. 마지막까지 숨은 타일이 남은 사람이 승리.
"""
import random

from .common import GameError

INFO = {
    "id": "cipher",
    "title": "숫자 암호",
    "icon": "🔢",
    "tagline": "상대의 숨겨진 숫자 타일을 추리해서 맞히는 두뇌 게임",
    "min": 2,
    "max": 4,
    "time": "15~30분",
}

COLORS = ("b", "w")
COLOR_NAME = {"b": "검정", "w": "흰색"}
MAX_NUM = 11
JOKER = "J"


def hand_size(n):
    return 3 if n >= 4 else 4


def label(t):
    return "조커" if t["num"] is None else str(t["num"])


def sort_key(t):
    return (t["num"], 0 if t["color"] == "b" else 1)


# ---------------------------------------------------------------------------
# 모듈 인터페이스
# ---------------------------------------------------------------------------

def client_meta():
    return {"max_num": MAX_NUM, "hand_sizes": {n: hand_size(n) for n in range(INFO["min"], INFO["max"] + 1)}}


def default_settings():
    return {"jokers": False}


def update_settings(settings, data, n):
    if "jokers" in data:
        settings["jokers"] = bool(data["jokers"])
    return settings


def validate(n):
    if n < INFO["min"]:
        return [f"최소 {INFO['min']}명이 필요합니다. (현재 {n}명)"]
    if n > INFO["max"]:
        return [f"최대 {INFO['max']}명까지 가능합니다."]
    return []


def lobby_view(settings, n):
    return {
        "jokers": settings["jokers"],
        "errors": validate(n),
        "hand_size": hand_size(max(INFO["min"], min(INFO["max"], n))),
    }


def create(players, settings, rng=None):
    return CipherGame(players, settings, rng=rng)


# ---------------------------------------------------------------------------
# 게임
# ---------------------------------------------------------------------------

class CipherGame:
    def __init__(self, players, settings, rng=None):
        self.rng = rng or random.Random()
        self.n = len(players)
        errors = validate(self.n)
        if errors:
            raise GameError(errors[0])
        self.order = [p for p, _ in players]
        self.names = dict(players)
        self.jokers = bool(settings.get("jokers"))

        tiles = [{"color": c, "num": k, "revealed": False} for c in COLORS for k in range(MAX_NUM + 1)]
        if self.jokers:
            tiles += [{"color": c, "num": None, "revealed": False} for c in COLORS]
        self.rng.shuffle(tiles)
        for i, t in enumerate(tiles):
            t["id"] = i
        self.total_tiles = len(tiles)
        self.pool = tiles
        self.hands = {p: [] for p in self.order}
        self.pending = {p: [] for p in self.order}   # 시작할 때 받은 조커 (자리 정하기 전)
        for p in self.order:
            for _ in range(hand_size(self.n)):
                t = self.pool.pop()
                if t["num"] is None:
                    self.pending[p].append(t)
                else:
                    self._insert(p, t)

        self.out = []                 # 탈락 순서대로
        self.turn = self.rng.randrange(self.n)
        self.drawn = None             # 이번 차례에 뽑은 타일
        self.placing = None           # 자리를 정해야 하는 조커
        self.streak = 0               # 이번 차례 연속 정답 수
        self.last_guess = None
        self.history = []
        self.log = []
        self.winner = None
        self.reason = ""
        self.phase = "setup"

        self._log(f"게임 시작! {self.n}명 · 1인당 타일 {hand_size(self.n)}개" + (" · 조커 사용" if self.jokers else ""))
        if any(self.pending.values()):
            self._log("조커를 받은 사람은 먼저 조커를 놓을 자리를 정합니다.")
        else:
            self._start_turn()

    # ---------- helpers ----------
    @property
    def current(self):
        return self.order[self.turn]

    def _log(self, text):
        self.log.append(text)

    def _check(self, pid, phases, current=True):
        if pid not in self.hands:
            raise GameError("이 게임의 참가자가 아닙니다.")
        if self.phase not in phases:
            raise GameError("지금은 할 수 없는 행동입니다.")
        if current and pid != self.current:
            raise GameError("내 차례가 아닙니다.")

    def _insert(self, pid, t):
        """숫자 타일은 정해진 자리에 자동으로 들어간다 (조커는 그대로 둔 채)."""
        hand = self.hands[pid]
        key = sort_key(t)
        idx = len(hand)
        for i, x in enumerate(hand):
            if x["num"] is not None and sort_key(x) > key:
                idx = i
                break
        hand.insert(idx, t)

    def hidden_count(self, pid):
        return sum(1 for t in self.hands[pid] if not t["revealed"])

    def alive(self):
        return [p for p in self.order if p not in self.out]

    def _check_out(self, pid):
        if pid not in self.out and self.hidden_count(pid) == 0 and not (pid == self.current and self.drawn):
            self.out.append(pid)
            self._log(f"💥 {self.names[pid]}님의 타일이 모두 공개되어 탈락했습니다.")

    def _check_winner(self):
        alive = self.alive()
        if len(alive) == 1:
            self.phase = "end"
            self.winner = alive[0]
            self.reason = f"{self.names[alive[0]]}님이 마지막까지 암호를 지켜냈습니다."
            self._log(f"🏆 {self.names[alive[0]]}님 승리!")
            return True
        return False

    def _start_turn(self):
        self.drawn = None
        self.streak = 0
        self.phase = "draw" if self.pool else "guess"
        self._log(f"— {self.names[self.current]}님 차례" + ("" if self.pool else " (남은 타일 없음)"))

    def _end_turn(self):
        pid = self.current
        self._check_out(pid)
        if self._check_winner():
            return
        while True:
            self.turn = (self.turn + 1) % self.n
            if self.current not in self.out:
                break
        self._start_turn()

    def _put_drawn(self, revealed):
        """뽑은 타일을 내 줄에 넣는다. 조커면 자리를 고르는 단계로."""
        t = self.drawn
        self.drawn = None
        if t is None:
            self._end_turn()
            return
        t["revealed"] = revealed
        if t["num"] is None:
            self.placing = t
            self.phase = "place"
        else:
            self._insert(self.current, t)
            self._end_turn()

    # ---------- actions ----------
    def place(self, pid, slot):
        """조커를 놓을 자리(0 ~ 타일 수)를 정한다."""
        if self.phase == "setup":
            self._check(pid, ("setup",), current=False)
            if not self.pending[pid]:
                raise GameError("놓을 조커가 없습니다.")
            t = self.pending[pid][0]
        else:
            self._check(pid, ("place",))
            t = self.placing
        hand = self.hands[pid]
        try:
            slot = int(slot)
        except (TypeError, ValueError):
            raise GameError("자리를 골라 주세요.")
        if not 0 <= slot <= len(hand):
            raise GameError("놓을 수 없는 자리입니다.")
        hand.insert(slot, t)
        if self.phase == "setup":
            self.pending[pid].pop(0)
            if not any(self.pending.values()):
                self._log("모두 조커 자리를 정했습니다.")
                self._start_turn()
        else:
            self.placing = None
            self._end_turn()

    def draw(self, pid, color):
        self._check(pid, ("draw",))
        options = [t for t in self.pool if t["color"] == color]
        if not options:
            raise GameError(f"남은 {COLOR_NAME.get(color, '?')} 타일이 없습니다.")
        t = self.rng.choice(options)
        self.pool.remove(t)
        self.drawn = t
        self.phase = "guess"
        self._log(f"{self.names[pid]}님이 {COLOR_NAME[color]} 타일을 뽑았습니다.")

    def guess(self, pid, target, idx, value):
        self._check(pid, ("guess",))
        if target not in self.hands or target == pid:
            raise GameError("상대의 타일을 골라 주세요.")
        if target in self.out:
            raise GameError("이미 탈락한 사람입니다.")
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            raise GameError("타일을 골라 주세요.")
        hand = self.hands[target]
        if not 0 <= idx < len(hand):
            raise GameError("없는 타일입니다.")
        t = hand[idx]
        if t["revealed"]:
            raise GameError("이미 공개된 타일입니다.")
        if value == JOKER:
            if not self.jokers:
                raise GameError("이번 게임에는 조커가 없습니다.")
        else:
            try:
                value = int(value)
            except (TypeError, ValueError):
                raise GameError("숫자를 골라 주세요.")
            if not 0 <= value <= MAX_NUM:
                raise GameError(f"0부터 {MAX_NUM}까지만 말할 수 있습니다.")
        correct = (t["num"] is None) if value == JOKER else (t["num"] == value)
        said = "조커" if value == JOKER else str(value)
        rec = {"by": pid, "target": target, "idx": idx, "color": t["color"], "value": value, "correct": correct}
        self.history.append(rec)
        self.last_guess = rec
        where = f"{self.names[target]}님의 {idx + 1}번째({COLOR_NAME[t['color']]}) 타일"
        if correct:
            t["revealed"] = True
            self.streak += 1
            self._log(f"⭕ {self.names[pid]}: {where}은(는) {said}? → 정답!")
            self._check_out(target)
            if self._check_winner():
                return
            self.phase = "continue"
        else:
            self._log(f"❌ {self.names[pid]}: {where}은(는) {said}? → 틀림")
            if self.drawn:
                self._log(f"{self.names[pid]}님이 뽑은 타일({COLOR_NAME[self.drawn['color']]} {label(self.drawn)})이 공개됩니다.")
                self._put_drawn(revealed=True)
            else:
                self.phase = "reveal"

    def decide(self, pid, again):
        self._check(pid, ("continue",))
        if again:
            self.phase = "guess"
        else:
            self._log(f"{self.names[pid]}님이 추측을 멈췄습니다.")
            self._put_drawn(revealed=False)

    def reveal_own(self, pid, idx):
        self._check(pid, ("reveal",))
        try:
            idx = int(idx)
        except (TypeError, ValueError):
            raise GameError("공개할 타일을 골라 주세요.")
        hand = self.hands[pid]
        if not 0 <= idx < len(hand) or hand[idx]["revealed"]:
            raise GameError("숨겨진 내 타일을 골라 주세요.")
        hand[idx]["revealed"] = True
        self._log(f"{self.names[pid]}님이 자기 타일 하나({COLOR_NAME[hand[idx]['color']]} {label(hand[idx])})를 공개했습니다.")
        self._end_turn()

    def act(self, pid, kind, data):
        if kind == "place":
            self.place(pid, data.get("slot"))
        elif kind == "draw":
            self.draw(pid, data.get("color"))
        elif kind == "guess":
            self.guess(pid, data.get("target"), data.get("idx"), data.get("value"))
        elif kind == "decide":
            self.decide(pid, bool(data.get("again")))
        elif kind == "reveal":
            self.reveal_own(pid, data.get("idx"))
        else:
            raise GameError("알 수 없는 요청입니다.")

    # ---------- information ----------
    def _tile_view(self, t, owner, viewer):
        v = {"color": t["color"], "revealed": t["revealed"]}
        if t["revealed"] or owner == viewer or self.phase == "end":
            v["num"] = JOKER if t["num"] is None else t["num"]
        return v

    def view_for(self, pid):
        def tv(t, owner):
            return self._tile_view(t, owner, pid)
        cur = self.current
        return {
            "phase": self.phase,
            "n": self.n,
            "order": self.order,
            "names": self.names,
            "turn": cur,
            "jokers": self.jokers,
            "max_num": MAX_NUM,
            "hands": {p: [tv(t, p) for t in self.hands[p]] for p in self.order},
            "out": self.out,
            "pool": {c: sum(1 for t in self.pool if t["color"] == c) for c in COLORS},
            "drawn": tv(self.drawn, cur) if self.drawn else None,
            "placing": tv(self.placing, cur) if self.placing else None,
            "pending": {p: len(v) for p, v in self.pending.items() if v},
            "my_pending": [tv(t, pid) for t in self.pending.get(pid, [])],
            "streak": self.streak,
            "last_guess": self.last_guess,
            "log": self.log[-80:],
            "winner": self.winner,
            "reason": self.reason,
            "me": pid if pid in self.hands else None,
        }
