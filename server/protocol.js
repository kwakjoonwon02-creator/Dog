/**
 * 바이너리 프로토콜.
 * 25Hz 로 스냅샷을 뿌려야 하므로 JSON 대신 고정 폭 레코드를 쓴다.
 * 모든 값은 리틀엔디언.
 */
'use strict';

/* 클라이언트 -> 서버 */
const C_JOIN = 0, C_INPUT = 1, C_STAT = 2, C_TANK = 3, C_PING = 4, C_RESPAWN = 5;
/* 서버 -> 클라이언트 */
const S_WELCOME = 0, S_SNAPSHOT = 1, S_SELF = 2, S_ROSTER = 3,
      S_PONG = 4, S_DIED = 5;

/* 엔티티 종류 */
const K_TANK = 0, K_SHAPE = 1, K_PROJ = 2;

/* 색 팔레트 인덱스 (클라이언트의 COLOR 와 짝을 맞춘다) */
const COLOR_IDX = {
  Tank: 0, EnemyTank: 1, EnemySquare: 2, EnemyTriangle: 3,
  EnemyPentagon: 4, EnemyCrasher: 5, NecromancerSquare: 6, Shiny: 7
};

const ENT_BYTES = 14;

/** 스냅샷 한 개 엔티티를 기록한다 */
function writeEntity(view, off, e) {
  view.setUint16(off, e.id & 0xFFFF, true);            off += 2;
  view.setUint8(off, (e.kind & 3) | ((e.sides & 7) << 2) | ((e.flags & 7) << 5)); off += 1;
  view.setUint8(off, e.sub & 0xFF);                    off += 1;
  view.setInt16(off, Math.round(e.x / 4), true);       off += 2;
  view.setInt16(off, Math.round(e.y / 4), true);       off += 2;
  view.setInt16(off, Math.round(e.angle * 5000), true); off += 2;
  view.setUint16(off, Math.round(e.r * 4), true);      off += 2;
  view.setUint8(off, e.color & 0xFF);                  off += 1;
  view.setUint8(off, e.health & 0xFF);                 off += 1;
  return off;
}

function readEntity(view, off, out) {
  out.id = view.getUint16(off, true);          off += 2;
  const packed = view.getUint8(off);           off += 1;
  out.kind = packed & 3;
  out.sides = (packed >> 2) & 7;
  out.flags = (packed >> 5) & 7;
  out.sub = view.getUint8(off);                off += 1;
  out.x = view.getInt16(off, true) * 4;        off += 2;
  out.y = view.getInt16(off, true) * 4;        off += 2;
  out.angle = view.getInt16(off, true) / 5000; off += 2;
  out.r = view.getUint16(off, true) / 4;       off += 2;
  out.color = view.getUint8(off);              off += 1;
  out.health = view.getUint8(off);             off += 1;
  return off;
}

module.exports = {
  C_JOIN, C_INPUT, C_STAT, C_TANK, C_PING, C_RESPAWN,
  S_WELCOME, S_SNAPSHOT, S_SELF, S_ROSTER, S_PONG, S_DIED,
  K_TANK, K_SHAPE, K_PROJ, COLOR_IDX, ENT_BYTES,
  writeEntity, readEntity
};
