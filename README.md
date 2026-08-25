# Diep Arena — Google Apps Script 단독 구동

[ABCxFF/diepcustom](https://github.com/ABCxFF/diepcustom) 의 게임 데이터를 그대로 옮겨
**Google Apps Script 웹앱 하나로 돌아가는** diep.io 스타일 탱크 게임입니다.
멀티플레이도 Apps Script 만으로 동작합니다.

* 탱크 48종 · 부가장치 · 도형 · 봇 · 스탯/진화 트리
* 아이패드 4:3 비율 고정 + 터치 조작
* **공용 방 1개** — 배포한 주소를 연 사람은 모두 같은 경기장에 들어갑니다

---

## 1. 배포 방법

### 방법 A — 편집기에 붙여넣기 (권장)

1. <https://script.google.com> 에서 **새 프로젝트** 생성
2. 아래 파일들을 그대로 만들어 넣습니다. **이름이 정확해야 합니다.**

   | Apps Script 편집기에서 만들 파일 | 종류 | 내용을 가져올 곳 |
   |---|---|---|
   | `Code.gs` | 스크립트 | `src/Code.gs` |
   | `index` | HTML | `src/index.html` |
   | `styles` | HTML | `src/styles.html` |
   | `js_data` | HTML | `src/js_data.html` |
   | `js_engine` | HTML | `src/js_engine.html` |
   | `js_net` | HTML | `src/js_net.html` |
   | `js_world` | HTML | `src/js_world.html` |
   | `js_render` | HTML | `src/js_render.html` |
   | `js_main` | HTML | `src/js_main.html` |

   > HTML 파일은 `파일 → +` → **HTML** 로 만들고, 이름에 `.html` 은 붙이지 않습니다.
   > (편집기가 자동으로 붙입니다)

3. **배포 → 새 배포 → 유형: 웹 앱**
   * 실행 계정: **나**
   * 액세스 권한: **모든 사용자** ← 공용 방을 쓰려면 필수
4. 나온 `/exec` 주소를 아이패드/PC 브라우저로 엽니다.
   **이 주소를 받은 사람은 모두 같은 공용 방에 들어갑니다.** 방 이름을 정할 필요가 없습니다.

> 코드를 고친 뒤에는 **배포 → 배포 관리 → 편집(연필) → 버전: 새 버전 → 배포**를 해야
> 반영됩니다. 새 배포를 만들면 주소가 바뀌니 주의하세요.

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

## 2. 조작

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

## 3. 공용 방

방은 **`public` 하나뿐**입니다 (`Code.gs` 의 `PUBLIC_ROOM`). 시작 화면에서
`공용 방 입장`을 누르면 바로 들어가고, 들어가기 전에 현재 접속 인원이 표시됩니다.
네트워크가 필요 없는 `혼자 연습하기`도 따로 있습니다.

* **봇** — 가장 먼저 들어온 사람이 호스트가 되어 봇을 굴리고, 그 상태를 나머지에게
  중계합니다. 호스트가 나가면 다음 사람이 이어받습니다. 인원이 적어도 경기장이
  비지 않습니다.
* **연결 실패 시** — 서버에 닿지 못하면 알림을 띄우고 봇을 채워 혼자라도 계속
  플레이할 수 있게 합니다.

---

## 4. 멀티플레이가 동작하는 원리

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

## 5. 원본 데이터 출처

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

## 6. 개발

```bash
# Apps Script 없이 브라우저에서 바로 테스트할 단일 파일 만들기
python3 tools/build_standalone.py > dist/game.html
# dist/game.html 을 브라우저로 열면 됩니다.
# 공용 방은 '이 브라우저 안에서만' 전송으로 동작하므로 탭 두 개를 띄우면 시험됩니다.

# 문법 검사
./tools/check_js.sh src/js_*.html

# 자동 테스트 (원본 수치 검증 · 탱크 48종 시뮬 · 멀티 동기화)
npm i playwright
node tools/test.mjs
```

### 파일 구성

```
src/
  Code.gs         Apps Script 서버 - doGet, 공용 방 중계(sync), 인원 조회, 최고점수
  index.html      화면 구조 + 다른 파일 include
  styles.html     HUD (diep 배치: 좌상단 진화 / 우상단 순위 / 좌하단 스탯 / 하단 점수 / 우하단 미니맵)
  js_data.html    [생성물] 원본에서 뽑은 색·탱크·도형·부가장치 데이터
  js_engine.html  수학, 시드 난수, 공간분할, 입력, 화면 비율, 카메라
  js_net.html     공용 방 - 파이프라인 동기화, 직렬화, 전송 방식 3종
  js_world.html   시뮬레이션 - 원본 물리/피해/발사/드론/봇
  js_render.html  렌더러
  js_main.html    부팅, 게임 루프, HUD
tools/
  gen_data.py          diepcustom -> js_data.html
  build_standalone.py  Apps Script 템플릿 -> 단일 HTML
  check_js.sh          문법 검사
  test.mjs             자동 테스트
```

---

## 7. 라이선스

원본 [ABCxFF/diepcustom](https://github.com/ABCxFF/diepcustom) 이 **AGPL-3.0** 이고
이 프로젝트는 그 데이터와 공식을 옮겨 만든 파생물이므로 동일하게 **AGPL-3.0** 을 따릅니다.
전문은 [LICENSE](./LICENSE) 를 보세요.

diep.io 는 Matheus Valadares 의 상표입니다. 이 프로젝트는 비공식 팬 구현이며
diep.io 의 코드나 에셋을 포함하지 않습니다.
