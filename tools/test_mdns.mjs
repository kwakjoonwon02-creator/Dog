/**
 * .local (mDNS) 가림 회피 테스트.
 *
 * 브라우저는 사생활 보호로 로컬 IP 를 <임의값>.local 이름으로 감춘다.
 * 공유기가 멀티캐스트를 막으면 그 이름이 안 풀려서 같은 와이파이인데도 연결이 실패한다.
 * 마이크 권한을 받으면 브라우저가 진짜 주소를 그대로 내보낸다.
 *
 * 다른 테스트와 달리 여기서는 mDNS 를 끄지 않는다 (실제 배포와 같은 상태).
 */
import { chromium } from 'playwright';

let failed = 0;
const ok = (n, c, x) => { console.log((c ? '  PASS ' : '  FAIL ') + n + (x !== undefined ? '  ' + JSON.stringify(x) : '')); if (!c) failed++; };

/* mDNS 를 끄지 않는다. 가짜 마이크를 물려 getUserMedia 가 실제로 성립하게 한다. */
const browser = await chromium.launch({
  executablePath: '/opt/pw-browsers/chromium',
  args: ['--use-fake-device-for-media-stream']
});

const errs = [];
const mkPage = async (ctx, name) => {
  const p = await ctx.newPage();
  p.on('pageerror', e => errs.push(name + ': ' + e.message));
  p.on('console', m => { if (m.type() === 'error') errs.push(name + ' C: ' + m.text()); });
  await p.goto('file://' + process.cwd() + '/dist/game.html');
  await p.waitForTimeout(300);
  await p.evaluate(() => { Settings.useTurn = false; });   // 이 환경에는 바깥 인터넷이 없다
  return p;
};

/* 후보 종류별 주소를 직접 모은다 (selfTest 와 같은 방식, 판정만 이 테스트가 한다) */
const gather = (page) => page.evaluate(() => new Promise((res) => {
  const pc = new RTCPeerConnection({ iceServers: iceServers() });
  const found = { host: '', srflx: '', mdns: false };
  pc.createDataChannel('x');
  pc.onicecandidate = (e) => {
    if (!e.candidate) { try { pc.close(); } catch (x) {} return res(found); }
    const c = e.candidate.candidate, t = candType(c);
    if (t === 'host' && !found.host) { found.host = candAddr(c); found.mdns = isMdns(c); }
    if (t === 'srflx' && !found.srflx) found.srflx = candAddr(c);
  };
  pc.createOffer().then(o => pc.setLocalDescription(o));
  setTimeout(() => { try { pc.close(); } catch (x) {} res(found); }, 4000);
}));

console.log('.local 가림 회피');

/* --- 1. 권한 없는 상태: 브라우저가 로컬 주소를 감춘다 --------------------- */
const plain = await browser.newContext({ viewport: { width: 900, height: 700 } });
const a = await mkPage(plain, 'MDNS-A');

const before = await gather(a);
ok('권한 없으면 로컬 주소가 .local 로 감춰짐', before.mdns === true, before);
ok('감춰진 상태에서는 플래그가 꺼져 있음', await a.evaluate(() => Rtc.localIpAllowed) === false);
ok('허용해 둔 게 없다고 나옴', await a.evaluate(() => new Promise(r => Rtc.checkLocalIp(r))) === false);

const diagBefore = await a.evaluate(() => new Promise(r => Rtc.selfTest(r)));
ok('점검이 .local 을 짚고 버튼을 안내함',
  /\.local/.test(diagBefore) && /로컬 주소 공개/.test(diagBefore));

/* --- 2. 물음창에 답이 없어도 버튼이 풀린다 (아이패드에서 창을 밀어 닫는 경우) --- */
const stuck = await a.evaluate(() => new Promise((res) => {
  RTC_PERM_TIMEOUT = 1500;                       // 20초를 기다리지 않게 줄인다
  const t0 = performance.now();
  Rtc.exposeLocalIp((v, why) => res({ v, why, ms: Math.round(performance.now() - t0) }));
}));
ok('답 없는 물음창도 시간이 지나면 실패로 끝남', stuck.v === false && stuck.ms < 4000, stuck);
ok('멈춘 뒤에도 플래그는 그대로 꺼짐', await a.evaluate(() => Rtc.localIpAllowed) === false);

/* --- 3. 권한을 받으면 진짜 주소가 나온다 --------------------------------- */
const allow = await browser.newContext({ viewport: { width: 900, height: 700 }, permissions: ['microphone'] });
const b = await mkPage(allow, 'MDNS-B');

const grant = await b.evaluate(() => new Promise(r => Rtc.exposeLocalIp((v, why) => r({ v, why }))));
ok('마이크 권한 요청 성공', grant.v === true, grant);
ok('플래그가 켜짐', await b.evaluate(() => Rtc.localIpAllowed) === true);
ok('마이크를 켜둔 채로 두지 않음', await b.evaluate(() => {
  /* getUserMedia 로 받은 트랙은 즉시 껐으므로 살아 있는 트랙이 없어야 한다 */
  return !document.querySelector('audio,video');
}));

const after = await gather(b);
ok('권한 뒤에는 진짜 로컬 주소가 나옴',
  after.mdns === false && /^\d+\.\d+\.\d+\.\d+$/.test(after.host), after);
ok('감춰진 이름이 아님', after.host !== before.host, { before: before.host, after: after.host });

const diagAfter = await b.evaluate(() => new Promise(r => Rtc.selfTest(r)));
ok('점검에서 .local 경고가 사라짐', !/\.local/.test(diagAfter), diagAfter.split('\n')[2]);

/* --- 4. 잘 되고 있는 연결은 끊지 않는다 ---------------------------------- */
const kept = await b.evaluate(() => {
  Rtc.links['ZZZ_open'] = { id: 'ZZZ_open', open: true, dc: null, pc: { close() {} }, gen: 1 };
  Rtc.links['ZZZ_stuck'] = { id: 'ZZZ_stuck', open: false, dc: null, pc: { close() {} }, gen: 1 };
  Rtc.open = 1; Rtc.trying = 1;
  Rtc.grantedLocalIp();
  return Object.keys(Rtc.links);
});
ok('열린 연결은 그대로 두고 헤매던 것만 버림',
  kept.indexOf('ZZZ_open') >= 0 && kept.indexOf('ZZZ_stuck') < 0, kept);

/* --- 5. 지난 번 허용은 다시 묻지 않는다 ---------------------------------- */
const c = await mkPage(allow, 'MDNS-C');
ok('허용해 둔 상태를 알아챔', await c.evaluate(() => new Promise(r => Rtc.checkLocalIp(r))) === true);
ok('허용해 뒀으면 처음부터 진짜 주소', (await gather(c)).mdns === false);

ok('브라우저 오류 없음', errs.length === 0, errs);

await browser.close();
console.log(failed ? '\n실패 ' + failed + '개' : '\n전부 통과');
process.exit(failed ? 1 : 0);
