/**
 * Diep Arena - WebSocket 게임 서버
 *
 * 이 서버 하나가 게임 페이지까지 같이 서빙하므로 Apps Script 없이도 돌아간다.
 *   VPS      : node server/index.js   (또는 Docker / systemd)
 *   Cloud Run: 그대로 컨테이너로 배포 - WebSocket 기본 지원, 주소가 *.run.app
 *
 * 환경변수
 *   PORT        기본 8080
 *   BOTS        봇 수 (기본 8)
 *   SHAPES      도형 수 (기본 1000 = 원본 wantedShapes)
 *   MAX_PLAYERS 기본 50
 */
'use strict';
const http = require('http');
const os = require('os');
const path = require('path');
const { WebSocketServer } = require('ws');
const { Room, TICK_MS } = require('./room');
const { getClientHtml } = require('./client');
const P = require('./protocol');

const PORT = Number(process.env.PORT) || 8080;
const BOTS = Number(process.env.BOTS != null ? process.env.BOTS : 8);
const SHAPES = Number(process.env.SHAPES != null ? process.env.SHAPES : 1000);
const MAX_PLAYERS = Number(process.env.MAX_PLAYERS) || 50;

const room = new Room({ bots: BOTS, shapes: SHAPES });
room.start();

/* --------------------------------------------------------------- HTTP */
const server = http.createServer((req, res) => {
  const url = (req.url || '/').split('?')[0];

  if (url === '/health' || url === '/healthz') {
    const s = room.stats;
    res.writeHead(200, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({
      ok: true, tick: room.tick, players: room.clients.size,
      tanks: room.ctx.World.tanks.length,
      shapes: room.ctx.World.shapes.length,
      projectiles: room.ctx.World.projs.length,
      avgTickMs: s.ticks ? +(s.ms / s.ticks).toFixed(2) : 0,
      peakTickMs: s.peak, tps: Math.round(1000 / TICK_MS)
    }));
    return;
  }

  if (url === '/favicon.ico') {
    res.writeHead(204);
    res.end();
    return;
  }

  if (url === '/' || url === '/index.html') {
    try {
      const html = getClientHtml(process.env.NODE_ENV !== 'development');
      res.writeHead(200, {
        'Content-Type': 'text/html; charset=utf-8',
        'Cache-Control': 'no-cache'
      });
      res.end(html);
    } catch (err) {
      res.writeHead(500, { 'Content-Type': 'text/plain; charset=utf-8' });
      res.end('클라이언트 빌드 실패: ' + err.message);
    }
    return;
  }

  res.writeHead(404, { 'Content-Type': 'text/plain' });
  res.end('not found');
});

/* ---------------------------------------------------------- WebSocket */
const wss = new WebSocketServer({ server, perMessageDeflate: false });

wss.on('connection', (ws) => {
  if (room.clients.size >= MAX_PLAYERS) { ws.close(1013, 'full'); return; }
  const c = room.add(ws);

  const welcome = Buffer.alloc(1 + 4 + 4 + 4 + 1);
  let o = 0;
  welcome.writeUInt8(P.S_WELCOME, o); o += 1;
  welcome.writeUInt32LE(c.id, o); o += 4;
  welcome.writeUInt32LE(room.seed >>> 0, o); o += 4;
  welcome.writeUInt32LE(Math.round(room.ctx.World.half), o); o += 4;
  welcome.writeUInt8(Math.round(1000 / TICK_MS), o);
  ws.send(welcome, { binary: true });

  ws.on('message', (data, isBinary) => {
    if (!isBinary || !data.length) return;
    const buf = Buffer.isBuffer(data) ? data : Buffer.from(data);
    try { handle(c, buf); }
    catch (err) { console.error('bad packet from', c.id, err && err.message); }
  });

  ws.on('close', () => room.remove(ws));
  ws.on('error', () => room.remove(ws));
});

function handle(c, buf) {
  c.lastSeen = Date.now();
  const op = buf.readUInt8(0);

  switch (op) {
    case P.C_JOIN: {
      const n = Math.max(0, Math.min(buf.readUInt8(1), buf.length - 2));
      const name = buf.toString('utf8', 2, 2 + n) || 'unnamed';
      const t = room.spawn(c, name);
      c.tank = t;
      /* 진행 상황을 함께 보냈다면 이어준다 (호스트 승계 / 재접속) */
      let o = 2 + n;
      if (t && buf.length >= o + 14) {
        const W = room.ctx;
        t.scoreVal = buf.readUInt32LE(o); o += 4;
        const lv = Math.max(1, Math.min(W.MAX_PLAYER_LEVEL, buf.readUInt8(o))); o += 1;
        const did = buf.readUInt8(o); o += 1;
        for (let i = 0; i < 8; i++) t.stat[i] = Math.max(0, Math.min(W.MAX_STAT, buf.readUInt8(o + i)));
        o += 8;
        if (W.TANK_BY_ID[did]) { t.def = W.TANK_BY_ID[did]; W.World.buildBarrels(t); }
        t.level = lv;
        t.statsSpent = 0;
        for (let i = 0; i < 8; i++) t.statsSpent += t.stat[i];
        t.statsAvailable = Math.max(0, W.calculateStatCount(lv) - t.statsSpent);
        t.maxHealth = 0;
        W.calcStats(t, true);
      }
      /* 있던 자리를 이어준다. 안 그러면 다시 붙을 때마다 화면이 순간이동한다.
         (죽어 있었거나 옛 클라이언트면 NaN 이 와서 findSpawn 자리를 그대로 쓴다) */
      if (t && buf.length >= o + 8) {
        const jx = buf.readFloatLE(o), jy = buf.readFloatLE(o + 4);
        if (jx === jx && jy === jy) {
          const h = room.ctx.World.half;
          t.x = t.px = Math.max(-h, Math.min(h, jx));
          t.y = t.py = Math.max(-h, Math.min(h, jy));
          t.vx = t.vy = 0;
        }
      }
      break;
    }
    case P.C_INPUT: {
      if (buf.length < 8) return;
      c.input.aimX = buf.readInt16LE(1);
      c.input.aimY = buf.readInt16LE(3);
      const f = buf.readUInt8(5);
      c.input.fire = !!(f & 1);
      c.input.repel = !!(f & 2);
      c.input.spin = !!(f & 4);
      c.input.mvx = buf.readInt8(6) / 100;
      c.input.mvy = buf.readInt8(7) / 100;
      break;
    }
    case P.C_STAT: {
      const i = buf.readUInt8(1);
      if (i < 8 && c.pendingStat.length < 40) c.pendingStat.push(i);
      break;
    }
    case P.C_TANK:
      c.pendingTank = buf.readUInt8(1);
      break;
    case P.C_PING: {
      const out = Buffer.alloc(5);
      out.writeUInt8(P.S_PONG, 0);
      out.writeUInt32LE(buf.readUInt32LE(1), 1);
      c.ws.send(out, { binary: true });
      break;
    }
    case P.C_RESPAWN:
      room.spawn(c, c.name);
      break;
  }
}

/* 죽은 연결 정리 */
setInterval(() => {
  const now = Date.now();
  for (const [ws, c] of room.clients) {
    if (now - c.lastSeen > 30000) { try { ws.close(); } catch (e) {} room.remove(ws); }
  }
}, 10000);

process.on('uncaughtException', (err) => {
  console.error('uncaught:', err && err.stack || err);   // 죽지 않고 버틴다
});

/** 같은 와이파이의 다른 기기가 접속할 주소를 찾는다 */
function lanAddresses() {
  const out = [];
  const ifaces = os.networkInterfaces();
  for (const name of Object.keys(ifaces)) {
    for (const ni of ifaces[name] || []) {
      if (ni.family === 'IPv4' && !ni.internal) out.push(ni.address);
    }
  }
  return out;
}

server.listen(PORT, () => {
  console.log('');
  console.log(`  Diep Arena 서버가 떴습니다  (봇 ${BOTS} · 도형 ${SHAPES} · ${Math.round(1000 / TICK_MS)}tps)`);
  console.log('');
  console.log(`  이 PC 에서       http://localhost:${PORT}/`);
  const lan = lanAddresses();
  if (lan.length) {
    console.log('');
    console.log('  같은 와이파이의 아이패드/휴대폰에서 아래 주소를 여세요:');
    for (const ip of lan) console.log(`      http://${ip}:${PORT}/`);
    console.log('');
    console.log('  (안 열리면 PC 방화벽에서 이 포트를 허용해야 합니다)');
  } else {
    console.log('  랜 주소를 찾지 못했습니다. 네트워크 연결을 확인하세요.');
  }
  console.log('');
  console.log(`  상태 확인        http://localhost:${PORT}/health`);
  console.log('');
});

for (const sig of ['SIGINT', 'SIGTERM']) {
  process.on(sig, () => { room.stop(); server.close(() => process.exit(0)); });
}
