#!/usr/bin/env python3
"""Apps Script 템플릿을 브라우저에서 바로 열 수 있는 단일 HTML 로 만든다.

    python3 tools/build_standalone.py > dist/game.html

Apps Script 없이 테스트할 때 쓴다. 멀티는 LocalTransport(같은 브라우저의 탭 간)로 동작하고
WebRTC 직통도 그대로 시험할 수 있다.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_appsscript import inline   # noqa: E402  (인라이너를 공유한다)

HEAD = """<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<title>Diep Arena</title>
</head>
<body>
"""

body = inline().replace("<?!= bootScores ?>", "[]").replace('"<?!= execUrl ?>"', '""')
print(HEAD + body + "\n</body>\n</html>")
