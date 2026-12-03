"""비밀 금고 — 감지기들의 숨은 규칙을 추리해 세 자리 비밀번호를 알아내는 1~8인 추리 게임.

규칙 요약
  - 비밀번호는 해·달·별 세 숫자 (각각 1~5, 같은 숫자가 겹쳐도 됨).
  - 감지기 4~6개. 감지기마다 '규칙 카드'가 있고, 카드에 적힌 후보 규칙 중 딱 하나만 진짜(숨은 규칙)다.
  - 문제는 항상 이렇게 만들어진다. (추리할 때 써먹을 수 있음)
      · 숨은 규칙을 모두 만족하는 비밀번호는 딱 하나
      · 감지기를 하나라도 빼면 비밀번호가 하나로 정해지지 않는다 (쓸모없는 감지기 없음)
  - 모두 동시에 라운드를 진행한다. 라운드마다 각자:
      1) 시험해 볼 번호를 정한다. 첫 검사를 하면 이번 라운드 번호는 고정.
      2) 감지기를 최대 3개 골라 검사 → 그 번호가 숨은 규칙에 맞으면 ✓, 아니면 ✗ (결과는 나만 봄)
      3) '라운드 마치기' 또는 '정답 도전'
  - 모두 마치면 라운드 판정. 정답을 맞힌 사람이 있으면 게임 끝:
    그중 검사를 가장 적게 한 사람이 승리(같으면 공동 승리). 틀린 사람은 탈락.
    모두 탈락하면 아무도 이기지 못한다.

비트마스크: 가능한 비밀번호 125개에 번호(0~124)를 매기고, 규칙마다 '맞는 번호' 집합을 정수 비트로 저장한다.
"""
import itertools
import random
import secrets

from .common import GameError

INFO = {
    "id": "vault",
    "title": "비밀 금고",
    "icon": "🔐",
    "tagline": "감지기마다 숨은 규칙을 추리해 금고의 세 자리 비밀번호를 가장 먼저 알아내는 두뇌 게임",
    "min": 1,
    "max": 8,
    "time": "15~30분",
}

DIALS = [
    {"name": "해", "color": "#ffa94d"},
    {"name": "달", "color": "#4dc3ff"},
    {"name": "별", "color": "#c58bff"},
]
DIAL_NAMES = [d["name"] for d in DIALS]
DIGITS = (1, 2, 3, 4, 5)
CODES = list(itertools.product(DIGITS, repeat=3))
CODE_INDEX = {c: i for i, c in enumerate(CODES)}
ALL = (1 << len(CODES)) - 1
LETTERS = "ABCDEF"

TESTS_PER_ROUND = 3
SENSOR_COUNTS = (4, 5, 6)
LEVELS = [
    {"id": "easy", "name": "쉬움", "desc": "기본 규칙 카드만 (숫자 하나·둘 비교, 홀짝, 순서)"},
    {"id": "normal", "name": "보통", "desc": "합·개수 카드 추가, '누구일까?' 카드가 가끔 1장"},
    {"id": "hard", "name": "어려움", "desc": "'누구일까?' 카드 2장 이상 — 어느 숫자 이야기인지부터 추리"},
]
LEVEL_IDS = [lv["id"] for lv in LEVELS]
LEVEL_NAME = {lv["id"]: lv["name"] for lv in LEVELS}
# 정답 후보 최소 개수: 감지기 규칙 조합만 따져서(검사 없이) 정답이 하나로 정해지는 너무 쉬운 문제는 뺀다
MIN_ANSWERS = {"easy": 3, "normal": 4, "hard": 5}


def code_text(code):
    return " ".join(f"{n}{v}" for n, v in zip(DIAL_NAMES, code))


def plain(text):
    """규칙 글의 @0 @1 @2 를 해 달 별 로 (기록용)"""
    for i, n in enumerate(DIAL_NAMES):
        text = text.replace(f"@{i}", n)
    return text


# ---------------------------------------------------------------------------
# 규칙 카드
#   화면에는 @0 @1 @2 자리에 색깔 있는 해·달·별 표시가 들어간다.
#   tier 1: 기본 / tier 2: 합·개수 / tier 3: '누구일까?' (후보 규칙끼리 겹칠 수 있음)
# ---------------------------------------------------------------------------

CARDS = []
CARD = {}


def _mask(fn):
    m = 0
    for i, c in enumerate(CODES):
        if fn(c):
            m |= 1 << i
    return m


def _add(cid, tier, title, rules):
    masks = [_mask(fn) for _, fn in rules]
    union, overlap = 0, False
    for m in masks:
        overlap = overlap or bool(union & m)
        union |= m
    card = {"id": cid, "tier": tier, "title": title, "rules": [t for t, _ in rules], "masks": masks,
            "partition": not overlap and union == ALL}
    CARDS.append(card)
    CARD[cid] = card


def _three(label, value, lo, eq, hi):
    """값 비교 세 갈래: label < value / = / >"""
    return [(f"{label} < {value}", lo), (f"{label} = {value}", eq), (f"{label} > {value}", hi)]


def _build():
    pairs = ((0, 1), (0, 2), (1, 2))
    # ---- tier 1
    for d in range(3):
        _add(f"cmp3-{d}", 1, f"@{d} 크기 (3 기준)",
             _three(f"@{d}", 3, lambda c, d=d: c[d] < 3, lambda c, d=d: c[d] == 3, lambda c, d=d: c[d] > 3))
    for d in range(3):
        _add(f"par-{d}", 1, f"@{d} 홀짝",
             [(f"@{d} 홀수", lambda c, d=d: c[d] % 2 == 1), (f"@{d} 짝수", lambda c, d=d: c[d] % 2 == 0)])
    for a, b in pairs:
        _add(f"vs-{a}{b}", 1, f"@{a} · @{b} 크기 비교",
             _three(f"@{a}", f"@{b}", lambda c, a=a, b=b: c[a] < c[b], lambda c, a=a, b=b: c[a] == c[b],
                    lambda c, a=a, b=b: c[a] > c[b]))
    _add("sumpar", 1, "세 수의 합 홀짝",
         [("합이 홀수", lambda c: sum(c) % 2 == 1), ("합이 짝수", lambda c: sum(c) % 2 == 0)])
    _add("same", 1, "겹치는 숫자",
         [("세 수 모두 다름", lambda c: len(set(c)) == 3), ("딱 두 수만 같음", lambda c: len(set(c)) == 2),
          ("세 수 모두 같음", lambda c: len(set(c)) == 1)])
    _add("ones", 1, "숫자 1의 개수",
         [("1이 없음", lambda c: c.count(1) == 0), ("1이 1개", lambda c: c.count(1) == 1),
          ("1이 2개 이상", lambda c: c.count(1) >= 2)])
    _add("order", 1, "크기 순서",
         [("@0 < @1 < @2", lambda c: c[0] < c[1] < c[2]), ("@0 > @1 > @2", lambda c: c[0] > c[1] > c[2]),
          ("둘 다 아님", lambda c: not (c[0] < c[1] < c[2] or c[0] > c[1] > c[2]))])
    # ---- tier 2
    for d in range(3):
        _add(f"cmp4-{d}", 2, f"@{d} 크기 (4 기준)",
             _three(f"@{d}", 4, lambda c, d=d: c[d] < 4, lambda c, d=d: c[d] == 4, lambda c, d=d: c[d] > 4))
    for a, b in pairs:
        _add(f"sum-{a}{b}", 2, f"@{a} + @{b} (6 기준)",
             _three(f"@{a} + @{b}", 6, lambda c, a=a, b=b: c[a] + c[b] < 6, lambda c, a=a, b=b: c[a] + c[b] == 6,
                    lambda c, a=a, b=b: c[a] + c[b] > 6))
    _add("sum9", 2, "세 수의 합 (9 기준)",
         _three("합", 9, lambda c: sum(c) < 9, lambda c: sum(c) == 9, lambda c: sum(c) > 9))
    _add("evens", 2, "짝수의 개수",
         [(f"짝수 {k}개", lambda c, k=k: sum(1 for x in c if x % 2 == 0) == k) for k in range(4)])
    _add("fives", 2, "숫자 5의 개수",
         [("5가 없음", lambda c: c.count(5) == 0), ("5가 1개", lambda c: c.count(5) == 1),
          ("5가 2개 이상", lambda c: c.count(5) >= 2)])
    _add("spread", 2, "가장 큰 수 − 가장 작은 수",
         [("차이 0~1", lambda c: max(c) - min(c) <= 1), ("차이 2", lambda c: max(c) - min(c) == 2),
          ("차이 3", lambda c: max(c) - min(c) == 3), ("차이 4", lambda c: max(c) - min(c) == 4)])
    # ---- tier 3: '누구일까?' — 어느 숫자 이야기인지 숨어 있다
    _add("max", 3, "누가 혼자 가장 클까?",
         [(f"@{d} 혼자 가장 큼", lambda c, d=d: all(c[d] > c[e] for e in range(3) if e != d)) for d in range(3)])
    _add("min", 3, "누가 혼자 가장 작을까?",
         [(f"@{d} 혼자 가장 작음", lambda c, d=d: all(c[d] < c[e] for e in range(3) if e != d)) for d in range(3)])
    _add("lt3", 3, "누가 3보다 작을까?", [(f"@{d} < 3", lambda c, d=d: c[d] < 3) for d in range(3)])
    _add("even", 3, "누가 짝수일까?", [(f"@{d} 짝수", lambda c, d=d: c[d] % 2 == 0) for d in range(3)])
    _add("pair6", 3, "어느 두 수의 합이 6일까?",
         [(f"@{a} + @{b} = 6", lambda c, a=a, b=b: c[a] + c[b] == 6) for a, b in pairs])
    _add("pairEq", 3, "어느 두 수가 같을까?",
         [(f"@{a} = @{b}", lambda c, a=a, b=b: c[a] == c[b]) for a, b in pairs])


_build()


def rule_holds(cid, rule, code):
    return bool(CARD[cid]["masks"][rule] >> CODE_INDEX[tuple(code)] & 1)


# ---------------------------------------------------------------------------
# 문제 만들기 / 풀기
# ---------------------------------------------------------------------------

def valid_combos(card_ids):
    """카드마다 규칙을 하나씩 골랐을 때 '정답이 딱 하나 + 모든 감지기가 필요한' 조합 전부.
    [(규칙 번호 튜플, 정답 번호)]"""
    masks = [CARD[c]["masks"] for c in card_ids]
    k = len(masks)
    out = []
    choice = [0] * k

    def dfs(i, acc):
        if i == k:
            if acc & (acc - 1):          # 정답이 둘 이상
                return
            for j in range(k):           # 감지기 j를 빼도 정답이 하나면 j는 쓸모없음
                rest = ALL
                for t in range(k):
                    if t != j:
                        rest &= masks[t][choice[t]]
                if rest == acc:
                    return
            out.append((tuple(choice), acc.bit_length() - 1))
            return
        for r, m in enumerate(masks[i]):
            nxt = acc & m
            if nxt:
                choice[i] = r
                dfs(i + 1, nxt)

    dfs(0, ALL)
    return out


def possible_answers(card_ids, observations, combos=None):
    """검사 결과 [(번호, 감지기 번호, ✓여부), ...] 와 맞는 정답 후보 집합 (테스트·봇용)"""
    combos = valid_combos(card_ids) if combos is None else combos
    res = set()
    for choice, ans in combos:
        if all(rule_holds(card_ids[s], choice[s], code) == ok for code, s, ok in observations):
            res.add(CODES[ans])
    return res


def _pick_cards(rng, level, k):
    t1 = [c["id"] for c in CARDS if c["tier"] == 1]
    t12 = [c["id"] for c in CARDS if c["tier"] <= 2]
    t3 = [c["id"] for c in CARDS if c["tier"] == 3]
    if level == "easy":
        return rng.sample(t1, k)
    if level == "normal":
        hard = 1 if rng.random() < 0.5 else 0
    else:
        hard = rng.choice((2, 3)) if k >= 5 else 2
    return rng.sample(t3, hard) + rng.sample(t12, k - hard)


def generate(rng, level, k, tries=30000):
    """(카드 id 목록, 숨은 규칙 번호 목록, 정답) 을 만든다."""
    for _ in range(tries):
        cards = _pick_cards(rng, level, k)
        rng.shuffle(cards)
        combos = valid_combos(cards)
        if len({a for _, a in combos}) < MIN_ANSWERS[level]:
            continue
        choice, ans = rng.choice(combos)
        return cards, list(choice), CODES[ans]
    raise GameError("문제를 만들지 못했습니다. 다시 시작해 주세요.")


# ---------------------------------------------------------------------------
# 모듈 인터페이스
# ---------------------------------------------------------------------------

def client_meta():
    return {"dials": DIALS, "digits": list(DIGITS), "levels": LEVELS, "sensor_counts": list(SENSOR_COUNTS),
            "tests_per_round": TESTS_PER_ROUND, "letters": LETTERS}


def default_settings():
    return {"level": "normal", "sensors": 5}


def update_settings(settings, data, n):
    if "level" in data:
        if data["level"] not in LEVEL_IDS:
            raise GameError("고를 수 없는 난이도입니다.")
        settings["level"] = data["level"]
    if "sensors" in data:
        try:
            value = int(data["sensors"])
        except (TypeError, ValueError):
            raise GameError("잘못된 값입니다.")
        if value not in SENSOR_COUNTS:
            raise GameError("고를 수 없는 값입니다.")
        settings["sensors"] = value
    return settings


def validate(n):
    if n < INFO["min"]:
        return [f"최소 {INFO['min']}명이 필요합니다."]
    if n > INFO["max"]:
        return [f"최대 {INFO['max']}명까지 가능합니다."]
    return []


def lobby_view(settings, n):
    return {"level": settings["level"], "sensors": settings["sensors"], "errors": validate(n)}


def create(players, settings, rng=None):
    return VaultGame(players, settings, rng=rng)


# ---------------------------------------------------------------------------
# 게임
# ---------------------------------------------------------------------------

class VaultGame:
    """단계(phase): play → end

    pl[p]["state"]    play(이번 라운드 진행 중) / done(라운드 마침) / guess(정답 도전) / out(탈락)
    pl[p]["history"]  라운드마다 {"round", "code", "checks": [[감지기 번호, ✓여부], ...]}. 마지막 원소가 이번 라운드
    """

    def __init__(self, players, settings, rng=None):
        self.rng = rng or random.Random()
        self.n = len(players)
        errors = validate(self.n)
        if errors:
            raise GameError(errors[0])
        self.order = [p for p, _ in players]
        self.names = dict(players)
        self.level = settings.get("level", "normal")
        self.k = int(settings.get("sensors", 5))
        if self.level not in LEVEL_IDS or self.k not in SENSOR_COUNTS:
            raise GameError("잘못된 설정입니다.")
        self.gid = secrets.token_hex(4)
        self.cards, self.active, self.answer = generate(self.rng, self.level, self.k)
        self.round = 0
        self.pl = {p: {"state": "play", "history": [], "total": 0, "guess": None, "out_round": None}
                   for p in self.order}
        self.out = []
        self.winners = []
        self.ranking = []
        self.reason = ""
        self.log = []
        self.phase = "play"
        self._log(f"게임 시작! 난이도 {LEVEL_NAME[self.level]} · 감지기 {self.k}개. 비밀번호는 해·달·별 세 숫자(1~5)입니다.")
        self._new_round()

    # ---------- helpers ----------
    def _log(self, text):
        self.log.append(text)

    def _new_round(self):
        self.round += 1
        for p in self.order:
            st = self.pl[p]
            if st["state"] != "out":
                st["state"] = "play"
                st["guess"] = None
                st["history"].append({"round": self.round, "code": None, "checks": []})
        self._log(f"— 라운드 {self.round} 시작")

    def alive(self):
        return [p for p in self.order if self.pl[p]["state"] != "out"]

    def _me(self, pid):
        if pid not in self.pl:
            raise GameError("이 게임의 참가자가 아닙니다.")
        if self.phase != "play":
            raise GameError("게임이 끝났습니다.")
        st = self.pl[pid]
        if st["state"] == "out":
            raise GameError("탈락해서 더 할 수 없어요. 끝까지 구경해 주세요!")
        return st

    def _playing(self, pid):
        st = self._me(pid)
        if st["state"] != "play":
            raise GameError("이번 라운드를 이미 마쳤어요. 다른 사람을 기다리는 중입니다.")
        return st

    @staticmethod
    def _code(code):
        try:
            c = tuple(int(x) for x in code)
        except (TypeError, ValueError):
            raise GameError("해·달·별 숫자를 모두 골라 주세요.")
        if len(c) != 3 or any(x not in DIGITS for x in c):
            raise GameError("해·달·별 숫자를 1~5 중에서 하나씩 골라 주세요.")
        return c

    # ---------- actions ----------
    def test(self, pid, code, sensor):
        st = self._playing(pid)
        code = self._code(code)
        try:
            sensor = int(sensor)
        except (TypeError, ValueError):
            raise GameError("검사할 감지기를 골라 주세요.")
        if not 0 <= sensor < self.k:
            raise GameError("없는 감지기입니다.")
        cur = st["history"][-1]
        if cur["code"] is not None and tuple(cur["code"]) != code:
            raise GameError("이번 라운드에는 처음 검사한 번호로만 검사할 수 있어요.")
        if len(cur["checks"]) >= TESTS_PER_ROUND:
            raise GameError(f"한 라운드에 감지기는 {TESTS_PER_ROUND}번까지만 검사할 수 있어요.")
        if any(s == sensor for s, _ in cur["checks"]):
            raise GameError("이번 라운드에 이미 검사한 감지기예요.")
        ok = rule_holds(self.cards[sensor], self.active[sensor], code)
        cur["code"] = list(code)
        cur["checks"].append([sensor, ok])
        st["total"] += 1
        return ok

    def finish(self, pid):
        st = self._playing(pid)
        st["state"] = "done"
        self._maybe_resolve()

    def resume(self, pid):
        st = self._me(pid)
        if st["state"] != "done":
            raise GameError("지금은 되돌릴 수 없어요.")
        st["state"] = "play"

    def guess(self, pid, code):
        st = self._playing(pid)
        st["guess"] = list(self._code(code))
        st["state"] = "guess"
        self._log(f"🔐 {self.names[pid]}님이 정답에 도전합니다!")
        self._maybe_resolve()

    def skip(self, pid, is_host):
        if not is_host:
            raise GameError("방장만 할 수 있습니다.")
        if self.phase != "play":
            raise GameError("게임이 끝났습니다.")
        me = self.pl.get(pid)
        if me and me["state"] == "play":
            raise GameError("내 라운드를 먼저 마쳐 주세요.")
        waiting = [p for p in self.order if self.pl[p]["state"] == "play"]
        if not waiting:
            raise GameError("기다리는 사람이 없습니다.")
        for p in waiting:
            self.pl[p]["state"] = "done"
        self._log(f"방장이 기다리지 않고 라운드를 끝냈습니다. ({', '.join(self.names[p] for p in waiting)}님은 여기까지)")
        self._maybe_resolve()

    def act(self, pid, kind, data):
        if kind == "test":
            self.test(pid, data.get("code"), data.get("sensor"))
        elif kind == "finish":
            self.finish(pid)
        elif kind == "resume":
            self.resume(pid)
        elif kind == "guess":
            self.guess(pid, data.get("code"))
        elif kind == "skip":
            self.skip(pid, bool(data.get("is_host")))
        else:
            raise GameError("알 수 없는 요청입니다.")

    # ---------- round end ----------
    def _maybe_resolve(self):
        alive = self.alive()
        if any(self.pl[p]["state"] == "play" for p in alive):
            return
        r = self.round
        used = ", ".join(f"{self.names[p]} {len(self.pl[p]['history'][-1]['checks'])}번" for p in alive)
        self._log(f"라운드 {r} 끝 · 검사 횟수: {used}")
        tried = [p for p in alive if self.pl[p]["state"] == "guess"]
        correct = [p for p in tried if tuple(self.pl[p]["guess"]) == self.answer]
        for p in tried:
            if p not in correct:
                self.pl[p]["state"] = "out"
                self.pl[p]["out_round"] = r
                self.out.append(p)
                self._log(f"❌ {self.names[p]}님 정답 도전 실패 — 탈락")
        for p in correct:
            self._log(f"⭕ {self.names[p]}님 정답! (검사 {self.pl[p]['total']}번)")
        if correct:
            self._end(correct)
        elif not self.alive():
            self._end([])
        else:
            self._new_round()

    def _end(self, correct):
        self.phase = "end"
        r = self.round
        ans = code_text(self.answer)
        if correct:
            best = min(self.pl[p]["total"] for p in correct)
            self.winners = [p for p in correct if self.pl[p]["total"] == best]
            who = ", ".join(self.names[p] for p in self.winners)
            if len(self.winners) > 1:
                self.reason = f"{who}님이 라운드 {r}에서 똑같이 검사 {best}번 만에 비밀번호를 알아냈습니다!"
            else:
                self.reason = f"{who}님이 라운드 {r}에서 검사 {best}번 만에 비밀번호를 알아냈습니다!"
            if len(correct) > len(self.winners):
                self.reason += " (같은 라운드에 맞힌 사람 중 검사를 가장 적게 한 사람이 승리)"
        else:
            self.reason = "모두 정답 도전에 실패했습니다."
        self._log(f"🔓 비밀번호는 {ans} 였습니다.")
        # 순위: 맞힌 사람(검사 적은 순) → 끝까지 남은 사람 → 탈락한 사람(늦게 탈락할수록 위)
        ranking = []
        solved = sorted(correct, key=lambda p: self.pl[p]["total"])
        for i, p in enumerate(solved):
            place = ranking[-1]["place"] if i and self.pl[p]["total"] == self.pl[solved[i - 1]]["total"] else i + 1
            ranking.append({"pid": p, "place": place, "result": "win" if p in self.winners else "solved"})
        rest = [p for p in self.alive() if p not in correct]
        for p in rest:
            ranking.append({"pid": p, "place": None, "result": "none"})
        for p in reversed(self.out):
            ranking.append({"pid": p, "place": None, "result": "out"})
        self.ranking = ranking

    # ---------- information ----------
    def view_for(self, pid):
        end = self.phase == "end"
        st = self.pl.get(pid)
        v = {
            "phase": self.phase,
            "gid": self.gid,
            "n": self.n,
            "order": self.order,
            "names": self.names,
            "me": pid if st else None,
            "round": self.round,
            "level": self.level,
            "k": self.k,
            "sensors": [{"id": c, "title": CARD[c]["title"], "rules": CARD[c]["rules"]} for c in self.cards],
            # 다른 사람에 대해서는 진행 상태와 검사 횟수만 공개 (번호와 결과는 비밀)
            "status": {p: {"state": s["state"], "used": len(s["history"][-1]["checks"]) if s["history"] else 0,
                           "total": s["total"]} for p, s in self.pl.items()},
            "out": self.out,
            "mine": {"history": st["history"], "guess": st["guess"]} if st else None,
            "winners": self.winners,
            "ranking": self.ranking,
            "reason": self.reason,
            "log": self.log[-80:],
        }
        if end:
            v["answer"] = list(self.answer)
            v["active"] = self.active
            v["all"] = {p: {"history": s["history"], "guess": s["guess"], "total": s["total"],
                            "out_round": s["out_round"]} for p, s in self.pl.items()}
        return v
