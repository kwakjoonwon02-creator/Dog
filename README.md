# Diep Arena — Google Apps Script 단독 구동

[ABCxFF/diepcustom](https://github.com/ABCxFF/diepcustom) 의 게임 데이터를 그대로 옮겨
**Google Apps Script 웹앱 하나로 돌아가는** diep.io 스타일 탱크 게임입니다.
멀티플레이도 Apps Script 만으로 동작합니다.

* 탱크 48종 · 부가장치 · 도형 · 봇 · 스탯/진화 트리
* 아이패드 4:3 비율 고정 + 터치 조작
* **공용 방 1개** — 배포한 주소를 연 사람은 모두 같은 경기장에 들어갑니다
* 멀티 경로 3가지 — 환경에 맞는 것이 자동으로 쓰입니다 (아래 표)

## 멀티플레이 경로

| 경로 | 지연 | 필요한 것 | 언제 쓰나 |
|---|---|---|---|
| **WebRTC 직통** | **1~10ms** (같은 망)<br>20~80ms (다른 망) | 없음 (다른 망끼리는 TURN 권장) | 기본. 공용 방에 들어가면 자동으로 시도합니다.<br>가장 먼저 들어온 사람이 **호스트**가 되어 전부 판정합니다 |
| **WebSocket 서버** | 20~50ms | VPS 또는 Cloud Run | 서버를 띄울 수 있을 때. 서버가 판정하는 정식 구조 |
| **Apps Script 폴링** | 400~1500ms | 없음 | 위 둘이 다 막혔을 때의 폴백 |

### WebRTC 직통이 방화벽 안에서 되는 이유

구글 도메인만 허용하는 망에서도 다음이 전부 통과합니다.

* 연결 협상(시그널링) → **Apps Script** 를 거칩니다
* 주소 탐색(STUN) → `stun.l.google.com` — **구글 도메인**입니다
* 실제 게임 데이터 → **상대 브라우저로 직접** 갑니다

마지막이 핵심인데, **같은 학교/회사 망에 있는 사람끼리라면 트래픽이 공유기 안에서만
오가므로 방화벽을 아예 거치지 않습니다.** 그래서 1~10ms 가 나옵니다 — 서버를 두는 것보다
빠릅니다. 다른 망에 있으면 UDP 아웃바운드가 열려 있어야 하고, 막히면 그 상대만
Apps Script 폴링으로 자동 폴백합니다.

### 호스트가 전부 판정합니다

직통이 붙으면 방에 **가장 먼저 들어온 사람이 호스트**가 되어 `server/` 와 똑같이
25tps 로 모든 물리·피해·점수를 판정하고, 나머지에게는 화면에 보이는 것만 내려줍니다.
바이너리 프로토콜도 서버와 같은 것을 씁니다.

각자 따로 시뮬레이션하면 상대 탱크가 내 쪽 도형과 충돌해 제멋대로 밀리고 탄환도
각자 만들어내서, 지연이 2ms 여도 위치가 순간이동하고 탄환이 어긋납니다. 호스트가
판정하면 **보이는 것이 곧 실제**이고 피격도 한 곳에서 결정됩니다.

직통이 붙으면 Apps Script 요청 간격이 40ms → 1200ms 로 늘어나 할당량도 아낍니다
(발견과 연결 협상에만 씁니다). HUD 왼쪽 위에 `호스트 · 손님 N명` 또는
`직통(호스트) Nms` 로 표시됩니다.

### 서로 다른 망에 있을 때

같은 와이파이면 그냥 붙습니다. **다른 망**이면 공유기가 직통 경로를 안 열어주는 경우가
많아 **TURN 중계**가 필요합니다. 기본값으로 무료 공개 중계가 켜져 있어 대개는 그냥
되지만, 남의 서버라 언제든 막힐 수 있고 게임 데이터가 제3자를 지나갑니다.

확실하게 하려면 coturn 을 직접 띄우고 설정에 주소를 넣으세요 — [`deploy/turn.md`](./deploy/turn.md).

### 안 붙을 때 뭘 보나

**설정 → 네트워크 점검** 은 상대가 없어도 혼자 돌릴 수 있습니다. 이 기기에서
어떤 주소를 얻을 수 있는지만 봅니다.

| 결과 | 뜻 | 할 일 |
|---|---|---|
| 중계 주소 있음 | 다른 망끼리도 붙습니다 | 없음 |
| 공인 주소만 있음 | STUN 은 되고 TURN 이 막힘 | 같은 망이면 대개 됨. 다른 망이면 coturn 필요 |
| 내 주소만 있음 | STUN 이 막힘 | 같은 망끼리만 가능 |
| `.local` 로 감춰짐 | 브라우저가 로컬 주소를 숨김 | 아래 **로컬 주소 공개** 를 두 기기 모두에서 |
| 아무것도 없음 | 네트워크가 완전히 막힘 | 서버 방식(`server/`)으로 가야 합니다 |

**두 기기에서 각각 돌려서 비교**하세요. 결과 밑의 `진단 결과 복사` 로 통째로 복사됩니다.

### 같은 와이파이인데 `.local` 로 막힐 때

점검 결과에 `내 주소 : <임의값>.local` 이 나오면 브라우저가 사생활 보호로 **로컬 IP 를
가짜 이름으로 감춘 것**입니다. 이 이름은 멀티캐스트 DNS 로 푸는데, 학교·회사·공용
와이파이 공유기는 멀티캐스트를 막는 일이 많아 **같은 망에 있어도 서로를 못 찾습니다.**

브라우저는 페이지에 **마이크·카메라 권한이 있으면 진짜 로컬 주소를 그대로 내보냅니다.**
그래서 **설정 → 로컬 주소 공개** 버튼이 권한만 한 번 받고 **마이크를 즉시 끕니다.**
소리를 읽지도, 보내지도, 저장하지도 않습니다 (`Rtc.exposeLocalIp`).

* **두 기기 모두에서** 눌러야 확실합니다.
* 이미 헤매고 있던 연결만 버리고 다시 겁니다. **잘 되고 있는 연결은 안 끊습니다.**
* 한 번 허용하면 다음부터는 브라우저가 기억하므로 다시 묻지 않습니다
  (버튼이 `로컬 주소 공개됨 (지난 번 허용)` 으로 바뀝니다).
* 물음창을 그냥 닫아서 답이 없으면 20초 뒤 실패로 끝납니다. 버튼이 멈추지 않습니다.

권한을 주기 싫다면 TURN 중계를 쓰면 됩니다 — 감춰진 주소끼리도 중계로는 붙습니다
([`deploy/turn.md`](./deploy/turn.md)).

### 호스트가 나가면

남은 사람 중 id 가 가장 작은 사람이 **1~2초 안에** 이어받습니다. 서버 캐시가 만료되기를
기다리지 않고, 호스트가 1.5초 넘게 조용하면(25Hz 로 보내오므로 확실합니다) 각자
스스로 판단해 같은 결론에 도달합니다.

접속 패킷에 점수·레벨·탱크·스탯을 함께 실어 보내므로 **호스트가 바뀌어도 진행 상황이
그대로 이어집니다.**

한 번 끊긴 걸 확인한 사람은 **시간이 지났다고 다시 후보로 보지 않습니다.** 서버는 그
사람을 25초까지 목록에 남겨두기 때문에, 타이머로 풀어주면 아직 목록에 있는 죽은
호스트를 다시 뽑아버립니다. 그러면 붙지 못해 또 죽었다고 표시하기를 반복하면서
세계를 계속 갈아엎습니다. 푸는 길은 둘뿐입니다 — 서버 목록에서 빠지거나, 직통이
실제로 다시 붙거나. (후자가 있어서 잠깐 끊긴 걸 잘못 짚어도 스스로 회복합니다.)

승계 중에 손님은 **세계를 새로 만들지 않고** 마지막 화면을 그대로 둔 채 새 호스트를
기다립니다(최대 6초). 예전에는 혼자 쓸 세계를 급히 만들었다가 1~2초 뒤 새 호스트에
붙으면서 그걸 또 버려, 화면이 두 번 순간이동했습니다. 새로 호스트가 된 사람만
자기 세계를 만들므로 도형 배치는 그때 한 번 달라집니다.

접속 패킷에는 **마지막 위치도** 실어 보냅니다. 안 보내면 새 호스트가 `findSpawn` 으로
아무 데나 자리를 잡아줘서, 호스트가 바뀔 때마다 화면이 통째로 순간이동합니다.
죽어 있었다면 위치 대신 `NaN` 을 보내고, 그때는 부활 자리를 새로 잡는 게 맞습니다.

### 죽고 살아날 때

부활한 탱크는 **새 엔티티 id 를 받습니다.** 같은 id 를 그대로 쓰면 손님 화면에서는
같은 탱크가 죽은 자리에서 부활 자리까지 지도를 가로질러 미끄러집니다(실측 8882 유닛,
경기장 너비의 40%). id 가 바뀌면 옛 탱크가 사라지고 새 탱크가 생긴 것으로 보입니다.

그래도 남는 경우를 대비해 스냅샷 쪽에도 그물을 하나 더 쳤습니다. 스냅샷 한 번 사이에
**700 유닛보다 멀리 뛴 것은 보간하지 않고** 그 자리에 놓습니다. 엔티티 id 는 16비트라
6만 번쯤 만들어지면 한 바퀴 돌아 겹칠 수 있는데, 그때도 날아가지 않습니다.

죽으면 **내 탱크도 실제로 죽습니다.** 예전에는 사망 화면만 띄우고 탱크는 살아 있어서
죽은 자리에 그대로 남아 계속 조종됐고, 부활할 때 호스트가 잡아준 자리로 화면이
튀었습니다. 호스트도 죽는 중인 탱크의 상태를 더 보내지 않습니다 — 보내면 손님 쪽이
그걸 받고 되살아나 버립니다.

참고: **가만히 서 있으면 떠다니는 도형에 부딪혀 죽습니다.** 원본과 같은 동작입니다.

---

## 1. 배포 방법

### 방법 A — 파일 2개만 붙여넣기 (권장)

`dist/appsscript/` 에 **합쳐 놓은 배포본**이 있습니다. `src/` 의 12개 파일을 하나씩
옮길 필요 없이 2개만 붙여넣으면 됩니다.

1. <https://script.google.com> 에서 **새 프로젝트** 생성
2. 기본으로 있는 `Code.gs` 내용을 지우고
   [`dist/appsscript/Code.gs`](./dist/appsscript/Code.gs) 를 통째로 붙여넣기
3. `파일 → +` → **HTML** 로 `index` 를 만들고 (이름에 `.html` 은 붙이지 않습니다)
   [`dist/appsscript/index.html`](./dist/appsscript/index.html) 를 통째로 붙여넣기
4. **배포 → 새 배포 → 유형: 웹 앱**
   * 실행 계정: **나**
   * 액세스 권한: **모든 사용자** ← 공용 방을 쓰려면 필수
5. 나온 `/exec` 주소를 아이패드/PC 브라우저로 엽니다.
   **이 주소를 받은 사람은 모두 같은 공용 방에 들어갑니다.** 방 이름을 정할 필요가 없습니다.

> 코드를 고친 뒤에는 **배포 → 배포 관리 → 편집(연필) → 버전: 새 버전 → 배포**를 해야
> 반영됩니다. 새 배포를 만들면 주소가 바뀌니 주의하세요.

배포본을 다시 만들려면:

```bash
python3 tools/build_appsscript.py
```

<details>
<summary>파일을 나눠서 넣고 싶다면 (clasp 로 관리할 때)</summary>

`src/` 의 파일을 이름 그대로 만들면 됩니다. HTML 파일은 확장자를 빼고 만듭니다.

| Apps Script 편집기 | 종류 | 원본 |
|---|---|---|
| `Code.gs` | 스크립트 | `src/Code.gs` |
| `index` | HTML | `src/index.html` |
| `styles` | HTML | `src/styles.html` |
| `js_data` | HTML | `src/js_data.html` |
| `js_core` | HTML | `src/js_core.html` |
| `js_client` | HTML | `src/js_client.html` |
| `js_rtc` | HTML | `src/js_rtc.html` |
| `js_net` | HTML | `src/js_net.html` |
| `js_ws` | HTML | `src/js_ws.html` |
| `js_world` | HTML | `src/js_world.html` |
| `js_render` | HTML | `src/js_render.html` |
| `js_main` | HTML | `src/js_main.html` |

</details>

### 방법 B — clasp

```bash
npm i -g @google/clasp
clasp login
clasp create --type webapp --title "Diep Arena" --rootDir src
cp .clasp.json.example .clasp.json   # scriptId 를 채워 넣습니다
clasp push
clasp deploy
```

---

## 2. 버전이 어긋나면 못 만납니다

**두 기기가 같은 주소를 열어도 화면이 다르면, 서로 다른 코드 버전을 보고 있는 것입니다.**
브라우저(특히 아이패드 사파리)가 옛 페이지를 캐시하기 때문입니다. 옛 버전은 방 이름부터
달라서 같은 방에 들어가지 못합니다.

시작 화면 아래쪽에 `버전 xxxxxxx` 가 찍힙니다. **두 기기에서 이 값이 같아야 합니다.**
다르면 게임 안에서도 `상대는 다른 버전입니다` 알림이 뜹니다.

캐시 지우는 법:

* **아이패드/아이폰** — 설정 → Safari → 방문 기록 및 웹 사이트 데이터 지우기
  (또는 주소창 새로고침을 길게 눌러 `캐시 지우고 새로고침`)
* **PC 크롬** — `Ctrl+Shift+R` (맥은 `Cmd+Shift+R`)

코드를 고쳤다면 **배포 → 배포 관리 → 편집(연필) → 버전: 새 버전 → 배포** 를 반드시
해야 합니다. 이걸 빼먹으면 `/exec` 주소는 계속 옛 코드를 내려줍니다.

---

## 3. 조작

| | PC | 아이패드 |
|---|---|---|
| 이동 | `W A S D` / 방향키 | 화면 **왼쪽** 드래그 |
| 조준·발사 | 마우스 + 좌클릭 / `Space` | 화면 **오른쪽** 드래그 |
| 드론 밀어내기 | 우클릭 / `Shift` | — |
| 자동 발사 | `E` | `AUTO FIRE` 버튼 |
| 자동 회전 | `C` | `AUTO SPIN` 버튼 |
| 스탯 찍기 | `1` ~ `8` | 좌하단 막대 탭 |
| 탱크 진화 | `Y U I O H J K L` | 좌상단 카드 탭 |

---

## 4. 실시간 서버 (VPS / Cloud Run)

`server/` 는 diepcustom 과 같은 **권위 서버**입니다. 25tps 로 모든 물리/피해/점수를
판정하고 클라이언트에는 화면에 보이는 것만 내려줍니다. 게임 페이지도 이 서버가 직접
주므로 Apps Script 없이 주소 하나로 끝납니다.

```bash
cd server && npm install
node index.js                 # http://localhost:8080
```

환경변수: `PORT`(8080) `BOTS`(8) `SHAPES`(1000) `MAX_PLAYERS`(50)

| 배포 방법 | 파일 |
|---|---|
| Docker | `Dockerfile` |
| VPS + systemd | `deploy/diep-arena.service` |
| VPS + HTTPS 자동 | `deploy/Caddyfile` |
| VPS + nginx | `deploy/nginx.conf` |
| TURN 중계 (다른 망끼리 P2P) | `deploy/turn.md` |
| **Cloud Run** | **`deploy/cloudrun.md`** |

> **방화벽이 구글 도메인만 허용한다면 Cloud Run 을 쓰세요.**
> 주소가 `*.run.app` 이라 구글 도메인이고 [WebSocket 을 기본 지원](https://cloud.google.com/run/docs/triggering/websockets)합니다.
> `--timeout 3600 --min-instances 1 --max-instances 1` 이 필수입니다 (이유는 `deploy/cloudrun.md`).

서버는 클라이언트와 **똑같은 시뮬레이션 코드**를 씁니다. `src/js_data.html`,
`js_core.html`, `js_world.html` 세 파일은 DOM 을 참조하지 않아 `server/shared.js` 가
`<script>` 태그만 벗겨 Node 에서 그대로 실행합니다. 물리/피해 공식이 갈라질 수 없습니다.

---

## 5. 공용 방

방은 **`public` 하나뿐**입니다 (`Code.gs` 의 `PUBLIC_ROOM`). 시작 화면에서
`공용 방 입장`을 누르면 바로 들어가고, 들어가기 전에 현재 접속 인원이 표시됩니다.
네트워크가 필요 없는 `혼자 연습하기`도 따로 있습니다.

* **봇** — 가장 먼저 들어온 사람이 호스트가 되어 봇을 굴리고, 그 상태를 나머지에게
  중계합니다. 호스트가 나가면 다음 사람이 이어받습니다. 인원이 적어도 경기장이
  비지 않습니다.
* **연결 실패 시** — 서버에 닿지 못하면 알림을 띄우고 봇을 채워 혼자라도 계속
  플레이할 수 있게 합니다.

---

## 6. Apps Script 폴링이 동작하는 원리

Apps Script 는 **WebSocket 서버를 띄울 수 없습니다.** 상주 프로세스가 없고 요청/응답만
가능하며 `google.script.run` 왕복은 보통 200~600ms 입니다. 그래서 다음 구조로
"체감 지연"을 최대한 줄였습니다.

**1) 요청 파이프라인** — 클라이언트가 요청 2개를 항상 물려두고, 응답이 오는 즉시 다음
요청을 보냅니다. 갱신 주기가 *폴링 간격*이 아니라 *RTT* 로만 결정됩니다.
한 번의 왕복이 **내 상태 업로드 + 남의 상태 다운로드**를 겸합니다.

**2) 내 것은 전부 로컬** — 내 탱크와 내가 쏜 탄환은 100% 브라우저에서 시뮬레이션합니다.
**내 조작 지연은 0** 입니다.

**3) 남의 탄환도 로컬 생성** — 상대 탱크는 위치·각도·발사여부만 받고, 탄환은 각
클라이언트가 똑같은 정의로 직접 만듭니다. 그래서 상대 탄환도 60fps 로 부드럽고
대역폭도 거의 안 듭니다.

**4) 도형은 시드 공유** — 공용 방에 시드가 하나 있고, 모든 클라이언트가 그 시드로 똑같은
도형 배치를 생성합니다. 파괴만 이벤트로 주고받습니다.

**5) 체력은 맞은 쪽이 판정** — 피격 판정을 맞은 클라이언트가 내리고 결과만 알립니다.
지연 때문에 생기는 판정 다툼이 없습니다.

**6) 서버는 잠금을 쓰지 않음** — `CacheService` 에 플레이어별 키로 저장하므로
`LockService` 경합이 없고 서버 처리 시간이 짧습니다.

### 한계

* 동시 실행 30개(배포 계정 기준)가 상한이라 **공용 방 최대 16명**으로 제한했습니다.
  (`Code.gs` 의 `MAX_MEMBERS`)
* 상대 움직임은 RTT 만큼(보통 0.2~0.6초) 늦게 보입니다. 예측 보정을 넣었지만
  빠른 근접전에서는 어긋남이 보일 수 있습니다.
* 하루 90분 런타임 제한은 **트리거 실행**에만 적용되고 웹앱 요청에는 해당하지 않습니다.
* 설정 → **멀티 전송**에서 `fetch` 를 고르면 `google.script.run` 보다 빠를 수 있습니다.
  환경에 따라 다르니 HUD 왼쪽 위의 `ms` 표시를 보고 고르세요.

---

## 7. 원본 데이터 출처

렌더링 수치는 전부 diepcustom 저장소에서 뽑았습니다. `tools/gen_data.py` 가 유일한 출처이고
`src/js_data.html` 은 그 결과물이라 직접 고치지 않습니다.

| 가져온 것 | 원본 파일 |
|---|---|
| 색상표 `ColorsHexCode` | `src/Const/Enums.ts` |
| 탱크·포신·탄환 정의 48종 | `src/Const/TankDefinitions.json` |
| 레벨 곡선 `levelToScoreTable`, `calculateStatCount`, FOV | `src/Const/Enums.ts`, `src/Native/Camera.ts` |
| 도형 체력·크기·점수 | `src/Entity/Shape/*.ts` |
| 도형 스폰 구역/확률, 개수 1000 | `src/Misc/ShapeManager.ts` |
| 경기장 22300 × 22300 | `src/Native/Arena.ts` |
| 부가장치(스매셔/스파이크/랜드마인/런처/프로나운스드) | `src/Entity/Tank/Addons.ts` |
| 오토터렛 | `src/Entity/Tank/AutoTurret.ts` |
| 트랩 런처 | `src/Entity/Tank/BarrelAddons.ts` |
| 로켓/스키머/미니언 내장 포신 | `src/Entity/Tank/Projectile/*.ts` |
| 물리 (마찰 0.9, `maintainVelocity`) | `src/Entity/Object.ts` |
| 피해 계산 `applyCollision` | `src/Entity/Live.ts` |
| 탱크 스탯 공식 | `src/Entity/Tank/TankBody.ts` |
| 발사 사이클 `ShootCycle` | `src/Entity/Tank/Barrel.ts` |

diepcustom 저장소에는 **렌더러가 없습니다.** `client/loader.js` 가 `static.diep.io` 에서
diep.io 의 비공개 WASM 빌드를 받아 패치하는 방식이기 때문입니다. 그래서 "무엇을 어떤
크기로 그릴지"는 위 데이터를 그대로 쓰고, 저장소에 없는 값(배경색, 사다리꼴 기울기 등)만
diep.io 실제 화면에 맞췄습니다. 해당 부분은 `src/js_render.html` 상단에 표시해 두었습니다.

데이터를 다시 뽑으려면:

```bash
git clone --depth 1 https://github.com/ABCxFF/diepcustom /tmp/diepcustom
python3 tools/gen_data.py /tmp/diepcustom > src/js_data.html
```

---

## 8. 개발

```bash
# Apps Script 붙여넣기용 2파일 배포본
python3 tools/build_appsscript.py

# Apps Script 없이 브라우저에서 바로 테스트할 단일 파일
python3 tools/build_standalone.py > dist/game.html
# dist/game.html 을 브라우저로 열면 됩니다.
# 공용 방은 '이 브라우저 안에서만' 전송으로 동작하므로 탭 두 개를 띄우면 시험됩니다.

# 문법 검사
./tools/check_js.sh src/js_*.html

# 자동 테스트
npm i playwright
node tools/test.mjs       # 원본 수치 검증 · 탱크 48종 시뮬 · Apps Script 동기화
node tools/test_rtc.mjs   # WebRTC 브라우저 직통
node tools/test_ws.mjs    # WebSocket 권위 서버 (서버를 띄워서 검증)
node tools/test_mdns.mjs  # .local 가림 회피 (mDNS 를 켠 채로 검증)
node tools/test_handover.mjs  # 호스트 승계 안정성 (25초 넘게 지켜본다)
```

### 파일 구성

```
src/
  Code.gs         Apps Script 서버 - doGet, 공용 방 중계(sync), 인원 조회, 최고점수
  index.html      화면 구조 + 다른 파일 include
  styles.html     HUD (diep 배치: 좌상단 진화 / 우상단 순위 / 좌하단 스탯 / 하단 점수 / 우하단 미니맵)
  js_data.html    [생성물][공유] 원본에서 뽑은 색·탱크·도형·부가장치 데이터
  js_core.html    [공유] 수학, 시드 난수, 공간분할, 상수  (DOM 참조 금지)
  js_world.html   [공유] 시뮬레이션 - 원본 물리/피해/발사/드론/봇  (DOM 참조 금지)
  js_client.html  입력, 화면 비율, 카메라
  js_rtc.html     WebRTC 브라우저 직통 - 연결 협상, 호스트/손님 역할 배선
  js_host.html    호스트 모드 - 브라우저가 server/room.js 와 같은 일을 한다
  js_net.html     Apps Script 폴링 - 파이프라인 동기화, 직렬화, 전송 방식 3종
  js_ws.html      WebSocket 실시간 모드 - 스냅샷 보간, 내 탱크 예측
  js_render.html  렌더러
  js_main.html    부팅, 게임 루프, HUD

  [공유] 표시된 세 파일은 브라우저와 Node 서버가 함께 씁니다.

server/
  index.js        HTTP + WebSocket, 게임 페이지 서빙
  room.js         방 = World 하나를 25tps 로 돌린다
  protocol.js     바이너리 프로토콜
  shared.js       src/ 의 공유 파일을 Node 로 로드
  client.js       src/ 를 단일 HTML 로 합쳐서 서빙
deploy/           systemd / Caddy / nginx / Cloud Run
tools/
  gen_data.py          diepcustom -> js_data.html
  build_appsscript.py  src/ -> dist/appsscript/ (붙여넣기용 2파일)
  build_standalone.py  src/ -> 단일 HTML (인라이너는 위와 공유)
  check_js.sh          문법 검사
  test.mjs             Apps Script 폴링 테스트
  test_rtc.mjs         WebRTC 직통 테스트
  test_ws.mjs          WebSocket 서버 테스트
  test_mdns.mjs        .local 가림 회피 테스트
  test_handover.mjs    호스트 승계 안정성 테스트
```

---

## 9. 라이선스

원본 [ABCxFF/diepcustom](https://github.com/ABCxFF/diepcustom) 이 **AGPL-3.0** 이고
이 프로젝트는 그 데이터와 공식을 옮겨 만든 파생물이므로 동일하게 **AGPL-3.0** 을 따릅니다.
전문은 [LICENSE](./LICENSE) 를 보세요.

diep.io 는 Matheus Valadares 의 상표입니다. 이 프로젝트는 비공식 팬 구현이며
diep.io 의 코드나 에셋을 포함하지 않습니다.
