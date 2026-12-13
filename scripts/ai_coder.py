#!/usr/bin/env python3
"""AI Coder — 이슈 내용대로 코드를 고쳐 파일로 저장합니다. (신 관전, Gemini → 보조 AI 폴백)

워크플로(docs/ci.yml → .github/workflows/ci.yml)의 '실행 (scripts/ci.sh)' 단계에서
호출됩니다. rider-remote 에서 검증된 구조를 그대로 쓰되, 다음이 다릅니다.

  * 파일 개수 20개 제한 없음 — `app/src/**` 의 주요 소스·웹 파일을 모두 읽습니다.
    (vendor/three.min.js 같은 라이브러리 원본과 큰 바이너리는 제외)
  * 모델 폴백 순서: gemini-4-hydrogen → gemini-3.8-flash → gemini-3.5-flash-lite
  * Gemini 가 429/503/타임아웃/잘림으로 막히거나 GEMINI_API_KEY 가 없으면, 무료 보조 AI
    (OPENROUTER_API_KEY / GROQ_API_KEY / NVIDIA_API_KEY / AI_FALLBACK_*)로 자동 전환합니다.
    GitHub Models 추론 API 는 2026-07-30 종료되어 쓰지 않습니다.

입력:
  - /tmp/issue_title.txt, /tmp/issue_body.txt, /tmp/comment_body.txt
  - GEMINI_API_KEY, GEMINI_MODELS, ISSUE_NUMBER 환경변수
출력:
  - 변경된 파일들 (작업 폴더에 직접 기록)
  - /tmp/ai_summary.txt (PR 본문에 쓸 요약), /tmp/ai_model.txt (사용한 모델 이름)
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
SKIP_PARTS = ("vendor/", ".min.js", ".min.css", "/build/", ".png", ".jpg", ".webp", ".keystore", ".jar", ".glb", ".gltf", ".bin")
GAME_FILE = "app/src/main/assets/www/index.html"

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()


def log(message):
    print(message, flush=True)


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
hint = "\n".join([title, body, comment])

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


def collect_sources(budget=TOTAL_BUDGET_CHARS):
    sources = {}
    used = 0
    for path in readable:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        if used + len(text) > budget and path != GAME_FILE:
            continue
        sources[path] = text
        used += len(text)
    return sources


def trim_sources(sources, budget):
    """보조 AI의 입력 한도에 맞춰 이슈에 나온 파일 위주로 컨텍스트를 줄입니다."""
    total = sum(len(value.encode("utf-8")) for value in sources.values())
    if total <= budget:
        return sources
    named = [path for path in sources if path in hint or os.path.basename(path) in hint]
    rest = sorted((path for path in sources if path not in named), key=lambda p: len(sources[p]))
    picked, used = {}, 0
    for path in named + rest:
        if path in picked:
            continue
        cost = len(sources[path].encode("utf-8"))
        if used + cost > budget:
            continue
        picked[path] = sources[path]
        used += cost
    log("보조 AI 입력 한도(%d bytes)에 맞춰 파일 %d개 → %d개로 줄였습니다." % (budget, len(sources), len(picked)))
    return picked


def build_prompt(sources):
    file_list = "\n".join(readable)
    source_block = "\n\n".join(
        "<<<FILE %s>>>\n%s\n<<<END %s>>>" % (p, sources[p], p) for p in sources
    )
    return """You are an Android + WebGL coding assistant working on repository jdene827/god-watch.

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


sources = collect_sources()
if GAME_FILE not in sources:
    print("게임 본체(%s)를 프롬프트에 넣지 못했습니다. 읽기 한도를 확인하세요." % GAME_FILE, file=sys.stderr)
    sys.exit(1)
log("읽은 파일 %d개 / 목록 %d개 / %d자" % (len(sources), len(readable), sum(len(v) for v in sources.values())))
prompt = build_prompt(sources)


# --------------------------------------------------------------------------- Gemini


def call_gemini(model, thinking_budget=THINKING_BUDGET):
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
        headers={"Content-Type": "application/json", "x-goog-api-key": GEMINI_API_KEY},
    )
    with urllib.request.urlopen(req, timeout=240) as resp:
        return json.loads(resp.read().decode("utf-8"))


def finish_reason(data):
    try:
        return str(data["candidates"][0].get("finishReason") or "")
    except (KeyError, IndexError, TypeError, AttributeError):
        return ""


def parse_answer(text):
    """모델이 돌려준 JSON 을 읽습니다.

    긴 index.html 을 그대로 옮겨 적다 보면 모델이 JSON 에서 빠져나가지 않은
    역슬래시(`\\d`, `\\s` 등)나 줄바꿈을 그대로 넣는 경우가 있다. 그때는
    finishReason 이 STOP 이고 내용은 멀쩡한데 파싱만 실패하므로, 고칠 수 있는
    오류는 고쳐서 읽는다.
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


def ask_gemini(models):
    """Gemini 를 순서대로 호출합니다. 모두 실패하면 (None, 오류)를 돌려줍니다."""
    last_err = "알 수 없는 오류"
    for round_no in range(3):
        if round_no > 0:
            log("재시도 라운드 %d — 60초 뒤 다시 시도합니다." % (round_no + 1))
            time.sleep(60 * round_no)
        for model in models:
            for attempt in range(1, 4):
                try:
                    resp_data = call_gemini(model)
                    reason = finish_reason(resp_data)
                    if reason == "MAX_TOKENS":
                        log("[%s] 시도 %d — 출력 한도(MAX_TOKENS)로 잘렸습니다. 다시 시도합니다." % (model, attempt))
                        last_err = "%s → MAX_TOKENS" % model
                        time.sleep(5 * attempt)
                        continue
                    try:
                        raw = resp_data["candidates"][0]["content"]["parts"][0]["text"].strip()
                    except (KeyError, IndexError, TypeError):
                        log("[%s] 시도 %d — 응답에 텍스트가 없습니다: %s" % (
                            model, attempt, json.dumps(resp_data, ensure_ascii=False)[:600]))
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
                        log("응답 진단 — finishReason=%s, 길이=%d bytes, usage=%s, 마지막 오류=%s" % (
                            reason or "?", len(raw.encode("utf-8")),
                            json.dumps(usage, ensure_ascii=False), err))
                        log("Gemini 응답을 JSON으로 읽지 못했습니다:\n" + raw[:1200] + "\n...\n" + raw[-800:])
                        last_err = "%s → JSON 파싱 실패: %s" % (model, err)
                        continue
                    bad = truncation_issue(parsed)
                    if bad:
                        log("[%s] 시도 %d — 응답이 중간에서 끊겼습니다: %s" % (model, attempt, bad))
                        last_err = "%s → %s" % (model, bad)
                        continue
                    return parsed, model
                except urllib.error.HTTPError as e:
                    detail = e.read().decode("utf-8", "replace")
                    log("[%s] 시도 %d 실패 — HTTP %s: %s" % (model, attempt, e.code, detail[:400]))
                    last_err = "%s → HTTP %s: %s" % (model, e.code, detail[:300])
                    if e.code == 400 and THINKING_BUDGET is not None and "thinking" in detail.lower():
                        log("[%s] thinkingConfig 미지원 — 추론 예산 없이 다시 시도합니다." % model)
                        try:
                            without_budget = call_gemini(model, None)
                            if finish_reason(without_budget) != "MAX_TOKENS":
                                raw2 = without_budget["candidates"][0]["content"]["parts"][0]["text"].strip()
                                parsed2 = parse_answer(raw2)
                                if not truncation_issue(parsed2):
                                    return parsed2, model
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
                    log("[%s] 시도 %d 실패 — %s: %s" % (model, attempt, type(e).__name__, e))
                    last_err = "%s → %s: %s" % (model, type(e).__name__, e)
                    time.sleep(5 * attempt)
    log("Gemini 호출이 모두 실패했습니다. 마지막 오류 — %s" % last_err)
    return None, last_err


# --------------------------------------------------------------------------- 보조 AI (폴백)
#
# 2026-07-30 GitHub Models 추론 API가 완전히 종료되었습니다(models.github.ai 는 지금
# 200 + 본문 "OK" 만 돌려줍니다). 그래서 GITHUB_TOKEN 만으로 부르는 무료 보조 AI는 쓸 수
# 없고, OpenAI 호환 chat/completions 를 주는 무료 티어를 순서대로 씁니다. 키가 등록된
# 제공자만 호출하므로, 아무 것도 넣지 않으면 지금과 똑같이 Gemini 만 씁니다.

AI_FALLBACK_HELP = (
    "보조 AI를 쓰려면 저장소 Settings → Secrets and variables → Actions 에 아래 중 하나를 등록하세요"
    "(모두 카드 없이 무료 키 발급).\n"
    "  - OPENROUTER_API_KEY  https://openrouter.ai/keys  — ':free' 모델을 자동으로 골라 쓴다(권장)\n"
    "  - GROQ_API_KEY        https://console.groq.com/keys\n"
    "  - NVIDIA_API_KEY      https://build.nvidia.com\n"
    "  - AI_FALLBACK_BASE_URL + AI_FALLBACK_API_KEY (+ AI_FALLBACK_MODELS)\n"
)

# (이름, 시작 주소, 키 환경변수, 모델 환경변수, 기본 모델, 프롬프트 입력 한도 bytes)
FALLBACK_PRESETS = (
    ("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", "OPENROUTER_MODELS", "", 600_000),
    ("nvidia", "https://integrate.api.nvidia.com/v1", "NVIDIA_API_KEY", "NVIDIA_MODELS", "", 200_000),
    ("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", "GROQ_MODELS",
     "openai/gpt-oss-120b,openai/gpt-oss-20b,qwen/qwen3.8-27b", 24_000),
)

# 무료 티어는 출력 한도가 4K~8K인 모델이 많습니다. 너무 크게 요청하면 400으로 거절되므로 8192로 둡니다.
FALLBACK_MAX_OUTPUT = int(os.environ.get("AI_FALLBACK_MAX_OUTPUT_TOKENS", "8192"))


def _provider(name, url, key, models_env, defaults, max_prompt):
    models = [item.strip() for item in (models_env or "").split(",") if item.strip()]
    return {
        "name": name,
        "base_url": url.rstrip("/"),
        "key": key,
        "models": models or [item.strip() for item in defaults.split(",") if item.strip()],
        "max_prompt": max_prompt,
    }


def fallback_providers():
    """키가 등록된 보조 AI만 앞에서부터 모읍니다."""
    providers = []
    custom_url = os.environ.get("AI_FALLBACK_BASE_URL", "").strip()
    custom_key = os.environ.get("AI_FALLBACK_API_KEY", "").strip()
    if custom_url and custom_key:
        providers.append(_provider(
            "custom", custom_url, custom_key, os.environ.get("AI_FALLBACK_MODELS", ""), "",
            int(os.environ.get("AI_FALLBACK_MAX_PROMPT_BYTES", "240000")),
        ))
    for name, url, key_env, models_env, defaults, max_prompt in FALLBACK_PRESETS:
        key = os.environ.get(key_env, "").strip()
        if key:
            providers.append(_provider(name, url, key, os.environ.get(models_env, ""), defaults, max_prompt))
    return providers


def discover_models(provider):
    """모델 이름을 모르면 제공자의 /models 에서 쓸 만한 것을 골라 옵니다."""
    try:
        request = urllib.request.Request(
            provider["base_url"] + "/models",
            headers={"Authorization": "Bearer " + provider["key"], "Accept": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = json.loads(response.read().decode("utf-8", "replace"))
    except Exception as error:  # noqa: BLE001 — 모델 목록을 못 받아도 다른 제공자를 쓰면 된다
        log("[%s] 모델 목록을 받지 못했습니다 — %s: %s" % (provider["name"], type(error).__name__, error))
        return []
    items = payload.get("data") if isinstance(payload, dict) else payload
    skip = ("embed", "whisper", "tts", "guard", "rerank", "moderation", "image", "audio", "ocr")
    picked = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        model_id = str(item.get("id") or "")
        if not model_id or any(word in model_id.lower() for word in skip):
            continue
        if provider["name"] == "openrouter" and not model_id.endswith(":free"):
            continue
        picked.append((int(item.get("context_length") or 0), model_id))
    picked.sort(reverse=True)
    return [model_id for _, model_id in picked[:3]]


def call_openai_compatible(provider, model, text):
    """OpenAI 호환 chat/completions 호출. 본문 텍스트만 돌려줍니다."""
    body = {
        "model": model,
        "messages": [{"role": "user", "content": text}],
        "temperature": 0.2,
        "max_tokens": FALLBACK_MAX_OUTPUT,
        "stream": False,
    }
    request = urllib.request.Request(
        provider["base_url"] + "/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": "Bearer " + provider["key"],
            "HTTP-Referer": "https://github.com/" + os.environ.get("GITHUB_REPOSITORY", "jdene827"),
            "X-Title": "ai-coder",
        },
    )
    with urllib.request.urlopen(request, timeout=240) as response:
        raw = response.read().decode("utf-8", "replace")
    if not raw.lstrip().startswith("{"):
        # 종료된 GitHub Models 처럼 200 + "OK" 만 주는 응답을 걸러냅니다.
        raise ValueError("%s 응답이 JSON이 아닙니다: %r" % (model, raw[:200]))
    data = json.loads(raw)
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise ValueError("%s 응답에 content가 없습니다: %s" % (model, json.dumps(data, ensure_ascii=False)[:400]))
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return str(content or "").strip()


def ask_fallback():
    """보조 AI를 순서대로 호출합니다. 성공하면 (결과, 모델이름), 모두 실패하면 (None, 오류)."""
    providers = fallback_providers()
    if not providers:
        return None, "보조 AI 키가 없습니다."
    last_err = "알 수 없는 오류"
    for provider in providers:
        models = provider["models"] or discover_models(provider)
        if not models:
            log("[%s] 쓸 모델이 없어 건너뜁니다." % provider["name"])
            continue
        trimmed = trim_sources(sources, provider["max_prompt"])
        if GAME_FILE not in trimmed:
            log("[%s] 입력 한도(%d bytes)가 작아 게임 본체(index.html)를 넣지 못했습니다 — 건너뜁니다."
                % (provider["name"], provider["max_prompt"]))
            last_err = "%s → 입력 한도 초과" % provider["name"]
            continue
        small_prompt = build_prompt(trimmed)
        log("[%s] 보조 AI 시도 — 프롬프트 %d bytes, 후보 %s" % (
            provider["name"], len(small_prompt.encode("utf-8")), ", ".join(models)))
        provider_blocked = False
        for model in models:
            for attempt in (1, 2):
                try:
                    log("[%s/%s] 호출 시도 %d" % (provider["name"], model, attempt))
                    text = call_openai_compatible(provider, model, small_prompt)
                except urllib.error.HTTPError as error:
                    detail = error.read().decode("utf-8", "replace")
                    log("[%s/%s] 시도 %d 실패 — HTTP %s: %s" % (provider["name"], model, attempt, error.code, detail[:300]))
                    last_err = "%s/%s → HTTP %s" % (provider["name"], model, error.code)
                    if error.code in (401, 403):
                        provider_blocked = True
                        break
                    if error.code in (400, 404, 429):
                        break
                    time.sleep(5 * attempt)
                    continue
                except Exception as error:  # noqa: BLE001 — 네트워크·타임아웃 모두 다음 모델로
                    log("[%s/%s] 시도 %d 실패 — %s: %s" % (provider["name"], model, attempt, type(error).__name__, error))
                    last_err = "%s/%s → %s: %s" % (provider["name"], model, type(error).__name__, error)
                    time.sleep(5 * attempt)
                    continue
                if text.startswith("```"):
                    text = text.split("\n", 1)[1] if "\n" in text else text
                    if text.rstrip().endswith("```"):
                        text = text.rstrip()[:-3]
                try:
                    parsed = parse_answer(text)
                except json.JSONDecodeError as err:
                    log("[%s/%s] 응답을 JSON으로 읽지 못했습니다: %s" % (provider["name"], model, err))
                    log("---- 응답 앞부분 ----\n" + text[:600])
                    last_err = "%s/%s → JSON 파싱 실패" % (provider["name"], model)
                    break
                bad = truncation_issue(parsed)
                if bad:
                    log("[%s/%s] 응답이 중간에서 끊겼습니다: %s" % (provider["name"], model, bad))
                    last_err = "%s/%s → %s" % (provider["name"], model, bad)
                    break
                log("[%s/%s] 응답 %d자 — 파일 %d개" % (provider["name"], model, len(text), len(parsed.get("files") or [])))
                return parsed, "%s/%s" % (provider["name"], model)
            if provider_blocked:
                break
    return None, last_err


# --------------------------------------------------------------------------- 실행

if GEMINI_API_KEY:
    models = [m.strip() for m in os.environ.get(
        "GEMINI_MODELS", "gemini-4-hydrogen,gemini-3.8-flash,gemini-3.5-flash-lite"
    ).split(",") if m.strip()]
    log("모델 후보: " + " → ".join(models))
    result, used_model = ask_gemini(models)
else:
    result, used_model = None, "GEMINI_API_KEY가 비어 있습니다."
    log("GEMINI_API_KEY가 비어 있습니다 → 보조 AI로 전환합니다.")

if result is None:
    log("보조 AI로 전환합니다. (%s)" % used_model)
    result, used_model = ask_fallback()
    if result is None:
        print("Gemini 호출·응답이 모두 실패했습니다. 마지막 오류 — %s\n%s" % (used_model, AI_FALLBACK_HELP),
              file=sys.stderr)
        sys.exit(1)

log("사용 모델: %s" % used_model)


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
with open("/tmp/ai_model.txt", "w", encoding="utf-8") as f:
    f.write(str(used_model))

if changed == 0:
    print("변경된 파일이 없습니다.", file=sys.stderr)
    sys.exit(1)
