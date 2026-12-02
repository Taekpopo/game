"""그림 릴레이 — 제시어를 그림으로, 그림을 말로 번갈아 전달하는 3~12인 파티 게임.

규칙 요약
  - 모두 동시에 진행한다. 각자 자기 스케치북을 한 권씩 가진다.
  - 1단계: 각자 추천 제시어 중 하나를 고르거나 직접 써서 첫 장을 채운다.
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
SUGGEST = 3                         # 1단계에서 보여줄 추천 제시어 수
GRACE = 8                           # 시간이 끝난 뒤 자동 제출을 기다려 주는 초
DRAW_TIMES = (0, 45, 60, 90, 120, 180)
GUESS_TIMES = (0, 30, 45, 60, 90)
PLAY_PHASES = ("word", "draw", "guess")

WORDS = tuple(w.strip() for w in """
고양이, 강아지, 기린, 펭귄, 문어, 거북이, 코끼리, 낙타, 상어, 고래, 부엉이, 공룡, 달팽이, 거미, 나비,
꿀벌, 캥거루, 판다, 원숭이, 토끼, 사자, 뱀, 악어, 앵무새, 오리, 돼지, 닭, 젖소, 얼룩말, 양, 해파리,
불가사리, 고슴도치, 다람쥐, 박쥐, 개구리, 홍학, 하마, 북극곰, 두더지, 무지개, 화산, 번개, 눈사람,
선인장, 해바라기, 폭포, 사막, 무인도, 보름달, 별똥별, 먹구름, 회오리바람, 단풍, 벚꽃, 버섯, 네잎클로버,
피자, 김밥, 떡볶이, 라면, 햄버거, 아이스크림, 수박, 바나나, 파인애플, 치킨, 핫도그, 도넛, 생일 케이크,
팝콘, 초밥, 만두, 계란 프라이, 붕어빵, 솜사탕, 팥빙수, 샌드위치, 포도, 딸기, 당근, 옥수수, 브로콜리,
커피, 우유, 치즈, 식빵, 삼겹살, 짜장면, 호떡, 김치, 막대사탕, 감자튀김, 군고구마, 와플,
우산, 안경, 손목시계, 자전거, 비행기, 잠수함, 로켓, 기차, 열기구, 헬리콥터, 흔들의자, 이층 침대,
냉장고, 세탁기, 선풍기, 텔레비전, 스마트폰, 노트북, 카메라, 헤드폰, 마이크, 기타, 피아노, 드럼,
망원경, 현미경, 자석, 전구, 가위, 연필, 칫솔, 거울, 열쇠, 자물쇠, 사다리, 망치, 양초, 풍선, 가오리연,
왕관, 반지, 넥타이, 밀짚모자, 장화, 양말, 배낭, 돋보기, 나침반, 보물 지도, 보물 상자, 낙하산, 신호등,
소화기, 텐트, 모닥불, 썰매, 스케이트보드, 볼링, 축구공, 트로피, 주사위, 체스, 퍼즐, 로봇, 모래시계,
확성기, 리모컨, 변기, 욕조, 청소기, 다리미, 우체통, 자판기, 회전의자,
외계인, 유령, 마녀, 해적, 인어, 용, 유니콘, 산타클로스, 허수아비, 미라, 좀비, 슈퍼히어로, 닌자,
카우보이, 우주비행사, 소방관, 경찰관, 요리사, 의사, 화가, 마술사, 광대, 발레리나, 권투 선수, 왕,
공주, 기사, 탐정, 도둑, 천사, 도깨비, 요정, 거인, 마법사, 원시인,
놀이공원, 롤러코스터, 회전목마, 병원, 학교, 도서관, 수영장, 동물원, 캠핑장, 등대, 성, 피라미드,
이글루, 찜질방, 노래방, 편의점, 지하철, 엘리베이터, 에스컬레이터, 공항, 주유소, 세차장, 결혼식장,
미용실, 치과, 영화관, 우주 정거장, 해적선, 시골 마을,
줄넘기, 낚시, 요가, 스키, 서핑, 번지점프, 낮잠, 코골이, 재채기, 하품, 딸꾹질, 셀카, 윙크, 박수,
눈싸움, 줄다리기, 숨바꼭질, 소풍, 생일 파티, 졸업식, 이사, 야근, 다이어트, 짝사랑, 첫눈, 월요병,
지각, 시험 공부, 악몽, 방귀, 양치질, 머리 감기, 설거지, 빨래, 장보기, 등산, 마라톤, 줄 서기,
택배 받기, 길 잃기, 소나기, 정전, 벼락치기, 고백, 김장,
춤추는 고양이, 화난 감자, 우산 쓴 물고기, 하늘을 나는 돼지, 졸린 사자, 우는 눈사람, 수영하는 기린,
피자 먹는 공룡, 노래하는 바나나, 달리는 냉장고, 자전거 타는 문어, 모자 쓴 달팽이, 요리하는 곰,
우주에 간 강아지, 산책하는 로봇, 부끄러운 토마토, 출근하는 펭귄, 운동하는 할머니, 선글라스 낀 태양,
낮잠 자는 화산, 사랑에 빠진 양말, 시험 보는 외계인, 화장실 급한 코끼리,
그림의 떡, 우물 안 개구리, 누워서 떡 먹기, 식은 죽 먹기, 금강산도 식후경, 원숭이도 나무에서 떨어진다,
소 잃고 외양간 고친다, 발 없는 말이 천 리 간다, 하늘의 별 따기, 고래 싸움에 새우 등 터진다,
꿩 먹고 알 먹고, 티끌 모아 태산, 낮말은 새가 듣고 밤말은 쥐가 듣는다, 백지장도 맞들면 낫다,
등잔 밑이 어둡다, 바늘 도둑이 소도둑 된다, 귀가 얇다, 발이 넓다, 눈이 높다, 입이 무겁다, 간이 크다
""".replace("\n", " ").split(",") if w.strip())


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
    }


def default_settings():
    return {"draw_time": 90, "guess_time": 0}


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
    return settings


def validate(n):
    if n < INFO["min"]:
        return [f"최소 {INFO['min']}명이 필요합니다. (현재 {n}명)"]
    if n > INFO["max"]:
        return [f"최대 {INFO['max']}명까지 가능합니다."]
    return []


def lobby_view(settings, n):
    m = max(INFO["min"], min(INFO["max"], n))
    return {
        "draw_time": settings["draw_time"],
        "guess_time": settings["guess_time"],
        "steps": chain_length(m),
        "even": m % 2 == 0,
        "errors": validate(n),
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
        errors = validate(self.n)
        if errors:
            raise GameError(errors[0])
        self.order = [p for p, _ in players]
        self.names = dict(players)
        self.seat = {p: i for i, p in enumerate(self.order)}
        self.steps = chain_length(self.n)
        self.draw_time = int(settings.get("draw_time", 0))
        self.guess_time = int(settings.get("guess_time", 0))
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
        if self.n % 2 == 0:
            self._log("인원이 짝수라서 제시어를 정한 사람이 자기 제시어를 먼저 그립니다.")
        self._begin(0)

    # ---------- helpers ----------
    def _log(self, text):
        self.log.append(text)

    def _now(self):
        return self.clock()

    def _pick_words(self):
        left = [w for w in WORDS if w not in self.used]
        if len(left) < SUGGEST:
            self.used = {w for ws in getattr(self, "suggest", {}).values() for w in ws}
            left = [w for w in WORDS if w not in self.used]
        pick = self.rng.sample(left, SUGGEST)
        self.used.update(pick)
        return pick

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

    def _advance(self):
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
            self._add(pid, {"kind": "text", "text": self.suggest[pid][0], "skipped": False, "auto": True})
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
        else:
            text = clean_text(data.get("text"), MAX_WORD if self.phase == "word" else MAX_GUESS)
            if not text and not auto:
                raise GameError("제시어를 고르거나 써 주세요." if self.phase == "word" else "답을 적어 주세요.")
            if not text and self.phase == "word":
                self._fill(pid)
                entry = None
            else:
                entry = {"kind": "text", "text": text, "skipped": not text}
        if entry:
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

    def reroll(self, pid):
        self._check_play(pid)
        if self.phase != "word" or self.submitted(pid):
            raise GameError("지금은 제시어를 바꿀 수 없습니다.")
        self.suggest[pid] = self._pick_words()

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
        elif kind == "reroll":
            self.reroll(pid)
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
            if e.get("auto"):
                v["auto"] = True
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
