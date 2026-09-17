# serial-web

시리얼 포트를 브라우저에서 쓰는 웹 터미널. **의존성은 pyserial 하나**,
나머지는 파이썬 표준 라이브러리다.

```bash
python3 serial_web.py --port /dev/ttyUSB1 --baud 9600
# -> http://localhost:8765
```

![](docs/shot.png)

## 되는 것

- 실시간 수신 (SSE 스트림)
- 전송 — 줄끝 없음 / LF / CRLF / CR 선택
- 보드레이트 즉시 변경 (300 ~ 921600)
- **HEX 보기** — 깨진 바이트를 볼 때 필수
- 줄마다 밀리초 타임스탬프
- RX/TX 바이트 카운터, 연결 상태 표시등

## 왜 로컬 서버인가

브라우저에서 시리얼을 직접 잡는 **WebSerial** 이 있지만 크롬 전용이고 매번
사용자 제스처가 필요하다. 그리고 이 페이지를 어딘가에 호스팅하면 CSP 가
로컬 장치 접근을 막는다. stdlib + pyserial 로 도는 작은 서버가 제일 확실하다.

RX 는 **SSE**(Server-Sent Events)로 흘린다. WebSocket 을 쓰면 의존성이
늘어나는데, 단방향 스트림 + 별도 POST 로 충분한 용도다.

## 함정

**포트는 한 프로세스만 연다.** 이 서버가 떠 있는 동안 `screen`, `minicom`,
다른 파이썬 스크립트에서 같은 포트를 열면
`device reports readiness to read but returned no data` 가 난다.
쓰기 전에 서버를 내릴 것.

```bash
kill $(pgrep -f 'serial_web.py --port')
```

## 옵션

| | 기본값 |
|---|---|
| `--port` | `/dev/ttyUSB1` |
| `--baud` | `9600` |
| `--listen` | `8765` |

`127.0.0.1` 에만 바인딩한다. 밖에서 접근할 일이 있으면 코드를 고칠 것 —
시리얼 포트를 네트워크에 여는 것이므로 의도적으로 막아 뒀다.
