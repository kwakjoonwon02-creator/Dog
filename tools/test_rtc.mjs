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
  await p.evaluate(() => { LocalTransport.latency = 600; });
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

// A 가 움직이면 B 가 직통으로 즉시 본다
await a.evaluate(() => { World.player.x = 0; World.player.y = 0; });
await a.waitForTimeout(600);
await a.keyboard.down('KeyD');
await a.waitForTimeout(1500);
await a.keyboard.up('KeyD');

/* 직통 갱신이 반영될 때까지 잠깐 확인한다 */
let seen = null;
for (let i = 0; i < 12; i++) {
  await a.waitForTimeout(250);
  seen = await Promise.all([
    a.evaluate(() => Math.round(World.player.x)),
    b.evaluate(() => {
      const r = World.tanks.filter(t => t.isRemote);
      return r.length ? Math.round(r[0].x) : null;
    })
  ]);
  if (seen[1] !== null && Math.abs(seen[0] - seen[1]) < 20) break;
}
/* 직통은 예측을 안 쓰므로 보이는 위치가 실제와 거의 같아야 한다 */
ok('상대 위치가 실제와 일치 (오차 <20)',
   seen[1] !== null && Math.abs(seen[0] - seen[1]) < 20, seen);

// 직통이 붙으면 Apps Script 폴링이 느려져야 한다 (할당량 절약)
ok('직통 성립 후 Apps Script 요청 간격이 늘어남', both[0].minGap > 500, both[0].minGap);

/* 한쪽에서만 끊겼을 때 양쪽이 같이 다시 붙는가 (예전에는 여기서 영구히 꼬였다) */
await a.evaluate(() => {
  for (const k in Rtc.links) Rtc.drop(k, true);
});
let back = null;
for (let i = 0; i < 40; i++) {
  await a.waitForTimeout(500);
  back = await Promise.all([
    a.evaluate(() => Rtc.open),
    b.evaluate(() => Rtc.open)
  ]);
  if (back[0] === 1 && back[1] === 1) break;
}
ok('한쪽만 끊겨도 양쪽이 다시 붙음', back[0] === 1 && back[1] === 1, back);
const gens = await Promise.all([
  a.evaluate(() => Object.values(Rtc.links).map(l => l.gen)),
  b.evaluate(() => Object.values(Rtc.links).map(l => l.gen))
]);
ok('양쪽 협상 세대가 일치', JSON.stringify(gens[0]) === JSON.stringify(gens[1]), gens);

/* 진단 리포트 */
const rep = await a.evaluate(() => Rtc.report());
ok('진단 리포트 생성', rep.includes('직통 연결') && rep.includes('--- 해석 ---'));
ok('진단이 정상으로 판정', rep.includes('정상입니다'), rep.split('--- 해석 ---')[1].trim().slice(0, 60));
console.log('\n--- 진단 리포트 예시 ---\n' + rep.split('\n').slice(0, 14).join('\n'));

ok('브라우저 오류 없음', errs.length === 0, errs.slice(0, 4));
await browser.close();
console.log(failed ? `\n실패 ${failed}건` : '\n전부 통과');
process.exit(failed ? 1 : 0);
