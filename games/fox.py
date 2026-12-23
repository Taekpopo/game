"""여우 구슬 — 색만 보이는 구슬로 아홉 번 겨루는 2인 심리전.

규칙 요약
  - 각자 1~9가 적힌 구슬 9개를 갖는다. 홀수(1·3·5·7·9)는 흰 구슬, 짝수(2·4·6·8)는 검은 구슬.
  - 라운드마다 한 사람이 먼저 구슬을 놓고, 상대는 그 구슬의 '색만' 보고 자기 구슬을 놓는다. 쓴 구슬은 다시 못 쓴다.
  - 숫자가 큰 쪽이 라운드를 이긴다. 같으면 비긴다. 단, 1은 9를 이긴다(설정, 기본 켬).
  - 이겼는지 졌는지만 알려 주고, 숫자는 대결이 끝날 때까지 공개하지 않는다.
  - 라운드를 이긴 사람이 다음 라운드에 먼저 놓는다. 비기면 먼저 놓던 사람이 그대로. 첫 라운드는 무작위.
  - 9라운드 동안 더 많이 이긴 사람이 대결 승리. 남은 라운드를 다 져도 뒤집히지 않으면 바로 끝난다.
  - 대결을 정해진 수(설정: 1·2·3, 기본 2)만큼 먼저 이기면 최종 승리. 비긴 대결은 아무도 승리를 못 얻고 한 번 더 한다.
"""
import random
import time

from .common import GameError

INFO = {
    "id": "fox",
    "title": "여우 구슬",
    "icon": "🦊",
    "tagline": "상대가 놓은 구슬은 색만 보인다! 아홉 구슬로 수를 읽는 1:1 눈치 대결",
    "min": 2,
    "max": 2,
    "time": "5~15분",
}

ORBS = 9
WIN_OPTIONS = (1, 2, 3)                 # 대결을 몇 번 먼저 이기면 최종 승리인지
TURN_OPTIONS = (0, 20, 40, 60)          # 차례 제한 시간(초). 0 = 없음
SHOW_SECS = 2.8                         # 라운드 결과를 보여 주는 시간
NEXT_SECS = 40.0                        # 대결이 끝나고 다음 대결까지 (둘 다 준비되면 바로)
MAX_DUELS = 9                           # 비기기만 해서 끝나지 않는 것을 막는 안전장치


def color(n):
    return "w" if n % 2 else "b"


def compare(a, b, one9=True):
    """a가 이기면 1, b가 이기면 -1, 비기면 0"""
    if one9 and {a, b} == {1, ORBS}:
        return 1 if a == 1 else -1
    return (a > b) - (a < b)


def validate(n):
    if n < INFO["min"]:
        return ["2명이 있어야 시작할 수 있어요. 친구를 초대해 주세요."]
    if n > INFO["max"]:
        return ["2명만 할 수 있는 게임이에요."]
    return []


# ---------------------------------------------------------------------------
# 모듈 인터페이스
# ---------------------------------------------------------------------------

def client_meta():
    return {"orbs": ORBS, "win_options": WIN_OPTIONS, "turn_times": TURN_OPTIONS}


def default_settings():
    return {"win_to": 2, "turn_time": 0, "one9": True}


def update_settings(settings, data, n):
    if "one9" in data:
        settings["one9"] = data["one9"] is True
    for key, options in (("win_to", WIN_OPTIONS), ("turn_time", TURN_OPTIONS)):
        if key not in data:
            continue
        try:
            v = int(data[key])
        except (TypeError, ValueError):
            raise GameError("잘못된 값입니다.")
        if v not in options:
            raise GameError("고를 수 없는 값입니다.")
        settings[key] = v
    return settings


def lobby_view(settings, n):
    return {**{k: settings[k] for k in default_settings()}, "errors": validate(n)}


def create(players, settings, rng=None, clock=None):
    return FoxGame(players, settings, rng=rng, clock=clock)


# ---------------------------------------------------------------------------
# 게임
# ---------------------------------------------------------------------------

class FoxGame:
    """단계(phase): play (번갈아 놓기) → show (라운드 결과) → play … → duel (대결 결과·숫자 공개) → play … → end

    duels   대결별 {"rounds": [{"first", "n": {pid: 숫자}, "win": pid|None}], "win": pid|None, "rest": {pid: [남은 숫자]}}
            지금 하는 대결이 마지막 항목. 상대 숫자는 그 대결이 끝나야 보인다
    placed  이번 라운드에 놓은 구슬 {pid: 숫자}
    seq     놓은 구슬 수. 화면을 보고 누르는 사이에 상황이 바뀌었는지 확인하는 번호
    """

    def __init__(self, players, settings, rng=None, clock=None):
        self.rng = rng or random.Random()
        self.clock = clock or time.time
        errors = validate(len(players))
        if errors:
            raise GameError(errors[0])
        conf = {**default_settings(), **settings}
        if conf["win_to"] not in WIN_OPTIONS or conf["turn_time"] not in TURN_OPTIONS:
            raise GameError("잘못된 설정입니다.")
        self.win_to = conf["win_to"]
        self.turn_time = conf["turn_time"]
        self.one9 = conf["one9"] is True
        self.order = [p for p, _ in players]
        self.names = dict(players)
        self.wins = {p: 0 for p in self.order}
        self.duels = []
        self.placed = {}
        self.ready = set()
        self.seq = 0
        self.turn = None
        self.deadline = None
        self.next_at = None
        self.winner = None
        self.reason = ""
        self.log = []
        self.first = self.rng.choice(self.order)
        self._log(f"게임 시작! 대결을 먼저 {self.win_to}번 이기면 승리" + ("" if self.one9 else " · 1은 9를 못 이김"))
        self._new_duel()

    # ---------- helpers ----------
    def _log(self, text):
        self.log.append(text)

    def other(self, pid):
        return self.order[1 - self.order.index(pid)]

    @property
    def rounds(self):
        return self.duels[-1]["rounds"]

    def score(self, rounds=None):
        rounds = self.rounds if rounds is None else rounds
        return {p: sum(1 for r in rounds if r["win"] == p) for p in self.order}

    def _set_turn(self, pid):
        self.turn = pid
        self.deadline = self.clock() + self.turn_time if self.turn_time and pid else None

    def _new_duel(self):
        self.duels.append({"rounds": [], "win": None, "rest": None})
        self.hand = {p: list(range(1, ORBS + 1)) for p in self.order}
        self.ready = set()
        self._log(f"— 대결 {len(self.duels)} · {self.names[self.first]}님부터")
        self._new_round()

    def _new_round(self):
        self.phase = "play"
        self.placed = {}
        self.next_at = None
        self._set_turn(self.first)

    def _check_player(self, pid):
        if pid not in self.names:
            raise GameError("이 게임의 참가자가 아닙니다.")
        if self.phase == "end":
            raise GameError("게임이 끝났습니다.")

    # ---------- actions ----------
    def place(self, pid, n):
        self._check_player(pid)
        if self.phase != "play":
            raise GameError("결과를 보는 중이에요. 잠시만 기다려 주세요.")
        if pid != self.turn:
            raise GameError("내 차례가 아닙니다.")
        try:
            n = int(n)
        except (TypeError, ValueError):
            raise GameError("구슬을 골라 주세요.")
        if not 1 <= n <= ORBS:
            raise GameError("없는 구슬입니다.")
        if n not in self.hand[pid]:
            raise GameError("이미 쓴 구슬이에요.")
        self.hand[pid].remove(n)
        self.placed[pid] = n
        self.seq += 1
        rival = self.other(pid)
        if rival in self.placed:
            self._judge()
        else:
            self._set_turn(rival)

    def _judge(self):
        a, b = self.order
        c = compare(self.placed[a], self.placed[b], self.one9)
        win = a if c > 0 else b if c < 0 else None
        self.rounds.append({"first": self.first, "n": dict(self.placed), "win": win})
        self._log(f"라운드 {len(self.rounds)}: " + (f"{self.names[win]}님 승" if win else "비김"))
        if win:
            self.first = win
        self.phase = "show"
        self._set_turn(None)
        self.next_at = self.clock() + SHOW_SECS

    def next(self, pid):
        """대결 결과를 다 봤다고 알림. 둘 다 누르면 바로 다음 대결"""
        self._check_player(pid)
        if self.phase != "duel":
            raise GameError("지금은 넘어갈 수 없습니다.")
        self.ready.add(pid)
        if len(self.ready) == len(self.order):
            self._new_duel()

    def act(self, pid, kind, data):
        self.tick()
        if kind == "place":
            # 화면을 보고 누른 뒤 시간 초과 등으로 상황이 바뀌었으면 엉뚱한 라운드에 놓이지 않게 막는다
            if data.get("seq") is not None and data.get("seq") != self.seq:
                raise GameError("그 사이에 상황이 바뀌었어요. 다시 골라 주세요.")
            self.place(pid, data.get("n"))
        elif kind == "next":
            self.next(pid)
        else:
            raise GameError("알 수 없는 요청입니다.")

    # ---------- flow ----------
    def tick(self):
        now = self.clock()
        if self.phase == "play" and self.deadline is not None and now >= self.deadline:
            self._log(f"⏰ {self.names[self.turn]}님 시간 초과 — 아무 구슬이나 놓습니다.")
            self.place(self.turn, self.rng.choice(self.hand[self.turn]))
        elif self.phase == "show" and now >= self.next_at:
            self._after_show()
        elif self.phase == "duel" and now >= self.next_at:
            self._new_duel()

    def _after_show(self):
        s = self.score()
        a, b = self.order
        left = ORBS - len(self.rounds)
        if left and abs(s[a] - s[b]) <= left:
            self._new_round()
            return
        # 대결 끝: 숫자를 모두 공개한다
        win = a if s[a] > s[b] else b if s[b] > s[a] else None
        duel = self.duels[-1]
        duel["win"] = win
        duel["rest"] = {p: list(self.hand[p]) for p in self.order}
        self.placed = {}
        if win:
            self.wins[win] += 1
            self._log(f"🔮 대결 {len(self.duels)}: {self.names[win]}님 승리 ({s[win]}:{s[self.other(win)]})")
        else:
            self._log(f"🔮 대결 {len(self.duels)}: {s[a]}:{s[b]} 비김 — 한 번 더!")
        if win and self.wins[win] == self.win_to:
            self._end(win, f"{self.names[win]}님이 대결을 {self.win_to}번 이겼어요!")
        elif len(self.duels) == MAX_DUELS:
            self._end_by_wins()
        else:
            self.phase = "duel"
            self.next_at = self.clock() + NEXT_SECS

    def _end_by_wins(self):
        a, b = self.order
        if self.wins[a] == self.wins[b]:
            self._end(None, f"대결을 {MAX_DUELS}번 해도 승부가 나지 않아 무승부예요.")
        else:
            w = a if self.wins[a] > self.wins[b] else b
            self._end(w, f"대결 {MAX_DUELS}번 중 {self.names[w]}님이 더 많이 이겼어요!")

    def _end(self, winner, reason):
        self.phase = "end"
        self.next_at = None
        self.winner = winner
        self.reason = reason
        self._log(("🏆 " if winner else "🤝 ") + reason)

    # ---------- information ----------
    def view_for(self, pid):
        me = pid if pid in self.names else None
        now = self.clock()

        def left(t):
            return None if t is None else round(max(0.0, t - now), 2)

        def orb(p, n, shown):
            """구슬 하나. 상대 구슬은 색만 보이고, 숫자(n)는 내 것이거나 대결이 끝났을 때만 넣는다"""
            return {"c": color(n), "n": n} if shown or p == me else {"c": color(n)}

        def duel_view(d):
            shown = d["rest"] is not None
            return {"win": d["win"], "score": self.score(d["rounds"]), "over": shown, "rest": d["rest"],
                    "rounds": [{"first": r["first"], "win": r["win"],
                                "o": {p: orb(p, r["n"][p], shown) for p in self.order}} for r in d["rounds"]]}

        return {
            "phase": self.phase,
            "order": self.order,
            "names": self.names,
            "me": me,
            "win_to": self.win_to,
            "one9": self.one9,
            "wins": self.wins,
            "duels": [duel_view(d) for d in self.duels],
            "round": len(self.rounds) + (1 if self.phase == "play" else 0),
            "orbs": ORBS,
            "first": self.first,
            "turn": self.turn,
            "placed": {p: orb(p, n, False) for p, n in self.placed.items()},
            "hand": list(self.hand[me]) if me else None,
            "colors": {p: {c: sum(1 for n in self.hand[p] if color(n) == c) for c in "wb"} for p in self.order},
            "ready": [p for p in self.order if p in self.ready],
            "turn_time": self.turn_time,
            "turn_left": left(self.deadline),
            "next_in": left(self.next_at),
            "seq": self.seq,
            "winner": self.winner,
            "reason": self.reason,
            "log": self.log[-80:],
        }
