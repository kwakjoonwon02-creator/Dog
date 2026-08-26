/**
 * WebRTC 브라우저 직통 연결 테스트.
 * 시그널링은 LocalTransport(같은 브라우저의 localStorage)로 흉내낸다.
 * 실제 배포에서는 Apps Script 가 같은 역할을 한다.
 */
import { chromium } from 'playwright';

let failed = 0;
const ok = (n, c, x) => { console.log((c ? '  PASS ' : '  FAIL ') + n + (x !== undefined ? '  ' + JSON.stringify(x) : '')); if (!c) failed++; };

const browser = await chromium.launch({
  executablePath: '/opt/pw-browsers/chromium',
  // 테스트 환경에서 mDNS 후보 대신 실제 로컬 IP 를 쓰게 한다
  args: ['--disable-features=WebRtcHideLocalIpsWithMdns']
});
const ctx = await browser.newContext({ viewport: { width: 900, height: 700 } });
const errs = [];
const mk = async (name) => {
  const p = await ctx.newPage();
  p.on('pageerror', e => errs.push(name + ': ' + e.message));
  p.on('console', m => { if (m.type() === 'error') errs.push(name + ' C: ' + m.text()); });
  await p.goto('file://' + process.cwd() + '/dist/game.html');
  await p.waitForTimeout(300);
  /* Apps Script 실제 왕복(400~1500ms)을 흉내낸다. 예전 시그널링은 여기서 실패했다. */
  await p.evaluate(() => {
    LocalTransport.latency = 600;   // Apps Script 실제 왕복을 흉내낸다
    Settings.useTurn = false;       // 이 환경에는 바깥 인터넷이 없다
  });
  await p.fill('#nameInput', name);
  await p.selectOption('#botSel', '0');
  await p.click('#playBtn');
  return p;
};

const a = await mk('RTCA'); await a.waitForTimeout(700);
const b = await mk('RTCB');

console.log('WebRTC 직통');
ok('WebRTC 지원', await a.evaluate(() => Rtc.supported));

// 연결이 성립할 때까지 최대 15초 기다린다
let state = null;
for (let i = 0; i < 30; i++) {
  await a.waitForTimeout(500);
  state = await a.evaluate(() => ({ open: Rtc.open, trying: Rtc.trying, failed: Rtc.failed,
    links: Object.keys(Rtc.links).length }));
  if (state.open > 0) break;
}
ok('직통 연결 성립', state.open === 1, state);

const both = await Promise.all([
  a.evaluate(() => ({ open: Rtc.open, rtt: Math.round(Rtc.bestRtt), minGap: Net.minGap })),
  b.evaluate(() => ({ open: Rtc.open, rtt: Math.round(Rtc.bestRtt), minGap: Net.minGap }))
]);
ok('양쪽 모두 직통', both[0].open === 1 && both[1].open === 1, both);
ok('직통 지연이 Apps Script 보다 훨씬 낮음 (<60ms)', both[0].rtt < 60, both[0].rtt);

// 역할 분담 - 한 명이 호스트, 나머지는 손님
let roles = null;
for (let i = 0; i < 30; i++) {
  await a.waitForTimeout(400);
  roles = await Promise.all([
    a.evaluate(() => ({ host: Host.active, guest: Ws.viaRtc, online: Game.online,
                        clients: Object.keys(Host.clients).length })),
    b.evaluate(() => ({ host: Host.active, guest: Ws.viaRtc, online: Game.online,
                        clients: Object.keys(Host.clients).length }))
  ]);
  if ((roles[0].host && roles[1].guest) || (roles[1].host && roles[0].guest)) break;
}
const hostIdx = roles[0].host ? 0 : 1;
const H = [a, b][hostIdx], G = [a, b][1 - hostIdx];
ok('한 명만 호스트', roles[0].host !== roles[1].host, roles);
ok('손님은 호스트 판정 모드', roles[1 - hostIdx].guest && roles[1 - hostIdx].online, roles[1 - hostIdx]);
ok('호스트가 손님을 받음', roles[hostIdx].clients === 1, roles[hostIdx].clients);

// 손님이 스냅샷으로 세계를 받는가
let gs = null;
for (let i = 0; i < 20; i++) {
  await G.waitForTimeout(300);
  gs = await G.evaluate(() => ({ ents: Snap.map.size, shapes: World.shapes.length,
                                 tanks: World.tanks.length, ping: Ws.ping }));
  if (gs.ents > 0) break;
}
ok('손님이 스냅샷을 받음', gs.ents > 0, gs);
ok('손님 핑이 직통 수준 (<60ms)', gs.ping < 60, gs.ping);

// 손님 입력 -> 호스트가 판정 -> 손님이 그 결과를 봄
const before = await G.evaluate(() => Math.round(World.player.x));
await G.keyboard.down('KeyD');
await G.waitForTimeout(2000);
await G.keyboard.up('KeyD');
await G.waitForTimeout(500);
const after = await G.evaluate(() => ({
  x: Math.round(World.player.x),
  corr: Math.round(Math.hypot(World.player.corrX, World.player.corrY))
}));
ok('손님 입력이 호스트에 반영되어 이동', after.x - before > 300, after.x - before);
ok('손님 예측이 호스트와 거의 일치 (<40)', after.corr < 40, after.corr);

// 손님이 쏜 탄환은 호스트가 만들어 내려준다 (각자 만들지 않는다)
await G.evaluate(() => { Input.autoFire = true; });
await G.waitForTimeout(1500);
const shots = await G.evaluate(() =>
  World.projs.filter(p => p.isNet).length);
ok('탄환이 호스트에서 내려옴', shots > 0, shots);

/* 호스트가 사라지면 즉시 다음 사람이 이어받는가 */
await G.evaluate(() => { Input.autoFire = false; });   // 점수가 더 오르지 않게
await G.waitForTimeout(400);
await H.evaluate(() => {
  const g = World.tanks.find(t => !t.isPlayer && !t.isBot);
  if (g) g.scoreVal = 4321;                 // 손님에게 점수를 준다
});
await G.waitForTimeout(700);
const scoreBefore = await G.evaluate(() => World.player.scoreVal);
ok('손님 점수가 호스트에서 내려옴', scoreBefore >= 4321, scoreBefore);

const t0 = Date.now();
await H.close();                            // 호스트가 사라진다
let taken = null, tookMs = 0;
for (let i = 0; i < 40; i++) {
  await G.waitForTimeout(200);
  taken = await G.evaluate(() => ({
    host: Host.active, online: Game.online, isHost: Net.isHost,
    score: World.player.scoreVal, alive: World.player.alive,
    shapes: World.shapes.length
  }));
  if (taken.host) { tookMs = Date.now() - t0; break; }
}
ok('호스트 이탈 후 즉시 승계 (<3초)', taken.host && tookMs < 3000, { tookMs, ...taken });
ok('승계해도 점수가 유지됨', taken.score >= 4321, [scoreBefore, taken.score]);
ok('승계 후 세계가 복구됨', taken.shapes > 0, taken.shapes);

await browser.close();
console.log(failed ? `\n실패 ${failed}건` : '\n전부 통과');
process.exit(failed ? 1 : 0);

/* 아래는 호스트 승계 테스트 전에 끝난다 */
/* 한쪽에서만 끊겼을 때 양쪽이 같이 다시 붙는가 (예전에는 여기서 영구히 꼬였다) */
await H.evaluate(() => { for (const k in Rtc.links) Rtc.drop(k, true); });
let back = null;
for (let i = 0; i < 40; i++) {
  await a.waitForTimeout(500);
  back = await Promise.all([H.evaluate(() => Rtc.open), G.evaluate(() => Rtc.open)]);
  if (back[0] === 1 && back[1] === 1) break;
}
ok('한쪽만 끊겨도 양쪽이 다시 붙음', back[0] === 1 && back[1] === 1, back);
const gens = await Promise.all([
  H.evaluate(() => Object.values(Rtc.links).map(l => l.gen)),
  G.evaluate(() => Object.values(Rtc.links).map(l => l.gen))
]);
ok('양쪽 협상 세대가 일치', JSON.stringify(gens[0]) === JSON.stringify(gens[1]), gens);

/* 진단 리포트 */
const rep = await H.evaluate(() => Rtc.report());
ok('진단 리포트 생성', rep.includes('직통 연결') && rep.includes('--- 해석 ---'));
ok('진단이 정상으로 판정', rep.includes('정상입니다'), rep.split('--- 해석 ---')[1].trim().slice(0, 60));
console.log('\n--- 진단 리포트 예시 ---\n' + rep.split('\n').slice(0, 14).join('\n'));

ok('브라우저 오류 없음', errs.length === 0, errs.slice(0, 4));
await browser.close();
console.log(failed ? `\n실패 ${failed}건` : '\n전부 통과');
process.exit(failed ? 1 : 0);
