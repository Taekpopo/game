"""짝꿍 그림 — 어떤 카드 두 장이든 똑같은 그림이 딱 하나! 그 그림을 가장 먼저 찾는 1~8인 순발력 게임.

카드
  - 카드 57장, 한 장에 그림 8개, 그림 57종. 어떤 두 카드를 골라도 같은 그림이 정확히 하나 있다.
    (7차 유한 사영평면: 점 57개 = 그림, 직선 57개 = 카드)

방식 (방장이 고름)
  - 모으기: 각자 카드 1장을 앞에 펼치고, 나머지는 가운데 더미. 가운데 카드와 내 카드의 짝꿍 그림을 먼저 누르면
           가운데 카드를 가져와 내 더미 위에 올린다(이제 그게 내 카드). 가운데 더미가 떨어지면 끝. 많이 모은 사람 승리.
  - 털어내기: 카드를 모두에게 똑같이 나누고 가운데에 1장. 짝꿍 그림을 먼저 누르면 내 맨 위 카드를 가운데에 내려놓는다.
           내 카드를 가장 먼저 다 털어낸 사람 승리.
  - 틀린 그림을 누르면 FREEZE초 동안 쉰다.

공정한 판정 (인터넷 속도 차이 보정)
  - 각자의 브라우저가 '카드가 화면에 나타난 순간 → 그림을 누른 순간'(반응 시간)을 재서 보낸다.
  - 첫 정답이 도착하면 WINDOW초 동안 다른 정답을 더 받은 뒤, 반응 시간이 가장 짧은 사람이 가져간다.
  - 판정 뒤 PAUSE초 동안은 결과를 보여 주고 카드를 가린다. 다음 카드는 각자 화면에 나타난 순간부터 다시 잰다.
"""
import math
import random
import secrets
import time

from .common import GameError

INFO = {
    "id": "spot",
    "title": "짝꿍 그림",
    "icon": "👀",
    "tagline": "어떤 두 카드든 같은 그림은 딱 하나! 내 카드와 가운데 카드의 짝꿍을 가장 먼저 찾아라",
    "min": 1,
    "max": 8,
    "time": "5~10분",
}

SYMBOLS = [
    ("🍎", "사과"), ("🍌", "바나나"), ("🍇", "포도"), ("🍓", "딸기"), ("🍉", "수박"), ("🍋", "레몬"),
    ("🥕", "당근"), ("🌽", "옥수수"), ("🍄", "버섯"), ("🌵", "선인장"), ("🌻", "해바라기"), ("🌈", "무지개"),
    ("🌞", "해"), ("🌙", "달"), ("⭐", "별"), ("⚡", "번개"), ("🧊", "얼음"), ("🔥", "불"),
    ("💧", "물방울"), ("🍀", "클로버"), ("🐶", "강아지"), ("🐱", "고양이"), ("🐰", "토끼"), ("🦊", "여우"),
    ("🐼", "판다"), ("🐯", "호랑이"), ("🐷", "돼지"), ("🐸", "개구리"), ("🐵", "원숭이"), ("🐔", "닭"),
    ("🐧", "펭귄"), ("🐢", "거북이"), ("🐙", "문어"), ("🦋", "나비"), ("🐝", "벌"), ("🐞", "무당벌레"),
    ("🦄", "유니콘"), ("🐳", "고래"), ("🦀", "게"), ("🎈", "풍선"), ("🎁", "선물"), ("🔑", "열쇠"),
    ("⏰", "시계"), ("🎸", "기타"), ("🚗", "자동차"), ("🚀", "로켓"), ("⚽", "축구공"), ("🎩", "모자"),
    ("👓", "안경"), ("🍦", "아이스크림"), ("🍕", "피자"), ("🧀", "치즈"), ("💡", "전구"), ("🎨", "팔레트"),
    ("⚓", "닻"), ("🔔", "종"), ("🍩", "도넛"),
]
ORDER = 7                              # 사영평면 차수 → 카드 57장, 한 장에 그림 8개
PER_CARD = ORDER + 1
DECK_SIZE = ORDER * ORDER + ORDER + 1  # 57

MODES = ("tower", "well")
MODE_NAME = {"tower": "모으기", "well": "털어내기"}
CARD_OPTIONS = (20, 35, 57)            # 이번 게임에 쓸 카드 수

COUNTDOWN = 3.0     # 시작 전 카운트다운
WINDOW = 0.5        # 첫 정답 뒤 다른 정답을 더 받는 시간
PAUSE = 1.4         # 판정 결과를 보여 주는 시간 (카드 가림)
FREEZE = 2.0        # 틀리면 쉬는 시간
MAX_RT = 60000      # 반응 시간 최댓값 (ms)


def make_cards():
    """7차 사영평면. 그림 번호: (x, y) → x*7+y (0~48), 기울기 m의 무한원점 → 49+m, 세로 방향 무한원점 → 56"""
    q = ORDER
    cards = []
    for m in range(q):
        for b in range(q):
            cards.append(tuple([x * q + (m * x + b) % q for x in range(q)] + [q * q + m]))
    for x in range(q):
        cards.append(tuple([x * q + y for y in range(q)] + [q * q + q]))
    cards.append(tuple(range(q * q, q * q + q + 1)))
    return cards


CARDS = make_cards()


def common(a, b):
    """두 카드(그림 번호 목록)의 같은 그림"""
    same = set(a) & set(b)
    return next(iter(same)) if len(same) == 1 else None


def validate(n):
    if n < INFO["min"]:
        return ["최소 1명이 필요합니다."]
    if n > INFO["max"]:
        return [f"최대 {INFO['max']}명까지 가능합니다."]
    return []


def deal_counts(mode, n, cards):
    """(1인당 카드, 가운데 카드) — 털어내기는 나누고 남는 카드를 가운데 밑에 넣는다"""
    if mode == "tower":
        return 1, cards - n
    per = (cards - 1) // n
    return per, cards - per * n


# ---------------------------------------------------------------------------
# 모듈 인터페이스
# ---------------------------------------------------------------------------

def client_meta():
    return {"symbols": [{"e": e, "name": name} for e, name in SYMBOLS], "per_card": PER_CARD,
            "modes": [{"id": m, "name": MODE_NAME[m]} for m in MODES], "cards": CARD_OPTIONS,
            "freeze": FREEZE}


def default_settings():
    return {"mode": "tower", "cards": 35}


def update_settings(settings, data, n):
    if "mode" in data:
        if data["mode"] not in MODES:
            raise GameError("없는 방식입니다.")
        settings["mode"] = data["mode"]
    if "cards" in data:
        try:
            v = int(data["cards"])
        except (TypeError, ValueError):
            raise GameError("잘못된 값입니다.")
        if v not in CARD_OPTIONS:
            raise GameError("고를 수 없는 값입니다.")
        settings["cards"] = v
    return settings


def lobby_view(settings, n):
    m = max(INFO["min"], min(INFO["max"], n))
    each, center = deal_counts(settings["mode"], m, settings["cards"])
    return {"mode": settings["mode"], "cards": settings["cards"], "each": each, "center": center,
            "errors": validate(n)}


def create(players, settings, rng=None, clock=None):
    return SpotGame(players, settings, rng=rng, clock=clock)


# ---------------------------------------------------------------------------
# 게임
# ---------------------------------------------------------------------------

class SpotGame:
    """단계(phase): ready (카운트다운) → play → end

    center   가운데 더미 (마지막 원소가 맨 위 = 보이는 카드). 카드 번호 목록
    piles[p] 내 더미 (마지막 원소가 맨 위 = 내 카드)
    seq      가운데 카드가 바뀔 때마다 1씩 증가. 그림을 누를 때 '어느 화면을 보고 눌렀는지' 확인용
    judge    정답을 모으는 중이면 {"until", "hits": {pid: {"rt", "n"}}}
    """

    def __init__(self, players, settings, rng=None, clock=None):
        self.rng = rng or random.Random()
        self.clock = clock or time.time
        self.n = len(players)
        errors = validate(self.n)
        if errors:
            raise GameError(errors[0])
        self.mode = settings.get("mode", "tower")
        self.total = int(settings.get("cards", 35))
        if self.mode not in MODES or self.total not in CARD_OPTIONS:
            raise GameError("잘못된 설정입니다.")
        self.order = [p for p, _ in players]
        self.names = dict(players)
        self.seat = {p: i for i, p in enumerate(self.order)}
        self.gid = secrets.token_hex(4)

        deck = self.rng.sample(range(DECK_SIZE), self.total)
        each, _ = deal_counts(self.mode, self.n, self.total)
        self.piles = {p: deck[i * each:(i + 1) * each] for i, p in enumerate(self.order)}
        self.center = deck[self.n * each:]
        # 카드마다 그림 순서를 섞어 둔다 (화면 배치용. 모두에게 같게 보임)
        self.faces = {c: self.rng.sample(CARDS[c], PER_CARD) for c in deck}

        now = self.clock()
        self.start_at = now + COUNTDOWN
        self.seq = 0
        self.judge = None
        self.pause_until = 0.0
        self.frozen = {p: 0.0 for p in self.order}
        self.stats = {p: {"wins": 0, "wrong": 0, "best": None, "sum": 0} for p in self.order}
        self.last = None
        self.rid = 0
        self.ranking = None
        self.winners = []
        self.reason = ""
        self.log = []
        self.phase = "ready"
        self._log(f"게임 시작! {MODE_NAME[self.mode]} · 카드 {self.total}장 · "
                  + ("각자 1장, 가운데 " + str(len(self.center)) + "장" if self.mode == "tower"
                     else f"1인당 {each}장, 가운데 {len(self.center)}장"))

    # ---------- helpers ----------
    def _log(self, text):
        self.log.append(text)

    def top(self, p):
        return self.piles[p][-1] if self.piles[p] else None

    def center_top(self):
        return self.center[-1] if self.center else None

    def answer(self, p):
        """p의 카드와 가운데 카드의 짝꿍 그림"""
        a, b = self.top(p), self.center_top()
        if a is None or b is None:
            return None
        return common(CARDS[a], CARDS[b])

    def active(self):
        """지금 그림을 찾을 수 있는 사람 (털어내기에서 카드가 없으면 끝난 것)"""
        return [p for p in self.order if self.piles[p]]

    # ---------- actions ----------
    def claim(self, pid, seq, sym, rt):
        if pid not in self.seat:
            raise GameError("이 게임의 참가자가 아닙니다.")
        self.tick()
        if self.phase == "ready":
            raise GameError("아직 시작 전이에요!")
        if self.phase != "play":
            raise GameError("게임이 끝났습니다.")
        now = self.clock()
        if now < self.pause_until:
            raise GameError("늦었어요! 이미 판정이 끝났어요.")
        try:
            seq = int(seq)
            sym = int(sym)
            rt = float(rt)
        except (TypeError, ValueError, OverflowError):
            raise GameError("잘못된 요청입니다.")
        if seq != self.seq:
            raise GameError("앗, 카드가 이미 바뀌었어요!")
        if not 0 <= sym < DECK_SIZE:
            raise GameError("없는 그림입니다.")
        if not self.piles[pid]:
            raise GameError("이미 카드를 다 털어냈어요.")
        if now < self.frozen[pid]:
            raise GameError(f"틀려서 쉬는 중이에요. ({self.frozen[pid] - now:.1f}초)")
        if self.judge and pid in self.judge["hits"]:
            return                                  # 이미 맞혔음
        rt = min(max(rt, 0.0), MAX_RT) if math.isfinite(rt) else MAX_RT
        if sym != self.answer(pid):
            self.frozen[pid] = now + FREEZE
            self.stats[pid]["wrong"] += 1
            return
        if not self.judge:
            self.judge = {"until": now + WINDOW, "hits": {}}
        self.judge["hits"][pid] = {"rt": rt, "n": len(self.judge["hits"])}
        if all(p in self.judge["hits"] for p in self.active()):
            self._resolve(now)

    def _resolve(self, now):
        j, self.judge = self.judge, None
        hits = sorted(j["hits"].items(), key=lambda kv: (kv[1]["rt"], kv[1]["n"]))
        win, h = hits[0]
        sym = self.answer(win)
        mine, mid = self.top(win), self.center_top()
        if self.mode == "tower":
            self.piles[win].append(self.center.pop())
        else:
            self.center.append(self.piles[win].pop())
        self.seq += 1
        st = self.stats[win]
        st["wins"] += 1
        st["sum"] += round(h["rt"])
        if st["best"] is None or h["rt"] < st["best"]:
            st["best"] = round(h["rt"])
        self.rid += 1
        self.last = {"id": self.rid, "by": win, "rt": round(h["rt"]), "sym": sym,
                     "cards": [self._card(mine), self._card(mid)],
                     "others": [{"pid": p, "rt": round(x["rt"])} for p, x in hits[1:]]}
        e, name = SYMBOLS[sym]
        self._log(f"👀 {self.names[win]}님 정답! {e} {name} ({h['rt'] / 1000:.2f}초)")
        self.pause_until = now + PAUSE
        if self.mode == "tower" and not self.center:
            self._finish("가운데 카드를 모두 가져갔습니다. 카드를 가장 많이 모은 사람이 이깁니다.")
        elif self.mode == "well" and not self.piles[win]:
            self._finish(f"{self.names[win]}님이 카드를 가장 먼저 다 털어냈습니다!")

    def tick(self):
        now = self.clock()
        if self.phase == "ready" and now >= self.start_at:
            self.phase = "play"
            self._log("시작!")
        if self.phase == "play" and self.judge and now >= self.judge["until"]:
            self._resolve(now)

    def _finish(self, reason):
        self.phase = "end"
        self.judge = None
        # 모으기: 많이 모은 순 / 털어내기: 적게 남은 순
        sign = -1 if self.mode == "tower" else 1
        key = {p: sign * len(self.piles[p]) for p in self.order}
        ranking = []
        for p in sorted(self.order, key=lambda p: (key[p], self.seat[p])):
            place = 1 + sum(1 for q in self.order if key[q] < key[p])
            ranking.append({"pid": p, "cards": len(self.piles[p]), "place": place})
        self.ranking = ranking
        self.winners = [r["pid"] for r in ranking if r["place"] == 1]
        self.reason = reason
        who = ", ".join(self.names[p] for p in self.winners)
        self._log(("🏆 공동 1등: " if len(self.winners) > 1 else "🏆 승리: ") + who)

    def act(self, pid, kind, data):
        if kind == "claim":
            self.claim(pid, data.get("seq"), data.get("sym"), data.get("rt"))
        else:
            raise GameError("알 수 없는 요청입니다.")

    # ---------- information ----------
    def _card(self, c):
        return None if c is None else {"id": c, "s": self.faces[c]}

    def view_for(self, pid):
        self.tick()
        now = self.clock()
        play = self.phase == "play"
        hide = self.phase == "ready" or (play and now < self.pause_until)

        def left(t):
            return round(max(0.0, t - now), 2)

        hits = sorted(self.judge["hits"].items(), key=lambda kv: kv[1]["n"]) if self.judge else []
        return {
            "phase": self.phase,
            "gid": self.gid,
            "mode": self.mode,
            "n": self.n,
            "order": self.order,
            "names": self.names,
            "me": pid if pid in self.seat else None,
            "seq": self.seq,
            "hidden": hide,
            "center": {"card": None if hide else self._card(self.center_top()), "left": len(self.center)},
            "piles": {p: {"count": len(self.piles[p]), "top": None if hide else self._card(self.top(p))}
                      for p in self.order},
            "judge": {"hits": [p for p, _ in hits]} if self.judge else None,   # 반응 시간은 판정 뒤에 공개
            "last": self.last,
            "starts_in": left(self.start_at) if self.phase == "ready" else None,
            "pause_in": left(self.pause_until) if play and now < self.pause_until else None,
            "frozen_in": left(self.frozen[pid]) if pid in self.seat and play and now < self.frozen[pid] else None,
            "total": self.total,
            "stats": self.stats,
            "ranking": self.ranking,
            "winners": self.winners,
            "reason": self.reason,
            "log": self.log[-80:],
        }
