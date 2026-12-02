"""보드게임 서버 (파이썬 표준 라이브러리만 사용).

실행:  python server.py            (기본 포트 8000, 같은 와이파이의 친구도 접속 가능)
       python server.py --port 9000 --host 127.0.0.1

게임 목록은 games/__init__.py 에서 관리한다.
"""
import argparse
import json
import mimetypes
import os
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from games import GAME_MODULES, GAMES, GameError

PUBLIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "public")
ONLINE_TIMEOUT = 6        # 초. 이 시간 동안 응답이 없으면 오프라인 표시
ROOM_TTL = 3 * 60 * 60    # 3시간 동안 아무도 없으면 방 삭제
MAX_NAME = 12
MAX_CHAT = 200
MAX_BODY = 1024 * 1024    # 요청 최대 크기 (그림 데이터 때문에 넉넉하게)

LOCK = threading.RLock()
ROOMS = {}


class Room:
    def __init__(self, code, game_type):
        self.code = code
        self.game_type = game_type
        self.module = GAMES[game_type]
        self.settings = self.module.default_settings()
        self.players = []       # [{id, name, seen}]
        self.host = None
        self.game = None
        self.back = set()       # 게임이 끝난 뒤 먼저 대기실로 돌아간 사람 (나머지는 결과 화면을 계속 봄)
        self.chat = []
        self.chat_seq = 0
        self.touched = time.time()

    @property
    def max_players(self):
        return self.module.INFO["max"]

    def player(self, pid):
        for p in self.players:
            if p["id"] == pid:
                return p
        return None

    def online(self, p):
        return time.time() - p["seen"] < ONLINE_TIMEOUT

    def in_progress(self):
        return self.game is not None and self.game.phase != "end"

    def ended(self):
        return self.game is not None and self.game.phase == "end"

    def settle(self):
        """끝난 게임의 결과를 보는 사람이 아무도 없으면 게임을 정리한다."""
        if self.ended() and all(p["id"] in self.back for p in self.players):
            self.game = None
            self.back.clear()

    def system(self, text):
        self.chat_seq += 1
        self.chat.append({"seq": self.chat_seq, "name": None, "text": text, "t": time.time()})
        del self.chat[:-MAX_CHAT]

    def lobby(self):
        return self.module.lobby_view(self.settings, len(self.players))

    def view_for(self, pid):
        ended = self.ended()
        in_lobby = self.game is None or pid in self.back
        return {
            "room": self.code,
            "game_type": self.game_type,
            "you": pid,
            "host": self.host,
            "players": [{"id": p["id"], "name": p["name"], "online": self.online(p),
                         "watching": ended and p["id"] not in self.back} for p in self.players],
            "lobby": self.lobby(),
            "game": None if in_lobby else self.game.view_for(pid),
            "last_game": ended and in_lobby,      # 대기실에서 '지난 게임 결과 다시 보기' 가능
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
    game_type = data.get("game") or GAME_MODULES[0].INFO["id"]
    if game_type not in GAMES:
        raise GameError("없는 게임입니다.")
    room = Room(new_code(), game_type)
    ROOMS[room.code] = room
    pid = secrets.token_urlsafe(12)
    room.players.append({"id": pid, "name": name, "seen": time.time()})
    room.host = pid
    room.system(f"{name}님이 {room.module.INFO['title']} 방을 만들었습니다.")
    return {"room": room.code, "pid": pid}


def api_join(data):
    room = get_room(data.get("room"))
    name = clean_name(data.get("name"))
    existing = [p for p in room.players if p["name"] == name]
    if room.in_progress():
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
    if len(room.players) >= room.max_players:
        raise GameError(f"방이 가득 찼습니다. (최대 {room.max_players}명)")
    pid = secrets.token_urlsafe(12)
    room.players.append({"id": pid, "name": name, "seen": time.time()})
    if room.game:
        room.back.add(pid)      # 끝난 게임 결과 대신 대기실에서 시작
    room.system(f"{name}님이 들어왔습니다.")
    return {"room": room.code, "pid": pid}


def tick(room):
    """제한 시간이 있는 게임은 시간이 지났는지 수시로 확인한다 (게임 객체에 tick()이 있을 때만)."""
    fn = getattr(room.game, "tick", None) if room.game else None
    if fn:
        fn()


def api_state(room_code, pid):
    room = get_room(room_code)
    p = get_member(room, pid)
    p["seen"] = time.time()
    room.touched = time.time()
    tick(room)
    return room.view_for(pid)


def api_blob(room_code, pid, ref):
    """큰 데이터(그림 등)를 따로 받기. 게임 객체에 blob(pid, ref)이 있을 때만."""
    room = get_room(room_code)
    get_member(room, pid)
    tick(room)
    fn = getattr(room.game, "blob", None) if room.game else None
    if not fn:
        raise GameError("없는 데이터입니다.")
    return fn(pid, ref)


def remove_player(room, pid):
    room.players = [x for x in room.players if x["id"] != pid]
    room.back.discard(pid)
    if room.host == pid and room.players:
        room.host = room.players[0]["id"]
        room.system(f"{room.players[0]['name']}님이 새 방장이 되었습니다.")
    if not room.players:
        ROOMS.pop(room.code, None)
    else:
        room.settle()


def api_action(data):
    room = get_room(data.get("room"))
    pid = data.get("pid")
    me = get_member(room, pid)
    me["seen"] = time.time()
    room.touched = time.time()
    kind = data.get("type")

    if kind == "chat":
        text = str(data.get("text") or "").strip()[:300]
        if text:
            room.chat_seq += 1
            room.chat.append({"seq": room.chat_seq, "name": me["name"], "text": text, "t": time.time()})
            del room.chat[:-MAX_CHAT]
        return {}

    # ----- 대기실 -----
    if kind == "leave":
        if room.in_progress():
            raise GameError("게임 중에는 나갈 수 없습니다. 방장이 게임을 중단한 뒤 나가 주세요.")
        remove_player(room, pid)
        room.system(f"{me['name']}님이 나갔습니다.")
        return {}
    if kind == "kick":
        require_host(room, pid)
        if room.in_progress():
            raise GameError("게임 중에는 내보낼 수 없습니다.")
        target = room.player(data.get("target"))
        if not target or target["id"] == pid:
            raise GameError("내보낼 수 없는 대상입니다.")
        remove_player(room, target["id"])
        room.system(f"{target['name']}님을 내보냈습니다.")
        return {}
    if kind == "settings":
        require_host(room, pid)
        if room.in_progress():
            raise GameError("게임 중에는 설정을 바꿀 수 없습니다.")
        room.settings = room.module.update_settings(room.settings, data, len(room.players))
        return {}
    if kind == "start":
        require_host(room, pid)
        if room.in_progress():
            raise GameError("이미 게임이 진행 중입니다.")
        errors = room.lobby()["errors"]
        if errors:
            raise GameError(errors[0])
        room.game = room.module.create([(p["id"], p["name"]) for p in room.players], room.settings)
        room.back.clear()       # 결과를 보던 사람·대기실에 있던 사람 모두 새 게임으로
        room.system("게임이 시작되었습니다!")
        return {}
    if kind == "abort":
        require_host(room, pid)
        if not room.game:
            raise GameError("진행 중인 게임이 없습니다.")
        if room.in_progress():
            room.system("방장이 게임을 중단했습니다.")
        room.game = None
        room.back.clear()
        return {}
    # ----- 게임이 끝난 뒤: 각자 대기실로 가거나 결과 다시 보기 -----
    if kind == "to_lobby":
        if room.in_progress():
            raise GameError("게임이 끝난 뒤에 대기실로 갈 수 있습니다.")
        if room.game:
            room.back.add(pid)
            room.settle()
        return {}
    if kind == "to_result":
        if not room.ended():
            raise GameError("다시 볼 게임 결과가 없습니다.")
        room.back.discard(pid)
        return {}

    # ----- 게임 진행 (각 게임 모듈이 처리) -----
    if not room.game:
        raise GameError("게임이 시작되지 않았습니다.")
    tick(room)
    # is_host는 서버가 직접 넣는다 (클라이언트가 보낸 값은 덮어씀)
    room.game.act(pid, kind, dict(data, is_host=(room.host == pid)))
    return {}


def api_meta():
    return {
        "games": [dict(m.INFO, meta=m.client_meta()) for m in GAME_MODULES],
    }


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = "BoardGames/1.0"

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
            self.send_json(api_meta())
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
        if url.path == "/api/blob":
            q = parse_qs(url.query)
            try:
                with LOCK:
                    out = api_blob(q.get("room", [""])[0], q.get("pid", [""])[0], q.get("ref", [""])[0])
                self.send_json(out)
            except GameError as e:
                self.send_json({"error": str(e)}, 400)
            return
        self.serve_static(url.path)

    def do_POST(self):
        url = urlparse(self.path)
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self.send_json({"error": "보내는 데이터가 너무 큽니다."}, 413)
                return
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
    print(f"보드게임 서버 실행 중: http://localhost:{args.port}", flush=True)
    ip = lan_ip()
    if args.host == "0.0.0.0" and ip:
        print(f"같은 와이파이의 친구는:  http://{ip}:{args.port}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
