/**
 * 방 하나 = World 하나. 원본과 같은 25tps 로 돈다.
 * 서버가 모든 물리/피해/점수를 판정하고, 클라이언트에는 화면에 보이는 것만 보낸다.
 */
'use strict';
const { createWorld } = require('./shared');
const P = require('./protocol');

const TICK_MS = 40;              // config.ts :: mspt = 40  (25 tps)
const ROSTER_EVERY = 12;         // 스냅샷 12번마다 명단 갱신
const VIEW_MARGIN = 300;         // 화면 밖 여유

class Room {
  constructor(opts = {}) {
    this.ctx = createWorld();
    const W = this.ctx;
    W.TUNE.shapeCount = opts.shapes != null ? opts.shapes : W.WANTED_SHAPES;

    this.seed = opts.seed || ((Math.random() * 0x7FFFFFFF) | 0);
    W.World.init({
      name: '', seed: this.seed,
      bots: opts.bots || 0,
      shapeCount: W.TUNE.shapeCount
    });

    /* 서버에는 "내 탱크" 가 없다. init 이 만든 플레이어 탱크를 치운다. */
    const pl = W.World.player;
    if (pl) {
      const arr = W.World.tanks;
      const i = arr.indexOf(pl);
      if (i >= 0) { arr[i] = arr[arr.length - 1]; arr.pop(); }
      W.World.player = null;
    }
    /* 봇은 붉은 색, 서로 다른 팀 */
    W.World.tanks.forEach((t, i) => { t.team = 100 + i; });

    this.clients = new Map();     // ws -> client
    this.nextId = 1;

    /* 죽은 플레이어 탱크는 봇이 아니라 치워진다. 참조를 놓지 않으면 다음 사람이
       그 자리를 받아 엉뚱한 탱크를 조종한다. 사망 통지도 치우기 전에 보낸다. */
    W.World.onTankGone = (t) => {
      for (const c of this.clients.values()) {
        if (c.tank !== t) continue;
        if (!c.dead) { c.dead = true; this.onDeath(c, t); }
        c.tank = null;
      }
    };
    this.tick = 0;
    this.timer = null;
    this.lastTime = Date.now();
    this.stats = { ticks: 0, ms: 0, peak: 0 };
  }

  start() {
    if (this.timer) return;
    this.lastTime = Date.now();
    this.timer = setInterval(() => this.step(), TICK_MS);
  }
  stop() { clearInterval(this.timer); this.timer = null; }

  /* ----------------------------------------------------------- 접속 */
  add(ws) {
    const c = {
      ws, id: this.nextId++, name: 'unnamed', tank: null,
      input: { mvx: 0, mvy: 0, aimX: 0, aimY: 0, fire: false, repel: false, spin: false },
      lastSeen: Date.now(), pendingStat: [], pendingTank: -1, wantRespawn: false,
      rosterAt: 0
    };
    this.clients.set(ws, c);
    return c;
  }

  remove(ws) {
    const c = this.clients.get(ws);
    if (c && c.tank) this.killTank(c.tank);
    this.clients.delete(ws);
  }

  killTank(t) {
    const W = this.ctx;
    W.destroyDrones(t);
    const arr = W.World.tanks;
    const i = arr.indexOf(t);
    if (i >= 0) { arr[i] = arr[arr.length - 1]; arr.pop(); }
    W.release(t);
  }

  spawn(c, name) {
    const W = this.ctx;
    if (c.tank) this.killTank(c.tank);
    const t = W.World.createTank(String(name || 'unnamed').slice(0, 16), false);
    t.team = 10000 + c.id;
    t.color = W.COLOR.EnemyTank;
    t.netClientId = c.id;
    c.tank = t;
    c.name = t.name;
    c.dead = false;
    return t;
  }

  /* ------------------------------------------------------------- 루프 */
  step() {
    try { this.stepInner(); }
    catch (err) { console.error('tick error:', err && err.stack || err); }
  }

  stepInner() {
    const t0 = Date.now();
    const W = this.ctx;
    const dt = TICK_MS / 1000;

    /* 1. 입력 반영 */
    for (const c of this.clients.values()) {
      const t = c.tank;
      if (!t || !t.alive || t.dying) continue;
      t.mvx = c.input.mvx; t.mvy = c.input.mvy;
      t.aimX = t.x + c.input.aimX; t.aimY = t.y + c.input.aimY;
      t.firing = c.input.fire;
      t.repel = c.input.repel;
      t.autoSpin = c.input.spin;
      while (c.pendingStat.length) W.upgradeStat(t, c.pendingStat.shift());
      if (c.pendingTank >= 0) { W.upgradeTank(t, c.pendingTank); c.pendingTank = -1; }
    }

    /* 2. 시뮬레이션 (원본과 같은 1틱) */
    W.World.step(dt);
    this.tick++;

    /* 3. 사망 통지 */
    for (const c of this.clients.values()) {
      const t = c.tank;
      if (t && !c.dead && (!t.alive || t.dying)) {
        c.dead = true;
        this.onDeath(c, t);
      }
    }

    /* 4. 스냅샷 전송 */
    this.broadcast();

    const ms = Date.now() - t0;
    this.stats.ticks++; this.stats.ms += ms;
    if (ms > this.stats.peak) this.stats.peak = ms;
  }

  onDeath(c, t) {
    const killer = t.killer && t.killer.name ? t.killer.name : '';
    const buf = Buffer.alloc(1 + 4 + 2 + 2 + 1 + Buffer.byteLength(killer));
    let o = 0;
    buf.writeUInt8(P.S_DIED, o); o += 1;
    buf.writeUInt32LE(Math.max(0, t.scoreVal | 0), o); o += 4;
    buf.writeUInt16LE(t.level, o); o += 2;
    buf.writeUInt16LE(t.kills, o); o += 2;
    buf.writeUInt8(Buffer.byteLength(killer), o); o += 1;
    buf.write(killer, o);
    send(c.ws, buf);
  }

  /* --------------------------------------------------------- 스냅샷 */
  broadcast() {
    const W = this.ctx;
    const roster = (this.tick % ROSTER_EVERY === 0) ? this.buildRoster() : null;
    for (const c of this.clients.values()) {
      if (c.ws.readyState !== 1) continue;
      const t = c.tank;
      /* 죽는 중이면 보내지 않는다. 보내면 손님 쪽 applySelf 가 되살려버린다. */
      if (t && t.alive && !t.dying) send(c.ws, this.buildSelf(c, t));
      send(c.ws, this.buildSnapshot(c, t));
      if (roster) send(c.ws, roster);
    }
  }

  /** 내 탱크의 권위 상태 */
  buildSelf(c, t) {
    const buf = Buffer.alloc(48);   // 실제 사용 41B - 여유 포함
    let o = 0;
    buf.writeUInt8(P.S_SELF, o); o += 1;
    buf.writeUInt32LE(this.tick, o); o += 4;
    buf.writeUInt16LE(t.id & 0xFFFF, o); o += 2;   // 순위표에서 나를 걸러내는 데 쓴다
    buf.writeFloatLE(t.x, o); o += 4;
    buf.writeFloatLE(t.y, o); o += 4;
    buf.writeFloatLE(t.vx, o); o += 4;
    buf.writeFloatLE(t.vy, o); o += 4;
    buf.writeUInt32LE(Math.max(0, t.scoreVal | 0), o); o += 4;
    buf.writeUInt16LE(Math.max(0, Math.round(t.health)), o); o += 2;
    buf.writeUInt16LE(Math.max(1, Math.round(t.maxHealth)), o); o += 2;
    buf.writeUInt8(t.level, o); o += 1;
    buf.writeUInt8(t.def.id, o); o += 1;
    buf.writeUInt8(t.statsAvailable, o); o += 1;
    for (let i = 0; i < 8; i++) { buf.writeUInt8(t.stat[i], o); o += 1; }
    buf.writeUInt8(Math.round(t.opacity * 255), o); o += 1;
    return buf.subarray(0, o);
  }

  /** 화면에 보이는 엔티티만 골라 담는다 */
  buildSnapshot(c, t) {
    const W = this.ctx;
    const cx = t ? t.x : 0, cy = t ? t.y : 0;
    const fov = W.cameraFOV(t ? t.def.ff : 1, t ? t.level : 1);
    const halfH = (1080 / fov) / 2 + VIEW_MARGIN;
    const halfW = halfH * 2 + VIEW_MARGIN;   // 가로가 넓은 화면까지 넉넉히
    const x0 = cx - halfW, x1 = cx + halfW, y0 = cy - halfH, y1 = cy + halfH;

    const rec = [];
    const push = (e, kind, sub, colorIdx, flags) => {
      if (e.x < x0 || e.x > x1 || e.y < y0 || e.y > y1) return;
      rec.push({
        id: e.id, kind, sub, sides: Math.min(7, e.sides | 0),
        flags, x: e.x, y: e.y, angle: e.angle, r: e.r,
        color: colorIdx,
        health: Math.max(0, Math.min(255, Math.round(e.health / (e.maxHealth || 1) * 255)))
      });
    };

    const myTeam = t ? t.team : -1;
    for (const e of W.World.tanks) {
      if (!e.alive) continue;
      if (e.opacity < 0.02 && e !== t) continue;
      push(e, P.K_TANK, e.def.id,
           e === t ? P.COLOR_IDX.Tank : P.COLOR_IDX.EnemyTank,
           (e.dying ? 1 : 0) | (e.opacity < 0.95 ? 2 : 0));
    }
    for (const e of W.World.shapes) {
      if (!e.alive) continue;
      push(e, P.K_SHAPE, 0, shapeColor(e), e.dying ? 1 : 0);
    }
    for (const e of W.World.projs) {
      if (!e.alive) continue;
      const own = e.team === myTeam;
      push(e, P.K_PROJ, e.sub,
           e.sub === W.P_NECRO ? P.COLOR_IDX.NecromancerSquare
             : (own ? P.COLOR_IDX.Tank : P.COLOR_IDX.EnemyTank),
           (e.dying ? 1 : 0) | (e.isStar ? 2 : 0));
    }

    const buf = Buffer.alloc(1 + 4 + 2 + rec.length * P.ENT_BYTES);
    const view = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
    let o = 0;
    view.setUint8(o, P.S_SNAPSHOT); o += 1;
    view.setUint32(o, this.tick, true); o += 4;
    view.setUint16(o, rec.length, true); o += 2;
    for (const e of rec) o = P.writeEntity(view, o, e);
    return buf;
  }

  /** 이름 / 레벨 / 점수 (순위표와 머리 위 이름표에 쓴다) */
  buildRoster() {
    const W = this.ctx;
    const rows = [];
    for (const e of W.World.tanks) {
      if (!e.alive || e.dying) continue;
      rows.push(e);
    }
    rows.sort((a, b) => b.scoreVal - a.scoreVal);
    const use = rows.slice(0, 32);
    let size = 1 + 2;
    for (const e of use) size += 2 + 4 + 1 + 1 + 2 + 2 + 1 + Buffer.byteLength(e.name);
    const buf = Buffer.alloc(size);
    let o = 0;
    buf.writeUInt8(P.S_ROSTER, o); o += 1;
    buf.writeUInt16LE(use.length, o); o += 2;
    for (const e of use) {
      buf.writeUInt16LE(e.id & 0xFFFF, o); o += 2;
      buf.writeUInt32LE(Math.max(0, e.scoreVal | 0), o); o += 4;
      buf.writeUInt8(e.level, o); o += 1;
      buf.writeUInt8(e.def.id, o); o += 1;
      buf.writeInt16LE(Math.round(e.x / 4), o); o += 2;   // 미니맵용
      buf.writeInt16LE(Math.round(e.y / 4), o); o += 2;
      const nb = Buffer.byteLength(e.name);
      buf.writeUInt8(nb, o); o += 1;
      buf.write(e.name, o); o += nb;
    }
    return buf.subarray(0, o);
  }
}

function shapeColor(e) {
  if (e.shiny) return P.COLOR_IDX.Shiny;
  switch (e.shapeKey) {
    case 'square': return P.COLOR_IDX.EnemySquare;
    case 'triangle': return P.COLOR_IDX.EnemyTriangle;
    case 'pentagon':
    case 'alphaPentagon': return P.COLOR_IDX.EnemyPentagon;
    default: return P.COLOR_IDX.EnemyCrasher;
  }
}

function send(ws, buf) {
  if (ws.readyState === 1) ws.send(buf, { binary: true });
}

module.exports = { Room, TICK_MS };
