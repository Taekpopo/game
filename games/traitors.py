"""궤도의 배신자 — 정체 숨김 추리 게임 규칙 엔진 (5~10인).

서버/네트워크와 무관한 순수 로직. 모든 비공개 정보(역할)는 여기서만 관리하고,
view_for()가 플레이어별로 볼 수 있는 정보만 잘라서 내보낸다.
"""
import random

from .common import GameError

INFO = {
    "id": "traitors",
    "title": "궤도의 배신자",
    "icon": "🛰️",
    "tagline": "우주정거장에 숨어든 침투자를 찾아내는 정체 숨김 추리 게임",
    "min": 5,
    "max": 10,
    "time": "30~60분",
}

GOOD = "good"
EVIL = "evil"

ROLE_INFO = {
    "signal": {
        "name": "통신관", "team": GOOD,
        "desc": "침투자들의 정체를 알고 있습니다(유령 제외). 승무원을 승리로 이끌되, "
                "너무 티를 내면 마지막에 추적자에게 저격당합니다.",
    },
    "guardian": {
        "name": "경호관", "team": GOOD,
        "desc": "통신관 후보를 알고 있습니다. 위장자가 있으면 두 명이 보이며 "
                "누가 진짜 통신관인지는 모릅니다. 통신관을 지켜주세요.",
    },
    "crew": {
        "name": "승무원", "team": GOOD,
        "desc": "특별한 정보가 없습니다. 투표와 임무 결과를 보고 침투자를 찾아내세요.",
    },
    "hunter": {
        "name": "추적자", "team": EVIL,
        "desc": "침투자입니다. 승무원이 임무를 3번 성공해도, 마지막에 통신관을 정확히 "
                "지목하면 침투자의 역전승입니다.",
    },
    "phantom": {
        "name": "유령", "team": EVIL,
        "desc": "침투자입니다. 통신관에게도 정체가 보이지 않습니다.",
    },
    "mimic": {
        "name": "위장자", "team": EVIL,
        "desc": "침투자입니다. 경호관에게 통신관처럼 보입니다. 진짜 통신관인 척 하세요.",
    },
    "rogue": {
        "name": "이탈자", "team": EVIL,
        "desc": "침투자지만 동료가 누구인지 모르고, 동료들도 당신을 모릅니다. "
                "(통신관에게는 보입니다)",
    },
    "agent": {
        "name": "침투자", "team": EVIL,
        "desc": "동료 침투자를 알고 있습니다. 정체를 숨기고 임무를 사보타주하세요.",
    },
}

# 방장이 켜고 끌 수 있는 특수 역할 (표시 순서)
OPTIONAL_ROLES = ["signal", "guardian", "hunter", "mimic", "phantom", "rogue"]
EVIL_SPECIALS = ["hunter", "mimic", "phantom", "rogue"]
# 의미가 있으려면 다른 역할이 필요한 역할들
REQUIRES = {"guardian": "signal", "hunter": "signal", "phantom": "signal", "mimic": "guardian"}

MIN_PLAYERS = 5
MAX_PLAYERS = 10
TEAM_COUNTS = {5: (3, 2), 6: (4, 2), 7: (4, 3), 8: (5, 3), 9: (6, 3), 10: (6, 4)}
MISSION_SIZES = {
    5: [2, 3, 2, 3, 3],
    6: [2, 3, 4, 3, 4],
    7: [2, 3, 3, 4, 4],
    8: [3, 4, 4, 5, 5],
    9: [3, 4, 4, 5, 5],
    10: [3, 4, 4, 5, 5],
}
MAX_REJECTS = 5          # 한 임무에서 팀 구성이 5번 연속 부결되면 침투자 승리
SCAN_AFTER = (1, 2, 3)   # 2·3·4번째 임무가 끝난 뒤 보안 스캐너 사용


def fails_needed(n, mission_idx):
    """7인 이상 게임의 4번째 임무는 사보타주 2장이 있어야 실패."""
    return 2 if n >= 7 and mission_idx == 3 else 1


def recommended_settings(n):
    roles = ["signal", "guardian", "hunter", "mimic"]
    if n >= 7:
        roles.append("phantom")
    if n >= 10:
        roles.append("rogue")
    return {"roles": roles, "scanner": n >= 7}


def validate_setup(n, roles):
    errors = []
    if n < MIN_PLAYERS:
        errors.append(f"최소 {MIN_PLAYERS}명이 필요합니다. (현재 {n}명)")
    if n > MAX_PLAYERS:
        errors.append(f"최대 {MAX_PLAYERS}명까지 가능합니다.")
    for r in roles:
        if r not in OPTIONAL_ROLES:
            errors.append(f"알 수 없는 역할: {r}")
    for r, req in REQUIRES.items():
        if r in roles and req not in roles:
            errors.append(f"{ROLE_INFO[r]['name']} 역할은 {ROLE_INFO[req]['name']} 역할이 있어야 쓸 수 있습니다.")
    if n in TEAM_COUNTS:
        evil = TEAM_COUNTS[n][1]
        ne = len([r for r in roles if r in EVIL_SPECIALS])
        if ne > evil:
            errors.append(f"{n}인 게임은 침투자가 {evil}명이라 특수 침투자 역할은 {evil}개까지만 넣을 수 있습니다. (현재 {ne}개)")
    return errors


def composition(n, roles):
    """n명일 때 실제로 배정될 역할 덱(정렬된 리스트)."""
    good, evil = TEAM_COUNTS[n]
    sg = [r for r in OPTIONAL_ROLES if r in roles and ROLE_INFO[r]["team"] == GOOD]
    se = [r for r in OPTIONAL_ROLES if r in roles and ROLE_INFO[r]["team"] == EVIL]
    return sg + ["crew"] * (good - len(sg)) + se + ["agent"] * (evil - len(se))


class Game:
    def __init__(self, players, roles, scanner, rng=None):
        """players: [(pid, name), ...] 좌석 순서."""
        self.rng = rng or random.Random()
        self.n = len(players)
        errors = validate_setup(self.n, roles)
        if errors:
            raise GameError(errors[0])
        self.order = [p for p, _ in players]
        self.names = dict(players)
        deck = composition(self.n, roles)
        self.deck = sorted(deck, key=lambda r: list(ROLE_INFO).index(r))
        shuffled = list(deck)
        self.rng.shuffle(shuffled)
        self.roles = dict(zip(self.order, shuffled))

        self.phase = "team"          # team, vote, mission, scan, assassin, end
        self.leader = self.rng.randrange(self.n)
        self.mission = 0
        self.results = []            # [{team, size, fails, needed, success}]
        self.rejects = 0
        self.proposal = []
        self.votes = {}
        self.team = []
        self.cards = {}
        self.vote_history = []
        self.last_vote = None
        self.log = []
        self.winner = None
        self.reason = ""
        self.assassin_target = None

        self.scanner = bool(scanner)
        self.scanner_holder = self.order[(self.leader - 1) % self.n] if self.scanner else None
        self.scanner_past = [self.scanner_holder] if self.scanner else []
        self.scans = []              # [{by, target, team}]

        self._log(f"게임 시작! {self.n}명 · 승무원 {TEAM_COUNTS[self.n][0]} vs 침투자 {TEAM_COUNTS[self.n][1]}")
        self._log(f"첫 지휘관: {self.names[self.leader_id]}")

    # ---------- helpers ----------
    @property
    def leader_id(self):
        return self.order[self.leader]

    @property
    def team_size(self):
        return MISSION_SIZES[self.n][self.mission]

    def team_of(self, pid):
        return ROLE_INFO[self.roles[pid]]["team"]

    def has_role(self, role):
        return role in self.roles.values()

    def _log(self, text):
        self.log.append(text)

    def _check_player(self, pid):
        if pid not in self.roles:
            raise GameError("이 게임의 참가자가 아닙니다.")

    def _end(self, winner, reason):
        self.phase = "end"
        self.winner = winner
        self.reason = reason
        self._log(("🟦 승무원 승리 — " if winner == GOOD else "🟥 침투자 승리 — ") + reason)

    # ---------- actions ----------
    def toggle_member(self, pid, target):
        self._check_player(pid)
        if self.phase != "team":
            raise GameError("지금은 팀을 고르는 단계가 아닙니다.")
        if pid != self.leader_id:
            raise GameError("지휘관만 팀원을 고를 수 있습니다.")
        if target not in self.roles:
            raise GameError("없는 플레이어입니다.")
        if target in self.proposal:
            self.proposal.remove(target)
        else:
            if len(self.proposal) >= self.team_size:
                raise GameError(f"이번 임무는 {self.team_size}명만 보낼 수 있습니다.")
            self.proposal.append(target)

    def propose(self, pid):
        self._check_player(pid)
        if self.phase != "team":
            raise GameError("지금은 팀을 제안하는 단계가 아닙니다.")
        if pid != self.leader_id:
            raise GameError("지휘관만 팀을 제안할 수 있습니다.")
        if len(self.proposal) != self.team_size:
            raise GameError(f"팀원 {self.team_size}명을 골라야 합니다.")
        self.phase = "vote"
        self.votes = {}
        self._log(f"지휘관 {self.names[pid]}의 팀 제안: " + ", ".join(self.names[p] for p in self.proposal))

    def vote(self, pid, approve):
        self._check_player(pid)
        if self.phase != "vote":
            raise GameError("지금은 투표 단계가 아닙니다.")
        self.votes[pid] = bool(approve)
        if len(self.votes) == self.n:
            self._resolve_vote()

    def _resolve_vote(self):
        yes = sum(1 for v in self.votes.values() if v)
        approved = yes > self.n / 2
        record = {
            "mission": self.mission,
            "attempt": self.rejects + 1,
            "leader": self.leader_id,
            "team": list(self.proposal),
            "votes": {p: self.votes[p] for p in self.order},
            "approved": approved,
        }
        self.vote_history.append(record)
        self.last_vote = record
        self._log(f"투표 결과: 찬성 {yes} / 반대 {self.n - yes} → " + ("가결" if approved else "부결"))
        self.leader = (self.leader + 1) % self.n
        if approved:
            self.team = list(self.proposal)
            self.cards = {}
            self.phase = "mission"
        else:
            self.rejects += 1
            self.proposal = []
            if self.rejects >= MAX_REJECTS:
                self._end(EVIL, f"팀 구성이 {MAX_REJECTS}번 연속 부결되었습니다.")
            else:
                self.phase = "team"
                self._log(f"다음 지휘관: {self.names[self.leader_id]} (연속 부결 {self.rejects}/{MAX_REJECTS})")

    def play_card(self, pid, success):
        self._check_player(pid)
        if self.phase != "mission":
            raise GameError("지금은 임무 단계가 아닙니다.")
        if pid not in self.team:
            raise GameError("임무 팀원만 카드를 낼 수 있습니다.")
        if not success and self.team_of(pid) == GOOD:
            raise GameError("승무원은 성공 카드만 낼 수 있습니다.")
        self.cards[pid] = bool(success)
        if len(self.cards) == len(self.team):
            self._resolve_mission()

    def _resolve_mission(self):
        fails = sum(1 for v in self.cards.values() if not v)
        needed = fails_needed(self.n, self.mission)
        success = fails < needed
        self.results.append({
            "team": list(self.team), "size": len(self.team),
            "fails": fails, "needed": needed, "success": success,
        })
        self._log(f"임무 {self.mission + 1} " + ("성공" if success else "실패") + f" (사보타주 {fails}장)")
        done = self.mission
        self.mission += 1
        self.proposal = []
        self.team = []
        self.cards = {}
        self.rejects = 0
        wins = sum(1 for r in self.results if r["success"])
        losses = len(self.results) - wins
        if losses >= 3:
            self._end(EVIL, "임무 3개가 사보타주되었습니다.")
        elif wins >= 3:
            if self.has_role("hunter"):
                self.phase = "assassin"
                self._log("임무 3개 성공! 하지만 추적자가 통신관을 지목할 기회가 남았습니다.")
            else:
                self._end(GOOD, "임무 3개를 성공했습니다.")
        elif self.scanner and done in SCAN_AFTER:
            self.phase = "scan"
            self._log(f"{self.names[self.scanner_holder]}이(가) 보안 스캐너를 사용합니다.")
        else:
            self.phase = "team"
            self._log(f"다음 지휘관: {self.names[self.leader_id]}")

    def scan(self, pid, target):
        self._check_player(pid)
        if self.phase != "scan":
            raise GameError("지금은 스캐너 단계가 아닙니다.")
        if pid != self.scanner_holder:
            raise GameError("스캐너를 가진 사람만 사용할 수 있습니다.")
        if target not in self.roles or target == pid:
            raise GameError("다른 플레이어를 골라야 합니다.")
        if target in self.scanner_past:
            raise GameError("이미 스캐너를 가졌던 사람은 조사할 수 없습니다.")
        self.scans.append({"by": pid, "target": target, "team": self.team_of(target)})
        self._log(f"{self.names[pid]}이(가) {self.names[target]}을(를) 스캔했습니다. 스캐너는 {self.names[target]}에게 넘어갑니다.")
        self.scanner_holder = target
        self.scanner_past.append(target)
        self.phase = "team"
        self._log(f"다음 지휘관: {self.names[self.leader_id]}")

    def assassinate(self, pid, target):
        self._check_player(pid)
        if self.phase != "assassin":
            raise GameError("지금은 저격 단계가 아닙니다.")
        if self.roles[pid] != "hunter":
            raise GameError("추적자만 지목할 수 있습니다.")
        if target not in self.roles or target == pid:
            raise GameError("다른 플레이어를 골라야 합니다.")
        self.assassin_target = target
        self._log(f"추적자 {self.names[pid]}의 지목: {self.names[target]}")
        if self.roles[target] == "signal":
            self._end(EVIL, f"추적자가 통신관({self.names[target]})을 찾아냈습니다.")
        else:
            self._end(GOOD, f"추적자가 통신관을 찾지 못했습니다. ({self.names[target]}은(는) {ROLE_INFO[self.roles[target]]['name']})")

    def act(self, pid, kind, data):
        """서버에서 들어온 요청을 해당 동작으로 연결."""
        if kind == "toggle":
            self.toggle_member(pid, data.get("target"))
        elif kind == "propose":
            self.propose(pid)
        elif kind == "vote":
            self.vote(pid, bool(data.get("approve")))
        elif kind == "card":
            self.play_card(pid, bool(data.get("success")))
        elif kind == "scan":
            self.scan(pid, data.get("target"))
        elif kind == "assassinate":
            self.assassinate(pid, data.get("target"))
        else:
            raise GameError("알 수 없는 요청입니다.")

    # ---------- information ----------
    def knowledge(self, pid):
        """게임 시작 시 이 플레이어가 아는 정보: {pid: label}."""
        r = self.roles[pid]
        out = {}
        for o in self.order:
            if o == pid:
                continue
            ro = self.roles[o]
            if r == "signal":
                if self.team_of(o) == EVIL and ro != "phantom":
                    out[o] = "침투자"
            elif r == "guardian":
                if ro in ("signal", "mimic"):
                    out[o] = "통신관 후보" if self.has_role("mimic") else "통신관"
            elif self.team_of(pid) == EVIL and r != "rogue":
                if self.team_of(o) == EVIL and ro != "rogue":
                    out[o] = "동료 침투자"
        return out

    def knowledge_note(self, pid):
        r = self.roles[pid]
        notes = []
        if r == "signal":
            if self.has_role("phantom"):
                notes.append("유령은 보이지 않습니다.")
        elif r == "guardian":
            if self.has_role("mimic"):
                notes.append("둘 중 하나는 위장자입니다.")
        elif self.team_of(pid) == EVIL and r != "rogue":
            if self.has_role("rogue"):
                notes.append("이탈자는 보이지 않습니다.")
        return " ".join(notes)

    def view_for(self, pid):
        ended = self.phase == "end"
        v = {
            "phase": self.phase,
            "n": self.n,
            "order": self.order,
            "names": self.names,
            "leader": self.leader_id,
            "mission": self.mission,
            "sizes": MISSION_SIZES[self.n],
            "needed": [fails_needed(self.n, i) for i in range(5)],
            "results": self.results,
            "rejects": self.rejects,
            "max_rejects": MAX_REJECTS,
            "team_size": self.team_size if self.mission < 5 else 0,
            "proposal": self.proposal,
            "voted": [p for p in self.order if p in self.votes] if self.phase == "vote" else [],
            "team": self.team,
            "submitted": [p for p in self.team if p in self.cards],
            "last_vote": self.last_vote,
            "vote_history": self.vote_history,
            "deck": self.deck,
            "counts": TEAM_COUNTS[self.n],
            "scanner": self.scanner,
            "scanner_holder": self.scanner_holder,
            "scanner_past": self.scanner_past,
            "scans": [{"by": s["by"], "target": s["target"]} for s in self.scans],
            "log": self.log[-80:],
            "winner": self.winner,
            "reason": self.reason,
            "assassin_target": self.assassin_target,
            "roles": dict(self.roles) if ended else None,
        }
        if pid in self.roles:
            role = self.roles[pid]
            v["me"] = {
                "role": role,
                "role_name": ROLE_INFO[role]["name"],
                "team": self.team_of(pid),
                "desc": ROLE_INFO[role]["desc"],
                "knowledge": self.knowledge(pid),
                "note": self.knowledge_note(pid),
                "vote": self.votes.get(pid) if self.phase == "vote" else None,
                "card": (pid in self.cards) if self.phase == "mission" else None,
                "scans": [{"target": s["target"], "team": s["team"]} for s in self.scans if s["by"] == pid],
            }
        else:
            v["me"] = None
        return v


# ---------------------------------------------------------------------------
# 게임 모듈 공통 인터페이스 (games/__init__.py 참고)
# ---------------------------------------------------------------------------

def client_meta():
    return {
        "roles": ROLE_INFO, "optional": OPTIONAL_ROLES, "requires": REQUIRES,
        "team_counts": TEAM_COUNTS, "sizes": MISSION_SIZES,
    }


def _clamp(n):
    return max(MIN_PLAYERS, min(MAX_PLAYERS, n))


def default_settings():
    return {"auto": True, "roles": recommended_settings(MIN_PLAYERS)["roles"], "scanner": False}


def effective_settings(settings, n):
    """자동 구성이면 인원수에 맞는 추천값, 아니면 방장이 고른 값."""
    if settings["auto"]:
        rec = recommended_settings(_clamp(n))
        return rec["roles"], rec["scanner"]
    return settings["roles"], settings["scanner"]


def update_settings(settings, data, n):
    if "auto" in data:
        settings["auto"] = bool(data["auto"])
        if not settings["auto"]:
            # 자동 → 수동 전환 시 현재 추천값에서 출발
            rec = recommended_settings(_clamp(n))
            settings["roles"], settings["scanner"] = rec["roles"], rec["scanner"]
    if "role" in data and not settings["auto"]:
        r = data["role"]
        if r not in OPTIONAL_ROLES:
            raise GameError("알 수 없는 역할입니다.")
        if r in settings["roles"]:
            # 이 역할에 의존하는 역할도 함께 해제
            drop = {r}
            changed = True
            while changed:
                changed = False
                for dep, req in REQUIRES.items():
                    if req in drop and dep not in drop:
                        drop.add(dep)
                        changed = True
            settings["roles"] = [x for x in settings["roles"] if x not in drop]
        else:
            settings["roles"] = [x for x in OPTIONAL_ROLES if x in settings["roles"] or x == r]
    if "scanner" in data and not settings["auto"]:
        settings["scanner"] = bool(data["scanner"])
    return settings


def lobby_view(settings, n):
    roles, scanner = effective_settings(settings, n)
    nn = _clamp(n)
    return {
        "auto": settings["auto"],
        "roles": roles,
        "scanner": scanner,
        "errors": validate_setup(n, roles),
        "preview_n": nn,
        "counts": TEAM_COUNTS[nn],
        "sizes": MISSION_SIZES[nn],
        "needed": [fails_needed(nn, i) for i in range(5)],
        "deck": composition(nn, roles) if not validate_setup(nn, roles) else [],
    }


def create(players, settings, rng=None):
    roles, scanner = effective_settings(settings, len(players))
    return Game(players, roles, scanner, rng=rng)
