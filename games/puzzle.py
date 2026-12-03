"""빈틈없이 — 모두 같은 조각으로 같은 빈칸을 빈틈없이 채우는 1~8인 실시간 퍼즐 레이스.

규칙 요약
  - 라운드마다 모두에게 똑같은 퍼즐: 빈칸 모양(판) + 조각 3~5개.
  - 조각을 돌리거나 뒤집어서 판을 빈틈없이, 겹치지 않게 채운다. 조각은 모두 써야 한다.
  - 빨리 완성한 순서대로 3점 · 2점 · 1점(나머지 완성한 사람). 시간 안에 못 하면 0점.
  - 모두 완성(또는 포기)하거나 제한 시간이 끝나면 라운드 끝. 정해진 라운드가 끝나면 점수가 가장 높은 사람이 승리.
    점수가 같으면 완성한 퍼즐이 많은 사람, 그다음은 완성 시간 합이 짧은 사람이 앞선다.

공정한 시간 재기 (인터넷 속도 차이 보정)
  - 각자의 브라우저가 '퍼즐이 내 화면에 나타난 순간 → 완성한 순간'을 재서 보낸다.
  - 서버는 그 값이 서버 기준 경과 시간보다 길거나, SLACK초 넘게 짧으면 범위 안으로 맞춘다.
"""
import math
import random
import secrets
import time

from .common import GameError

INFO = {
    "id": "puzzle",
    "title": "빈틈없이",
    "icon": "🧩",
    "tagline": "모두 같은 조각, 같은 빈칸! 조각을 돌리고 뒤집어 빈틈없이 가장 먼저 채우는 실시간 퍼즐 레이스",
    "min": 1,
    "max": 8,
    "time": "10~20분",
}

# 조각: 칸 좌표 (행, 열). 화면에서는 처음에 무작위 방향으로 놓인다.
PIECES = [
    {"id": "I3", "color": "#f4a261", "cells": [(0, 0), (0, 1), (0, 2)]},
    {"id": "L3", "color": "#e8590c", "cells": [(0, 0), (1, 0), (1, 1)]},
    {"id": "I4", "color": "#4dabf7", "cells": [(0, 0), (0, 1), (0, 2), (0, 3)]},
    {"id": "O4", "color": "#ffd43b", "cells": [(0, 0), (0, 1), (1, 0), (1, 1)]},
    {"id": "T4", "color": "#b197fc", "cells": [(0, 0), (0, 1), (0, 2), (1, 1)]},
    {"id": "S4", "color": "#51cf66", "cells": [(0, 1), (0, 2), (1, 0), (1, 1)]},
    {"id": "L4", "color": "#ff8787", "cells": [(0, 0), (1, 0), (2, 0), (2, 1)]},
    {"id": "L5", "color": "#22b8cf", "cells": [(0, 0), (1, 0), (2, 0), (3, 0), (3, 1)]},
    {"id": "P5", "color": "#f783ac", "cells": [(0, 0), (0, 1), (1, 0), (1, 1), (2, 0)]},
    {"id": "U5", "color": "#a9e34b", "cells": [(0, 0), (0, 2), (1, 0), (1, 1), (1, 2)]},
    {"id": "V5", "color": "#ffa94d", "cells": [(0, 0), (1, 0), (2, 0), (2, 1), (2, 2)]},
    {"id": "T5", "color": "#748ffc", "cells": [(0, 0), (0, 1), (0, 2), (1, 1), (2, 1)]},
    {"id": "N5", "color": "#38d9a9", "cells": [(0, 0), (1, 0), (1, 1), (2, 1), (3, 1)]},
    {"id": "Y5", "color": "#da77f2", "cells": [(0, 1), (1, 0), (1, 1), (2, 1), (3, 1)]},
    {"id": "Z5", "color": "#fab005", "cells": [(0, 0), (0, 1), (1, 1), (2, 1), (2, 2)]},
    {"id": "W5", "color": "#ff6b6b", "cells": [(0, 0), (1, 0), (1, 1), (2, 1), (2, 2)]},
    {"id": "F5", "color": "#91a7ff", "cells": [(0, 1), (0, 2), (1, 0), (1, 1), (2, 1)]},
]
PIECE = {p["id"]: p for p in PIECES}
SIZE = {p["id"]: len(p["cells"]) for p in PIECES}
DIRS = ((1, 0), (-1, 0), (0, 1), (0, -1))

LEVELS = [
    {"id": "easy", "name": "쉬움", "pieces": 3, "cells": (10, 13), "side": 5, "desc": "조각 3개 · 빈칸 10~13칸"},
    {"id": "normal", "name": "보통", "pieces": 4, "cells": (14, 17), "side": 6, "desc": "조각 4개 · 빈칸 14~17칸"},
    {"id": "hard", "name": "어려움", "pieces": 5, "cells": (19, 22), "side": 6, "desc": "조각 5개 · 빈칸 19~22칸"},
]
LEVEL = {lv["id"]: lv for lv in LEVELS}
ROUND_OPTIONS = (3, 5, 7, 9)
TIME_OPTIONS = (60, 90, 120, 180, 0)     # 라운드 제한 시간(초), 0 = 없음
POINTS = (3, 2)                          # 1등 3점, 2등 2점, 나머지 완성 1점

MIN_FILL = 0.66      # 판이 차지하는 칸 / 판을 감싸는 직사각형 칸 — 너무 삐죽삐죽한 판은 다시 만든다

COUNTDOWN = 3.0      # 퍼즐 공개 전 카운트다운
RESULT_SECS = 8.0    # 라운드 결과를 보여 주는 시간
GRACE = 1.0          # 제한 시간이 끝난 직후 도착한 완성은 인정
SLACK = 2.0          # 내 화면에 늦게 나타난 만큼 빼 주는 최대 시간 (초)


def normalize(cells):
    r0 = min(r for r, _ in cells)
    c0 = min(c for _, c in cells)
    return tuple(sorted((r - r0, c - c0) for r, c in cells))


def orientations(cells):
    """돌리기 4가지 × 뒤집기 2가지 중 서로 다른 모양"""
    out = []
    for flip in (False, True):
        cur = [(r, -c) for r, c in cells] if flip else list(cells)
        for _ in range(4):
            cur = [(c, -r) for r, c in cur]
            n = normalize(cur)
            if n not in out:
                out.append(n)
    return out


ORIENTS = {pid: orientations(PIECE[pid]["cells"]) for pid in PIECE}


def dims(cells):
    rs = [r for r, _ in cells]
    cs = [c for _, c in cells]
    return max(rs) - min(rs) + 1, max(cs) - min(cs) + 1


def perimeter(cells):
    return sum(1 for r, c in cells for dr, dc in DIRS if (r + dr, c + dc) not in cells)


def has_hole(cells):
    """판 안에 갇힌 빈 곳이 있으면 True (바깥에서 닿지 않는 빈칸)"""
    rs = [r for r, _ in cells]
    cs = [c for _, c in cells]
    r0, r1, c0, c1 = min(rs) - 1, max(rs) + 1, min(cs) - 1, max(cs) + 1
    seen = {(r0, c0)}
    stack = [(r0, c0)]
    while stack:
        r, c = stack.pop()
        for dr, dc in DIRS:
            nxt = (r + dr, c + dc)
            if r0 <= nxt[0] <= r1 and c0 <= nxt[1] <= c1 and nxt not in cells and nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    return len(seen) != (r1 - r0 + 1) * (c1 - c0 + 1) - len(cells)


# ---------------------------------------------------------------------------
# 퍼즐 만들기 / 풀기 / 검사
# ---------------------------------------------------------------------------

def _pick_pieces(rng, level):
    lv = LEVEL[level]
    lo, hi = lv["cells"]
    while True:
        pick = rng.sample(list(PIECE), lv["pieces"])
        if lo <= sum(SIZE[p] for p in pick) <= hi:
            return pick


def _assemble(rng, pick, side):
    """조각을 하나씩 붙여 판을 만든다. 둘레가 짧은(뭉툭한) 자리를 고르되 조금씩 무작위."""
    occ = set()
    placed = {}
    for pid in sorted(pick, key=lambda p: (-SIZE[p], rng.random())):
        best, best_score = None, None
        for shape in ORIENTS[pid]:
            if occ:
                frontier = {(r + dr, c + dc) for r, c in occ for dr, dc in DIRS} - occ
                offsets = {(fr - sr, fc - sc) for fr, fc in frontier for sr, sc in shape}
            else:
                offsets = {(0, 0)}
            for dr, dc in offsets:
                cells = {(sr + dr, sc + dc) for sr, sc in shape}
                if cells & occ:
                    continue
                new = occ | cells
                h, w = dims(new)
                if max(h, w) > side:
                    continue
                score = perimeter(new) + 0.4 * h * w + rng.random() * 2.5
                if best_score is None or score < best_score:
                    best, best_score = cells, score
        if best is None:
            return None
        occ |= best
        placed[pid] = best
    return occ, placed


def generate(rng, level):
    """{"rows", "cols", "board", "pieces": [{"id", "cells", "color"}], "solution": [조각별 칸 목록]}"""
    lv = LEVEL[level]
    for _ in range(500):
        pick = _pick_pieces(rng, level)
        res = _assemble(rng, pick, lv["side"])
        if not res:
            continue
        occ, placed = res
        rows, cols = dims(occ)
        if min(rows, cols) < 3 or len(occ) < MIN_FILL * rows * cols or has_hole(occ):
            continue
        r0 = min(r for r, _ in occ)
        c0 = min(c for _, c in occ)
        rng.shuffle(pick)
        return {
            "rows": rows,
            "cols": cols,
            "board": sorted([r - r0, c - c0] for r, c in occ),
            "pieces": [{"id": p, "color": PIECE[p]["color"], "cells": [list(x) for x in rng.choice(ORIENTS[p])]}
                       for p in pick],
            "solution": [sorted([r - r0, c - c0] for r, c in placed[p]) for p in pick],
        }
    raise GameError("퍼즐을 만들지 못했습니다. 다시 시작해 주세요.")


def solve(board, piece_ids):
    """판을 채우는 방법 하나를 찾는다 (봇·테스트용). [조각별 칸 목록] 또는 None"""
    left = {tuple(x) for x in board}
    used = [None] * len(piece_ids)

    def dfs():
        if not left:
            return True
        target = min(left)              # 가장 위·왼쪽 빈칸은 어떤 조각의 '가장 위·왼쪽 칸'이 덮어야 한다
        for i, pid in enumerate(piece_ids):
            if used[i] is not None:
                continue
            for shape in ORIENTS[pid]:
                dr, dc = target[0] - shape[0][0], target[1] - shape[0][1]
                cells = [(r + dr, c + dc) for r, c in shape]
                if all(x in left for x in cells):
                    left.difference_update(cells)
                    used[i] = cells
                    if dfs():
                        return True
                    left.update(cells)
                    used[i] = None
        return False

    if sum(SIZE[p] for p in piece_ids) != len(left) or not dfs():
        return None
    return [sorted([r, c] for r, c in cells) for cells in used]


def check_solution(puzzle, cells_list):
    """제출한 배치가 판을 빈틈없이, 겹치지 않게, 조각 모양 그대로 채우는지. 틀리면 GameError"""
    pieces = puzzle["pieces"]
    if not isinstance(cells_list, list) or len(cells_list) != len(pieces):
        raise GameError("조각을 모두 놓아 주세요.")
    covered = set()
    for piece, cells in zip(pieces, cells_list):
        try:
            cs = {(int(r), int(c)) for r, c in cells}
        except (TypeError, ValueError):
            raise GameError("잘못된 배치입니다.")
        if len(cs) != SIZE[piece["id"]] or len(cells) != len(cs) or normalize(cs) not in ORIENTS[piece["id"]]:
            raise GameError("조각 모양이 맞지 않습니다.")
        if cs & covered:
            raise GameError("조각끼리 겹쳤어요.")
        covered |= cs
    if covered != {tuple(x) for x in puzzle["board"]}:
        raise GameError("빈칸이 남았거나 판 밖으로 나간 조각이 있어요.")


# ---------------------------------------------------------------------------
# 모듈 인터페이스
# ---------------------------------------------------------------------------

def client_meta():
    return {"levels": [{k: lv[k] for k in ("id", "name", "desc", "pieces")} for lv in LEVELS],
            "rounds": list(ROUND_OPTIONS), "times": list(TIME_OPTIONS), "points": list(POINTS),
            "result_secs": RESULT_SECS}


def default_settings():
    return {"level": "normal", "rounds": 5, "time": 120}


def update_settings(settings, data, n):
    if "level" in data:
        if data["level"] not in LEVEL:
            raise GameError("고를 수 없는 난이도입니다.")
        settings["level"] = data["level"]
    for key, allowed in (("rounds", ROUND_OPTIONS), ("time", TIME_OPTIONS)):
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
        return [f"최소 {INFO['min']}명이 필요합니다."]
    if n > INFO["max"]:
        return [f"최대 {INFO['max']}명까지 가능합니다."]
    return []


def lobby_view(settings, n):
    return {"level": settings["level"], "rounds": settings["rounds"], "time": settings["time"], "errors": validate(n)}


def create(players, settings, rng=None, clock=None):
    return PuzzleGame(players, settings, rng=rng, clock=clock)


# ---------------------------------------------------------------------------
# 게임
# ---------------------------------------------------------------------------

class PuzzleGame:
    """단계(phase): ready(카운트다운, 퍼즐 비공개) → play → result → ready … → end

    status[p]  이번 라운드 {"done", "ms", "passed"}  (ms = 완성까지 걸린 시간)
    scores[p]  {"pts", "solved", "total_ms", "best"}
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
        self.level = settings.get("level", "normal")
        self.rounds = int(settings.get("rounds", 5))
        self.time_limit = int(settings.get("time", 120))
        if self.level not in LEVEL or not 1 <= self.rounds <= max(ROUND_OPTIONS) or self.time_limit not in TIME_OPTIONS:
            raise GameError("잘못된 설정입니다.")
        self.gid = secrets.token_hex(4)
        self.scores = {p: {"pts": 0, "solved": 0, "total_ms": 0, "best": None} for p in self.order}
        self.round = 0
        self.puzzle = None
        self.status = {}
        self.last = None
        self.start_at = self.deadline = self.next_at = None
        self.log = []
        self.winners = []
        self.ranking = []
        self.reason = ""
        self.phase = "ready"
        lv = LEVEL[self.level]
        self._log(f"게임 시작! {self.rounds}라운드 · {lv['name']}(조각 {lv['pieces']}개) · "
                  + (f"라운드마다 {self.time_limit}초" if self.time_limit else "시간 제한 없음"))
        self._start_round()

    # ---------- helpers ----------
    def _log(self, text):
        self.log.append(text)

    def _start_round(self):
        self.round += 1
        self.puzzle = generate(self.rng, self.level)
        self.start_at = self.clock() + COUNTDOWN
        self.deadline = self.start_at + self.time_limit if self.time_limit else None
        self.next_at = None
        self.status = {p: {"done": False, "ms": None, "passed": False} for p in self.order}
        self.phase = "ready"
        self._log(f"— 라운드 {self.round}/{self.rounds} · 빈칸 {len(self.puzzle['board'])}칸")

    def _elapsed(self):
        return max(0.0, self.clock() - self.start_at)

    def tick(self):
        now = self.clock()
        for _ in range(4):
            if self.phase == "ready" and now >= self.start_at:
                self.phase = "play"
            elif self.phase == "play" and self.deadline is not None and now >= self.deadline + GRACE:
                self._finish_round("time")
            elif self.phase == "result" and now >= self.next_at:
                self._start_round()
            else:
                break

    def _me(self, pid):
        if pid not in self.status:
            raise GameError("이 게임의 참가자가 아닙니다.")
        if self.phase == "ready":
            raise GameError("아직 시작 전이에요.")
        if self.phase != "play":
            raise GameError("이번 라운드는 끝났어요.")
        st = self.status[pid]
        if st["done"] or st["passed"]:
            raise GameError("이번 라운드는 이미 끝냈어요.")
        return st

    # ---------- actions ----------
    def solve(self, pid, cells, ms):
        st = self._me(pid)
        check_solution(self.puzzle, cells)
        el = self._elapsed() * 1000
        try:
            ms = float(ms)
        except (TypeError, ValueError):
            ms = el
        if not math.isfinite(ms):
            ms = el
        st["done"] = True
        st["ms"] = int(round(min(el, max(el - SLACK * 1000, ms, 0))))
        self._log(f"✔ {self.names[pid]}님 완성! ({st['ms'] / 1000:.1f}초)")
        self._maybe_finish()

    def give_up(self, pid):
        st = self._me(pid)
        st["passed"] = True
        self._log(f"{self.names[pid]}님이 이번 퍼즐을 포기했습니다.")
        self._maybe_finish()

    def skip(self, is_host):
        if not is_host:
            raise GameError("방장만 할 수 있습니다.")
        if self.phase in ("ready", "play"):
            self._log("방장이 라운드를 끝냈습니다.")
            self._finish_round("skip")
        elif self.phase == "result":
            self._start_round()
        else:
            raise GameError("게임이 끝났습니다.")

    def act(self, pid, kind, data):
        self.tick()
        if kind == "solve":
            self.solve(pid, data.get("cells"), data.get("ms"))
        elif kind == "pass":
            self.give_up(pid)
        elif kind == "skip":
            self.skip(bool(data.get("is_host")))
        else:
            raise GameError("알 수 없는 요청입니다.")

    # ---------- round end ----------
    def _maybe_finish(self):
        if all(s["done"] or s["passed"] for s in self.status.values()):
            self._finish_round("all")

    def _finish_round(self, why):
        done = sorted((p for p in self.order if self.status[p]["done"]), key=lambda p: self.status[p]["ms"])
        results = []
        for i, p in enumerate(done):
            ms = self.status[p]["ms"]
            place = results[-1]["place"] if i and ms == results[-1]["ms"] else i + 1
            pts = POINTS[place - 1] if place <= len(POINTS) else 1
            sc = self.scores[p]
            sc["pts"] += pts
            sc["solved"] += 1
            sc["total_ms"] += ms
            sc["best"] = ms if sc["best"] is None else min(sc["best"], ms)
            results.append({"pid": p, "ms": ms, "pts": pts, "place": place})
        self.last = {"round": self.round, "why": why, "results": results,
                     "missed": [p for p in self.order if not self.status[p]["done"]]}
        if results:
            self._log(f"라운드 {self.round} 끝 · " + ", ".join(
                f"{r['place']}등 {self.names[r['pid']]} +{r['pts']}점" for r in results))
        else:
            self._log(f"라운드 {self.round} 끝 · 아무도 완성하지 못했습니다.")
        if self.round >= self.rounds:
            self._end()
        else:
            self.phase = "result"
            self.next_at = self.clock() + RESULT_SECS

    def _end(self):
        self.phase = "end"
        key = lambda p: (-self.scores[p]["pts"], -self.scores[p]["solved"], self.scores[p]["total_ms"])  # noqa: E731
        order = sorted(self.order, key=key)
        ranking = []
        for i, p in enumerate(order):
            place = ranking[-1]["place"] if i and key(p) == key(order[i - 1]) else i + 1
            ranking.append({"pid": p, "place": place})
        self.ranking = ranking
        if self.scores[order[0]]["pts"] == 0:
            self.winners = []
            self.reason = "아무도 퍼즐을 완성하지 못했습니다."
        else:
            self.winners = [r["pid"] for r in ranking if r["place"] == 1]
            top = self.scores[order[0]]
            who = ", ".join(self.names[p] for p in self.winners)
            self.reason = f"{who}님이 {top['pts']}점으로 " + ("공동 1등!" if len(self.winners) > 1 else "1등!")
        self._log(f"🏁 게임 끝! {self.reason}")

    # ---------- information ----------
    def view_for(self, pid):
        now = self.clock()
        P = self.puzzle
        return {
            "phase": self.phase,
            "gid": self.gid,
            "n": self.n,
            "order": self.order,
            "names": self.names,
            "me": pid if pid in self.scores else None,
            "round": self.round,
            "rounds": self.rounds,
            "level": self.level,
            "time_limit": self.time_limit,
            # 카운트다운 동안에는 퍼즐을 보내지 않는다 (먼저 보는 사람이 없도록)
            "puzzle": None if self.phase == "ready" else {k: P[k] for k in ("rows", "cols", "board", "pieces")},
            "solution": P["solution"] if self.phase in ("result", "end") else None,
            "status": self.status,
            "scores": self.scores,
            "last": self.last,
            "starts_in": round(max(0.0, self.start_at - now), 3) if self.phase == "ready" else None,
            "elapsed": round(self._elapsed(), 3) if self.phase == "play" else None,
            "time_left": round(max(0.0, self.deadline - now), 3) if self.phase == "play" and self.deadline else None,
            "next_in": round(max(0.0, self.next_at - now), 3) if self.phase == "result" else None,
            "ranking": self.ranking,
            "winners": self.winners,
            "reason": self.reason,
            "log": self.log[-80:],
        }
