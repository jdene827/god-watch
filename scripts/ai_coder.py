#!/usr/bin/env python3
"""Gemini AI Coder — 이슈 내용대로 코드를 고쳐 파일로 저장합니다. (신 관전)

워크플로(docs/ci.yml → .github/workflows/ci.yml)의 '실행 (scripts/ci.sh)' 단계에서
호출됩니다. rider-remote 에서 검증된 구조를 그대로 쓰되, 다음이 다릅니다.

  * 파일 개수 20개 제한 없음 — `app/src/**` 의 주요 소스·웹 파일을 모두 읽습니다.
    (vendor/three.min.js 같은 라이브러리 원본과 큰 바이너리는 제외)
  * 모델 폴백 순서: gemini-4-hydrogen → gemini-3.8-flash → gemini-3.5-flash-lite

입력:
  - /tmp/issue_title.txt, /tmp/issue_body.txt, /tmp/comment_body.txt
  - GEMINI_API_KEY, GEMINI_MODELS, ISSUE_NUMBER 환경변수
출력:
  - 변경된 파일들 (작업 폴더에 직접 기록)
  - /tmp/ai_summary.txt (PR 본문에 쓸 요약)
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

MAX_FILE_CHARS = 220000         # 이보다 큰 파일은 읽지 않습니다 (미니파이 라이브러리 등)

# 추론(thinking) 토큰 예산. None 이면 thinkingConfig 를 보내지 않는다(모델 기본값).
# 65536 출력 예산 중 추론이 대부분을 먹으면 마지막 파일이 잘리므로 낮게 고정한다.
THINKING_BUDGET = 1024
TOTAL_BUDGET_CHARS = 700000     # 프롬프트에 넣는 소스 총량
SKIP_PARTS = ("vendor/", ".min.js", ".min.css", "/build/", ".png", ".jpg", ".webp", ".keystore", ".jar")

api_key = os.environ.get("GEMINI_API_KEY", "").strip()
if not api_key:
    print("GEMINI_API_KEY가 비어 있습니다. 저장소 Settings → Secrets and variables → Actions 에 등록해 주세요.", file=sys.stderr)
    sys.exit(1)


def read(path):
    if not os.path.exists(path):
        return ""
    with open(path, "r", encoding="utf-8") as f:
        return f.read().strip()


issue_number = os.environ.get("ISSUE_NUMBER", "")
title = read("/tmp/issue_title.txt")
body = read("/tmp/issue_body.txt")
comment = read("/tmp/comment_body.txt")
spec = read("SPEC.md")
readme = read("README.md")

# ------------------------------------------------------------------ 파일 수집
files = subprocess.check_output(
    ["git", "ls-files", "app/src", "docs", "SPEC.md", "README.md"], text=True
).splitlines()

readable = []
for path in files:
    if any(p in path for p in SKIP_PARTS):
        continue
    if not os.path.exists(path):
        continue
    try:
        size = os.path.getsize(path)
    except OSError:
        continue
    if size == 0 or size > MAX_FILE_CHARS:
        continue
    readable.append(path)

# 웹/코드 파일을 앞쪽에 (수정이 잦은 파일 우선)
def priority(p):
    order = (".html", ".kt", ".xml", ".kts", ".py", ".sh", ".md", ".yml")
    for i, ext in enumerate(order):
        if p.endswith(ext):
            return i
    return len(order)

readable.sort(key=priority)

sources = {}
used = 0
for path in readable:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        continue
    if used + len(text) > TOTAL_BUDGET_CHARS and path not in ("app/src/main/assets/www/index.html",):
        continue
    sources[path] = text
    used += len(text)

GAME_FILE = "app/src/main/assets/www/index.html"
if GAME_FILE not in sources:
    print("게임 본체(%s)를 프롬프트에 넣지 못했습니다. 읽기 한도를 확인하세요." % GAME_FILE, file=sys.stderr)
    sys.exit(1)

file_list = "\n".join(readable)
print("읽은 파일 %d개 / 목록 %d개 / %d자" % (len(sources), len(readable), used), flush=True)

source_block = "\n\n".join(
    "<<<FILE %s>>>\n%s\n<<<END %s>>>" % (p, sources[p], p) for p in sources
)

prompt = """You are an Android + WebGL coding assistant working on repository jdene827/god-watch.

The product is "신 관전 (God Watch)": a god-view 3D sandbox where the player watches 4 randomly
generated tribes evolve from 원시시대 to 미래 and may only change time speed, weather, and give
blessings. The app is one full-screen Android WebView showing app/src/main/assets/www/index.html,
which is a single self-contained Three.js page (no npm, no build step, no bundler).

Obey SPEC.md strictly:
- Do NOT add any Android permission, Gradle dependency, or library. Three.js is vendored at
  app/src/main/assets/www/vendor/three.min.js: never read, edit, rename or delete it.
- Never write to `.github/`, `gradle/`, `gradle.properties`, `settings.gradle.kts`,
  root `build.gradle.kts`, `app/build.gradle.kts`, `scripts/`, or keystore files.
- Only edit files under `app/src/` (except `vendor/`), plus `README.md`, `SPEC.md`, `docs/`.
- Keep index.html a single file: no external script tags, no imports, no new assets.
- Keep the WebView contract: window.godwatchBack() returns true only when it handled the back
  press, and window.godwatchSave() persists the world.
- All user-facing text in Korean. Every name/era/weather word followed by a particle must go
  through the J() helper (J(word, '이/가') etc). Never hardcode 이/가/을/를/은/는 after a
  variable name — that is the bug the previous prototype shipped with.
- If you change the localStorage save schema, bump `v` in save/load and keep old saves loading
  gracefully or starting a fresh world.
- Performance: it runs on a Galaxy S24 Ultra phone at 60fps. Do not add per-frame allocations
  or per-frame DOM writes that scale with villager count.
- Keep the code ES2017-safe (no optional chaining, no object spread, no class fields): the page
  is validated with a strict parser.

=== SPEC.md ===
{spec}

=== README.md ===
{readme}

=== Issue #{issue_number}: {title} ===
{body}

Extra command from a comment:
{comment}

Repository files ({file_count} readable):
{file_list}

Current source files:
{sources}

Return ONLY valid JSON in this exact schema:
{{
  "summary": "short Korean summary of the change (1-3 lines)",
  "files": [
    {{"path": "app/src/main/assets/www/index.html", "content": "full updated file content"}}
  ]
}}
Inside the JSON strings, a backslash that is part of the code (for example a JS regex) must be
written as two backslashes, and a line break must be written as the two characters backslash-n.
The content value must be the complete file, but the JSON itself has to stay parseable.
Return the complete file content for every file you change, not a diff. Only include files you
actually change. If nothing should change, return an empty files array.
""".format(
    spec=spec, readme=readme, issue_number=issue_number, title=title, body=body,
    comment=comment, file_list=file_list, file_count=len(readable), sources=source_block,
)

models = [m.strip() for m in os.environ.get(
    "GEMINI_MODELS", "gemini-4-hydrogen,gemini-3.8-flash,gemini-3.5-flash-lite"
).split(",") if m.strip()]
print("모델 후보: " + " → ".join(models), flush=True)


def call(model, thinking_budget=THINKING_BUDGET):
    url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model
    generation = {
        "responseMimeType": "application/json",
        "temperature": 0.2,
        "maxOutputTokens": 65536,
    }
    # index.html(약 81KB)을 통째로 돌려받아야 하는데, 추론(thinking) 토큰이 maxOutputTokens
    # 를 먹으면 JSON 이 중간에서 잘려 파싱에 실패한다(2026-12-11 이슈 #1 첫 실행 실패).
    if thinking_budget is not None:
        generation["thinkingConfig"] = {"thinkingBudget": thinking_budget}
    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": generation,
    }).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
    )
    with urllib.request.urlopen(req, timeout=240) as resp:
        return json.loads(resp.read().decode("utf-8"))


def finish_reason(data):
    try:
        return str(data["candidates"][0].get("finishReason") or "")
    except (KeyError, IndexError, TypeError, AttributeError):
        return ""


def parse_answer(text):
    """Gemini 가 돌려준 JSON 을 읽습니다.

    긴 index.html 을 그대로 옮겨 적다 보면 모델이 JSON 에서 빠져나가지 않은
    역슬래시(`\\d`, `\\s` 등)나 줄바꿈을 그대로 넣는 경우가 있습니다. 그때는
    finishReason 이 STOP 이고 내용은 멀쩡한데 파싱만 실패하므로, 고칠 수 있는
    오류는 고쳐서 읽습니다.
    """
    candidates = [text]
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        candidates.append(text[start:end + 1])
    for candidate in list(candidates):
        # 올바르지 않은 \x 이스케이프를 \\x 로 되돌립니다.
        candidates.append(re.sub(r'\\(?![\\"/bfnrtu])', r'\\\\', candidate))
    last_err = None
    for candidate in candidates:
        for strict in (True, False):
            try:
                return json.loads(candidate, strict=strict)
            except json.JSONDecodeError as err:
                last_err = err
    raise last_err


def truncation_issue(result):
    """AI 가 파일 내용을 끝까지 옮겨 적지 못한 경우를 찾습니다."""
    for item in result.get("files", []):
        path = str(item.get("path", ""))
        content = item.get("content")
        if not isinstance(content, str):
            continue
        if path.endswith(".html") and "</html>" not in content[-3000:]:
            return "%s 가 끝까지 오지 않았습니다 (%d bytes)" % (path, len(content.encode("utf-8")))
    return ""


result = None
used_model = None
last_err = "알 수 없는 오류"
for round_no in range(3):
    if round_no > 0:
        print("재시도 라운드 %d — 60초 뒤 다시 시도합니다." % (round_no + 1), flush=True)
        time.sleep(60 * round_no)
    for model in models:
        for attempt in range(1, 4):
            try:
                resp_data = call(model)
                reason = finish_reason(resp_data)
                if reason == "MAX_TOKENS":
                    print("[%s] 시도 %d — 출력 한도(MAX_TOKENS)로 잘렸습니다. 다시 시도합니다." % (model, attempt), flush=True)
                    last_err = "%s → MAX_TOKENS" % model
                    time.sleep(5 * attempt)
                    continue
                try:
                    raw = resp_data["candidates"][0]["content"]["parts"][0]["text"].strip()
                except (KeyError, IndexError, TypeError):
                    print("[%s] 시도 %d — 응답에 텍스트가 없습니다: %s" % (
                        model, attempt, json.dumps(resp_data, ensure_ascii=False)[:600]), flush=True)
                    last_err = "%s → 응답 형식 이상" % model
                    continue
                if raw.startswith("```"):
                    raw = raw.split("\n", 1)[1] if "\n" in raw else raw
                    if raw.rstrip().endswith("```"):
                        raw = raw.rstrip()[:-3]
                try:
                    parsed = parse_answer(raw)
                except json.JSONDecodeError as err:
                    usage = resp_data.get("usageMetadata") or {}
                    print("응답 진단 — finishReason=%s, 길이=%d bytes, usage=%s, 마지막 오류=%s" % (
                        reason or "?", len(raw.encode("utf-8")),
                        json.dumps(usage, ensure_ascii=False), err), flush=True)
                    print("Gemini 응답을 JSON으로 읽지 못했습니다:\n" + raw[:1200] + "\n...\n" + raw[-800:],
                          file=sys.stderr)
                    last_err = "%s → JSON 파싱 실패: %s" % (model, err)
                    continue
                bad = truncation_issue(parsed)
                if bad:
                    print("[%s] 시도 %d — 응답이 중간에서 끊겼습니다: %s" % (model, attempt, bad), flush=True)
                    last_err = "%s → %s" % (model, bad)
                    continue
                result, used_model = parsed, model
                break
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")
                print("[%s] 시도 %d 실패 — HTTP %s: %s" % (model, attempt, e.code, detail[:400]), flush=True)
                last_err = "%s → HTTP %s: %s" % (model, e.code, detail[:300])
                if e.code == 400 and THINKING_BUDGET is not None and "thinking" in detail.lower():
                    print("[%s] thinkingConfig 미지원 — 추론 예산 없이 다시 시도합니다." % model, flush=True)
                    try:
                        without_budget = call(model, None)
                        if finish_reason(without_budget) != "MAX_TOKENS":
                            raw2 = without_budget["candidates"][0]["content"]["parts"][0]["text"].strip()
                            parsed2 = parse_answer(raw2)
                            if not truncation_issue(parsed2):
                                result, used_model = parsed2, model
                                break
                        last_err = "%s → MAX_TOKENS" % model
                    except Exception as retry_err:  # noqa: BLE001
                        last_err = "%s → %s: %s" % (model, type(retry_err).__name__, retry_err)
                if e.code in (400, 401, 403, 404):
                    break
                if e.code in (429, 500, 502, 503, 504):
                    # 쿼터(429)·혼잡(5xx)은 짧은 간격으로 다시 때리면 계속 막힙니다. 넉넉히 쉬었다 갑니다.
                    time.sleep(40 + 25 * attempt)
                else:
                    time.sleep(5 * attempt)
            except Exception as e:  # noqa: BLE001 — 네트워크·시간 초과 모두 같은 방식으로 재시도
                print("[%s] 시도 %d 실패 — %s: %s" % (model, attempt, type(e).__name__, e), flush=True)
                last_err = "%s → %s: %s" % (model, type(e).__name__, e)
                time.sleep(5 * attempt)
        if result:
            break
    if result:
        break

if not result:
    print("Gemini 호출이 모두 실패했습니다. 마지막 오류 — %s" % last_err, file=sys.stderr)
    sys.exit(1)
print("사용 모델: %s" % used_model, flush=True)


def allowed(path):
    if not path or ".." in path or path.startswith("/"):
        return False
    blocked = (".github/", "keystore", "gradle.properties", "local.properties", "gradle/",
               "scripts/", "vendor/", "build.gradle.kts", "settings.gradle.kts")
    if any(b in path for b in blocked):
        return False
    return (path.startswith("app/src/") or path in ("README.md", "SPEC.md")
            or path.startswith("docs/"))


changed = 0
for item in result.get("files", []):
    path = str(item.get("path", "")).lstrip("/")
    content = item.get("content", "")
    if not allowed(path):
        print("건너뜀(허용되지 않은 경로): %s" % path)
        continue
    if not isinstance(content, str) or not content.strip():
        print("건너뜀(내용 없음): %s" % path)
        continue
    if len(content) > 400000:
        print("건너뜀(너무 큼): %s" % path)
        continue
    # 기존 파일을 절반 이하로 줄이는 응답은 잘린 것으로 보고 거부합니다.
    if os.path.exists(path):
        old_size = os.path.getsize(path)
        if old_size > 2000 and len(content.encode("utf-8")) < old_size * 0.5:
            print("건너뜀(잘린 응답으로 의심): %s (%d → %d 바이트)" % (
                path, old_size, len(content.encode("utf-8"))))
            continue
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    print("수정: %s" % path)
    changed += 1

with open("/tmp/ai_summary.txt", "w", encoding="utf-8") as f:
    f.write(result.get("summary") or "AI 수정 완료")

if changed == 0:
    print("변경된 파일이 없습니다.", file=sys.stderr)
    sys.exit(1)
