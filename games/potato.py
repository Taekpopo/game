"""뜨거운 감자 — 얼음 하나를 올려 떠넘길까, 그냥 가져갈까? 점수가 가장 낮으면 이기는 2~7인 눈치 게임.

규칙 요약
  - 3~35 숫자가 적힌 감자 카드 33장 중 몇 장(기본 9장)을 아무도 모르게 빼고 섞는다.
  - 각자 얼음을 받는다. (2~5명 11개, 6명 9개, 7명 7개)
  - 가운데 감자 한 장을 뒤집는다. 내 차례에는 둘 중 하나:
      넘기기   내 얼음 1개를 감자 위에 올리고 다음 사람에게 넘긴다. (얼음이 없으면 못 넘김)
      가져가기  감자와 그 위의 얼음을 모두 가져간다. 그리고 내가 새 감자를 뒤집고 다시 내 차례.
  - 감자 더미가 떨어지면 끝. 점수 = 내 감자 숫자의 합 − 내 얼음 개수.
    단, 이어진 숫자(예: 27·28·29)는 줄줄이 감자라서 가장 작은 숫자(27)만 센다.
  - 점수가 가장 낮은 사람이 승리. (같으면 공동 순위)
  - 얼음 숨기기(설정, 기본 켬): 다른 사람의 얼음 개수는 끝날 때까지 안 보인다.
"""
import random
import time

from .common import GameError

INFO = {
    "id": "potato",
    "title": "뜨거운 감자",
    "icon": "🥔",
    "tagline": "얼음 하나 올려서 떠넘길까, 그냥 가져갈까? 점수가 가장 낮으면 승리",
    "min": 2,
    "max": 7,
    "time": "15~20분",
}

LOW, HIGH = 3, 35
REMOVE_OPTIONS = (5, 9, 12)
TURN_OPTIONS = (0, 15, 30)              # 차례 제한 시간(초). 0 = 없음


def chips_for(n):
    return 11 if n <= 5 else (9 if n == 6 else 7)


def runs(cards):
    """줄줄이 감자 묶기: [3, 4, 5, 9, 11, 12] → [[3, 4, 5], [9], [11, 12]]"""
    out = []
    for c in sorted(cards):
        if out and c == out[-1][-1] + 1:
            out[-1].append(c)
        else:
            out.append([c])
    return out


def card_points(cards):
    return sum(r[0] for r in runs(cards))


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
    return {"low": LOW, "high": HIGH, "remove_options": REMOVE_OPTIONS, "turn_times": TURN_OPTIONS}


def default_settings():
    return {"remove": 9, "hide": True, "turn_time": 0}


def update_settings(settings, data, n):
    if "hide" in data:
        settings["hide"] = data["hide"] is True
    for key, allowed in (("remove", REMOVE_OPTIONS), ("turn_time", TURN_OPTIONS)):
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
    return {"remove": settings["remove"], "hide": settings["hide"], "turn_time": settings["turn_time"],
            "chips": chips_for(m), "cards": HIGH - LOW + 1 - settings["remove"], "errors": validate(n)}


def create(players, settings, rng=None, clock=None):
    return PotatoGame(players, settings, rng=rng, clock=clock)


# ---------------------------------------------------------------------------
# 게임
# ---------------------------------------------------------------------------

class PotatoGame:
    """단계(phase): play → end

    deck     남은 감자 (맨 뒤가 다음에 뒤집을 카드). 빼 둔 카드는 removed (끝나야 공개)
    card     지금 가운데 감자, pot = 그 위의 얼음
    cards    각자 가져간 감자 (모두에게 보임), chips = 각자 얼음 (숨기기 설정이면 본인만)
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
        self.remove = int(settings.get("remove", 9))
        self.turn_time = int(settings.get("turn_time", 0))
        if self.remove not in REMOVE_OPTIONS or self.turn_time not in TURN_OPTIONS:
            raise GameError("잘못된 설정입니다.")
        self.hide = settings.get("hide", True) is not False
        deck = list(range(LOW, HIGH + 1))
        self.rng.shuffle(deck)
        self.removed = sorted(deck[:self.remove])
        self.deck = deck[self.remove:]
        self.start_chips = chips_for(self.n)
        self.chips = {p: self.start_chips for p in self.order}
        self.cards = {p: [] for p in self.order}
        self.log = []
        self.last = None
        self.ranking = None
        self.winners = None
        self.reason = ""
        self.phase = "play"
        self.deadline = None
        self._log(f"게임 시작! {self.n}명 · 얼음 {self.start_chips}개씩 · 감자 {len(self.deck)}장 "
                  f"({self.remove}장은 몰래 뺌)" + (" · 얼음 숨기기" if self.hide else ""))
        self._flip()
        self._set_turn(self.rng.choice(self.order))

    # ---------- helpers ----------
    def _log(self, text):
        self.log.append(text)

    def _set_turn(self, p):
        self.turn = p
        self.deadline = self.clock() + self.turn_time if self.turn_time else None

    def _flip(self):
        self.card = self.deck.pop()
        self.pot = 0

    def score(self, p):
        return card_points(self.cards[p]) - self.chips[p]

    def _check(self, pid):
        if pid not in self.names:
            raise GameError("이 게임의 참가자가 아닙니다.")
        if self.phase != "play":
            raise GameError("게임이 끝났습니다.")
        if pid != self.turn:
            raise GameError("내 차례가 아닙니다.")

    # ---------- actions ----------
    def pass_(self, pid):
        self._check(pid)
        if self.chips[pid] <= 0:
            raise GameError("얼음이 없어서 넘길 수 없어요. 가져가야 해요!")
        self.chips[pid] -= 1
        self.pot += 1
        self.last = {"pid": pid, "kind": "pass", "card": self.card, "pot": self.pot}
        self._log(f"🧊 {self.names[pid]}: {self.card} 감자에 얼음 올리고 넘김 (얼음 {self.pot}개)")
        i = self.order.index(pid)
        self._set_turn(self.order[(i + 1) % self.n])

    def take(self, pid):
        self._check(pid)
        card, pot = self.card, self.pot
        self.cards[pid].append(card)
        self.cards[pid].sort()
        self.chips[pid] += pot
        self.last = {"pid": pid, "kind": "take", "card": card, "pot": pot}
        self._log(f"🥔 {self.names[pid]}: {card} 감자를 가져감" + (f" + 얼음 {pot}개" if pot else ""))
        if not self.deck:
            self._end()
            return
        self._flip()
        self._set_turn(pid)                      # 가져간 사람이 새 감자로 다시

    def act(self, pid, kind, data):
        self.tick()
        if kind == "pass":
            self.pass_(pid)
        elif kind == "take":
            self.take(pid)
        else:
            raise GameError("알 수 없는 요청입니다.")

    # ---------- flow ----------
    def tick(self):
        if self.phase == "play" and self.deadline is not None and self.clock() >= self.deadline:
            p = self.turn
            self._log(f"⏰ {self.names[p]}님 시간 초과")
            if self.chips[p] > 0:
                self.pass_(p)
            else:
                self.take(p)

    def _end(self):
        self.phase = "end"
        self.turn = None
        self.deadline = None
        self.card = None
        self.pot = 0
        order = sorted(self.order, key=lambda p: (self.score(p), self.order.index(p)))
        self.ranking = []
        for i, p in enumerate(order):
            s = self.score(p)
            place = i + 1 if i == 0 or s != self.ranking[-1]["score"] else self.ranking[-1]["place"]
            self.ranking.append({"pid": p, "place": place, "score": s, "points": card_points(self.cards[p]),
                                 "chips": self.chips[p]})
        self.winners = [r["pid"] for r in self.ranking if r["place"] == 1]
        self.reason = ", ".join(self.names[p] for p in self.winners) + f"님 승리! ({self.ranking[0]['score']}점)"
        self._log("🏁 감자가 모두 떨어졌어요. 빼 둔 감자: " + ", ".join(map(str, self.removed)))
        self._log("🏆 " + self.reason)

    # ---------- information ----------
    def view_for(self, pid):
        me = pid if pid in self.names else None
        ended = self.phase == "end"
        show = {p: (not self.hide or ended or p == me) for p in self.order}
        return {
            "phase": self.phase,
            "order": self.order,
            "names": self.names,
            "me": me,
            "card": self.card,
            "pot": self.pot,
            "deck": len(self.deck),
            "removed_count": self.remove,
            "removed": self.removed if ended else None,
            "start_chips": self.start_chips,
            "hide": self.hide,
            "cards": self.cards,
            "chips": {p: (self.chips[p] if show[p] else None) for p in self.order},
            "points": {p: card_points(self.cards[p]) for p in self.order},
            "score": {p: (self.score(p) if show[p] else None) for p in self.order},
            "turn": self.turn,
            "turn_time": self.turn_time,
            "turn_left": None if self.deadline is None else round(max(0.0, self.deadline - self.clock()), 2),
            "last": self.last,
            "ranking": self.ranking,
            "winners": self.winners,
            "reason": self.reason,
            "log": self.log[-80:],
        }
