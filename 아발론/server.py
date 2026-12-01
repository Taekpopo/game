"""궤도의 배신자 — 게임 서버 (파이썬 표준 라이브러리만 사용).

실행:  python server.py            (기본 포트 8000, 같은 와이파이의 친구도 접속 가능)
       python server.py --port 9000 --host 127.0.0.1
"""
import argparse
import json
import mimetypes
import os
import secrets
import socket
import string
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from game import (GOOD, MAX_PLAYERS, MIN_PLAYERS, OPTIONAL_ROLES, REQUIRES, ROLE_INFO,
                  MISSION_SIZES, TEAM_COUNTS, Game, GameError, composition,
                  recommended_settings, validate_setup, fails_needed)

PUBLIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "public")
ONLINE_TIMEOUT = 6        # 초. 이 시간 동안 응답이 없으면 오프라인 표시
ROOM_TTL = 3 * 60 * 60    # 3시간 동안 아무도 없으면 방 삭제
MAX_NAME = 12
MAX_CHAT = 200

LOCK = threading.RLock()
ROOMS = {}


class Room:
    def __init__(self, code):
        self.code = code
        self.players = []       # [{id, name, seen}]
        self.host = None
        self.auto = True        # 인원수에 맞춰 추천 구성 자동 적용
        self.roles = recommended_settings(5)["roles"]
        self.scanner = False
        self.game = None
        self.chat = []
        self.chat_seq = 0
        self.touched = time.time()

    # ----- helpers -----
    def player(self, pid):
        for p in self.players:
            if p["id"] == pid:
                return p
        return None

    def online(self, p):
        return time.time() - p["seen"] < ONLINE_TIMEOUT

    def effective_settings(self):
        n = len(self.players)
        if self.auto:
            rec = recommended_settings(max(MIN_PLAYERS, min(MAX_PLAYERS, n)))
            return rec["roles"], rec["scanner"]
        return self.roles, self.scanner

    def system(self, text):
        self.chat_seq += 1
        self.chat.append({"seq": self.chat_seq, "name": None, "text": text, "t": time.time()})
        del self.chat[:-MAX_CHAT]

    # ----- view -----
    def view_for(self, pid):
        n = len(self.players)
        roles, scanner = self.effective_settings()
        errors = validate_setup(n, roles)
        nn = max(MIN_PLAYERS, min(MAX_PLAYERS, n))
        lobby = {
            "auto": self.auto,
            "roles": roles,
            "scanner": scanner,
            "errors": errors,
            "preview_n": nn,
            "counts": TEAM_COUNTS[nn],
            "sizes": MISSION_SIZES[nn],
            "needed": [fails_needed(nn, i) for i in range(5)],
            "deck": composition(nn, roles) if not validate_setup(nn, roles) else [],
        }
        return {
            "room": self.code,
            "you": pid,
            "host": self.host,
            "players": [{"id": p["id"], "name": p["name"], "online": self.online(p)} for p in self.players],
            "lobby": lobby,
            "game": self.game.view_for(pid) if self.game else None,
            "chat": self.chat[-60:],
        }


# ---------------------------------------------------------------------------
# 방/플레이어 관리
# ---------------------------------------------------------------------------

def new_code():
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ"   # 헷갈리는 I, O 제외
    while True:
        code = "".join(secrets.choice(alphabet) for _ in range(4))
        if code not in ROOMS:
            return code


def clean_name(name):
    name = " ".join(str(name or "").split())[:MAX_NAME]
    if not name:
        raise GameError("이름을 입력해 주세요.")
    return name


def get_room(code):
    room = ROOMS.get(str(code or "").upper().strip())
    if not room:
        raise GameError("방을 찾을 수 없습니다. 코드를 확인해 주세요.")
    return room


def get_member(room, pid):
    p = room.player(pid)
    if not p:
        raise GameError("방에 참가하지 않은 상태입니다.")
    return p


def require_host(room, pid):
    if room.host != pid:
        raise GameError("방장만 할 수 있습니다.")


def cleanup():
    now = time.time()
    for code in [c for c, r in ROOMS.items() if now - r.touched > ROOM_TTL]:
        del ROOMS[code]


def api_create(data):
    cleanup()
    name = clean_name(data.get("name"))
    room = Room(new_code())
    ROOMS[room.code] = room
    pid = secrets.token_urlsafe(12)
    room.players.append({"id": pid, "name": name, "seen": time.time()})
    room.host = pid
    room.system(f"{name}님이 방을 만들었습니다.")
    return {"room": room.code, "pid": pid}


def api_join(data):
    room = get_room(data.get("room"))
    name = clean_name(data.get("name"))
    existing = [p for p in room.players if p["name"] == name]
    if room.game and room.game.phase != "end":
        # 게임 진행 중에는 같은 이름의 '오프라인' 자리로만 재접속 가능
        if existing and not room.online(existing[0]):
            p = existing[0]
            p["seen"] = time.time()
            room.system(f"{name}님이 다시 접속했습니다.")
            return {"room": room.code, "pid": p["id"]}
        if existing:
            raise GameError("같은 이름의 플레이어가 이미 접속해 있습니다.")
        raise GameError("이미 게임이 진행 중입니다. (끊긴 사람은 같은 이름으로 들어오면 재접속됩니다)")
    if existing:
        raise GameError("이미 사용 중인 이름입니다.")
    if len(room.players) >= MAX_PLAYERS:
        raise GameError(f"방이 가득 찼습니다. (최대 {MAX_PLAYERS}명)")
    pid = secrets.token_urlsafe(12)
    room.players.append({"id": pid, "name": name, "seen": time.time()})
    room.system(f"{name}님이 들어왔습니다.")
    return {"room": room.code, "pid": pid}


def api_state(room_code, pid):
    room = get_room(room_code)
    p = get_member(room, pid)
    p["seen"] = time.time()
    room.touched = time.time()
    return room.view_for(pid)


def remove_player(room, pid):
    p = room.player(pid)
    room.players = [x for x in room.players if x["id"] != pid]
    if room.host == pid and room.players:
        room.host = room.players[0]["id"]
        room.system(f"{room.players[0]['name']}님이 새 방장이 되었습니다.")
    if not room.players:
        ROOMS.pop(room.code, None)
    return p


def api_action(data):
    room = get_room(data.get("room"))
    pid = data.get("pid")
    me = get_member(room, pid)
    me["seen"] = time.time()
    room.touched = time.time()
    kind = data.get("type")
    g = room.game

    if kind == "chat":
        text = str(data.get("text") or "").strip()[:300]
        if text:
            room.chat_seq += 1
            room.chat.append({"seq": room.chat_seq, "name": me["name"], "text": text, "t": time.time()})
            del room.chat[:-MAX_CHAT]
        return {}

    # ----- 대기실 -----
    if kind == "leave":
        if g and g.phase != "end":
            raise GameError("게임 중에는 나갈 수 없습니다. 방장이 게임을 중단한 뒤 나가 주세요.")
        remove_player(room, pid)
        room.system(f"{me['name']}님이 나갔습니다.")
        return {}
    if kind == "kick":
        require_host(room, pid)
        if g and g.phase != "end":
            raise GameError("게임 중에는 내보낼 수 없습니다.")
        target = room.player(data.get("target"))
        if not target or target["id"] == pid:
            raise GameError("내보낼 수 없는 대상입니다.")
        remove_player(room, target["id"])
        room.system(f"{target['name']}님을 내보냈습니다.")
        return {}
    if kind == "settings":
        require_host(room, pid)
        if g:
            raise GameError("게임 중에는 설정을 바꿀 수 없습니다.")
        if "auto" in data:
            room.auto = bool(data["auto"])
            if not room.auto:
                # 자동 → 수동 전환 시 현재 추천값에서 출발
                rec = recommended_settings(max(MIN_PLAYERS, min(MAX_PLAYERS, len(room.players))))
                room.roles, room.scanner = rec["roles"], rec["scanner"]
        if "role" in data and not room.auto:
            r = data["role"]
            if r not in OPTIONAL_ROLES:
                raise GameError("알 수 없는 역할입니다.")
            if r in room.roles:
                # 이 역할에 의존하는 역할도 함께 해제
                drop = {r}
                changed = True
                while changed:
                    changed = False
                    for dep, req in REQUIRES.items():
                        if req in drop and dep not in drop:
                            drop.add(dep)
                            changed = True
                room.roles = [x for x in room.roles if x not in drop]
            else:
                room.roles = [x for x in OPTIONAL_ROLES if x in room.roles or x == r]
        if "scanner" in data and not room.auto:
            room.scanner = bool(data["scanner"])
        return {}
    if kind == "start":
        require_host(room, pid)
        if g and g.phase != "end":
            raise GameError("이미 게임이 진행 중입니다.")
        roles, scanner = room.effective_settings()
        errors = validate_setup(len(room.players), roles)
        if errors:
            raise GameError(errors[0])
        room.game = Game([(p["id"], p["name"]) for p in room.players], roles, scanner)
        room.system("게임이 시작되었습니다! 자신의 역할을 확인하세요.")
        return {}
    if kind == "abort":
        require_host(room, pid)
        if not g:
            raise GameError("진행 중인 게임이 없습니다.")
        if g.phase != "end":
            room.system("방장이 게임을 중단했습니다.")
        room.game = None
        return {}

    # ----- 게임 진행 -----
    if not g:
        raise GameError("게임이 시작되지 않았습니다.")
    if kind == "toggle":
        g.toggle_member(pid, data.get("target"))
    elif kind == "propose":
        g.propose(pid)
    elif kind == "vote":
        g.vote(pid, bool(data.get("approve")))
    elif kind == "card":
        g.play_card(pid, bool(data.get("success")))
    elif kind == "scan":
        g.scan(pid, data.get("target"))
    elif kind == "assassinate":
        g.assassinate(pid, data.get("target"))
    else:
        raise GameError("알 수 없는 요청입니다.")
    return {}


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "OrbitalTraitors/1.0"

    def log_message(self, fmt, *args):
        pass  # 1초마다 오는 폴링 로그는 생략

    def send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/api/meta":
            self.send_json({
                "roles": ROLE_INFO, "optional": OPTIONAL_ROLES, "requires": REQUIRES,
                "team_counts": TEAM_COUNTS, "sizes": MISSION_SIZES,
                "min": MIN_PLAYERS, "max": MAX_PLAYERS,
            })
            return
        if url.path == "/api/state":
            q = parse_qs(url.query)
            try:
                with LOCK:
                    out = api_state(q.get("room", [""])[0], q.get("pid", [""])[0])
                self.send_json(out)
            except GameError as e:
                self.send_json({"error": str(e)}, 404)
            return
        self.serve_static(url.path)

    def do_POST(self):
        url = urlparse(self.path)
        try:
            length = min(int(self.headers.get("Content-Length") or 0), 64 * 1024)
            data = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            self.send_json({"error": "잘못된 요청입니다."}, 400)
            return
        handlers = {"/api/create": api_create, "/api/join": api_join, "/api/action": api_action}
        fn = handlers.get(url.path)
        if not fn:
            self.send_json({"error": "없는 주소입니다."}, 404)
            return
        try:
            with LOCK:
                out = fn(data)
            self.send_json(out)
        except GameError as e:
            self.send_json({"error": str(e)}, 400)

    def serve_static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        full = os.path.normpath(os.path.join(PUBLIC_DIR, path.lstrip("/")))
        if not full.startswith(PUBLIC_DIR + os.sep) or not os.path.isfile(full):
            self.send_error(404)
            return
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        with open(full, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8000)))
    args = ap.parse_args()
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("text/css", ".css")
    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"궤도의 배신자 서버 실행 중: http://localhost:{args.port}")
    ip = lan_ip()
    if args.host == "0.0.0.0" and ip:
        print(f"같은 와이파이의 친구는:    http://{ip}:{args.port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
