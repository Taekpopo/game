"""뻥튀기 장수 — 카드를 엎어 놓고 "옥수수 7!" 하고 부르는 2~6인 허풍 카드 게임. 진짜일까, 뻥일까?

규칙 요약
  - 카드 100장: 재료 3가지(옥수수·쌀·땅콩) × 숫자 1~10 × 3장 = 90장
      + 숫자 만능 5장 (숫자는 언제나 맞고, 재료는 언제나 틀림)
      + 재료 만능 5장 (재료는 언제나 맞고, 숫자는 언제나 틀림)
  - 손패 6장. 내 차례에는 둘 중 하나:
      내기   카드 1장을 엎어 놓고 재료와 숫자를 부른다. 거짓말해도 된다.
             새 더미의 첫 카드는 1~3, 그다음부터는 같은 재료로 더 큰 숫자. 10 다음에는 같은 재료로 다시 1~3.
      쉬기   카드 1장을 뽑고 다음 사람에게 넘긴다.
  - 맨 위 카드는 다음 카드가 덮기 전까지 낸 사람 말고 누구나 의심할 수 있다. "숫자 뻥!" 또는 "재료 뻥!" 중 하나를 고른다.
      고른 것만 확인한다. 틀렸으면 의심한 사람이, 맞았으면 낸 사람이 이긴다.
      이긴 사람은 더미를 모두 가져가고(장당 1점), 진 사람은 2장을 뽑고 새 더미를 시작한다.
  - 손패의 마지막 카드를 내면 나머지 모두가 믿을지 의심할지 정한다.
      모두 믿거나, 의심을 이겨 내면 황금 뻥튀기(10점)를 받고 새로 6장을 뽑는다.
  - 끝: 누가 황금 뻥튀기 2개를 모으거나(바로 승리), 3개가 모두 나가거나, 뽑을 카드가 떨어지면('장사 끝' 카드).
  - 점수 = 가져간 카드 수 + 황금 뻥튀기 × 10 − 남은 손패 수. 같으면 공동 승리.

온라인이라서 더한 것
  - 의심할 시간(설정): 카드가 나온 뒤 몇 초 동안은 다음 카드로 덮을 수 없다. (의심과 쉬기는 바로 가능)
  - 마지막 카드는 LAST_WAIT초 안에 답하지 않으면 믿은 것으로 친다.
"""
import random
import time

from .common import GameError

INFO = {
    "id": "puffed",
    "title": "뻥튀기 장수",
    "icon": "🍿",
    "tagline": "엎어 놓고 \"옥수수 7!\" 진짜일까, 뻥일까? 숫자나 재료를 콕 집어 의심하는 허풍 카드 게임",
    "min": 2,
    "max": 6,
    "time": "15~25분",
}

SUITS = ("옥수수", "쌀", "땅콩")
SUIT_ICONS = ("🌽", "🍚", "🥜")
MAX_NUM = 10
COPIES = 3
WILDS = 5
HAND = 6
TROPHIES = 3
TROPHY_POINTS = 10
PENALTY = 2
ANY = "*"                                 # 만능 (그 특징은 언제나 맞음). None 은 언제나 틀림

LENGTHS = {"short": 4, "normal": 6, "long": 8}   # 게임 길이 = 12 + 인원 × 이 값 만큼 뽑으면 '장사 끝'
DOUBT_OPTIONS = (0, 3, 5, 8)              # 카드를 덮기 전에 기다리는 시간(초)
TURN_OPTIONS = (0, 20, 40, 60)            # 차례 제한 시간(초). 0 = 없음
LAST_WAIT = 20                            # 마지막 카드를 믿을지 정하는 시간(초)
REVEAL_TIME = 8                           # 의심 결과를 보여 주는 시간(초)


def make_deck():
    cards = [(s, n) for s in range(len(SUITS)) for n in range(1, MAX_NUM + 1) for _ in range(COPIES)]
    cards += [(None, ANY)] * WILDS + [(ANY, None)] * WILDS
    return [{"id": i, "s": s, "n": n} for i, (s, n) in enumerate(cards)]


def draw_limit(n, length):
    return 12 + n * LENGTHS[length]


def matches(card, trait, value):
    """trait 'n'(숫자) 또는 's'(재료)가 부른 값과 맞는지. 만능은 맞고, 없는 특징은 언제나 틀림."""
    return card[trait] == ANY or (card[trait] is not None and card[trait] == value)


def sort_key(card):
    wild = card["s"] in (None, ANY)
    return (wild, str(card["s"]) if wild else card["s"], 0 if wild else card["n"], card["id"])


def say(suit, num):
    return f"{SUIT_ICONS[suit]} {SUITS[suit]} {num}"


def card_name(card):
    if card["n"] == ANY:
        return "숫자 만능"
    if card["s"] == ANY:
        return "재료 만능"
    return say(card["s"], card["n"])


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
    return {"suits": SUITS, "icons": SUIT_ICONS, "max_num": MAX_NUM, "hand": HAND, "trophies": TROPHIES,
            "trophy_points": TROPHY_POINTS, "doubt_times": DOUBT_OPTIONS, "turn_times": TURN_OPTIONS}


def default_settings():
    return {"length": "normal", "doubt_time": 3, "turn_time": 0}


def update_settings(settings, data, n):
    if "length" in data:
        if not isinstance(data["length"], str) or data["length"] not in LENGTHS:
            raise GameError("고를 수 없는 값입니다.")
        settings["length"] = data["length"]
    for key, allowed in (("doubt_time", DOUBT_OPTIONS), ("turn_time", TURN_OPTIONS)):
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
    return {**settings, "draws": draw_limit(m, settings["length"]), "errors": validate(n)}


def create(players, settings, rng=None, clock=None):
    return PuffedGame(players, settings, rng=rng, clock=clock)


# ---------------------------------------------------------------------------
# 게임
# ---------------------------------------------------------------------------

class PuffedGame:
    """단계(phase): play ⇄ (last) ⇄ reveal → end

    play     turn 인 사람이 내거나 쉰다. 그동안 누구나(낸 사람 제외) 맨 위 카드를 의심할 수 있다.
    last     누가 마지막 카드를 냈다. 나머지 모두가 믿기/의심 중 하나를 고를 때까지 다음 카드를 낼 수 없다.
    reveal   의심한 카드를 공개하고 잠깐 보여 준다. 이미 카드·점수는 모두 옮겨진 상태.

    deck     뽑을 수 있는 카드만 들어 있다 ('장사 끝' 카드 위의 카드들). 다 뽑으면 게임 끝
    stack    지금 더미 [{"pid", "card", "s", "n", "seq"}] — card 는 실제 카드(비밀), s·n 은 부른 것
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
        self.length = settings.get("length", "normal")
        self.doubt_time = settings.get("doubt_time", 3)
        self.turn_time = settings.get("turn_time", 0)
        if self.length not in LENGTHS or self.doubt_time not in DOUBT_OPTIONS or self.turn_time not in TURN_OPTIONS:
            raise GameError("잘못된 설정입니다.")
        cards = make_deck()
        self.rng.shuffle(cards)
        self.hands = {p: sorted((cards.pop() for _ in range(HAND)), key=sort_key) for p in self.order}
        self.deck = cards[:draw_limit(self.n, self.length)]
        self.won = {p: 0 for p in self.order}            # 가져간 카드 수
        self.trophies = {p: 0 for p in self.order}
        self.stack = []
        self.seq = 0                                     # 낸 카드 번호 (의심이 어느 카드를 향한 것인지 구분)
        self.open_at = None                              # 이 시각부터 맨 위 카드를 덮을 수 있음
        self.trusted = []                                # 마지막 카드를 믿는다고 답한 사람
        self.after_last = None                           # 마지막 카드 뒤에 이어서 할 사람
        self.deadline = None
        self.result = None
        self.last = None                                 # 방금 한 일 (화면 안내용)
        self.ranking = None
        self.winners = None
        self.instant = False                             # 황금 뻥튀기 2개로 바로 이겼는지
        self.reason = ""
        self.why = ""                                    # 게임이 끝난 까닭
        self.log = []
        self._log(f"게임 시작! {self.n}명 · 손패 {HAND}장 · 뽑을 카드 {len(self.deck)}장")
        self.phase = "play"
        self._set_turn(self.rng.choice(self.order))

    # ---------- helpers ----------
    def _log(self, text):
        self.log.append(text)

    def _next(self, pid):
        return self.order[(self.order.index(pid) + 1) % self.n]

    def _set_turn(self, pid):
        self.phase = "play"
        self.turn = pid
        self.deadline = None
        if self.turn_time:
            self.deadline = max(self.clock(), self.open_at or 0) + self.turn_time

    def _draw(self, pid, k):
        """k장까지 뽑는다. 실제로 뽑은 수를 돌려준다. (더미가 비면 부른 쪽에서 끝낸다)"""
        got = [self.deck.pop() for _ in range(min(k, len(self.deck)))]
        self.hands[pid] = sorted(self.hands[pid] + got, key=sort_key)
        return len(got)

    def legal(self):
        """지금 부를 수 있는 재료와 숫자"""
        if not self.stack:
            return {"suits": list(range(len(SUITS))), "nums": [1, 2, 3]}
        top = self.stack[-1]
        nums = [1, 2, 3] if top["n"] == MAX_NUM else list(range(top["n"] + 1, MAX_NUM + 1))
        return {"suits": [top["s"]], "nums": nums}

    def score(self, p):
        return self.won[p] + TROPHY_POINTS * self.trophies[p] - len(self.hands[p])

    def _check_turn(self, pid):
        if self.phase == "last":
            raise GameError("마지막 카드를 믿을지 모두 정할 때까지 기다려 주세요.")
        if self.phase != "play":
            raise GameError("지금은 할 수 없습니다.")
        if pid != self.turn:
            raise GameError("내 차례가 아닙니다.")

    def _check_top(self, pid, data):
        """의심·믿기가 지금 맨 위 카드를 향한 것인지"""
        if self.phase == "reveal":
            raise GameError("이미 다른 사람이 먼저 의심했어요.")
        if self.phase not in ("play", "last") or not self.stack:
            raise GameError("의심할 카드가 없어요.")
        if data.get("seq") != self.stack[-1]["seq"]:
            raise GameError("이미 다음 카드가 나왔어요.")
        if pid == self.stack[-1]["pid"]:
            raise GameError("내가 낸 카드예요.")

    # ---------- actions ----------
    def play(self, pid, data):
        self._check_turn(pid)
        if self.open_at is not None and self.clock() < self.open_at:
            raise GameError("아직 의심할 시간이에요. 잠시 뒤에 내 주세요.")
        card = next((c for c in self.hands[pid] if c["id"] == data.get("card")), None)
        if card is None:
            raise GameError("손에 없는 카드입니다.")
        suit, num = data.get("s"), data.get("n")
        legal = self.legal()
        if type(suit) is not int or type(num) is not int or suit not in legal["suits"] or num not in legal["nums"]:
            raise GameError("지금은 그렇게 부를 수 없어요.")
        self.hands[pid].remove(card)
        self.seq += 1
        self.stack.append({"pid": pid, "card": card, "s": suit, "n": num, "seq": self.seq})
        self.open_at = self.clock() + self.doubt_time if self.doubt_time else None
        self.last = {"pid": pid, "kind": "play"}
        self._log(f"{self.names[pid]}: \"{say(suit, num)}!\"" + ("" if self.hands[pid] else " — 마지막 카드!"))
        if self.hands[pid]:
            self._set_turn(self._next(pid))
            return
        self.phase = "last"
        self.turn = None
        self.trusted = []
        self.after_last = self._next(pid)
        self.deadline = self.clock() + LAST_WAIT

    def pass_(self, pid):
        self._check_turn(pid)
        self._draw(pid, 1)
        self.last = {"pid": pid, "kind": "pass"}
        self._log(f"💤 {self.names[pid]}: 쉬기 (카드 1장 뽑음)")
        if not self.deck:
            self._end_deck()
            return
        self._set_turn(self._next(pid))

    def trust(self, pid, data):
        self._check_top(pid, data)
        if self.phase != "last":
            raise GameError("마지막 카드일 때만 답하면 돼요.")
        if pid in self.trusted:
            return
        self.trusted.append(pid)
        if len(self.trusted) == self.n - 1:
            self._last_ok()

    def doubt(self, pid, data):
        self._check_top(pid, data)
        trait = data.get("trait")
        if trait not in ("n", "s"):
            raise GameError("숫자와 재료 중 무엇을 의심하는지 골라 주세요.")
        if pid in self.trusted and self.phase == "last":
            raise GameError("이미 믿는다고 했어요.")
        top = self.stack[-1]
        owner, card = top["pid"], top["card"]
        was_last = self.phase == "last"
        honest = matches(card, trait, top[trait])
        winner, loser = (owner, pid) if honest else (pid, owner)
        pile = len(self.stack)
        self.won[winner] += pile
        trophy = was_last and honest
        if trophy:
            self.trophies[owner] += 1
        self._log(f"🔍 {self.names[pid]} → {self.names[owner]}: \"{'숫자' if trait == 'n' else '재료'} 뻥!\" "
                  f"실제 카드는 {card_name(card)}")
        drawn = self._draw(loser, PENALTY)
        self._log(f"{'😇 진짜였어요' if honest else '🎈 뻥이었어요'}! {self.names[winner]} +{pile}장 · "
                  f"{self.names[loser]} 카드 {drawn}장 뽑음")
        if trophy:
            self._log(f"🏅 {self.names[owner]}: 황금 뻥튀기! (+{TROPHY_POINTS}점)")
        self.result = {"seq": top["seq"], "caller": pid, "owner": owner, "trait": trait, "s": top["s"], "n": top["n"],
                       "card": card, "honest": honest, "winner": winner, "loser": loser, "pile": pile, "drawn": drawn,
                       "trophy": trophy, "last": was_last}
        self.stack = []
        self.open_at = None
        self.trusted = []
        self.last = None
        if trophy and self._trophy_end(owner):
            return
        if trophy and self.deck:
            self._draw(owner, HAND)
        if not self.deck:
            self._end_deck()
            return
        self.phase = "reveal"
        self.turn = loser                                # 진 사람이 새 더미를 시작
        self.deadline = self.clock() + REVEAL_TIME

    def _last_ok(self):
        """마지막 카드를 아무도 의심하지 않음 → 황금 뻥튀기. 더미는 그대로 이어진다."""
        owner = self.stack[-1]["pid"]
        self.trophies[owner] += 1
        self.trusted = []
        self.last = {"pid": owner, "kind": "trophy"}
        self._log(f"🏅 {self.names[owner]}: 아무도 의심하지 않아서 황금 뻥튀기! (+{TROPHY_POINTS}점)")
        if self._trophy_end(owner):
            return
        self._draw(owner, HAND)
        if not self.deck:
            self._end_deck()
            return
        self._set_turn(self.after_last)

    def skip(self, data):
        if not data.get("is_host"):
            raise GameError("방장만 넘길 수 있습니다.")
        if self.phase != "reveal":
            raise GameError("지금은 할 수 없습니다.")
        self._set_turn(self.turn)

    def act(self, pid, kind, data):
        self.tick()
        if pid not in self.names:
            raise GameError("이 게임의 참가자가 아닙니다.")
        if self.phase == "end":
            raise GameError("게임이 끝났습니다.")
        if kind == "play":
            self.play(pid, data)
        elif kind == "pass":
            self.pass_(pid)
        elif kind == "doubt":
            self.doubt(pid, data)
        elif kind == "trust":
            self.trust(pid, data)
        elif kind == "skip":
            self.skip(data)
        else:
            raise GameError("알 수 없는 요청입니다.")

    # ---------- flow ----------
    def tick(self):
        if self.deadline is None or self.clock() < self.deadline:
            return
        if self.phase == "play":
            self._log(f"⏰ {self.names[self.turn]}님 시간 초과")
            self.pass_(self.turn)
        elif self.phase == "last":
            self._last_ok()
        elif self.phase == "reveal":
            self._set_turn(self.turn)

    def _trophy_end(self, owner):
        if self.trophies[owner] >= 2:
            self._end(f"🏅 {self.names[owner]}님이 황금 뻥튀기 2개를 모았어요!", instant=owner)
            return True
        if sum(self.trophies.values()) >= TROPHIES:
            self._end(f"🏅 황금 뻥튀기 {TROPHIES}개가 모두 나갔어요.")
            return True
        return False

    def _end_deck(self):
        self._end("🌙 '장사 끝' 카드가 나왔어요.")

    def _end(self, why, instant=None):
        self.phase = "end"
        self.why = why
        self.turn = None
        self.deadline = None
        self.open_at = None
        # 황금 뻥튀기 2개면 점수와 상관없이 1위, 나머지는 점수 순
        key = {p: (p != instant, -self.score(p)) for p in self.order}
        self.ranking = []
        for i, p in enumerate(sorted(self.order, key=lambda p: (key[p], self.order.index(p)))):
            prev = self.ranking[-1] if self.ranking else None
            place = prev["place"] if prev and key[prev["pid"]] == key[p] else i + 1
            self.ranking.append({"pid": p, "place": place, "score": self.score(p), "won": self.won[p],
                                 "trophies": self.trophies[p], "hand": len(self.hands[p])})
        self.winners = [r["pid"] for r in self.ranking if r["place"] == 1]
        self.instant = instant is not None
        names = ", ".join(self.names[p] for p in self.winners)
        self.reason = f"{names}님 승리! " + ("(황금 뻥튀기 2개)" if instant else f"({self.ranking[0]['score']}점)")
        self._log("🏁 " + why)
        self._log("🏆 " + self.reason)

    # ---------- information ----------
    def view_for(self, pid):
        me = pid if pid in self.names else None
        now = self.clock()
        top = self.stack[-1] if self.stack else None
        playing = self.phase in ("play", "last")
        return {
            "phase": self.phase,
            "order": self.order,
            "names": self.names,
            "me": me,
            "hand": self.hands[me] if me else None,
            "counts": {p: len(self.hands[p]) for p in self.order},
            "won": self.won,
            "trophies": self.trophies,
            "score": {p: self.score(p) for p in self.order},
            "trophies_left": TROPHIES - sum(self.trophies.values()),
            "deck": len(self.deck),
            "stack": [{"pid": t["pid"], "s": t["s"], "n": t["n"], "seq": t["seq"]} for t in self.stack],
            "my_top": top["card"] if top and me == top["pid"] else None,   # 내가 낸 카드는 나만 기억
            "legal": self.legal() if self.phase == "play" else None,
            "turn": self.turn,
            "trusted": self.trusted,
            "can_doubt": bool(playing and top and me and me != top["pid"]
                              and not (self.phase == "last" and me in self.trusted)),
            "last": self.last,
            "result": self.result,
            "turn_time": self.turn_time,
            "doubt_time": self.doubt_time,
            "open_in": None if self.open_at is None or now >= self.open_at else round(self.open_at - now, 2),
            "turn_left": None if self.deadline is None else round(max(0.0, self.deadline - now), 2),
            "ranking": self.ranking,
            "winners": self.winners,
            "instant": self.instant,
            "reason": self.reason,
            "why": self.why,
            "log": self.log[-80:],
        }
