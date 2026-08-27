/**
 * 호스트 승계 안정성 테스트.
 *
 * 예전 버그
 *   1) electHost 가 10초 뒤 죽은 사람을 다시 후보로 봤다. 서버는 25초까지 목록에
 *      남겨두므로, 그 15초 동안 모두가 죽은 호스트를 다시 뽑았다가 못 붙어서 또
 *      죽었다고 표시하기를 반복했다. 그때마다 세계를 통째로 갈아엎어 위치가
 *      순간이동하고 계속 렉이 걸렸다.
 *   2) 손님도 (인원-1)개의 직통을 요구했다. 판정은 호스트가 하므로 실제로는 별 모양인데
 *      그물 모양으로 세어, 3명만 돼도 손님이 40ms 마다 Apps Script 를 계속 두드렸다.
 *   3) 승계 중에 손님이 혼자 쓰는 세계를 새로 만들고, 1~2초 뒤 새 호스트에 붙으면서
 *      그걸 또 버렸다. 화면이 두 번 순간이동했다.
 *
 * 그래서 이 테스트는 짧게 끝내지 않고 서버 목록 수명(25초)을 넘겨서 지켜본다.
 */
import { chromium } from 'playwright';

let failed = 0;
const ok = (n, c, x) => { console.log((c ? '  PASS ' : '  FAIL ') + n + (x !== undefined ? '  ' + JSON.stringify(x) : '')); if (!c) failed++; };

const browser = await chromium.launch({
  executablePath: '/opt/pw-browsers/chromium',
  args: ['--disable-features=WebRtcHideLocalIpsWithMdns']
});
const ctx = await browser.newContext({ viewport: { width: 800, height: 600 } });
const errs = [];
const mk = async (name) => {
  const p = await ctx.newPage();
  p.on('pageerror', e => errs.push(name + ': ' + e.message));
  p.on('console', m => { if (m.type() === 'error') errs.push(name + ' C: ' + m.text()); });
  await p.goto('file://' + (process.env.GAME_PAGE || process.cwd() + '/dist/game.html'));
  await p.waitForTimeout(300);
  await p.evaluate(() => { LocalTransport.latency = 600; Settings.useTurn = false; });
  await p.fill('#nameInput', name);
  await p.selectOption('#botSel', '0');
  await p.click('#playBtn');
  return p;
};

/* 이름 순서가 곧 id 순서라 호스트가 누가 될지 정해진다: AAA -> BBB -> CCC */
const A = await mk('AAA'); await A.waitForTimeout(700);
const B = await mk('BBB'); await B.waitForTimeout(700);
const C = await mk('CCC');

const state = (p) => p.evaluate(() => ({
  id: Net.id, host: Net.host, isHost: Net.isHost, hostActive: Host.active,
  online: Game.online, open: Rtc.open, minGap: Net.minGap, peers: Net.peerCount,
  dead: Object.keys(Net.deadPeers), members: Net.members.slice()
}));

const waitFor = async (p, fn, tries = 60, gap = 500) => {
  for (let i = 0; i < tries; i++) {
    const s = await state(p);
    if (fn(s)) return s;
    await p.waitForTimeout(gap);
  }
  return await state(p);
};

console.log('3명 별 모양 연결');
const a1 = await waitFor(A, s => s.open === 2 && s.peers === 3);
ok('호스트가 손님 둘과 직통', a1.open === 2 && a1.isHost, a1);
const b1 = await waitFor(B, s => s.open === 1 && s.online);
const c1 = await waitFor(C, s => s.open === 1 && s.online);
ok('손님 둘 다 호스트에 붙음', b1.online && c1.online, [b1.host, c1.host]);

/* 손님은 호스트 하나만 붙으면 된다. 예전에는 여기서 40ms 로 계속 두드렸다. */
const gaps = await waitFor(B, s => s.minGap === 1200).then(async b =>
  [b.minGap, (await waitFor(C, s => s.minGap === 1200)).minGap,
   (await waitFor(A, s => s.minGap === 1200)).minGap]);
ok('3명이어도 폴링이 느려짐 (40ms 로 계속 두드리지 않음)',
  gaps.every(g => g === 1200), { B: gaps[0], C: gaps[1], A: gaps[2] });

/* 승계 중 무슨 일이 몇 번 일어나는지 센다 */
const instrument = (p) => p.evaluate(() => {
  window.__ev = { leave: 0, join: 0, hostChg: [], reseed: 0, hostOff: 0 };
  const oL = UIEvents.onLeaveHost, oJ = UIEvents.onJoinHost, oC = UIEvents.onHostChanged;
  UIEvents.onLeaveHost = function () { window.__ev.leave++; return oL && oL.apply(this, arguments); };
  UIEvents.onJoinHost = function () { window.__ev.join++; return oJ && oJ.apply(this, arguments); };
  UIEvents.onHostChanged = function (h) { window.__ev.hostChg.push(h); return oC && oC.apply(this, arguments); };
  const oR = World.reseedShapes.bind(World);
  World.reseedShapes = function () { window.__ev.reseed++; return oR.apply(null, arguments); };
});
await Promise.all([instrument(B), instrument(C)]);

console.log('\n호스트가 사라진 뒤');
const t0 = Date.now();
await A.close();

const b2 = await waitFor(B, s => s.hostActive, 20, 200);
ok('다음 사람이 즉시 이어받음 (<3초)', b2.hostActive && Date.now() - t0 < 3000,
  { ms: Date.now() - t0, host: b2.host });

const c2 = await waitFor(C, s => s.online && s.host === b2.id, 40, 300);
ok('남은 손님이 새 호스트에 붙음', c2.online && c2.host === b2.id, { host: c2.host, want: b2.id });

/* 손님은 세계를 새로 만들지 않고 새 호스트 것을 그대로 받아야 한다 */
const cEv = await C.evaluate(() => window.__ev);
ok('손님은 승계 중에 세계를 새로 만들지 않음', cEv.reseed === 0, cEv);

console.log('\n서버 목록 수명(25초)을 넘겨서 지켜본다');
/* 예전에는 여기서 10초마다 죽은 호스트를 다시 뽑아 무한히 흔들렸다 */
const seen = { B: new Set(), C: new Set() };
let hostOff = 0;
for (let i = 0; i < 34; i++) {
  await C.waitForTimeout(1000);
  const [sb, sc] = await Promise.all([state(B), state(C)]);
  seen.B.add(sb.host); seen.C.add(sc.host);
  if (!sb.hostActive) hostOff++;
}
const [bEnd, cEnd] = await Promise.all([state(B), state(C)]);
const [bEv, cEv2] = await Promise.all([B.evaluate(() => window.__ev), C.evaluate(() => window.__ev)]);

ok('34초 내내 호스트가 그대로', seen.B.size === 1 && seen.C.size === 1,
  { B: [...seen.B], C: [...seen.C] });
ok('호스트 판정이 한 번도 꺼지지 않음', hostOff === 0, hostOff);
ok('죽은 호스트를 다시 뽑지 않음', bEv.hostChg.length <= 1 && cEv2.hostChg.length <= 1,
  { B: bEv.hostChg, C: cEv2.hostChg });
ok('손님이 세계를 다시 만들지 않음 (순간이동 없음)', cEv2.reseed === 0, cEv2);
ok('손님이 호스트를 놓쳤다 붙었다 하지 않음', cEv2.leave === 1 && cEv2.join === 1, cEv2);

/* 서버가 죽은 사람을 목록에서 뺐으면 죽음 표시도 지워져 있어야 한다 */
ok('서버 목록에서 빠진 뒤 죽음 표시도 정리됨',
  bEnd.members.indexOf('AAA') < 0 && !bEnd.dead.some(d => d.startsWith('AAA')),
  { members: bEnd.members, dead: bEnd.dead });
ok('폴링이 다시 느려짐', bEnd.minGap === 1200 && cEnd.minGap === 1200,
  { B: bEnd.minGap, C: cEnd.minGap });

console.log('\n손님이 죽었을 때 (호스트 시뮬레이션이 멈추면 안 된다)');
/* 예전에는 죽은 손님 탱크를 봇으로 보고 respawnBot 을 불렀다. 손님 탱크는 ai 가 없어
   매 프레임 예외가 났고, World.step 이 거기서 끊겨 스냅샷이 아예 안 나갔다. */
const entsBefore = await C.evaluate(() => Snap.map.size);
const errsBefore = errs.length;
await B.evaluate(() => {
  for (const id in Host.clients) {
    const t = Host.clients[id].tank;
    if (t) { t.health = 0; killEntity(t); }
  }
});
await C.waitForTimeout(3000);

ok('손님 사망이 호스트를 멈추지 않음', errs.length === errsBefore, errs.slice(errsBefore, errsBefore + 3));
ok('손님이 사망을 통지받음', await C.evaluate(() => Game.dead));
ok('호스트가 죽은 탱크 참조를 놓음',
  await B.evaluate(() => Object.values(Host.clients).every(c => !c.tank && c.dead)));
ok('세계에 유령 탱크가 남지 않음', await B.evaluate(() => World.tanks.length) === 1);

const entsAfter = await C.evaluate(() => Snap.map.size);
ok('스냅샷이 계속 흘러옴', entsAfter > 0, { before: entsBefore, after: entsAfter });

await C.evaluate(() => Ws.sendRespawn());
await C.waitForTimeout(1500);
ok('부활하면 호스트가 새 탱크를 만들어 줌',
  await B.evaluate(() => Object.values(Host.clients).every(c => !!c.tank && !c.dead)));

ok('브라우저 오류 없음', errs.length === 0, errs.slice(0, 4));

await browser.close();
console.log(failed ? '\n실패 ' + failed + '건' : '\n전부 통과');
process.exit(failed ? 1 : 0);
