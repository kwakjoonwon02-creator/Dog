/**
 * Diep Arena - Google Apps Script Web App
 *
 * 게임 시뮬레이션은 전부 클라이언트에서 돌아간다.
 * 서버가 하는 일은 딱 두 가지다.
 *   1) doGet  - 최초 1회 HTML 전달
 *   2) sync   - 방 안의 플레이어 상태를 주고받는 중계 (한 번의 왕복으로 업로드+다운로드)
 *
 * Apps Script 는 WebSocket 서버를 띄울 수 없으므로 실시간성은 다음으로 확보한다.
 *   - 클라이언트가 요청 2개를 항상 물려두고(pipelined) 응답 즉시 다음 요청을 쏜다
 *     => 갱신 주기가 폴링 간격이 아니라 RTT 에 의해서만 결정된다
 *   - 플레이어별로 캐시 키를 나눠 LockService 경합을 없애 서버 처리 시간을 최소화
 *   - 내 탱크/내 탄환은 클라이언트가 100% 로컬 시뮬레이션 (입력 지연 0)
 *
 * 참고: 하루 90분 런타임 제한은 "트리거 실행" 대상이며 웹앱 요청에는 적용되지 않는다.
 *       실질 제약은 동시 실행 30개 / 실행당 6분이다.
 */

var PUBLIC_ROOM = 'public';   // 공용 방 하나만 쓴다
var ROOM_TTL = 25;        // 플레이어 상태 캐시 수명(초)
var MEMBER_TTL = 90;      // 방 참가자 목록 수명(초)
var SEED_TTL = 21600;     // 방 시드 수명(초, 캐시 최대치 6시간)
var MAX_MEMBERS = 12;     // 롱폴링이 동시 실행 슬롯을 잡으므로 인원을 낮춘다

/* 롱폴링 - 새 소식이 생길 때까지 응답을 붙잡아 둔다.
   Apps Script 는 스트리밍(SSE)을 못 하지만 요청을 붙잡는 것은 된다.
   ContentService 가 응답을 버퍼링하므로 이게 유일한 서버 푸시 수단이다. */
var PRESENCE_MS = 4000;   // 이 시간 넘게 소식 없으면 나간 것으로 본다(호스트 승계를 빠르게)
var HOLD_MAX = 5000;      // 한 요청을 붙잡아 둘 최대 시간(ms)
var HOLD_STEP = 30;       // 캐시를 다시 확인하는 간격(ms)
var MEMBER_RECHECK = 8;   // 몇 번마다 참가자 목록을 다시 읽을지
var SCORE_KEY = 'diep_arena_highscores_v1';
var SCORE_LIMIT = 10;

/* ------------------------------------------------------------ 웹앱 */

function doGet(e) {
  var t = HtmlService.createTemplateFromFile('index');
  // 닉네임에 </script> 가 들어가도 페이지가 깨지지 않도록 '<' 를 이스케이프한다
  t.bootScores = JSON.stringify(readScores_()).replace(/</g, '\\u003c');
  t.execUrl = webAppUrl_();
  // addMetaTag 는 viewport / mobile-web-app-capable / apple-mobile-web-app-capable /
  // google-site-verification 네 가지만 허용한다. 다른 이름을 넣으면 예외가 난다.
  return t.evaluate()
    .setTitle('Diep Arena')
    .addMetaTag('viewport',
      'width=device-width, initial-scale=1.0, maximum-scale=1.0, minimum-scale=1.0, ' +
      'user-scalable=no, viewport-fit=cover')
    .addMetaTag('mobile-web-app-capable', 'yes')
    .addMetaTag('apple-mobile-web-app-capable', 'yes')
    .setXFrameOptionsMode(HtmlService.XFrameOptionsMode.ALLOWALL);
}

/** 아직 웹앱으로 배포하지 않았으면 getUrl() 이 실패할 수 있다. */
function webAppUrl_() {
  try {
    return ScriptApp.getService().getUrl() || '';
  } catch (err) {
    return '';
  }
}

/** fetch 전송 방식용 엔드포인트. google.script.run 보다 빠를 때가 있다. */
function doPost(e) {
  var out;
  try {
    var body = JSON.parse(e.postData.contents);
    out = (body.fn === 'sync') ? sync(body.arg)
        : (body.fn === 'submitScore') ? submitScore(body.arg)
        : (body.fn === 'getScores') ? getScores()
        : (body.fn === 'getRoomInfo') ? getRoomInfo()
        : { error: 'unknown fn' };
  } catch (err) {
    out = { error: String(err) };
  }
  return ContentService.createTextOutput(JSON.stringify(out))
    .setMimeType(ContentService.MimeType.JSON);
}

function include(name) {
  return HtmlService.createHtmlOutputFromFile(name).getContent();
}

/* ------------------------------------------------------- 멀티 중계 */

/**
 * 방 동기화. 내 상태를 올리고 방 안 모두의 상태를 받아온다.
 * @param {Object} p {r:방이름, i:내ID, s:내상태배열, e:이벤트목록, n:닉네임}
 * @return {Object} {t:서버시각, seed:방시드, p:[상태...], host:호스트ID}
 */
function sync(p) {
  if (!p || !p.r || !p.i) return { error: 'bad request' };
  var cache = CacheService.getScriptCache();
  var room = sanitize_(p.r);
  var id = sanitize_(p.i);
  var now = Date.now();

  /* 1. 내 상태 기록 (플레이어마다 키가 달라 잠금이 필요 없다) */
  cache.put(pkey_(room, id),
    JSON.stringify({ t: now, s: p.s, e: p.e || [], b: p.b, g: p.g || [], v: p.v || '' }), ROOM_TTL);

  /* 2. 참가자 목록 - 내가 빠져 있으면 넣는다 (경합이 나도 다음 요청에 복구됨) */
  var mkey = 'M|' + room;
  var raw = cache.get(mkey);
  var members = raw ? raw.split(',') : [];
  if (members.indexOf(id) < 0) {
    if (members.length >= MAX_MEMBERS) return { error: 'room full', full: true };
    members.push(id);
    cache.put(mkey, members.join(','), MEMBER_TTL);
  } else if (Math.random() < 0.1) {
    cache.put(mkey, members.join(','), MEMBER_TTL);   // 가끔 수명 연장
  }

  /* 3. 방 시드 - 모든 클라이언트가 같은 도형 배치를 만들기 위해 필요 */
  var seed = roomSeed_(cache, room);

  /* 4. 롱폴링 - since 보다 새로운 소식이 생기면 즉시 반환한다.
        hold 가 0 이면(업로드 전용 채널) 곧바로 돌려준다. */
  var hold = Math.max(0, Math.min(Number(p.h) || 0, HOLD_MAX));
  var since = Number(p.since) || 0;
  var deadline = now + hold;
  var out = collect_(cache, room, id, members, since);
  var spins = 0;

  while (!out.fresh && Date.now() < deadline) {
    Utilities.sleep(HOLD_STEP);
    spins++;
    if (spins % MEMBER_RECHECK === 0) {
      var raw2 = cache.get(mkey);
      if (raw2) members = raw2.split(',');
    }
    out = collect_(cache, room, id, members, since);
  }

  /* 죽은 참가자를 목록에서 정리 */
  if (out.live.length !== members.length) cache.put(mkey, out.live.join(','), MEMBER_TTL);
  out.live.sort();

  return {
    t: Date.now(), seed: seed, p: out.players,
    host: out.live[0] || id, n: out.live.length,
    held: spins * HOLD_STEP,
    mem: out.live,          // 진단용 - 서버가 보고 있는 참가자 목록
    me: id                  // 서버가 인식한 내 id (sanitize 결과)
  };
}

/** 방 안 모두의 상태를 모으고, since 이후 갱신이 있었는지 알려준다. */
function collect_(cache, room, id, members, since) {
  var keys = [], i;
  for (i = 0; i < members.length; i++) {
    if (members[i]) keys.push(pkey_(room, members[i]));
  }
  var all = keys.length ? cache.getAll(keys) : {};
  var players = [], live = [], fresh = false;
  var now = Date.now();
  for (i = 0; i < members.length; i++) {
    if (!members[i]) continue;
    var v = all[pkey_(room, members[i])];
    if (!v) continue;                        // 만료됨 = 나간 것으로 본다
    var d0;
    try { d0 = JSON.parse(v); } catch (err) { continue; }
    if (now - d0.t > PRESENCE_MS) continue;  // 소식이 끊긴 지 오래됨 = 나간 것으로 본다
    live.push(members[i]);
    if (members[i] === id) continue;          // 내 상태는 돌려받을 필요 없음
    if (d0.t > since) fresh = true;
    players.push({ i: members[i], t: d0.t, s: d0.s, e: d0.e, b: d0.b, g: d0.g, v: d0.v });
  }
  /* 혼자면 기다릴 이유가 없다 */
  if (live.length <= 1) fresh = true;
  return { players: players, live: live, fresh: fresh };
}

function roomSeed_(cache, room) {
  var skey = 'S|' + room;
  var seed = cache.get(skey);
  if (seed) return Number(seed);
  var lock = LockService.getScriptLock();
  if (lock.tryLock(1500)) {
    try {
      seed = cache.get(skey);
      if (!seed) {
        seed = String((Math.random() * 0x7FFFFFFF) | 0);
        cache.put(skey, seed, SEED_TTL);
      }
    } finally {
      lock.releaseLock();
    }
  }
  return Number(seed || 1);
}

function pkey_(room, id) { return 'P|' + room + '|' + id; }

/** 메뉴에서 공용 방 접속 인원만 가볍게 조회한다. */
function getRoomInfo() {
  try {
    var cache = CacheService.getScriptCache();
    var raw = cache.get('M|' + PUBLIC_ROOM);
    var members = raw ? raw.split(',') : [];
    var keys = [], i;
    for (i = 0; i < members.length; i++) {
      if (members[i]) keys.push(pkey_(PUBLIC_ROOM, members[i]));
    }
    if (!keys.length) return { room: PUBLIC_ROOM, n: 0, max: MAX_MEMBERS };
    var all = cache.getAll(keys);
    var n = 0;
    for (i = 0; i < keys.length; i++) if (all[keys[i]]) n++;
    return { room: PUBLIC_ROOM, n: n, max: MAX_MEMBERS };
  } catch (err) {
    return { room: PUBLIC_ROOM, n: 0, max: MAX_MEMBERS };
  }
}

function sanitize_(s) {
  return String(s).replace(/[^A-Za-z0-9_\-가-힣]/g, '').slice(0, 24) || 'x';
}

/* ------------------------------------------------------- 최고 점수 */

function submitScore(entry) {
  if (!entry || typeof entry !== 'object') return readScores_();
  var row = {
    name: String(entry.name || 'unnamed').slice(0, 16),
    score: Math.max(0, Math.floor(Number(entry.score) || 0)),
    level: Math.max(1, Math.min(45, Math.floor(Number(entry.level) || 1))),
    tank: String(entry.tank || 'Tank').slice(0, 24),
    at: new Date().toISOString().slice(0, 10)
  };
  var lock = LockService.getScriptLock();
  try { lock.waitLock(5000); } catch (err) { return readScores_(); }
  try {
    var list = readScores_();
    list.push(row);
    list.sort(function (a, b) { return b.score - a.score; });
    list = list.slice(0, SCORE_LIMIT);
    PropertiesService.getScriptProperties().setProperty(SCORE_KEY, JSON.stringify(list));
    return list;
  } finally {
    lock.releaseLock();
  }
}

function getScores() { return readScores_(); }

function readScores_() {
  try {
    var raw = PropertiesService.getScriptProperties().getProperty(SCORE_KEY);
    if (!raw) return [];
    var list = JSON.parse(raw);
    return Array.isArray(list) ? list : [];
  } catch (err) {
    return [];
  }
}
