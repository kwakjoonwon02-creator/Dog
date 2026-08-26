#!/usr/bin/env python3
"""Apps Script 에 붙여넣을 파일을 2개로 합친다.

    python3 tools/build_appsscript.py

결과: dist/appsscript/Code.gs, dist/appsscript/index.html

src/ 는 파일이 12개라 편집기에 하나씩 옮기기 번거롭다. include() 를 전부 인라인해서
`Code.gs` + `index` 두 개만 만들면 되게 한다. 서버 템플릿 변수(bootScores, execUrl)는
Apps Script 가 채워야 하므로 그대로 남긴다.
"""
import hashlib
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
INCLUDE = re.compile(r"<\?!=\s*include\('([\w_]+)'\);?\s*\?>")


def read(name):
    with open(os.path.join(SRC, name + ".html"), encoding="utf-8") as f:
        return f.read()


def build_version(parts):
    """소스 전체의 짧은 해시. 두 기기가 같은 버전을 보고 있는지 확인하는 데 쓴다."""
    h = hashlib.sha1("".join(parts).encode("utf-8")).hexdigest()[:7]
    return h


def inline():
    """index.html 의 include 를 전부 펼치고 버전을 박은 문자열을 돌려준다."""
    parts = []

    def grab(m):
        body = read(m.group(1))
        parts.append(body)
        return body

    out = INCLUDE.sub(grab, read("index"))
    return out.replace("__BUILD__", build_version(parts))


def main():
    out = os.path.join(ROOT, "dist", "appsscript")
    os.makedirs(out, exist_ok=True)

    html = ("<!-- 이 파일은 tools/build_appsscript.py 가 만든 것입니다.\n"
            "     원본은 src/ 이며, 고칠 때는 src/ 를 고치고 다시 생성하세요. -->\n"
            + inline())
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(html)
    shutil.copy(os.path.join(SRC, "Code.gs"), os.path.join(out, "Code.gs"))

    left = INCLUDE.findall(html)
    if left:
        print("남은 include: " + ", ".join(left), file=sys.stderr)
        sys.exit(1)
    print("dist/appsscript/Code.gs      %6d bytes" % os.path.getsize(os.path.join(out, "Code.gs")))
    print("dist/appsscript/index.html   %6d bytes" % len(html))


if __name__ == "__main__":
    main()
