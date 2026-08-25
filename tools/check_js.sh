#!/usr/bin/env bash
# Apps Script HTML 파일에서 <script> 본문만 뽑아 문법 검사
set -e
for f in "$@"; do
  tmp=$(mktemp /tmp/chk_XXXX.js)
  sed -e '1{/^<script>/d}' -e '${/^<\/script>$/d}' "$f" > "$tmp"
  if node --check "$tmp"; then echo "OK  $f"; else echo "FAIL $f"; exit 1; fi
  rm -f "$tmp"
done
