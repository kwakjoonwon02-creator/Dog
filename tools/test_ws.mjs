/**
 * WebSocket 실시간 서버 통합 테스트.
 *   python3 tools/build_standalone.py > dist/game.html && node tools/test_ws.mjs
 */
import { chromium } from 'playwright';
import { spawn } from 'child_process';

const PORT = 8123;
const URL = `http://127.0.0.1:${PORT}/`;
let failed = 0;
const ok = (n, c, x) => { console.log((c ? '  PASS ' : '  FAIL ') + n + (x !== undefined ? '  ' + JSON.stringify(x) : '')); if (!c) failed++; };

const srv = spawn('node', ['server/index.js'], {
  env: { ...process.env, PORT: String(PORT), BOTS: '6', SHAPES: '800' },
  stdio: ['ignore', 'pipe', 'pipe']
});
srv.stderr.on('data', d => console.log('SRV ERR', d.toString().trim()));

/* 고정 대기 대신 실제로 뜰 때까지 기다린다 */
for (let i = 0; i < 40; i++) {
  await new Promise(r => setTimeout(r, 250));
  try {
    const r = await fetch(`http://127.0.0.1:${PORT}/health`);
    if (r.ok) break;
  } catch (e) { /* 아직 안 떴다 */ }
  if (i === 39) { console.log('서버가 뜨지 않았습니다'); process.exit(1); }
}

const browser = await chromium.launch({ executablePath: '/opt/pw-browsers/chromium' });
const ctx = await browser.newContext({ viewport: { width: 1000, height: 750 } });
const errs = [];
const mk = async (name) => {
  const p = await ctx.newPage();
  p.on('pageerror', e => errs.push(name + ': ' + e.message));
  p.on('console', m => { if (m.type() === 'error') errs.push(name + ' C: ' + m.text()); });
  await p.goto(URL);
  await p.waitForTimeout(400);
  await p.fill('#nameInput', name);
  await p.click('#liveBtn');
  return p;
};

const a = await mk('ALPHA');
await a.waitForTimeout(2500);

const s1 = await a.evaluate(() => ({
  online: Game.online, connected: Ws.connected, myId: Ws.myId,
  seed: Ws.seed, arena: Ws.arenaHalf, tps: Ws.tps,
  snapEnts: Snap.map.size, tanks: World.tanks.length, shapes: World.shapes.length,
  projs: World.projs.length, ping: Ws.ping, fps: Math.round(Game.fps),
  hp: Math.round(World.player.health), max: World.player.maxHealth,
  level: World.player.level, hpStat: World.player.stat[6],
  expectMax: 50 + 2 * (World.player.level - 1) + World.player.stat[6] * 20,
  wsUrl: document.getElementById('wsInput').value
}));
console.log('실시간 접속');
ok('WebSocket 연결', s1.connected && s1.online);
ok('서버 주소 자동 감지', /^ws:\/\/127\.0\.0\.1:8123$/.test(s1.wsUrl), s1.wsUrl);
ok('WELCOME 수신 (시드/경기장/tps)', s1.seed > 0 && s1.arena === 11150 && s1.tps === 25,
   { seed: s1.seed, arena: s1.arena, tps: s1.tps });
ok('스냅샷으로 엔티티 수신', s1.snapEnts > 0, s1.snapEnts);
ok('도형이 보임', s1.shapes > 0, s1.shapes);
/* 체력 = def.maxHealth + 2*(레벨-1) + 20*체력스탯  (TankBody.calculateStatData) */
ok('최대 체력이 원본 공식과 일치', s1.max === s1.expectMax && s1.hp <= s1.max,
   { hp: s1.hp, max: s1.max, level: s1.level, expect: s1.expectMax });
ok('60fps 유지', s1.fps >= 50, s1.fps);
ok('핑 측정됨', s1.ping >= 0 && s1.ping < 200, s1.ping);

// 이동이 서버에 반영되는가
const before = await a.evaluate(() => ({ x: World.player.x, y: World.player.y }));
await a.keyboard.down('KeyD');
await a.waitForTimeout(2000);
await a.keyboard.up('KeyD');
await a.waitForTimeout(600);
const after = await a.evaluate(() => ({ x: World.player.x, y: World.player.y, corr: Math.hypot(World.player.corrX, World.player.corrY) }));
ok('입력이 서버에 반영되어 이동', after.x - before.x > 300, Math.round(after.x - before.x));
ok('예측 오차가 작음 (<80)', after.corr < 80, Math.round(after.corr));

// 두 번째 클라이언트가 첫 번째를 보는가
const b = await mk('BETA');
await b.waitForTimeout(2500);
await b.evaluate(() => { /* A 근처로 갈 수는 없으니 서버 명단으로 확인 */ });
const rosterB = await b.evaluate(() => Object.values(Ws.roster).map(r => r.name).sort());
ok('명단에 두 플레이어 모두 있음', rosterB.includes('ALPHA') && rosterB.includes('BETA'), rosterB);

const health = await (await fetch(`http://127.0.0.1:${PORT}/health`)).json();
ok('서버 상태 정상', health.ok && health.players === 2, {
  players: health.players, tanks: health.tanks, avgTickMs: health.avgTickMs, peak: health.peakTickMs
});
ok('서버 틱 여유 (평균 <10ms)', health.avgTickMs < 10, health.avgTickMs);

// 발사 -> 서버가 탄환을 만들어 내려주는가
await a.evaluate(() => { Input.autoFire = true; });
await a.waitForTimeout(1500);
const shots = await a.evaluate(() => World.projs.length);
ok('내 탄환이 서버에서 내려옴', shots > 0, shots);

await a.screenshot({ path: '/tmp/ws_a.png' });
ok('브라우저 오류 없음', errs.length === 0, errs.slice(0, 4));

await browser.close();
srv.kill();
console.log(failed ? `\n실패 ${failed}건` : '\n전부 통과');
process.exit(failed ? 1 : 0);
