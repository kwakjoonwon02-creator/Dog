#!/usr/bin/env python3
"""Apps Script 템플릿을 단일 HTML 파일로 합친다.

  python3 tools/build_standalone.py > dist/game.html

Apps Script 없이 브라우저에서 바로 열어 테스트할 수 있고,
멀티는 LocalTransport(같은 브라우저의 탭 간 통신)로 동작한다.
"""
import os
import re
import sys

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")


def read(name):
    with open(os.path.join(SRC, name), encoding="utf-8") as f:
        return f.read()


def expand(text):
    def sub(m):
        return read(m.group(1) + ".html")
    text = re.sub(r"<\?!=\s*include\('([\w_]+)'\);?\s*\?>", sub, text)
    text = text.replace("<?!= bootScores ?>", "[]")
    text = text.replace('"<?!= execUrl ?>"', '""')
    return text


body = expand(read("index.html"))
print("""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no, viewport-fit=cover">
<title>Diep Arena</title>
</head>
<body>
""" + body + """
</body>
</html>""")
