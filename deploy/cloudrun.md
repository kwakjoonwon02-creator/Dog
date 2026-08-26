# Cloud Run 에 올리기

방화벽이 **구글 도메인만 허용**하는 환경이라면 이 방법을 쓰세요.
Cloud Run 서비스 주소는 `https://<이름>-<해시>.<지역>.run.app` 으로 **구글 도메인**이고,
[WebSocket 을 기본 지원](https://cloud.google.com/run/docs/triggering/websockets)합니다.

```bash
# 1. 프로젝트/지역 설정
gcloud config set project 내프로젝트
gcloud config set run/region asia-northeast3      # 서울

# 2. 빌드 + 배포 (소스에서 바로)
gcloud run deploy diep-arena \
  --source . \
  --allow-unauthenticated \
  --port 8080 \
  --timeout 3600 \
  --min-instances 1 \
  --max-instances 1 \
  --cpu 1 --memory 512Mi \
  --set-env-vars BOTS=8,SHAPES=1000
```

## 반드시 지켜야 할 설정

| 설정 | 값 | 이유 |
|---|---|---|
| `--timeout` | `3600` | WebSocket 연결이 요청 타임아웃에 걸립니다. 기본 5분이면 5분마다 끊깁니다. 최대 60분. |
| `--min-instances` | `1` | 0 이면 아무도 없을 때 인스턴스가 꺼지고 게임 세계가 초기화됩니다. |
| `--max-instances` | `1` | 게임 상태가 인스턴스 메모리에 있으므로 **반드시 1개**여야 모두 같은 세계에 들어갑니다. |
| HTTP/2 | 끄기(기본) | 문서에서 end-to-end HTTP/2 를 쓰지 말라고 안내합니다. |

배포가 끝나면 나온 `https://...run.app` 주소를 그대로 브라우저로 열면 됩니다.
게임 페이지가 자동으로 같은 호스트의 `wss://` 로 붙습니다.

## 한계

- 연결이 **최대 60분**이면 끊깁니다. 클라이언트가 자동 재접속하지 않으므로
  끊기면 메뉴로 돌아가 다시 접속하면 됩니다.
- 인스턴스 1개 = 동시 접속이 CPU 한 개에 묶입니다. 봇 8기 + 도형 1000개 기준
  틱당 3~4ms 이므로 수십 명까지는 여유가 있습니다.
- `--min-instances 1` 은 항상 켜져 있으므로 요금이 계속 발생합니다.
