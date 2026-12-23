"""게임 목록.

새 게임을 추가하려면:
  1. games/새게임.py 를 만들고 아래 인터페이스를 구현한다.
  2. 이 파일의 import 와 GAME_MODULES 에 추가한다.
  3. public/games/새게임.js 를 만들고 public/index.html 에 <script> 한 줄을 추가한다.

게임 모듈 인터페이스
  INFO                         {"id", "title", "icon", "tagline", "min", "max", "time"}
  client_meta()                화면(JS)에 넘길 고정 정보 (역할 설명 등)
  default_settings()           방을 만들 때의 기본 설정 dict
  update_settings(s, data, n)  방장이 설정을 바꿀 때. 바뀐 dict 반환
  lobby_view(s, n)             대기실에 보여줄 정보. 반드시 "errors" 리스트 포함 (비어 있어야 시작 가능)
  create(players, s)           players=[(pid, name), ...] → 게임 객체

게임 객체 인터페이스
  .phase                       "end" 이면 게임 종료
  .act(pid, kind, data)        플레이어 행동 처리. 규칙 위반이면 GameError
                               data["is_host"]는 서버가 넣어 주는 방장 여부
  .view_for(pid)               이 플레이어가 볼 수 있는 정보만 담은 dict. "names", "log" 포함
  .tick()                      (선택) 제한 시간 처리. 서버가 요청마다 호출
  .blob(pid, ref)              (선택) 그림 같은 큰 데이터. /api/blob 으로 따로 받음
"""
from . import (bell, bluff, casino, cipher, fox, ghost, hush, potato, puffed, puzzle, relay, spot, traitors,
               treasure, tunnel, vault)
from .common import GameError

GAME_MODULES = [traitors, cipher, relay, bell, vault, puzzle, ghost, spot, casino, bluff, tunnel, potato, puffed,
                treasure, hush, fox]
GAMES = {m.INFO["id"]: m for m in GAME_MODULES}

__all__ = ["GAMES", "GAME_MODULES", "GameError"]
