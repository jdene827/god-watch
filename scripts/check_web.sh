#!/usr/bin/env bash
# 게임 본편과 독립 디오라마 미리보기의 인라인 스크립트 문법을 검사합니다.
set -euo pipefail

for path in app/src/main/assets/www/index.html app/src/main/assets/www/visual-prototype.html app/src/main/assets/www/kingdom-world.html; do
  python3 - "$path" <<'PY'
import pathlib
import re
import sys

path = pathlib.Path(sys.argv[1])
if not path.exists():
    sys.exit(f"{path} 이 없습니다")
html = path.read_text(encoding="utf-8")
if "</html>" not in html:
    sys.exit(f"{path}: HTML 끝 태그가 없습니다")
scripts = re.findall(r"<script(?![^>]*src)[^>]*>(.*?)</script>", html, re.S)
if not scripts:
    sys.exit(f"{path}: 인라인 스크립트를 찾지 못했습니다")
pathlib.Path("/tmp/godwatch-inline.js").write_text("\n".join(scripts), encoding="utf-8")
print(f"{path}: 인라인 스크립트 {sum(map(len, scripts))}자 추출")
PY
  if command -v node >/dev/null 2>&1; then
    node --check /tmp/godwatch-inline.js
    echo "✅ $path 문법 OK"
  else
    echo "node 가 없어 문법 검사를 건너뜁니다."
  fi
done
