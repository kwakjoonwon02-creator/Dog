/**
 * 브라우저와 서버가 공유하는 시뮬레이션을 Node 로 불러온다.
 *
 * src/js_data.html, js_core.html, js_world.html 세 파일은 DOM 을 참조하지 않으므로
 * <script> 태그만 벗겨내면 Node 에서 그대로 실행된다. 덕분에 클라이언트와 서버가
 * 완전히 같은 물리/피해 공식을 쓴다 (diepcustom 원본 수치 그대로).
 */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const SRC = path.join(__dirname, '..', 'src');
const SHARED_FILES = ['js_data', 'js_core', 'js_world'];

function strip(name) {
  const raw = fs.readFileSync(path.join(SRC, name + '.html'), 'utf8');
  return raw.replace(/<\/?script>/g, '');
}

function createWorld() {
  const sandbox = {
    Math, JSON, Object, Array, Number, String, Boolean, Int8Array, Uint8Array,
    Float32Array, Map, Set, Date, isNaN, parseInt, parseFloat, console,
    Infinity, NaN
  };
  sandbox.globalThis = sandbox;
  const ctx = vm.createContext(sandbox);
  const code = SHARED_FILES.map(strip).join('\n');
  vm.runInContext(code, ctx, { filename: 'shared.js' });
  return ctx;
}

module.exports = { createWorld, SHARED_FILES };
