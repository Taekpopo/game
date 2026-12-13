"""그림 릴레이 — 제시어를 그림으로, 그림을 말로 번갈아 전달하는 3~12인 파티 게임.

규칙 요약
  - 모두 동시에 진행한다. 각자 자기 스케치북을 한 권씩 가진다.
  - 게임 전에 방장이 제시어 분류(영화·드라마·책·노래·속담 …)를 여러 개 골라 둔다.
  - 1단계: 각자 고른 분류에서 나온 제시어 카드 3장 중 하나를 골라 첫 장을 채운다. (다른 카드로 바꾸기 없음)
          '아무거나' 카드가 나오면 제시어를 직접 쓸 수 있다. (방장이 끌 수 있음)
  - 그다음부터 스케치북이 한 칸씩 옆 사람에게 넘어가며
      그리기(바로 앞 장의 글을 보고 그림) ↔ 맞히기(바로 앞 장의 그림만 보고 무엇인지 적기)
    를 번갈아 한다. 그보다 앞 장은 볼 수 없다.
  - 인원이 짝수면 제시어를 정한 사람이 자기 제시어를 먼저 그린다. 그래서 항상 '맞히기'로 끝난다.
  - 모든 스케치북이 한 바퀴 돌면 리뷰. 방장이나 스케치북 주인이 한 장씩 넘기며 함께 본다.

그림은 이미지가 아니라 선 좌표로 저장한다.
  스트로크 = [도구, x0, y0, x1, y1, ...]   도구: 1 가는 펜, 2 굵은 펜, 3 지우개
  좌표는 800×600 기준 정수. 그래서 어떤 크기로도 깨끗하게 다시 그릴 수 있다.
"""
import math
import random
import secrets
import time

from .common import GameError
from .relay_words import CATEGORIES

INFO = {
    "id": "relay",
    "title": "그림 릴레이",
    "icon": "✏️",
    "tagline": "제시어를 그림으로, 그림을 말로! 돌고 돌아 엉뚱해지는 그림 전달 게임",
    "min": 3,
    "max": 12,
    "time": "15~30분",
}

W, H = 800, 600
TOOLS = {1: 4, 2: 11, 3: 34}        # 도구 번호 → 선 굵기 (800×600 기준)
MAX_POINTS = 25000                  # 그림 하나의 최대 점 개수
MAX_STROKES = 4000
MAX_WORD = 30
MAX_GUESS = 40
SUGGEST = 3                         # 1단계에서 보여줄 제시어 카드 수 (분류가 3개 이상이면 서로 다른 분류)
GRACE = 8                           # 시간이 끝난 뒤 자동 제출을 기다려 주는 초
DRAW_TIMES = (0, 45, 60, 90, 120, 180)
GUESS_TIMES = (0, 30, 45, 60, 90)
PLAY_PHASES = ("word", "draw", "guess")

WORDS = [(cat, w) for cat, ws in CATEGORIES.items() for w in ws]    # 제시어 목록은 relay_words.py
CAT_NAMES = list(CATEGORIES)
WILD = "아무거나"            # 이 카드가 나오면 제시어를 직접 쓸 수 있다
WILD_CAT = "자유"
WILD_CHANCE = 0.2            # 카드 묶음에 '아무거나'가 들어갈 확률

# 제시어가 정해질 때마다 부르는 함수 (서버가 Render 로그에 남기려고 넣어 둔다)
#   on_words([{"word", "cat", "how": "pick" | "free" | "auto"}, ...])
on_words = None


def pick_cats(value):
    """설정에 저장된 분류 목록을 정리 (모르는 이름은 빼고 원래 순서대로)"""
    chosen = set(value) if isinstance(value, (list, tuple)) else set(CAT_NAMES)
    return [c for c in CAT_NAMES if c in chosen]


def chain_length(n):
    """스케치북 한 권의 장 수. 항상 홀수라서 '맞히기'로 끝난다."""
    return n if n % 2 else n + 1


def step_kind(s):
    return "word" if s == 0 else ("draw" if s % 2 else "guess")


def offset(n, s):
    """s단계에서 스케치북이 주인에게서 몇 칸 옆으로 가 있는지. 짝수 인원은 1단계에 주인이 한 번 더 한다."""
    return s if n % 2 else max(0, s - 1)


def clean_text(value, limit):
    return " ".join(str(value or "").split())[:limit]


def clean_strokes(raw):
    """클라이언트가 보낸 그림을 검사하고 좌표를 캔버스 안의 정수로 정리한다."""
    if not isinstance(raw, list):
        raise GameError("그림 데이터가 올바르지 않습니다.")
    if len(raw) > MAX_STROKES:
        raise GameError("그림이 너무 복잡합니다. 조금 지우고 다시 내 주세요.")
    out = []
    points = 0
    for st in raw:
        if not isinstance(st, list) or len(st) < 3 or len(st) % 2 == 0:
            raise GameError("그림 데이터가 올바르지 않습니다.")
        tool = st[0]
        if type(tool) is not int or tool not in TOOLS:
            raise GameError("그림 데이터가 올바르지 않습니다.")
        coords = []
        for i in range(1, len(st), 2):
            x, y = st[i], st[i + 1]
            for v in (x, y):
                if type(v) not in (int, float) or not math.isfinite(v):
                    raise GameError("그림 데이터가 올바르지 않습니다.")
            coords.append(min(W, max(0, int(round(x)))))
            coords.append(min(H, max(0, int(round(y)))))
        points += len(coords) // 2
        if points > MAX_POINTS:
            raise GameError("그림이 너무 복잡합니다. 조금 지우고 다시 내 주세요.")
        out.append([tool] + coords)
    return out


# ---------------------------------------------------------------------------
# 모듈 인터페이스
# ---------------------------------------------------------------------------

def client_meta():
    return {
        "w": W, "h": H, "tools": TOOLS, "max_points": MAX_POINTS,
        "max_word": MAX_WORD, "max_guess": MAX_GUESS,
        "draw_times": DRAW_TIMES, "guess_times": GUESS_TIMES,
        "cats": [{"name": c, "count": len(CATEGORIES[c])} for c in CAT_NAMES],
        "suggest": SUGGEST, "wild_chance": WILD_CHANCE,
    }


def default_settings():
    return {"draw_time": 90, "guess_time": 0, "cats": list(CAT_NAMES), "wild": True}


def update_settings(settings, data, n):
    for key, allowed in (("draw_time", DRAW_TIMES), ("guess_time", GUESS_TIMES)):
        if key in data:
            try:
                value = int(data[key])
            except (TypeError, ValueError):
                raise GameError("잘못된 시간입니다.")
            if value not in allowed:
                raise GameError("고를 수 없는 시간입니다.")
            settings[key] = value
    cats = pick_cats(settings.get("cats"))
    if "cat" in data:                       # 분류 하나 켜고 끄기 (여러 개 고를 수 있음)
        name = data["cat"]
        if name not in CAT_NAMES:
            raise GameError("없는 제시어 분류입니다.")
        cats = [c for c in cats if c != name] if name in cats else pick_cats(cats + [name])
    if "cats_all" in data:                  # 모두 고르기 / 모두 빼기
        cats = list(CAT_NAMES) if data["cats_all"] is True else []
    settings["cats"] = cats
    if "wild" in data:
        settings["wild"] = data["wild"] is True
    settings.setdefault("wild", True)
    return settings


def validate(n, settings=None):
    if n < INFO["min"]:
        return [f"최소 {INFO['min']}명이 필요합니다. (현재 {n}명)"]
    if n > INFO["max"]:
        return [f"최대 {INFO['max']}명까지 가능합니다."]
    if settings is not None and not pick_cats(settings.get("cats")):
        return ["제시어 분류를 하나 이상 골라 주세요."]
    return []


def lobby_view(settings, n):
    m = max(INFO["min"], min(INFO["max"], n))
    cats = pick_cats(settings.get("cats"))
    return {
        "draw_time": settings["draw_time"],
        "guess_time": settings["guess_time"],
        "cats": cats,
        "words": sum(len(CATEGORIES[c]) for c in cats),
        "wild": settings.get("wild", True),
        "steps": chain_length(m),
        "even": m % 2 == 0,
        "errors": validate(n, settings),
    }


def create(players, settings, rng=None, clock=None):
    return RelayGame(players, settings, rng=rng, clock=clock)


# ---------------------------------------------------------------------------
# 게임
# ---------------------------------------------------------------------------

class RelayGame:
    """단계(phase): word(제시어 정하기) → draw ↔ guess … → end(리뷰)

    chains[i] = order[i]가 주인인 스케치북. 장(entry)은
      {"kind": "text", "by", "text", "skipped", "v"} 또는 {"kind": "draw", "by", "strokes", "skipped", "v"}
    v는 고칠 때마다 바뀌는 번호. 그림 주소(ref)는 "스케치북.장.v".
    """

    def __init__(self, players, settings, rng=None, clock=None):
        self.rng = rng or random.Random()
        self.clock = clock or time.time
        self.n = len(players)
        errors = validate(self.n, settings)
        if errors:
            raise GameError(errors[0])
        self.order = [p for p, _ in players]
        self.names = dict(players)
        self.seat = {p: i for i, p in enumerate(self.order)}
        self.steps = chain_length(self.n)
        self.draw_time = int(settings.get("draw_time", 0))
        self.guess_time = int(settings.get("guess_time", 0))
        self.cats = pick_cats(settings.get("cats"))
        self.wild = settings.get("wild", True) is not False
        self.gid = secrets.token_hex(4)      # 게임마다 다른 값 (화면의 그림 캐시 구분용)
        self.chains = [[] for _ in self.order]
        self.ver = 0
        self.used = set()
        self.suggest = {p: self._pick_words() for p in self.order}
        self.review = {"chain": 0, "step": 0, "all": False}
        self.log = []
        self.step = 0
        self.phase = "word"
        self.deadline = None

        self._log(f"게임 시작! {self.n}명 · 스케치북 {self.n}권 · 한 권에 {self.steps}장")
        self._log("제시어 분류: " + (" · ".join(self.cats) if len(self.cats) < len(CAT_NAMES) else "전체")
                  + (" + 아무거나" if self.wild else ""))
        if self.n % 2 == 0:
            self._log("인원이 짝수라서 제시어를 정한 사람이 자기 제시어를 먼저 그립니다.")
        self._begin(0)

    # ---------- helpers ----------
    def _log(self, text):
        self.log.append(text)

    def _now(self):
        return self.clock()

    def _pick_words(self):
        """방장이 고른 분류에서 SUGGEST장. 분류가 SUGGEST개 이상이면 모두 다른 분류에서 뽑는다.
        '아무거나'를 켜 두면 WILD_CHANCE 확률로 마지막 한 장이 '아무거나' 카드.
        한 게임 안에서는 다른 사람에게 보여준 단어를 다시 보여주지 않는다. (고른 분류의 단어가 모자라면 예외)"""
        def free(cat):
            return [w for w in CATEGORIES[cat] if w not in self.used]
        if sum(len(free(c)) for c in self.cats) < SUGGEST:
            self.used = set()
        cats = [c for c in self.cats if free(c)]
        self.rng.shuffle(cats)
        picks = []
        while len(picks) < SUGGEST:
            for cat in cats:                  # 분류를 돌아가며 한 장씩 → 분류가 적으면 같은 분류가 또 나옴
                left = free(cat)
                if left and len(picks) < SUGGEST:
                    w = self.rng.choice(left)
                    self.used.add(w)
                    picks.append({"word": w, "cat": cat})
        if self.wild and self.rng.random() < WILD_CHANCE:
            picks[-1] = {"word": WILD, "cat": WILD_CAT, "wild": True}
        return picks

    def _auto_word(self, pid):
        """직접 고르지 못했을 때 쓸 제시어: 추천 카드 중 '아무거나'가 아닌 첫 장"""
        o = next(o for o in self.suggest[pid] if not o.get("wild"))
        return {"kind": "text", "text": o["word"], "cat": o["cat"], "skipped": False, "auto": True}

    def _word_entry(self, pid, text, auto):
        opts = self.suggest[pid]
        if not text:
            if not auto:
                raise GameError("제시어 카드를 골라 주세요.")
            return self._auto_word(pid)
        for o in opts:
            if not o.get("wild") and o["word"] == text:
                return {"kind": "text", "text": text, "cat": o["cat"], "skipped": False}
        if any(o.get("wild") for o in opts):
            if text == WILD:
                raise GameError("직접 쓸 제시어를 입력해 주세요.")
            return {"kind": "text", "text": text, "cat": WILD_CAT, "skipped": False, "free": True}
        raise GameError("추천 카드 중에서 골라 주세요. ('아무거나' 카드가 나오면 직접 쓸 수 있어요)")

    def limit(self):
        return {"draw": self.draw_time, "guess": self.guess_time}.get(self.phase, 0)

    def chain_of(self, pid):
        """지금 단계에서 pid가 맡은 스케치북 번호"""
        return (self.seat[pid] - offset(self.n, self.step)) % self.n

    def performer(self, i, s):
        return self.order[(i + offset(self.n, s)) % self.n]

    def submitted(self, pid):
        return len(self.chains[self.chain_of(pid)]) > self.step

    def missing(self):
        return [p for p in self.order if not self.submitted(p)]

    def _begin(self, s):
        self.step = s
        self.phase = step_kind(s)
        lim = self.limit()
        self.deadline = self._now() + lim if lim else None
        what = {"word": "제시어 정하기", "draw": "그리기", "guess": "맞히기"}[self.phase]
        self._log(f"{s + 1}/{self.steps}단계: {what}" + (f" (제한 {lim}초)" if lim else ""))

    def picked_words(self):
        """정해진 제시어 목록 (스케치북 첫 장)"""
        out = []
        for chain in self.chains:
            if chain:
                e = chain[0]
                how = "free" if e.get("free") else ("auto" if e.get("auto") else "pick")
                out.append({"word": e["text"], "cat": e.get("cat"), "how": how})
        return out

    def _advance(self):
        if self.step == 0 and on_words:
            try:
                on_words(self.picked_words())     # 제시어가 모두 정해짐 → 서버가 기록
            except Exception:
                pass
        if self.step + 1 >= self.steps:
            self.phase = "end"
            self.deadline = None
            self._log("모든 스케치북이 주인에게 돌아왔습니다! 리뷰를 시작합니다. 🎉")
        else:
            self._begin(self.step + 1)

    def _add(self, pid, entry):
        self.ver += 1
        entry["by"] = pid
        entry["v"] = self.ver
        self.chains[self.chain_of(pid)].append(entry)

    def _fill(self, pid):
        """시간이 지났거나 방장이 넘겼을 때 빈 칸 채우기"""
        if self.phase == "word":
            self._add(pid, self._auto_word(pid))
        elif self.phase == "draw":
            self._add(pid, {"kind": "draw", "strokes": [], "skipped": True})
        else:
            self._add(pid, {"kind": "text", "text": "", "skipped": True})

    def _check_play(self, pid):
        if pid not in self.seat:
            raise GameError("이 게임의 참가자가 아닙니다.")
        if self.phase not in PLAY_PHASES:
            raise GameError("지금은 할 수 없는 행동입니다.")

    # ---------- actions ----------
    def submit(self, pid, data, auto=False):
        self._check_play(pid)
        if self.submitted(pid):
            raise GameError("이미 냈습니다. 고치려면 '고치기'를 누르세요.")
        if self.phase == "draw":
            strokes = clean_strokes(data.get("strokes"))
            entry = {"kind": "draw", "strokes": strokes, "skipped": auto and not strokes}
        elif self.phase == "word":
            entry = self._word_entry(pid, clean_text(data.get("text"), MAX_WORD), auto)
        else:
            text = clean_text(data.get("text"), MAX_GUESS)
            if not text and not auto:
                raise GameError("답을 적어 주세요.")
            entry = {"kind": "text", "text": text, "skipped": not text}
        self._add(pid, entry)
        if not self.missing():
            self._advance()

    def unsubmit(self, pid):
        self._check_play(pid)
        if not self.submitted(pid):
            raise GameError("아직 낸 것이 없습니다.")
        if self.deadline is not None and self._now() >= self.deadline:
            raise GameError("시간이 끝나서 고칠 수 없습니다.")
        self.chains[self.chain_of(pid)].pop()

    def force(self, pid, is_host):
        if not is_host:
            raise GameError("방장만 할 수 있습니다.")
        self._check_play(pid)
        missing = self.missing()
        for p in missing:
            self._fill(p)
        who = ", ".join(self.names[p] for p in missing)
        if self.phase == "word":
            self._log(f"방장이 기다리지 않고 넘어갔습니다. ({who}님은 추천 제시어로 정함)")
        else:
            self._log(f"방장이 기다리지 않고 넘어갔습니다. ({who}님 칸은 비워 둠)")
        self._advance()

    def tick(self):
        """시간이 끝나고 GRACE초가 더 지나도 안 낸 사람은 빈 칸으로 채우고 넘어간다. (서버가 수시로 호출)"""
        if self.phase in PLAY_PHASES and self.deadline is not None and self._now() >= self.deadline + GRACE:
            missing = self.missing()
            for p in missing:
                self._fill(p)
            if missing:
                self._log(f"⏰ 시간 종료 — {', '.join(self.names[p] for p in missing)}님 칸은 비워 둠")
            self._advance()

    # ---------- review ----------
    def _review_control(self, pid, is_host):
        if self.phase != "end":
            raise GameError("아직 리뷰 시간이 아닙니다.")
        if self.review["all"]:
            raise GameError("이미 모두 공개했습니다.")
        owner = self.order[self.review["chain"]]
        if not (is_host or pid == owner):
            raise GameError("방장이나 이 스케치북 주인만 넘길 수 있습니다.")

    def review_next(self, pid, is_host, rest=False):
        self._review_control(pid, is_host)
        rv = self.review
        if rv["step"] < self.steps - 1:
            rv["step"] = self.steps - 1 if rest else rv["step"] + 1
        elif rv["chain"] < self.n - 1:
            rv["chain"] += 1
            rv["step"] = 0
        else:
            rv["all"] = True

    def review_all(self, pid, is_host):
        if not is_host:
            raise GameError("방장만 할 수 있습니다.")
        if self.phase != "end":
            raise GameError("아직 리뷰 시간이 아닙니다.")
        self.review["all"] = True

    def revealed(self, i, s):
        rv = self.review
        return self.phase == "end" and (rv["all"] or i < rv["chain"] or (i == rv["chain"] and s <= rv["step"]))

    def act(self, pid, kind, data):
        is_host = bool(data.get("is_host"))     # 서버가 넣어 주는 값
        if kind == "submit":
            self.submit(pid, data, auto=bool(data.get("auto")))
        elif kind == "unsubmit":
            self.unsubmit(pid)
        elif kind == "force":
            self.force(pid, is_host)
        elif kind == "rv_next":
            self.review_next(pid, is_host)
        elif kind == "rv_rest":
            self.review_next(pid, is_host, rest=True)
        elif kind == "rv_all":
            self.review_all(pid, is_host)
        else:
            raise GameError("알 수 없는 요청입니다.")

    # ---------- information ----------
    def _entry_view(self, i, s):
        e = self.chains[i][s]
        v = {"kind": e["kind"], "by": e["by"], "skipped": e["skipped"]}
        if e["kind"] == "draw":
            v["ref"] = f"{i}.{s}.{e['v']}"
            v["empty"] = not e["strokes"]
        else:
            v["text"] = e["text"]
            for k in ("cat", "auto", "free"):
                if e.get(k):
                    v[k] = e[k]
        return v

    def blob(self, pid, ref):
        """그림 한 장의 선 데이터. 볼 수 있는 사람에게만 준다."""
        try:
            i, s, v = (int(x) for x in str(ref).split("."))
        except ValueError:
            raise GameError("없는 그림입니다.")
        if not (0 <= i < self.n and 0 <= s < len(self.chains[i])):
            raise GameError("없는 그림입니다.")
        e = self.chains[i][s]
        if e["kind"] != "draw" or e["v"] != v:
            raise GameError("없는 그림입니다.")
        allowed = (
            e["by"] == pid
            or self.revealed(i, s)
            or (self.phase in PLAY_PHASES and pid in self.seat
                and s == self.step - 1 and self.chain_of(pid) == i)
        )
        if not allowed:
            raise GameError("볼 수 없는 그림입니다.")
        return {"ref": ref, "strokes": e["strokes"]}

    def _task_view(self, pid):
        i = self.chain_of(pid)
        t = {
            "chain": i,
            "owner": self.order[i],
            "kind": self.phase,
            "prev": self._entry_view(i, self.step - 1) if self.step > 0 else None,
            "mine": self._entry_view(i, self.step) if self.submitted(pid) else None,
        }
        if self.phase == "word":
            t["suggest"] = self.suggest[pid]
        return t

    def _review_view(self):
        chains = []
        for i in range(self.n):
            shown = [s for s in range(self.steps) if self.revealed(i, s)]
            chains.append({"owner": self.order[i], "entries": [self._entry_view(i, s) for s in shown]})
        return dict(self.review, chains=chains)

    def view_for(self, pid):
        v = {
            "gid": self.gid,
            "phase": self.phase,
            "step": self.step,
            "steps": self.steps,
            "order": self.order,
            "names": self.names,
            "draw_time": self.draw_time,
            "guess_time": self.guess_time,
            "cats": self.cats,
            "log": self.log[-80:],
            "me": pid if pid in self.seat else None,
        }
        if self.phase in PLAY_PHASES:
            v["done"] = [p for p in self.order if self.submitted(p)]
            v["limit"] = self.limit()
            v["left"] = round(max(0.0, self.deadline - self._now()), 1) if self.deadline is not None else None
            v["task"] = self._task_view(pid) if pid in self.seat else None
        else:
            v["review"] = self._review_view()
        return v
