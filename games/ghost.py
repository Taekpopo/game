"""유령 탈출 — 상대 유령의 정체를 읽어내는 2인 심리전.

규칙 요약
  - 6×6 판. 각자 착한 유령 4마리 + 나쁜 유령 4마리. 내 유령의 정체는 나만 안다(상대에게는 모두 똑같이 보임).
  - 시작: 각자 자기 쪽 두 줄의 가운데 네 칸(8칸)에 유령을 원하는 대로 배치한다. 둘 다 준비되면 시작.
  - 내 차례: 내 유령 하나를 위·아래·왼쪽·오른쪽으로 한 칸 움직인다.
      상대 유령이 있는 칸으로 가면 그 유령을 잡는다(잡힌 유령의 정체는 모두에게 공개).
      내 유령끼리는 겹칠 수 없다.
  - 탈출: 상대 쪽 맨 끝 줄의 양쪽 모서리 칸(출구)에 내 착한 유령이 있으면,
          움직이는 대신 그 유령을 판 밖으로 탈출시킬 수 있다. 나쁜 유령은 탈출할 수 없다.
  - 승리 (셋 중 하나)
      1) 상대의 착한 유령 4마리를 모두 잡는다.
      2) 내 나쁜 유령 4마리가 모두 상대에게 잡힌다.
      3) 내 착한 유령 하나가 출구로 탈출한다.
  - 움직일 수 있는 유령이 하나도 없으면 차례를 넘긴다. 너무 오래 끝나지 않으면(양쪽 합쳐 300수) 무승부.
"""
import random

from .common import GameError

INFO = {
    "id": "ghost",
    "title": "유령 탈출",
    "icon": "👻",
    "tagline": "착한 유령은 탈출시키고, 나쁜 유령은 일부러 잡히게! 정체를 숨기고 읽어내는 1:1 심리전",
    "min": 2,
    "max": 2,
    "time": "10~20분",
}

SIZE = 6
EACH = 4                  # 착한 유령 · 나쁜 유령 각각의 수
MAX_MOVES = 300           # 양쪽 합쳐 이 수만큼 두면 무승부
STEPS = ((-1, 0), (1, 0), (0, -1), (0, 1))


def home_cells(side):
    """side 0 = 아래쪽(5·4줄), side 1 = 위쪽(0·1줄). 가운데 네 칸씩, 앞줄부터."""
    rows = (4, 5) if side == 0 else (1, 0)
    return [(r, c) for r in rows for c in range(1, SIZE - 1)]


def exit_cells(side):
    """side 쪽 플레이어가 탈출할 수 있는 칸 = 상대 쪽 맨 끝 줄의 양쪽 모서리."""
    r = 0 if side == 0 else SIZE - 1
    return [(r, 0), (r, SIZE - 1)]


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
    return {"size": SIZE, "each": EACH, "max_moves": MAX_MOVES}


def default_settings():
    return {}


def update_settings(settings, data, n):
    return settings           # 바꿀 설정 없음 (선은 무작위)


def lobby_view(settings, n):
    return {"errors": validate(n)}


def create(players, settings, rng=None):
    return GhostGame(players, settings, rng=rng)


# ---------------------------------------------------------------------------
# 게임
# ---------------------------------------------------------------------------

class GhostGame:
    """단계(phase)
        setup   각자 유령 배치 (동시에)
        play    번갈아 움직이기
        end     게임 끝
    """

    def __init__(self, players, settings, rng=None):
        self.rng = rng or random.Random()
        errors = validate(len(players))
        if errors:
            raise GameError(errors[0])
        self.order = [p for p, _ in players]
        self.names = dict(players)
        self.side = {p: i for i, p in enumerate(self.order)}      # 0 = 아래쪽, 1 = 위쪽 (화면은 각자 내 쪽이 아래)
        self.first = self.rng.randrange(2)
        self.turn = self.first

        # 유령: id는 처음 자리 순서라 정체와 무관
        self.pieces = []
        for p in self.order:
            for cell in home_cells(self.side[p]):
                self.pieces.append({"id": len(self.pieces), "owner": p, "good": None, "pos": cell, "out": None})
        self.ready = {p: False for p in self.order}
        self.moves = 0
        self.last = None              # 마지막 수 {by, from, to, caught, escape}
        self.winner = None
        self.reason = ""
        self.how = ""                 # good4 / bad4 / escape / resign / draw
        self.log = []
        self.phase = "setup"
        self._log("게임 시작! 각자 자기 쪽에 착한 유령 4마리와 나쁜 유령 4마리를 배치하세요.")

    # ---------- helpers ----------
    @property
    def current(self):
        return self.order[self.turn]

    def other(self, pid):
        return self.order[1 - self.side[pid]]

    def _log(self, text):
        self.log.append(text)

    def at(self, cell):
        for x in self.pieces:
            if x["pos"] == cell:
                return x
        return None

    def mine(self, pid):
        return [x for x in self.pieces if x["owner"] == pid]

    def lost(self, pid, good):
        """pid가 잃은(잡힌) 착한/나쁜 유령 수"""
        return sum(1 for x in self.mine(pid) if x["out"] == "caught" and x["good"] == good)

    def legal_moves(self, pid):
        out = []
        for x in self.mine(pid):
            if x["pos"] is None:
                continue
            r, c = x["pos"]
            for dr, dc in STEPS:
                to = (r + dr, c + dc)
                if not (0 <= to[0] < SIZE and 0 <= to[1] < SIZE):
                    continue
                y = self.at(to)
                if y and y["owner"] == pid:
                    continue
                out.append((x["pos"], to))
        return out

    def can_escape(self, pid):
        return [x["pos"] for x in self.mine(pid)
                if x["pos"] in exit_cells(self.side[pid]) and x["good"]]

    @staticmethod
    def _cell(v):
        try:
            r, c = v
            r, c = int(r), int(c)
        except (TypeError, ValueError):
            raise GameError("칸을 골라 주세요.")
        if not (0 <= r < SIZE and 0 <= c < SIZE):
            raise GameError("판 밖의 칸입니다.")
        return (r, c)

    def _check_turn(self, pid):
        if pid not in self.side:
            raise GameError("이 게임의 참가자가 아닙니다.")
        if self.phase != "play":
            raise GameError("지금은 움직일 수 없습니다.")
        if pid != self.current:
            raise GameError("내 차례가 아닙니다.")

    # ---------- actions ----------
    def setup(self, pid, goods):
        if pid not in self.side:
            raise GameError("이 게임의 참가자가 아닙니다.")
        if self.phase != "setup":
            raise GameError("이미 배치가 끝났습니다.")
        try:
            goods = sorted({int(i) for i in goods})
        except (TypeError, ValueError):
            raise GameError("착한 유령 자리를 골라 주세요.")
        n = len(home_cells(0))
        if len(goods) != EACH or not all(0 <= i < n for i in goods):
            raise GameError(f"착한 유령 {EACH}마리, 나쁜 유령 {EACH}마리를 배치해 주세요.")
        cells = home_cells(self.side[pid])
        for x in self.mine(pid):
            x["good"] = cells.index(x["pos"]) in goods
        self.ready[pid] = True
        if all(self.ready.values()):
            self.phase = "play"
            self._log(f"둘 다 배치를 마쳤어요. {self.names[self.current]}님부터 시작합니다.")
        else:
            self._log(f"{self.names[pid]}님이 배치를 마쳤어요.")

    def unready(self, pid):
        if pid not in self.side or self.phase != "setup" or not self.ready[pid]:
            raise GameError("지금은 배치를 고칠 수 없습니다.")
        self.ready[pid] = False
        self._log(f"{self.names[pid]}님이 배치를 다시 고칩니다.")

    def move(self, pid, frm, to):
        self._check_turn(pid)
        frm, to = self._cell(frm), self._cell(to)
        if (frm, to) not in self.legal_moves(pid):
            raise GameError("그 칸으로는 움직일 수 없습니다. 내 유령을 위·아래·왼쪽·오른쪽으로 한 칸 움직여 주세요.")
        x = self.at(frm)
        y = self.at(to)
        caught = None
        if y:
            y["pos"] = None
            y["out"] = "caught"
            caught = "good" if y["good"] else "bad"
        x["pos"] = to
        self.moves += 1
        self.last = {"by": pid, "from": list(frm), "to": list(to), "caught": caught, "escape": False}
        if caught:
            what = "착한 유령" if caught == "good" else "나쁜 유령"
            self._log(f"💥 {self.names[pid]}님이 {self.names[y['owner']]}님의 유령을 잡았어요 → {what}!")
        if not self._check_end(pid):
            self._next_turn()

    def escape(self, pid, at):
        self._check_turn(pid)
        at = self._cell(at)
        x = self.at(at)
        if not x or x["owner"] != pid or at not in exit_cells(self.side[pid]):
            raise GameError("출구(상대 쪽 모서리 칸)에 있는 내 유령만 탈출할 수 있습니다.")
        if not x["good"]:
            raise GameError("나쁜 유령은 탈출할 수 없어요.")
        x["pos"] = None
        x["out"] = "escaped"
        self.moves += 1
        self.last = {"by": pid, "from": list(at), "to": None, "caught": None, "escape": True}
        self._log(f"🚪 {self.names[pid]}님의 착한 유령이 출구로 탈출했어요!")
        self._finish(pid, "escape", f"{self.names[pid]}님의 착한 유령이 탈출에 성공했어요!")

    def resign(self, pid):
        if pid not in self.side or self.phase == "end":
            raise GameError("지금은 기권할 수 없습니다.")
        self._log(f"🏳️ {self.names[pid]}님이 기권했어요.")
        w = self.other(pid)
        self._finish(w, "resign", f"{self.names[pid]}님이 기권해서 {self.names[w]}님이 이겼어요.")

    def act(self, pid, kind, data):
        if kind == "setup":
            self.setup(pid, data.get("goods") or [])
        elif kind == "unready":
            self.unready(pid)
        elif kind == "move":
            self.move(pid, data.get("from"), data.get("to"))
        elif kind == "escape":
            self.escape(pid, data.get("at"))
        elif kind == "resign":
            self.resign(pid)
        else:
            raise GameError("알 수 없는 요청입니다.")

    # ---------- flow ----------
    def _check_end(self, mover):
        opp = self.other(mover)
        if self.lost(opp, True) == EACH:
            self._finish(mover, "good4", f"{self.names[mover]}님이 상대의 착한 유령 {EACH}마리를 모두 잡았어요!")
            return True
        if self.lost(opp, False) == EACH:
            self._finish(opp, "bad4", f"{self.names[opp]}님의 나쁜 유령 {EACH}마리가 모두 잡혔어요. 작전 성공!")
            return True
        if self.moves >= MAX_MOVES:
            self._finish(None, "draw", f"{MAX_MOVES}수가 지나도 끝나지 않아 무승부예요.")
            return True
        return False

    def _next_turn(self):
        for _ in range(2):
            self.turn = 1 - self.turn
            if self.legal_moves(self.current) or self.can_escape(self.current):
                return
            self._log(f"{self.names[self.current]}님은 움직일 수 있는 유령이 없어 차례를 넘깁니다.")
        self._finish(None, "draw", "둘 다 움직일 수 있는 유령이 없어 무승부예요.")

    def _finish(self, winner, how, reason):
        self.phase = "end"
        self.winner = winner
        self.how = how
        self.reason = reason
        self._log(("🏆 " if winner else "🤝 ") + reason)

    # ---------- information ----------
    def view_for(self, pid):
        reveal = self.phase == "end"
        board = []
        for x in self.pieces:
            if x["pos"] is None:
                continue
            v = {"id": x["id"], "owner": x["owner"], "r": x["pos"][0], "c": x["pos"][1]}
            if x["good"] is not None and (x["owner"] == pid or reveal):
                v["good"] = x["good"]
            board.append(v)
        out = {p: [{"good": x["good"], "how": x["out"]} for x in self.mine(p)
                   if x["out"] and (x["out"] == "caught" or p == pid or reveal)]
               for p in self.order}
        me = pid if pid in self.side else None
        return {
            "phase": self.phase,
            "order": self.order,
            "names": self.names,
            "side": self.side,
            "turn": self.current,
            "first": self.order[self.first],
            "ready": self.ready,
            "board": board,
            "out": out,                    # 판에서 나간 유령 (잡힌 것은 공개)
            "lost": {p: {"good": self.lost(p, True), "bad": self.lost(p, False)} for p in self.order},
            "exits": {p: [list(c) for c in exit_cells(self.side[p])] for p in self.order},
            "home": {p: [list(c) for c in home_cells(self.side[p])] for p in self.order},
            "moves": self.moves,
            "max_moves": MAX_MOVES,
            "last": self.last,
            "winner": self.winner,
            "how": self.how,
            "reason": self.reason,
            "log": self.log[-80:],
            "me": me,
        }
