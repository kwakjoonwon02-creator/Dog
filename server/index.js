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
const fs = require('fs');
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
      const n = buf.readUInt8(1);
      const name = buf.toString('utf8', 2, 2 + n) || 'unnamed';
      const t = room.spawn(c, name);
      c.tank = t;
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

server.listen(PORT, () => {
  console.log(`Diep Arena 서버 :${PORT}  (봇 ${BOTS} · 도형 ${SHAPES} · ${Math.round(1000 / TICK_MS)}tps)`);
  console.log(`  게임      http://localhost:${PORT}/`);
  console.log(`  상태확인  http://localhost:${PORT}/health`);
});

for (const sig of ['SIGINT', 'SIGTERM']) {
  process.on(sig, () => { room.stop(); server.close(() => process.exit(0)); });
}
