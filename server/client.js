/**
 * src/ 의 Apps Script 템플릿을 단일 HTML 로 합쳐서 서빙한다.
 * (tools/build_standalone.py 와 같은 일을 하지만 서버가 직접 하므로
 *  배포 이미지에 파이썬이나 dist/ 가 필요 없다)
 */
'use strict';
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src');
const INCLUDE = /<\?!=\s*include\('([\w_]+)'\);?\s*\?>/g;

const HEAD = `<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<title>Diep Arena</title>
</head>
<body>
`;
const TAIL = '\n</body>\n</html>';

let cache = null;

function build() {
  const read = (n) => fs.readFileSync(path.join(SRC, n + '.html'), 'utf8');
  let body = read('index')
    .replace(INCLUDE, (_, name) => read(name))
    .replace('<?!= bootScores ?>', '[]')
    .replace('"<?!= execUrl ?>"', '""');
  return HEAD + body + TAIL;
}

function getClientHtml(useCache = true) {
  if (useCache && cache) return cache;
  cache = build();
  return cache;
}

module.exports = { getClientHtml };
