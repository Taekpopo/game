"""숫자 암호 — 상대의 숨은 숫자 타일을 추리해 맞히는 2~4인 게임.

규칙 요약
  - 기본 2색: 검정/흰색 0~11 타일 24개 (+ 조커를 켜면 색깔별 1개씩, 모두 26개).
    3색:     빨강/노랑/파랑 0~11 타일 36개 (+ 조커를 켜면 색깔별 1개씩, 모두 39개).
  - 시작: 돌아가면서 한 명씩 원하는 색을 골라 1개씩 뽑고, 직접 자기 줄에 놓는다.
          2~3명은 4개, 4명은 3개가 될 때까지 반복한다.
  - 조커는 처음부터 더미에 섞여 있다. 그래서 시작 타일로도 나올 수 있다.
  - 타일은 항상 작은 수 → 큰 수. 같은 수면 색 순서대로 놓는다
    (2색: 검정 → 흰색, 3색: 빨강 → 노랑 → 파랑). 조커는 아무 자리에나 놓을 수 있다.
    규칙에 맞지 않는 자리에는 놓을 수 없다.
  - 내 차례: 더미에서 원하는 색을 1개 뽑고, 상대의 숨은 타일 하나를 골라 숫자를 말한다.
      0~11 어떤 숫자든(조커를 쓰면 '조커'도) 말할 수 있다.
      맞히면 그 타일이 공개되고, 계속 추측하거나 멈출 수 있다(멈추면 뽑은 타일을 숨긴 채 직접 내 줄에 놓음).
      틀리면 뽑은 타일을 공개한 채 직접 내 줄에 놓고 차례가 끝난다.
      더미가 비었을 때 틀리면 내 숨은 타일 하나를 골라 공개해야 한다.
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

# 색 수 → 쓰는 색 (같은 수일 때 왼쪽에 놓는 색부터). u = 파랑(blue)
PALETTES = {2: ("b", "w"), 3: ("r", "y", "u")}
COLOR_NAME = {"b": "검정", "w": "흰색", "r": "빨강", "y": "노랑", "u": "파랑"}
COLOR_RANK = {c: i for colors in PALETTES.values() for i, c in enumerate(colors)}
MAX_NUM = 11
JOKER = "J"


def hand_size(n):
    return 3 if n >= 4 else 4


def label(t):
    return "조커" if t["num"] is None else str(t["num"])


def sort_key(t):
    return (t["num"], COLOR_RANK[t["color"]])


def palette(settings):
    return PALETTES.get(settings.get("colors"), PALETTES[2])


def order_text(colors):
    """같은 수일 때 놓는 순서 설명"""
    if len(colors) == 2:
        return f"{COLOR_NAME[colors[0]]}이 왼쪽"
    return " → ".join(COLOR_NAME[c] for c in colors) + " 순서"


def tile_count(colors, jokers):
    return len(colors) * (MAX_NUM + 1) + (len(colors) if jokers else 0)


def valid_slots(hand, t):
    """타일 t를 놓을 수 있는 자리 번호(0 ~ len(hand)) 목록.

    조커는 어디든 가능. 숫자 타일은 놓은 뒤에도 숫자 타일끼리
    '작은 수 → 큰 수, 같은 수면 검정이 왼쪽' 순서가 지켜지는 자리만 가능.
    """
    if t["num"] is None:
        return list(range(len(hand) + 1))
    key = sort_key(t)
    out = []
    for s in range(len(hand) + 1):
        left = next((sort_key(x) for x in reversed(hand[:s]) if x["num"] is not None), None)
        right = next((sort_key(x) for x in hand[s:] if x["num"] is not None), None)
        if (left is None or left < key) and (right is None or key < right):
            out.append(s)
    return out


# ---------------------------------------------------------------------------
# 모듈 인터페이스
# ---------------------------------------------------------------------------

def client_meta():
    return {"max_num": MAX_NUM, "hand_sizes": {n: hand_size(n) for n in range(INFO["min"], INFO["max"] + 1)}}


def default_settings():
    return {"jokers": True, "colors": 2}


def update_settings(settings, data, n):
    if "jokers" in data:
        settings["jokers"] = bool(data["jokers"])
    if "colors" in data:
        try:
            v = int(data["colors"])
        except (TypeError, ValueError):
            raise GameError("잘못된 값입니다.")
        if v not in PALETTES:
            raise GameError("2색 또는 3색만 고를 수 있습니다.")
        settings["colors"] = v
    return settings


def validate(n):
    if n < INFO["min"]:
        return [f"최소 {INFO['min']}명이 필요합니다. (현재 {n}명)"]
    if n > INFO["max"]:
        return [f"최대 {INFO['max']}명까지 가능합니다."]
    return []


def lobby_view(settings, n):
    colors = palette(settings)
    return {
        "jokers": settings["jokers"],
        "colors": len(colors),
        "palette": list(colors),
        "tiles": tile_count(colors, settings["jokers"]),
        "errors": validate(n),
        "hand_size": hand_size(max(INFO["min"], min(INFO["max"], n))),
    }


def create(players, settings, rng=None):
    return CipherGame(players, settings, rng=rng)


# ---------------------------------------------------------------------------
# 게임
# ---------------------------------------------------------------------------

class CipherGame:
    """단계(phase)
        setup_draw   시작 타일 뽑기 (돌아가면서 색 선택)
        setup_place  방금 뽑은 시작 타일을 직접 놓기
        draw         내 차례: 색을 골라 뽑기
        guess        상대 타일 추측
        continue     정답 후 계속할지 선택
        place        뽑은 타일을 직접 놓기 (멈췄으면 숨긴 채, 틀렸으면 공개한 채)
        reveal       더미가 비었을 때 틀림 → 내 타일 하나 공개
        end          게임 끝
    """

    def __init__(self, players, settings, rng=None):
        self.rng = rng or random.Random()
        self.n = len(players)
        errors = validate(self.n)
        if errors:
            raise GameError(errors[0])
        self.order = [p for p, _ in players]
        self.names = dict(players)
        self.jokers = bool(settings.get("jokers"))
        self.colors = palette(settings)

        tiles = [{"color": c, "num": k, "revealed": False} for c in self.colors for k in range(MAX_NUM + 1)]
        jokers = [{"color": c, "num": None, "revealed": False} for c in self.colors] if self.jokers else []
        for i, t in enumerate(tiles + jokers):
            t["id"] = i
        self.total_tiles = len(tiles) + len(jokers)
        self.pool = tiles + jokers        # 조커도 처음부터 섞여 있다 (시작 타일로 나올 수 있음)
        self.hands = {p: [] for p in self.order}

        self.out = []                     # 탈락 순서대로
        self.first = self.rng.randrange(self.n)
        self.turn = self.first
        self.setup_left = self.n * hand_size(self.n)
        self.drawn = None                 # 손에 들고 있는(아직 놓지 않은) 타일
        self.streak = 0                   # 이번 차례 연속 정답 수
        self.last_guess = None
        self.moves = 0                    # 지금까지 한 행동 수
        self.fx = {}                      # 화면 움직임용: 행동 종류 → 마지막으로 한 때와 자리 {"n", "pid", "idx"}
        self.history = []
        self.log = []
        self.winner = None
        self.reason = ""
        self.phase = "setup_draw"

        mode = "·".join(COLOR_NAME[c] for c in self.colors)
        self._log(f"게임 시작! {self.n}명 · {len(self.colors)}색({mode}) · 1인당 시작 타일 {hand_size(self.n)}개"
                  + (" · 조커 사용" if self.jokers else ""))
        self._log(f"돌아가면서 시작 타일을 뽑습니다. {self.names[self.current]}님부터.")

    # ---------- helpers ----------
    @property
    def current(self):
        return self.order[self.turn]

    def _log(self, text):
        self.log.append(text)

    def _mark(self, kind, pid, idx=None):
        """방금 한 행동을 남긴다. 화면은 n이 바뀐 것만 움직인다. 숨은 숫자는 절대 넣지 않는다."""
        self.moves += 1
        self.fx[kind] = {"n": self.moves, "pid": pid, "idx": idx}

    def _check(self, pid, phases):
        if pid not in self.hands:
            raise GameError("이 게임의 참가자가 아닙니다.")
        if self.phase not in phases:
            raise GameError("지금은 할 수 없는 행동입니다.")
        if pid != self.current:
            raise GameError("내 차례가 아닙니다.")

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
        self._check_out(self.current)
        if self._check_winner():
            return
        while True:
            self.turn = (self.turn + 1) % self.n
            if self.current not in self.out:
                break
        self._start_turn()

    def _finish_setup(self):
        self._log("시작 타일을 모두 나눴습니다.")
        self.turn = self.first
        self._start_turn()

    # ---------- actions ----------
    def draw(self, pid, color):
        self._check(pid, ("setup_draw", "draw"))
        if color not in self.colors:
            raise GameError("이번 게임에 없는 색입니다.")
        options = [t for t in self.pool if t["color"] == color]
        if not options:
            raise GameError(f"남은 {COLOR_NAME[color]} 타일이 없습니다.")
        t = self.rng.choice(options)
        self.pool.remove(t)
        t["revealed"] = False
        self.drawn = t
        self._mark("draw", pid)
        if self.phase == "setup_draw":
            self.phase = "setup_place"
            have = len(self.hands[pid]) + 1
            self._log(f"{self.names[pid]}님이 시작 타일로 {COLOR_NAME[color]}을(를) 뽑았습니다. ({have}/{hand_size(self.n)})")
        else:
            self.phase = "guess"
            self._log(f"{self.names[pid]}님이 {COLOR_NAME[color]} 타일을 뽑았습니다.")

    def place(self, pid, slot):
        """손에 든 타일을 내 줄의 slot 자리(0 ~ 타일 수)에 놓는다."""
        self._check(pid, ("setup_place", "place"))
        t = self.drawn
        hand = self.hands[pid]
        try:
            slot = int(slot)
        except (TypeError, ValueError):
            raise GameError("놓을 자리를 골라 주세요.")
        if slot not in valid_slots(hand, t):
            raise GameError(f"그 자리에는 놓을 수 없습니다. 작은 수 → 큰 수 순서(같은 수면 {order_text(self.colors)})를 지켜 주세요.")
        hand.insert(slot, t)
        self.drawn = None
        self._mark("place", pid, slot)
        if self.phase == "setup_place":
            self.setup_left -= 1
            if self.setup_left == 0:
                self._finish_setup()
            else:
                self.turn = (self.turn + 1) % self.n
                self.phase = "setup_draw"
        else:
            if t["revealed"]:
                self._log(f"{self.names[pid]}님이 공개된 타일({COLOR_NAME[t['color']]} {label(t)})을 {slot + 1}번째 자리에 놓았습니다.")
            else:
                self._log(f"{self.names[pid]}님이 뽑은 타일을 {slot + 1}번째 자리에 숨겨 놓았습니다.")
            self._end_turn()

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
        self._mark("guess", target, idx)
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
                self.drawn["revealed"] = True
                self._log(f"{self.names[pid]}님이 뽑은 타일({COLOR_NAME[self.drawn['color']]} {label(self.drawn)})이 공개됩니다. 직접 자리에 놓습니다.")
                self.phase = "place"
            else:
                self.phase = "reveal"

    def decide(self, pid, again):
        self._check(pid, ("continue",))
        if again:
            self.phase = "guess"
            return
        self._log(f"{self.names[pid]}님이 추측을 멈췄습니다.")
        if self.drawn:
            self.phase = "place"      # 뽑은 타일을 숨긴 채 직접 놓기
        else:
            self._end_turn()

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
        self._mark("reveal", pid, idx)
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
        cur = self.current
        placing = self.phase in ("setup_place", "place")
        return {
            "phase": self.phase,
            "n": self.n,
            "order": self.order,
            "names": self.names,
            "turn": cur,
            "jokers": self.jokers,
            "colors": list(self.colors),
            "max_num": MAX_NUM,
            "hand_size": hand_size(self.n),
            "hands": {p: [self._tile_view(t, p, pid) for t in self.hands[p]] for p in self.order},
            "out": self.out,
            "pool": {c: sum(1 for t in self.pool if t["color"] == c) for c in self.colors},
            "drawn": self._tile_view(self.drawn, cur, pid) if self.drawn else None,
            # 놓을 수 있는 자리는 타일 숫자를 아는 본인에게만 알려준다
            "slots": valid_slots(self.hands[cur], self.drawn) if placing and pid == cur and self.drawn else None,
            "streak": self.streak,
            "last_guess": self.last_guess,
            "fx": self.fx,
            "log": self.log[-80:],
            "winner": self.winner,
            "reason": self.reason,
            "me": pid if pid in self.hands else None,
        }
