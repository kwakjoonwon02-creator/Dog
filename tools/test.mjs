/**
 * dist/game.html 을 헤드리스 크로미움으로 열어 핵심 동작을 검사한다.
 *   npm i playwright && python3 tools/build_standalone.py > dist/game.html && node tools/test.mjs
 */
import { chromium } from 'playwright';

const URL = 'file://' + process.cwd() + '/dist/game.html';
const browser = await chromium.launch({ executablePath: '/opt/pw-browsers/chromium' });
let failed = 0;
const ok = (name, cond, extra) => {
  console.log((cond ? '  PASS ' : '  FAIL ') + name + (extra !== undefined ? '  ' + JSON.stringify(extra) : ''));
  if (!cond) failed++;
};

/* ---------- 단독 플레이 ---------- */
{
  const ctx = await browser.newContext({ viewport: { width: 1080, height: 810 }, deviceScaleFactor: 2 });
  const page = await ctx.newPage();
  const errs = [];
  page.on('pageerror', e => errs.push(e.message));
  page.on('console', m => { if (m.type() === 'error') errs.push(m.text()); });
  await page.goto(URL);
  await page.waitForTimeout(400);
  await page.fill('#nameInput', 'TEST');
  await page.click('#soloBtn');        // 혼자 연습하기
  await page.waitForTimeout(1500);

  const s = await page.evaluate(() => ({
    running: Game.running, fps: Math.round(Game.fps),
    tanks: World.tanks.length, shapes: World.shapes.length,
    ratio: +(Screen.w / Screen.h).toFixed(3), dpr: Screen.dpr,
    viewH: Math.round(Screen.h / Cam.scale),
    expectViewH: Math.round(1080 / cameraFOV(World.player.def.ff, World.player.level)),
    lv1ViewH: Math.round(1080 / cameraFOV(1, 1))
  }));
  console.log('단독 플레이');
  ok('게임 실행', s.running);
  /* CI 머신 부하에 따라 흔들리므로 명백한 회귀만 잡는다 */
  ok('프레임이 정상 범위 (>=40fps)', s.fps >= 40, s.fps);
  ok('도형 1000개 (ShapeManager.wantedShapes)', s.shapes === 1000, s.shapes);
  ok('아이패드 4:3 비율', s.ratio === 1.333, s.ratio);
  ok('시야 높이 = 1080/FOV (레벨 반영)', s.viewH === s.expectViewH, [s.viewH, s.expectViewH]);
  ok('Lv1 시야 높이 1964', s.lv1ViewH === 1964, s.lv1ViewH);

  /* 원본 수치 */
  const f = await page.evaluate(() => {
    World.init({ name: 'x', seed: 1, bots: 0, shapeCount: 0 });
    const t = World.player;
    t.level = 1; calcStats(t, true);
    const a = { hp: t.maxHealth, reload: +t.reloadTime.toFixed(3), speed: +t.movementSpeed.toFixed(3),
                size: t.r, body: t.damagePerTick };
    t.level = 45; for (let i = 0; i < STAT_COUNT; i++) t.stat[i] = 7; calcStats(t, false);
    const b = { hp: t.maxHealth, reload: +t.reloadTime.toFixed(3), size: +t.r.toFixed(2) };
    return { a, b, lv45score: Math.round(levelToScore(45)), statCount45: calculateStatCount(45) };
  });
  console.log('원본 수치');
  ok('Lv1 체력 50 / 재장전 15 / 속도 2.55 / 크기 50 / 몸통 5',
     f.a.hp === 50 && f.a.reload === 15 && f.a.speed === 2.55 && f.a.size === 50 && f.a.body === 5, f.a);
  ok('Lv45 만렙 체력 278 / 재장전 7.993 / 크기 77.47',
     f.b.hp === 278 && f.b.reload === 7.993 && f.b.size === 77.47, f.b);
  ok('Lv45 필요 점수 23537', f.lv45score === 23537, f.lv45score);
  ok('Lv45 스탯 포인트 33', f.statCount45 === 33, f.statCount45);

  /* 전 탱크 시뮬레이션 + 렌더 */
  const sweep = await page.evaluate(() => {
    const bad = [];
    for (const def of TANK_DEFS) {
      try {
        World.init({ name: 'x', seed: 7, bots: 0, shapeCount: 60 });
        const p = World.player;
        p.def = def; World.buildBarrels(p); p.level = 45; calcStats(p, true);
        p.x = 0; p.y = 0;
        for (let i = 0; i < 240; i++) { p.firing = true; p.aimX = 900; p.aimY = 0; p.mvx = p.mvy = 0; World.step(1 / 60); }
        Render.frame(Screen, Cam, World);
        const c = document.createElement('canvas'); c.width = c.height = 120;
        Render.preview(c.getContext('2d'), def, 120, 120, COLOR.Tank);
      } catch (e) { bad.push(def.n + ': ' + e.message); }
    }
    return bad;
  });
  console.log('전 탱크(' + (await page.evaluate(() => TANK_DEFS.length)) + '종) 시뮬레이션 + 렌더');
  ok('예외 없음', sweep.length === 0, sweep.slice(0, 5));
  ok('콘솔 오류 없음', errs.length === 0, errs.slice(0, 3));
  await ctx.close();
}

/* ---------- 멀티 ---------- */
{
  const ctx = await browser.newContext({ viewport: { width: 900, height: 700 } });
  const errs = [];
  const mk = async (name, bots) => {
    const p = await ctx.newPage();
    p.on('pageerror', e => errs.push(name + ': ' + e.message));
    await p.goto(URL);
    await p.waitForTimeout(250);
    /* 이 파일은 WebRTC 가 막혔을 때의 폴백(Apps Script 폴링)을 검사한다 */
    await p.evaluate(() => { Rtc.enabled = false; });
    await p.fill('#nameInput', name);
    await p.selectOption('#botSel', String(bots));
    await p.click('#playBtn');          // 공용 방 입장
    return p;
  };
  const a = await mk('AAA', 0); await a.waitForTimeout(800);
  const b = await mk('BBB', 0); await b.waitForTimeout(2200);

  const grab = (p) => p.evaluate(() => ({
    seed: Net.seed, host: Net.host, peers: Object.keys(Net.peers).length,
    remotes: World.tanks.filter(t => t.isRemote).length,
    x: Math.round(World.player.x), y: Math.round(World.player.y),
    seenX: World.tanks.filter(t => t.isRemote).map(t => Math.round(t.x))[0]
  }));
  const A = await grab(a), B = await grab(b);
  console.log('멀티플레이 (WebRTC 차단 시 폴백 경로)');
  ok('같은 공용 방 시드 공유', A.seed === B.seed && A.seed > 1, [A.seed, B.seed]);
  ok('서로를 인식', A.remotes === 1 && B.remotes === 1, [A.remotes, B.remotes]);
  ok('호스트 합의', A.host === B.host, [A.host, B.host]);
  ok('상대 위치 오차 200 이내', Math.abs(B.seenX - A.x) < 200, [B.seenX, A.x]);

  await a.evaluate(() => {
    const p = World.player;
    const sh = World.shapes.find(x => x.shapeKey === 'square' && x.alive && !x.dying);
    window._idx = sh.shapeIdx;
    p.x = sh.x - 200; p.y = sh.y;
    for (let i = 0; i < 400; i++) { p.aimX = sh.x; p.aimY = sh.y; p.firing = true; p.mvx = p.mvy = 0; World.step(1 / 60); }
  });
  await b.waitForTimeout(2200);
  const idx = await a.evaluate(() => window._idx);
  const gens = await Promise.all([
    a.evaluate(i => World.shapeSlots[i] ? World.shapeSlots[i].shapeGen : -1, idx),
    b.evaluate(i => World.shapeSlots[i] ? World.shapeSlots[i].shapeGen : -1, idx)
  ]);
  ok('도형 파괴 동기화', gens[0] === gens[1] && gens[0] > 0, gens);

  await b.evaluate(() => { World.player.health = -1; });
  await a.waitForTimeout(2200);
  ok('사망 동기화', await a.evaluate(() => World.tanks.filter(t => t.isRemote).length) === 0);

  /* 호스트가 굴리는 봇이 상대에게도 보이는가 */
  await a.evaluate(() => { Game.wantBots = 4; Net.wantBots = 4; World.ensureBots(4); });
  await b.waitForTimeout(2500);
  /* 봇의 netId 는 '~<호스트id>:<번호>' 형태다 */
  const botsSeen = await b.evaluate(() =>
    Object.keys(Net.peers).filter(k => k.charAt(0) === '~').length);
  ok('호스트 봇 4기가 상대에게 중계됨', botsSeen === 4, botsSeen);
  ok('멀티 중 오류 없음', errs.length === 0, errs.slice(0, 3));
  await ctx.close();
}

await browser.close();
console.log(failed ? '\n실패 ' + failed + '건' : '\n전부 통과');
process.exit(failed ? 1 : 0);
