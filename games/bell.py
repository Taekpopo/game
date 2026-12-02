"""딱 다섯 — 같은 과일이 '딱 5개'가 되는 순간 종을 치는 2~8인 순발력 게임.

규칙 요약
  - 과일 카드 56장: 과일 4종 × (1개짜리 5장, 2개 3장, 3개 3장, 4개 2장, 5개 1장). 5명 이상이면 2벌.
  - 카드를 모두에게 똑같이 나눠 뒷면으로 쌓는다. (나누고 남는 카드는 뺀다)
  - 차례대로 맨 위 카드를 한 장씩 뒤집어 내 앞 '펼친 더미'에 올린다. 보이는 건 각 더미의 맨 위 카드뿐.
  - 보이는 카드에서 어떤 과일이든 합이 딱 5개면 종을 친다.
      맞으면: 가장 빠른 사람이 펼친 카드를 모두 가져가 자기 뒷면 더미 밑에 넣고, 다음 카드를 뒤집는다.
      틀리면: 종을 친 사람이 다른 사람들에게 카드를 1장씩 준다. 줄 카드가 모자라면 탈락.
  - 뒤집을 카드가 없으면 차례를 건너뛴다(종은 칠 수 있음). 펼친 카드까지 모두 잃으면 탈락.
  - 마지막 한 명이 남거나, 제한 시간이 끝나거나, 아무도 뒤집을 카드가 없으면 끝.
    카드를 가장 많이 가진 사람이 승리 (탈락한 사람은 늦게 탈락할수록 높은 순위).

공정한 판정 (인터넷 속도 차이 보정)
  - 각자의 브라우저가 '카드가 화면에 나타난 순간 → 종을 친 순간'(반응 시간)을 재서 보낸다.
  - 첫 종소리가 도착하면 WINDOW초 동안 다른 종소리를 더 받은 뒤, 반응 시간이 가장 짧은 사람이 이긴다.
  - 카드가 바뀐 직후(LATE초 안)에 도착한 종소리는 바로 앞 화면을 보고 친 것으로 인정한다.
  - 카드를 뒤집은 뒤 GAP초 동안은 다음 카드를 뒤집을 수 없다. (모두가 볼 시간)
"""
import math
import random
import secrets
import time

from .common import GameError

INFO = {
    "id": "bell",
    "title": "딱 다섯",
    "icon": "🔔",
    "tagline": "같은 과일이 딱 5개가 되는 순간, 누구보다 먼저 종을 쳐라! 순발력 파티 게임",
    "min": 2,
    "max": 8,
    "time": "5~10분",
}

FRUITS = [
    {"id": "grape", "emoji": "🍇", "name": "포도", "color": "#8e5bd6"},
    {"id": "lemon", "emoji": "🍋", "name": "레몬", "color": "#e0b400"},
    {"id": "melon", "emoji": "🍉", "name": "수박", "color": "#e04f5f"},
    {"id": "kiwi", "emoji": "🥝", "name": "키위", "color": "#5aa02c"},
]
FRUIT_IDS = [f["id"] for f in FRUITS]
FRUIT_NAME = {f["id"]: f["name"] for f in FRUITS}
COPIES = {1: 5, 2: 3, 3: 3, 4: 2, 5: 1}     # 과일 하나당 '그려진 개수: 카드 장수' (14장)
TARGET = 5
DECK_SIZE = len(FRUITS) * sum(COPIES.values())   # 56

FLIP_TIMES = (0, 3, 5, 8)        # 자동 뒤집기 (초, 0 = 끔)
GAME_MINUTES = (0, 3, 5, 10)     # 게임 시간 (분, 0 = 제한 없음)

FIRST_DELAY = 1.5   # 시작 직후 첫 카드를 뒤집을 수 있을 때까지
GAP = 0.8           # 카드를 뒤집은 뒤 다음 카드를 뒤집을 수 있을 때까지
WINDOW = 0.6        # 첫 종소리 뒤 다른 종소리를 더 받는 시간
LATE = 0.5          # 카드가 바뀐 직후 '직전 화면' 기준 종소리를 인정하는 시간
PAUSE_OK = 1.8      # 판정 결과를 보여 주는 시간 (그동안 뒤집기·종 멈춤)
PAUSE_BAD = 1.4
STALL = 3.0         # 아무도 뒤집을 카드가 없을 때 마지막 종을 기다리는 시간
MAX_RT = 10000      # 반응 시간 최댓값 (ms)


def make_deck(decks=1):
    return [(f, k) for _ in range(decks) for f in FRUIT_IDS for k, c in COPIES.items() for _ in range(c)]


def deck_count(n):
    return 1 if n <= 4 else 2


def cards_each(n):
    return DECK_SIZE * deck_count(n) // n


def fives(cards):
    """보이는 카드 [(과일, 개수), ...] 에서 합이 딱 5인 과일 목록"""
    total = {}
    for f, k in cards:
        total[f] = total.get(f, 0) + k
    return [f for f in FRUIT_IDS if total.get(f) == TARGET]


# ---------------------------------------------------------------------------
# 모듈 인터페이스
# ---------------------------------------------------------------------------

def client_meta():
    return {"fruits": FRUITS, "copies": COPIES, "target": TARGET, "deck": DECK_SIZE,
            "flip_times": FLIP_TIMES, "minutes": GAME_MINUTES}


def default_settings():
    return {"flip_time": 5, "minutes": 5}


def update_settings(settings, data, n):
    for key, allowed in (("flip_time", FLIP_TIMES), ("minutes", GAME_MINUTES)):
        if key in data:
            try:
                value = int(data[key])
            except (TypeError, ValueError):
                raise GameError("잘못된 값입니다.")
            if value not in allowed:
                raise GameError("고를 수 없는 값입니다.")
            settings[key] = value
    return settings


def validate(n):
    if n < INFO["min"]:
        return [f"최소 {INFO['min']}명이 필요합니다. (현재 {n}명)"]
    if n > INFO["max"]:
        return [f"최대 {INFO['max']}명까지 가능합니다."]
    return []


def lobby_view(settings, n):
    m = max(INFO["min"], min(INFO["max"], n))
    return {
        "flip_time": settings["flip_time"],
        "minutes": settings["minutes"],
        "decks": deck_count(m),
        "cards": cards_each(m),
        "errors": validate(n),
    }


def create(players, settings, rng=None, clock=None):
    return BellGame(players, settings, rng=rng, clock=clock)


# ---------------------------------------------------------------------------
# 게임
# ---------------------------------------------------------------------------

class BellGame:
    """단계(phase): play → end

    down[p]  뒷면 더미 (마지막 원소가 맨 위)
    up[p]    펼친 더미 (마지막 원소가 맨 위 = 보이는 카드). 탈락해도 가져가기 전까지 남아 있음
    seq      보이는 카드가 바뀔 때마다 1씩 증가. 종을 칠 때 '어느 화면을 보고 쳤는지' 확인용
    judge    종소리를 모으는 중이면 {"until", "hits": {pid: {"rt", "ok", "n"}}}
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
        self.seat = {p: i for i, p in enumerate(self.order)}
        self.flip_time = int(settings.get("flip_time", 0))
        self.minutes = int(settings.get("minutes", 0))
        self.gid = secrets.token_hex(4)

        self.decks = deck_count(self.n)
        deck = make_deck(self.decks)
        self.rng.shuffle(deck)
        per = len(deck) // self.n
        self.total = per * self.n
        self.down = {p: deck[i * per:(i + 1) * per] for i, p in enumerate(self.order)}
        self.up = {p: [] for p in self.order}
        self.out = []                     # 탈락 순서대로
        self.stats = {p: {"wins": 0, "wrong": 0, "best": None} for p in self.order}

        now = self.clock()
        self.ends_at = now + self.minutes * 60 if self.minutes else None
        self.seq = 0
        self.by_flip = False              # 마지막으로 seq가 바뀐 이유가 '뒤집기'인지 (가져가기면 False)
        self.prev_five = False            # 마지막 뒤집기 직전 화면에 딱 5가 있었는지
        self.flipped_at = None
        self.flipper = None
        self.ready_at = now + FIRST_DELAY  # 이 시각부터 뒤집기 가능
        self.pause_until = now             # 이 시각까지 판정 결과 보여 주는 중
        self.judge = None
        self.last = None                  # 마지막 판정 결과
        self.rid = 0
        self.stall_until = None
        self.turn = None
        self.turn_since = now
        self.cursor = self.order[self.rng.randrange(self.n)]   # 차례를 찾기 시작할 자리
        self.log = []
        self.ranking = None
        self.winners = []
        self.reason = ""
        self.end_why = None               # "last" | "time" | "stall"
        self.phase = "play"

        extra = (" (카드 2벌)" if self.decks > 1 else "") + (f" · {self.minutes}분" if self.minutes else "")
        self._log(f"게임 시작! {self.n}명 · 1인당 카드 {per}장{extra}")
        self._set_turn(self.cursor, now)
        self._log(f"{self.names[self.turn]}님부터 카드를 뒤집습니다.")

    # ---------- helpers ----------
    def _log(self, text):
        self.log.append(text)

    def alive(self):
        return [p for p in self.order if p not in self.out]

    def cards(self, p):
        return len(self.down[p]) + len(self.up[p])

    def can_flip(self, p):
        return p not in self.out and bool(self.down[p])

    def tops(self):
        return {p: self.up[p][-1] for p in self.order if self.up[p]}

    def fives(self):
        return fives(self.tops().values())

    def auto_at(self):
        return max(self.turn_since, self.ready_at) + self.flip_time

    def _seek(self, start, include_start):
        """start 자리부터 시계 방향으로 뒤집을 카드가 있는 사람을 찾는다."""
        i = self.seat[start]
        for k in (range(self.n) if include_start else range(1, self.n + 1)):
            p = self.order[(i + k) % self.n]
            if self.can_flip(p):
                return p
        return None

    def _set_turn(self, p, now):
        if p != self.turn:
            self.turn_since = now
        self.turn = p
        if p is None:
            if self.stall_until is None:
                self.stall_until = max(now, self.pause_until) + STALL
                self._log("아무도 뒤집을 카드가 없습니다. 딱 5개가 보이면 마지막 기회!")
        else:
            self.cursor = p
            self.stall_until = None

    def _fix_turn(self, now):
        if self.turn is None or not self.can_flip(self.turn):
            self._set_turn(self._seek(self.cursor, True), now)

    def _player(self, pid):
        if pid not in self.seat:
            raise GameError("이 게임의 참가자가 아닙니다.")
        if self.phase != "play":
            raise GameError("게임이 끝났습니다.")
        if pid in self.out:
            raise GameError("탈락해서 구경만 할 수 있어요.")

    def _eliminate(self, p, why):
        if p not in self.out:
            self.out.append(p)
            self._log(f"💥 {self.names[p]}님 탈락 — {why}")

    # ---------- actions ----------
    def flip(self, pid):
        self._player(pid)
        now = self.clock()
        if pid != self.turn:
            raise GameError("내 차례가 아닙니다.")
        if self.judge:
            raise GameError("종 판정 중이에요. 잠깐만요!")
        if now < self.ready_at:
            raise GameError("잠깐만요! 모두가 카드를 볼 시간이 필요해요.")
        self._flip(now)

    def _flip(self, now):
        p = self.turn
        self.prev_five = bool(self.fives())
        self.up[p].append(self.down[p].pop())
        self.seq += 1
        self.by_flip = True
        self.flipped_at = now
        self.flipper = p
        self.ready_at = now + GAP
        self._set_turn(self._seek(p, False), now)

    def ring(self, pid, seq, rt):
        self._player(pid)
        now = self.clock()
        if now < self.pause_until:
            raise GameError("늦었어요! 이미 판정이 끝났어요.")
        try:
            seq = int(seq)
            rt = float(rt)
        except (TypeError, ValueError, OverflowError):
            raise GameError("잘못된 요청입니다.")
        rt = min(max(rt, 0.0), MAX_RT) if math.isfinite(rt) else MAX_RT
        if self.judge and pid in self.judge["hits"]:
            return      # 이미 쳤음
        if seq == self.seq:
            ok = bool(self.fives())
        elif (seq == self.seq - 1 and self.by_flip and self.flipped_at is not None
              and now - self.flipped_at <= LATE):
            ok = self.prev_five or bool(self.fives())     # 카드가 막 바뀐 사이에 친 종
        else:
            raise GameError("앗, 카드가 이미 바뀌었어요!")
        if not self.judge:
            self.judge = {"until": now + WINDOW, "hits": {}}
        self.judge["hits"][pid] = {"rt": rt, "ok": ok, "n": len(self.judge["hits"])}
        if all(p in self.judge["hits"] for p in self.alive()):
            self._resolve(now)

    def _resolve(self, now):
        j, self.judge = self.judge, None
        hits = sorted(j["hits"].items(), key=lambda kv: (kv[1]["rt"], kv[1]["n"]))
        fruits = self.fives()
        self.rid += 1
        result = {
            "id": self.rid,
            "board": [[p, c[0], c[1]] for p, c in self.tops().items()],
            "fruits": fruits,
            "hits": [{"pid": p, "rt": round(h["rt"]), "ok": h["ok"]} for p, h in hits],
        }
        good = [(p, h) for p, h in hits if h["ok"]]
        if good:
            win, h = good[0]
            got = [c for p in self.order for c in self.up[p]]
            for p in self.order:
                self.up[p] = []
            self.rng.shuffle(got)
            self.down[win][:0] = got
            self.seq += 1
            self.by_flip = False
            st = self.stats[win]
            st["wins"] += 1
            if st["best"] is None or h["rt"] < st["best"]:
                st["best"] = round(h["rt"])
            what = ", ".join(FRUIT_NAME[f] for f in fruits) + " 5개" if fruits else "직전 화면"
            self._log(f"🔔 {self.names[win]}님 정답! ({h['rt'] / 1000:.2f}초 · {what}) 카드 {len(got)}장 획득")
            result.update(ok=True, by=win, rt=round(h["rt"]), gain=len(got))
            for p in self.alive():
                if p != win and not self.down[p]:
                    self._eliminate(p, "카드가 모두 떨어졌습니다")
            self.pause_until = now + PAUSE_OK
            self.ready_at = self.pause_until
            self._set_turn(win, now)          # 가져간 사람이 다음 카드를 뒤집음
        else:
            wrong = [p for p, _ in sorted(j["hits"].items(), key=lambda kv: kv[1]["n"])]
            for p in wrong:
                self._penalty(p)
            result.update(ok=False, wrong=wrong)
            self.pause_until = now + PAUSE_BAD
            self.ready_at = max(self.ready_at, self.pause_until)
            self._fix_turn(now)
        self.last = result
        if len(self.alive()) <= 1:
            self._finish("last")

    def _penalty(self, p):
        """틀리게 친 사람이 살아 있는 다른 사람에게 1장씩 (자기 더미 맨 위 → 받는 사람 더미 맨 밑)"""
        if p in self.out:
            return
        others = [self.order[(self.seat[p] + k) % self.n] for k in range(1, self.n)]
        others = [q for q in others if q not in self.out]
        given = 0
        for q in others:
            if not self.down[p]:
                break
            self.down[q].insert(0, self.down[p].pop())
            given += 1
        self.stats[p]["wrong"] += 1
        self._log(f"❌ {self.names[p]}님 땡! 딱 5개가 아니에요. 카드 {given}장을 나눠 줍니다.")
        if given < len(others):
            self._eliminate(p, "벌칙으로 줄 카드가 모자랍니다")
        elif not self.cards(p):
            self._eliminate(p, "카드가 모두 떨어졌습니다")

    def tick(self):
        if self.phase != "play":
            return
        now = self.clock()
        if self.judge and now >= self.judge["until"]:
            self._resolve(now)
            if self.phase != "play":
                return
        if self.judge or now < self.pause_until:
            return
        if self.ends_at is not None and now >= self.ends_at:
            self._finish("time")
            return
        if self.turn is None:
            if self.stall_until is not None and now >= self.stall_until:
                self._finish("stall")
            return
        if self.flip_time and now >= self.auto_at():
            self._flip(now)

    def _finish(self, why):
        self.phase = "end"
        self.end_why = why
        self.judge = None
        self.turn = None
        alive = sorted(self.alive(), key=lambda p: (-self.cards(p), self.seat[p]))
        ranking = []
        for p in alive:
            place = 1 + sum(1 for q in alive if self.cards(q) > self.cards(p))
            ranking.append({"pid": p, "cards": self.cards(p), "out": False, "place": place})
        for i, p in enumerate(reversed(self.out)):
            ranking.append({"pid": p, "cards": self.cards(p), "out": True, "place": len(alive) + i + 1})
        self.ranking = ranking
        self.winners = [r["pid"] for r in ranking if r["place"] == 1]
        who = ", ".join(self.names[p] for p in self.winners)
        if why == "last":
            self.reason = (f"{who}님만 끝까지 카드를 지켰습니다." if alive
                           else "모두 탈락했습니다. 가장 늦게 탈락한 사람이 이깁니다.")
        elif why == "time":
            self.reason = "시간이 다 됐습니다. 카드를 가장 많이 가진 사람이 이깁니다."
        else:
            self.reason = "모두 카드를 다 뒤집었습니다. 카드를 가장 많이 가진 사람이 이깁니다."
        self._log(("🏆 공동 1등: " if len(self.winners) > 1 else "🏆 승리: ") + who)

    def act(self, pid, kind, data):
        if kind == "flip":
            self.flip(pid)
        elif kind == "ring":
            self.ring(pid, data.get("seq"), data.get("rt"))
        else:
            raise GameError("알 수 없는 요청입니다.")

    # ---------- information ----------
    def view_for(self, pid):
        now = self.clock()
        play = self.phase == "play"

        def left(t):
            return None if t is None else round(max(0.0, t - now), 2)

        hits = sorted(self.judge["hits"].items(), key=lambda kv: kv[1]["n"]) if self.judge else []
        flippable = play and self.turn is not None and not self.judge
        return {
            "phase": self.phase,
            "gid": self.gid,
            "n": self.n,
            "order": self.order,
            "names": self.names,
            "me": pid if pid in self.seat else None,
            "seq": self.seq,
            "turn": self.turn,
            "flipper": self.flipper,
            # 뒷면 카드는 장수만 알려 준다
            "piles": {p: {"down": len(self.down[p]), "up": len(self.up[p]),
                          "top": list(self.up[p][-1]) if self.up[p] else None} for p in self.order},
            "out": self.out,
            "judge": {"hits": [p for p, _ in hits]} if self.judge else None,   # 반응 시간은 판정 뒤에 공개
            "last": self.last,
            "flip_in": left(self.ready_at) if flippable else None,
            "auto_in": left(self.auto_at()) if flippable and self.flip_time else None,
            "pause_in": left(self.pause_until) if play else None,
            "time_left": left(self.ends_at) if play else None,
            "stall_in": left(self.stall_until) if play and self.turn is None else None,
            "flip_time": self.flip_time,
            "minutes": self.minutes,
            "total": self.total,
            "decks": self.decks,
            "stats": self.stats,
            "ranking": self.ranking,
            "winners": self.winners,
            "reason": self.reason,
            "log": self.log[-80:],
        }
