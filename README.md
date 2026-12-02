# 보드게임 라운지

친구들과 브라우저로 함께 하는 보드게임 사이트. 파이썬 3만 있으면 설치 없이 실행됩니다.

| 게임 | 인원 | 설명 |
|---|---|---|
| 🛰️ 궤도의 배신자 | 5~10명 | 숨어든 침투자를 찾아내는 정체 숨김 추리 게임 |
| 🔢 숫자 암호 | 2~4명 | 상대의 숨겨진 숫자 타일을 추리해서 맞히는 게임 |
| ✏️ 그림 릴레이 | 3~12명 | 제시어를 그림으로, 그림을 말로 번갈아 전달하는 파티 게임. 끝나면 스케치북을 한 장씩 넘겨 보고 고화질 이미지로 저장 |
| 🔔 딱 다섯 | 2~8명 | 같은 과일이 딱 5개가 되는 순간 먼저 종을 치는 순발력 게임. 각자 화면 기준 반응 시간으로 판정해 인터넷 속도 차이를 보정 |

## 실행

```
python server.py
```

- 내 PC: http://localhost:8000
- 같은 와이파이의 친구: 서버 실행 시 출력되는 `http://192.168.x.x:8000` 주소
- Render 배포: Start Command `python 아발론/server.py` (저장소에서 이 폴더 안에 있을 때)

## 혼자 테스트하기

- 브라우저 탭을 여러 개 열면 탭마다 다른 플레이어가 됩니다.
- 또는 방을 만든 뒤 봇을 넣으세요: `python tools/bots.py 방코드 봇수`

## 테스트

```
python tests/test_game.py
```

## 구조

| 파일 | 역할 |
|---|---|
| `server.py` | HTTP 서버 + JSON API (방 관리, 재접속, 채팅) — 게임 종류와 무관 |
| `games/__init__.py` | **게임 목록** |
| `games/traitors.py` | 궤도의 배신자 규칙 |
| `games/cipher.py` | 숫자 암호 규칙 |
| `games/relay.py` | 그림 릴레이 규칙 (제한 시간, 그림 공개 범위, 리뷰 순서) |
| `games/relay_words.py` | 그림 릴레이 **제시어 목록** (카테고리별. 단어를 바꾸려면 이 파일만 고치면 됨) |
| `games/bell.py` | 딱 다섯 규칙 (카드 구성, 종 판정 시간, 벌칙, 순위) |
| `public/index.html` | 페이지 뼈대 |
| `public/app.js` | 첫 페이지(이름·게임 선택·입장 코드), 대기실, 채팅 |
| `public/games/*.js` | 게임별 화면 |
| `tools/bots.py` | 테스트용 봇 |
| `tests/test_game.py` | 시뮬레이션 테스트 |

## 새 게임 추가하는 법

1. `games/새게임.py` 를 만든다. 필요한 함수 목록은 `games/__init__.py` 맨 위 설명에 있고, `games/cipher.py` 가 가장 짧은 예시다.
2. `games/__init__.py` 에서 `from . import 새게임` 을 추가하고 `GAME_MODULES` 목록에 넣는다.
3. `public/games/새게임.js` 를 만든다. 필요한 함수 목록은 `public/app.js` 맨 위 설명에 있다.
4. `public/index.html` 에 `<script src="games/새게임.js"></script>` 한 줄을 추가한다.

첫 페이지 게임 목록에는 자동으로 나타난다.
