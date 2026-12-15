"""보물 지도 — 선장의 한 단어 힌트로 우리 보물이 묻힌 낱말을 찾는 두 팀 단어 연상 게임 (2~12명).

규칙 요약
  - 낱말 25개를 5×5로 깐다. 선장만 보는 '보물 지도'에 낱말마다 무엇이 묻혔는지 나와 있다.
      먼저 하는 팀 보물 9 · 나중 팀 보물 8 · 빈 땅 7 · 저주받은 해골 1
  - 팀마다 선장 1명, 나머지는 선원. 팀은 게임을 시작한 뒤 첫 화면(phase "team")에서 각자 고른다.
  - 선장은 차례마다 '한 단어 + 숫자'로 힌트를 준다. 판에 보이는 낱말(이나 그 일부)은 쓸 수 없다.
      숫자 N 이면 최대 N+1번 팔 수 있다. 0 이나 ∞ 이면 횟수 제한 없음. 적어도 1번은 파야 한다.
  - 선원은 낱말을 하나씩 판다.
      우리 보물 → 계속 팔 수 있다 (남은 횟수가 있으면)
      빈 땅     → 차례 끝
      상대 보물 → 상대 것으로 공개되고 차례 끝
      해골      → 그 팀이 바로 진다
  - 자기 보물을 먼저 모두 찾은 팀이 이긴다. (상대가 실수로 내 마지막 보물을 파도 내가 이긴다)
  - 협동 모드(모두 한 팀): 상대 해적단은 사람이 없다. 우리 차례가 끝날 때마다 선장이 상대 보물 하나를 골라 치운다.
      상대 보물 8개가 모두 치워지기 전에 우리 보물 9개를 찾으면 승리. 남은 상대 보물 수가 점수.

온라인이라서 더한 것
  - 차례 제한 시간(설정): 힌트·파기·치우기 단계마다. 넘기면 차례가 넘어간다 (치우기는 무작위).
  - 방장은 '차례 넘기기'로 멈춘 차례를 넘길 수 있다 (누가 접속이 끊겼을 때).
  - 낱말을 누르면 팀원에게 내 이름표가 보인다 (의논용). 파기는 따로 누른다.
"""
import random
import time

from .common import GameError
from .treasure_words import WORDS

INFO = {
    "id": "treasure",
    "title": "보물 지도",
    "icon": "🗺️",
    "tagline": "선장의 한 단어 힌트로 우리 보물이 묻힌 낱말을 찾아라! 해골을 파면 그대로 지는 두 팀 단어 연상 게임",
    "min": 2,
    "max": 12,
    "time": "15~30분",
}

TEAMS = ("red", "blue")
TEAM_NAMES = {"red": "붉은 해적단", "blue": "푸른 해적단"}
TEAM_ICONS = {"red": "🔴", "blue": "🔵"}
ROLES = ("captain", "crew")
SIZE = 25
FIRST, SECOND, SAND = 9, 8, 7             # + 저주받은 해골 1
MAX_CLUE = 12                             # 힌트 낱말 최대 글자 수
MAX_NUM = 9
UNLIMITED = "inf"
TURN_OPTIONS = (0, 60, 90, 120, 180)      # 차례 제한 시간(초). 0 = 없음


def other(team):
    return "blue" if team == "red" else "red"


def validate(n):
    if n < INFO["min"]:
        return [f"최소 {INFO['min']}명이 필요합니다. (현재 {n}명)"]
    if n > INFO["max"]:
        return [f"최대 {INFO['max']}명까지 가능합니다."]
    return []


def parse_num(v):
    """힌트 숫자: 0~9 또는 'inf'(∞). ∞ 는 None 으로 돌려준다."""
    if v == UNLIMITED:
        return None
    if isinstance(v, str) and v.isascii() and v.isdigit():
        v = int(v)
    if type(v) is not int or not 0 <= v <= MAX_NUM:
        raise GameError("숫자를 골라 주세요. (0~9 또는 ∞)")
    return v


def num_text(num):
    return "∞" if num is None else str(num)


# ---------------------------------------------------------------------------
# 모듈 인터페이스
# ---------------------------------------------------------------------------

def client_meta():
    return {"team_names": TEAM_NAMES, "team_icons": TEAM_ICONS, "turn_times": TURN_OPTIONS, "max_num": MAX_NUM,
            "max_clue": MAX_CLUE, "counts": {"first": FIRST, "second": SECOND, "sand": SAND}}


def default_settings():
    return {"turn_time": 0}


def update_settings(settings, data, n):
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
    # settings["teams"] 는 지난 판 팀 구성(다음 판 기본값)이라 대기실에는 보내지 않는다
    return {"turn_time": settings["turn_time"], "errors": validate(n)}


def create(players, settings, rng=None, clock=None):
    return TreasureGame(players, settings, rng=rng, clock=clock)


# ---------------------------------------------------------------------------
# 게임
# ---------------------------------------------------------------------------

class TreasureGame:
    """단계(phase): team → clue ⇄ guess (→ cover, 협동 모드) → end

    team    각자 팀과 역할을 고른다. 방장이 시작하면 판을 깐다.
    clue    turn_team 선장이 힌트(낱말 + 숫자)를 준다.
    guess   turn_team 선원들이 판다.
    cover   (협동 모드) 상대 해적단 차례: 선장이 상대 보물 하나를 골라 치운다.

    key[i]  낱말 i 밑에 묻힌 것: "red" · "blue" · "sand" · "skull". 선장과 게임이 끝난 뒤에만 보인다.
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
        self.turn_time = settings.get("turn_time", 0)
        if self.turn_time not in TURN_OPTIONS:
            raise GameError("잘못된 설정입니다.")
        self.memory = settings                           # 방 설정. 시작할 때 팀 구성을 남겨 다음 판 기본값으로 쓴다
        self.team, self.role = {}, {}
        self._assign(settings.get("teams"))
        self.phase = "team"
        self.mode = None                                 # "versus" 또는 "coop"
        self.first = None                                # 먼저 하는 팀 (보물 9개)
        self.turn_team = None
        self.board = self.key = self.open = None
        self.need = {}
        self.clues = []                                  # [{"team", "word", "num", "digs": [{"idx", "kind", "by"}]}]
        self.clue = None
        self.left = None                                 # 이번 힌트로 더 팔 수 있는 횟수 (None = 제한 없음)
        self.dug = 0                                     # 이번 차례에 판 횟수
        self.marks = {}                                  # {pid: idx} 선원이 '이거 어때?' 하고 찍어 둔 낱말
        self.turns = 0                                   # 힌트 차례 수
        self.deadline = None
        self.winner = None
        self.winners = None
        self.score = None                                # 협동 모드에서 이겼을 때 남은 상대 보물 수
        self.reason = ""
        self.why = ""
        self.log = []
        self._log("🗺️ 팀과 역할을 정하는 중이에요.")

    # ---------- helpers ----------
    def _log(self, text):
        self.log.append(text)

    def _members(self, t):
        return [p for p in self.order if self.team[p] == t]

    def captain(self, t):
        return next((p for p in self.order if self.team[p] == t and self.role[p] == "captain"), None)

    def _tag(self, t):
        return f"{TEAM_ICONS[t]} {TEAM_NAMES[t]}"

    def left_of(self, t):
        return self.need[t] - sum(1 for i, k in enumerate(self.key) if k == t and self.open[i])

    def _set_deadline(self):
        self.deadline = self.clock() + self.turn_time if self.turn_time else None

    # ---------- 팀 정하기 ----------
    def _assign(self, prev):
        """지난 판 팀 구성이 있으면 이어 쓰고, 없으면 무작위로 나눈다."""
        prev = prev if isinstance(prev, dict) else {}
        kept = [p for p in self.order if isinstance(prev.get(p), (list, tuple)) and len(prev[p]) == 2
                and prev[p][0] in TEAMS and prev[p][1] in ROLES]
        if not kept:
            self._shuffle()
            return
        for p in kept:
            self.team[p], self.role[p] = prev[p]
        used = {self.team[p] for p in kept}
        for p in self.order:
            if p not in self.team:                       # 새로 온 사람은 사람이 적은 팀의 선원으로
                self.team[p] = min(used, key=lambda t: (len([q for q in self.team if self.team[q] == t]), t))
                self.role[p] = "crew"
        for t in TEAMS:                                  # 선장이 빠진 팀은 첫 사람이 선장
            mem = self._members(t)
            if mem and not any(self.role[p] == "captain" for p in mem):
                self.role[mem[0]] = "captain"

    def _shuffle(self):
        ps = self.order[:]
        self.rng.shuffle(ps)
        both = self.n >= 4                               # 4명부터 두 팀, 그보다 적으면 협동 모드
        for i, p in enumerate(ps):
            self.team[p] = TEAMS[i % 2] if both else "red"
            self.role[p] = "captain" if (i < 2 if both else i == 0) else "crew"

    def setup_errors(self):
        errors = []
        for t in TEAMS:
            mem = self._members(t)
            if not mem:
                continue
            caps = [p for p in mem if self.role[p] == "captain"]
            if not caps:
                errors.append(f"{TEAM_NAMES[t]}에 선장이 없어요.")
            if len(mem) - len(caps) < 1:
                errors.append(f"{TEAM_NAMES[t]}에 선원이 한 명 이상 있어야 해요.")
        return errors

    def pick(self, pid, data):
        if self.phase != "team":
            raise GameError("지금은 팀을 바꿀 수 없어요.")
        t, r = data.get("team"), data.get("role")
        if t not in TEAMS or r not in ROLES:
            raise GameError("잘못된 선택입니다.")
        if r == "captain":                               # 이미 선장이 있으면 그 사람은 선원이 된다
            for p in self.order:
                if p != pid and self.team[p] == t and self.role[p] == "captain":
                    self.role[p] = "crew"
        self.team[pid], self.role[pid] = t, r

    def shuffle(self, data):
        if not data.get("is_host"):
            raise GameError("방장만 섞을 수 있습니다.")
        if self.phase != "team":
            raise GameError("지금은 팀을 바꿀 수 없어요.")
        self._shuffle()

    def begin(self, data):
        if not data.get("is_host"):
            raise GameError("방장만 시작할 수 있습니다.")
        if self.phase != "team":
            raise GameError("이미 시작했어요.")
        errors = self.setup_errors()
        if errors:
            raise GameError(errors[0])
        used = [t for t in TEAMS if self._members(t)]
        self.mode = "versus" if len(used) == 2 else "coop"
        self.first = used[0] if self.mode == "coop" else self.rng.choice(TEAMS)
        second = other(self.first)
        self.board = self.rng.sample(WORDS, SIZE)
        self.key = [self.first] * FIRST + [second] * SECOND + ["sand"] * SAND + ["skull"]
        self.rng.shuffle(self.key)
        self.open = [False] * SIZE
        self.need = {self.first: FIRST, second: SECOND}
        self.memory["teams"] = {p: [self.team[p], self.role[p]] for p in self.order}
        if self.mode == "versus":
            caps = " vs ".join(f"{self._tag(t)}(선장 {self.names[self.captain(t)]})" for t in (self.first, second))
            self._log(f"🗺️ 게임 시작! {caps} · {TEAM_ICONS[self.first]} 먼저 (보물 {FIRST}개 대 {SECOND}개)")
        else:
            self._log(f"🗺️ 협동 모드 시작! {self._tag(self.first)}(선장 {self.names[self.captain(self.first)]}) · "
                      f"상대 해적단은 사람 없이 움직여요")
        self._start_clue(self.first)

    # ---------- 진행 ----------
    def _start_clue(self, t):
        self.phase = "clue"
        self.turn_team = t
        self.clue = None
        self.left = None
        self.dug = 0
        self.marks = {}
        self.turns += 1
        self._set_deadline()

    def clash(self, word):
        """힌트가 판에 보이는(아직 안 판) 낱말과 겹치면 그 낱말을 돌려준다.
        같은 낱말이거나, 두 글자 이상 낱말이 힌트 안에 들어 있거나, 힌트(두 글자 이상)가 낱말 안에 들어 있으면 겹침.
        한 글자 낱말이 들어간 말('눈'과 '눈사람')은 뜻이 전혀 다른 말('배'와 '배우')과 구별할 수 없어서 사람에게 맡긴다."""
        w = word.casefold()
        for i, b in enumerate(self.board):
            if self.open[i]:
                continue
            bb = b.casefold()
            if w == bb or (len(bb) >= 2 and bb in w) or (len(w) >= 2 and w in bb):
                return b
        return None

    def give_clue(self, pid, data):
        if self.phase != "clue":
            raise GameError("지금은 힌트를 줄 때가 아니에요.")
        t = self.turn_team
        if self.team.get(pid) != t or self.role.get(pid) != "captain":
            raise GameError("이번 차례 선장만 힌트를 줄 수 있어요.")
        word = data.get("word")
        word = word.strip() if isinstance(word, str) else ""
        if not word:
            raise GameError("힌트 낱말을 적어 주세요.")
        if any(ch.isspace() for ch in word):
            raise GameError("힌트는 띄어쓰기 없이 한 단어로 적어 주세요.")
        if len(word) > MAX_CLUE:
            raise GameError(f"힌트는 {MAX_CLUE}글자까지 쓸 수 있어요.")
        if word.isdigit():
            raise GameError("숫자만으로는 힌트를 줄 수 없어요.")
        hit = self.clash(word)
        if hit:
            raise GameError(f"판에 보이는 「{hit}」 낱말과 겹쳐서 힌트로 쓸 수 없어요.")
        num = parse_num(data.get("num"))
        self.clue = {"team": t, "word": word, "num": num, "digs": []}
        self.clues.append(self.clue)
        self.left = None if num in (0, None) else num + 1
        self.phase = "guess"
        self.dug = 0
        self.marks = {}
        self._set_deadline()
        self._log(f"🧭 {TEAM_ICONS[t]} {self.names[pid]}: 「{word}」 {num_text(num)}")

    def _check_crew(self, pid):
        if self.phase != "guess":
            raise GameError("지금은 땅을 팔 때가 아니에요.")
        if self.team.get(pid) != self.turn_team:
            raise GameError("우리 팀 차례가 아니에요.")
        if self.role.get(pid) != "crew":
            raise GameError("선장은 땅을 팔 수 없어요. 선원들을 믿어 보세요!")

    def _index(self, data):
        i = data.get("idx")
        if type(i) is not int or not 0 <= i < SIZE:
            raise GameError("낱말을 골라 주세요.")
        if self.open[i]:
            raise GameError("이미 판 곳이에요.")
        return i

    def mark(self, pid, data):
        """이름표 붙이기 (idx 가 None 이면 떼기). 한 사람당 하나."""
        self._check_crew(pid)
        if data.get("idx") is None:
            self.marks.pop(pid, None)
            return
        self.marks[pid] = self._index(data)

    def dig(self, pid, data):
        self._check_crew(pid)
        i = self._index(data)
        t, o = self.turn_team, other(self.turn_team)
        kind = self.key[i]
        self.open[i] = True
        self.dug += 1
        self.clue["digs"].append({"idx": i, "kind": kind, "by": pid})
        self.marks = {p: m for p, m in self.marks.items() if m != i}
        what = {t: "💰 우리 보물!", o: f"💰 {TEAM_NAMES[o]} 보물…", "sand": "🕳️ 빈 땅", "skull": "💀 저주받은 해골!"}[kind]
        self._log(f"⛏️ {TEAM_ICONS[t]} {self.names[pid]} → 「{self.board[i]}」: {what}")
        if kind == "skull":
            self._end(o, f"💀 {TEAM_NAMES[t]}이 저주받은 해골을 팠어요!")
            return
        if self.left_of(t) == 0:
            self._end(t, f"💰 {TEAM_NAMES[t]}이 보물을 모두 찾았어요!")
            return
        if self.left_of(o) == 0:
            self._end(o, f"💰 {TEAM_NAMES[t]}이 실수로 {TEAM_NAMES[o]}의 마지막 보물을 팠어요!" if self.mode == "versus"
                      else "😢 우리가 판 곳에서 상대 해적단의 마지막 보물이 나왔어요.")
            return
        if kind != t:
            self._end_turn()
            return
        if self.left is not None:
            self.left -= 1
            if self.left == 0:
                self._end_turn()

    def stop(self, pid):
        self._check_crew(pid)
        if not self.dug:
            raise GameError("적어도 한 곳은 파야 해요.")
        self._log(f"✋ {TEAM_ICONS[self.turn_team]} {self.names[pid]}: 이번 차례는 여기까지")
        self._end_turn()

    def _end_turn(self):
        if self.mode == "coop":                          # 상대 해적단 차례: 선장이 상대 보물 하나를 치운다
            self.phase = "cover"
            self.left = None
            self.marks = {}
            self._set_deadline()
            return
        self._start_clue(other(self.turn_team))

    def cover(self, pid, data):
        if self.phase != "cover":
            raise GameError("지금은 할 수 없어요.")
        if self.role.get(pid) != "captain":
            raise GameError("선장만 고를 수 있어요.")
        i = self._index(data)
        if self.key[i] != other(self.first):
            raise GameError("상대 해적단의 보물만 고를 수 있어요.")
        self._cover(i)

    def _cover(self, i):
        ai = other(self.first)
        self.open[i] = True
        self._log(f"{TEAM_ICONS[ai]} 상대 해적단이 「{self.board[i]}」에서 보물을 찾았어요. (남은 보물 {self.left_of(ai)}개)")
        if self.left_of(ai) == 0:
            self._end(ai, "😢 상대 해적단이 먼저 보물을 모두 찾았어요.")
            return
        self._start_clue(self.first)

    def _timeout(self):
        if self.phase in ("clue", "guess"):
            self._end_turn()
        elif self.phase == "cover":
            ai = other(self.first)
            self._cover(self.rng.choice([i for i, k in enumerate(self.key) if k == ai and not self.open[i]]))

    def skip(self, data):
        if not data.get("is_host"):
            raise GameError("방장만 넘길 수 있습니다.")
        if self.phase not in ("clue", "guess", "cover"):
            raise GameError("지금은 넘길 차례가 없어요.")
        self._log("⏭️ 방장이 이번 차례를 넘겼어요.")
        self._timeout()

    def act(self, pid, kind, data):
        self.tick()
        if pid not in self.names:
            raise GameError("이 게임의 참가자가 아닙니다.")
        if self.phase == "end":
            raise GameError("게임이 끝났습니다.")
        if kind == "pick":
            self.pick(pid, data)
        elif kind == "shuffle":
            self.shuffle(data)
        elif kind == "begin":
            self.begin(data)
        elif kind == "clue":
            self.give_clue(pid, data)
        elif kind == "mark":
            self.mark(pid, data)
        elif kind == "dig":
            self.dig(pid, data)
        elif kind == "stop":
            self.stop(pid)
        elif kind == "cover":
            self.cover(pid, data)
        elif kind == "skip":
            self.skip(data)
        else:
            raise GameError("알 수 없는 요청입니다.")

    def tick(self):
        if self.deadline is None or self.clock() < self.deadline or self.phase not in ("clue", "guess", "cover"):
            return
        self._log("⏰ 시간이 다 됐어요.")
        self._timeout()

    def _end(self, winner, why):
        self.phase = "end"
        self.deadline = None
        self.marks = {}
        self.winner = winner
        self.winners = self._members(winner)
        self.why = why
        if self.mode == "coop":
            won = winner == self.first
            self.score = self.left_of(other(self.first)) if won else None
            self.reason = f"보물을 모두 찾았어요! (남은 상대 보물 {self.score}개)" if won else "아쉽게 졌어요."
        else:
            self.reason = f"{TEAM_NAMES[winner]} 승리!"
        self._log("🏁 " + why)
        self._log("🏆 " + self.reason)

    # ---------- information ----------
    def view_for(self, pid):
        me = pid if pid in self.names else None
        started = self.board is not None
        see_key = started and (self.phase == "end" or (me is not None and self.role.get(me) == "captain"))
        clue = None
        if self.clue and self.phase == "guess":
            clue = {"word": self.clue["word"], "num": self.clue["num"]}
        return {
            "phase": self.phase,
            "order": self.order,
            "names": self.names,
            "me": me,
            "team": self.team,
            "role": self.role,
            "setup_errors": self.setup_errors() if self.phase == "team" else [],
            "mode": self.mode,
            "first": self.first,
            "turn_team": self.turn_team,
            "board": [{"w": w, "open": self.key[i] if self.open[i] else None} for i, w in enumerate(self.board)]
            if started else None,
            "key": self.key if see_key else None,
            "left": {t: self.left_of(t) for t in TEAMS} if started else None,
            "clue": clue,
            "guesses_left": self.left,
            "dug": self.dug,
            "marks": self.marks,
            "clues": [{"team": c["team"], "word": c["word"], "num": c["num"],
                       "digs": [{"idx": d["idx"], "w": self.board[d["idx"]], "kind": d["kind"], "by": d["by"]} for d in c["digs"]]}
                      for c in self.clues],
            "turns": self.turns,
            "turn_time": self.turn_time,
            "turn_left": None if self.deadline is None else round(max(0.0, self.deadline - self.clock()), 2),
            "winner": self.winner,
            "winners": self.winners,
            "score": self.score,
            "reason": self.reason,
            "why": self.why,
            "log": self.log[-80:],
        }
