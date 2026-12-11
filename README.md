# 신 관전 (God Watch)

플레이어가 **신**이 되어 문명을 지켜보는 3D 샌드박스 게임입니다.
로우폴리 섬 위에서 네 종족이 원시시대부터 미래까지 스스로 발전하고, 싸우고, 가정을 꾸립니다.
신이 할 수 있는 일은 **시간 배속 · 날씨 · 신의 은총** 뿐입니다. 세계는 삭제하지 않는 한 끝나지 않습니다.

- 안드로이드 앱: 전체 화면 WebView 하나 (`MainActivity.kt`)
- 게임 본체: `app/src/main/assets/www/index.html` — Three.js 단일 파일
- `versionCode 2`, `versionName 0.1.1`, `applicationId com.jdene.godwatch`, `minSdk 24`, `targetSdk 35`

## 0.1.1 — 실행 직후 종료 대응 (2026-12-11)

0.1.0 을 폰에 설치하니 켜자마자 꺼지는 문제가 있었습니다. 0.1.1 에서는

- 화면(루트 뷰)을 붙인 **뒤에** 전체화면으로 전환하고(`setContentView` → `webView.post { hideSystemBars() }`),
  `insetsController` 접근을 `try/catch` 로 감쌌습니다.
- WebView 생성·설정·로드 전체를 `try/catch` 로 감싸, 실패하면 앱이 죽는 대신
  화면에 사유를 보여 주고(누르면 재시작) 넘어갑니다.
- `onPause`/`onResume`/`onDestroy`/뒤로가기도 `webView != null` 가드를 두고 예외를 삼킵니다.
- 웹 쪽도 부팅 예외를 `window.onerror` 로 잡아 검은 화면 대신 원인을 표시하고,
  WebGL 을 못 열면 안내 문구를 남깁니다. 부팅 성공 시 `godwatch:ready` 를 logcat 에 남깁니다.
- 그래도 잡지 못한 예외(WebView 내부 스레드 등)는 앱 내부 `last_crash.txt` 에 기록되고,
  **다음 실행 화면에 그 내용이 그대로 나옵니다**(누르면 지우고 다시 시작). 조용히 꺼지는 일을 없애기 위한 장치입니다.
- **에뮬레이터 실행 검증 CI**(`docs/launch-smoke.yml`)를 추가했습니다.
  빌드만 통과하고 실행이 안 되는 일을 막기 위해, 에뮬레이터에서 앱을 실제로 띄워
  프로세스 생존·크래시 버퍼·`godwatch:ready` 를 확인합니다.
  (워크플로 권한 때문에 원문은 `docs/` 에 두었습니다 — `docs/ci.yml` 과 같은 방식으로 옮기면 됩니다)

## 지금 되는 것 (0.1.0)

| 항목 | 내용 |
| --- | --- |
| 지형 | 시드 기반 로우폴리 섬/대륙 (산·숲·들판·모래사장·바다), 나무·바위·구름 |
| 종족 | 4종족. 종(인간·엘프·드워프·수인·정령족·거인족)·이름·특성 5종·초능력이 모두 무작위 |
| 시대 | 원시시대 → 고대 → 중세 → 근대 → 미래 (기술 축적으로 발전, 건물 외형이 시대별로 바뀜) |
| 주민·건물 | 이름·역할·나이·수명, 집·농장·작업장·기념물·중심 건물, 걷는 애니메이션 |
| 신의 개입 | 시간 배속(정지·1·2·5·10배), 날씨(맑음·비·눈·번개), 은총(풍년·지혜·치유·영감, 각 30년) |
| 연대기 | 하단 실시간 뉴스피드 (한국어 조사 자동 처리, `J()` 헬퍼) |
| 터치 | 주민·건물·종족·땅을 누르면 정보 팝업, 드래그로 회전, 두 손가락으로 확대 |
| 저장 | `localStorage` 자동 저장 (5년마다 + 백그라운드 진입 시). 다시 실행하면 문명이 이어짐 |

## 만드는 방법

### 1) 폰에 바로 설치 (Debug APK)

CI가 만들어 주는 APK를 받는 방법:

1. 저장소 **Actions** 탭 → 가장 최근 성공한 실행 → 아래 **Artifacts** 의 `god-watch-debug-apk` 다운로드
2. 압축을 풀면 `app-debug.apk` → 폰으로 옮겨 설치 (출처를 알 수 없는 앱 허용 필요)

PC에서 직접 빌드하려면 (Android SDK + JDK 17):

```bash
./gradlew :app:assembleDebug          # → app/build/outputs/apk/debug/app-debug.apk
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

### 2) `.github/workflows/ci.yml` 설치 (한 번만, 웹에서)

GitHub 앱 권한상 워크플로 파일은 이 저장소에 직접 푸시할 수 없습니다.
워크플로 전문은 **`docs/ci.yml`** 에 있으니, 아래 순서로 한 번만 옮겨 주세요.

1. https://github.com/jdene827/god-watch/new/main → 파일 이름에
   `.github/workflows/ci.yml` 입력 (`.github/workflows/` 폴더가 자동으로 만들어집니다)
2. 내용은 `docs/ci.yml` 을 그대로 붙여넣기 →
   원문: https://raw.githubusercontent.com/jdene827/god-watch/main/docs/ci.yml
3. **Settings → Actions → General → Workflow permissions**
   - `Read and write permissions` 선택
   - `Allow GitHub Actions to create and approve pull requests` 체크 (AI Coder가 PR을 만들려면 필요)
4. **Settings → Secrets and variables → Actions** 에 `GEMINI_API_KEY` 가 있는지 확인

설치 후에는 `main` 에 푸시하거나, PR을 열거나, `ai-code` 라벨을 붙인 이슈를 만들 때 자동으로 돕니다.

### 3) AI에게 시키기 (AI Coder)

- 이슈를 만들고 라벨 **`ai-code`** 를 붙이면, Gemini가 `app/src/**` 전체를 읽고 코드를 고쳐 **PR**을 만듭니다.
- 이미 있는 이슈에는 댓글로 **`/ai 내용`** 을 달면 됩니다.
- 모델 폴백: `gemini-4-hydrogen` → `gemini-3.8-flash` → `gemini-3.5-flash-lite`
- 파일 개수 제한 없이 `app/src/**` 를 읽습니다 (`vendor/`, 60KB 초과 파일 제외).
- AI는 `app/src/**`, `README.md`, `SPEC.md`, `docs/**` 만 고칩니다.
  `.github/`, `gradle/`, `scripts/`, `build.gradle.kts`, 키스토어는 건드리지 못하게 막혀 있습니다.
- 게임 규칙과 금지 사항은 **`SPEC.md`** 에 있습니다. AI도 이 문서를 먼저 읽습니다.

## 서명 키

- `app/debug.keystore` — 고정 디버그 키(PKCS12, 별칭 `androiddebugkey`, 비밀번호 `android`).
  저장소에 함께 올려 두었기 때문에, 새로 빌드한 APK가 폰에 설치된 것 위로 **덮어 설치**됩니다.
- **Play 스토어용 `.aab`**: 스토어에 올릴 때는 이 키를 쓰지 말고 새 업로드 키를 만드세요.

  ```bash
  keytool -genkeypair -v -keystore upload-keystore.jks -alias upload \
    -keyalg RSA -keysize 2048 -validity 10000
  ```

  그리고 저장소 루트에 `keystore.properties` 를 만들어 두면 릴리스 빌드가 그 키로 서명됩니다
  (`.gitignore` 에 포함되어 커밋되지 않습니다):

  ```properties
  storeFile=upload-keystore.jks
  storeType=JKS
  storePassword=********
  keyAlias=upload
  keyPassword=********
  ```

  ```bash
  ./gradlew :app:bundleRelease   # → app/build/outputs/bundle/release/app-release.aab
  ```

  현재는 `keystore.properties` 가 없으면 릴리스도 디버그 키로 서명되어 `.aab` 생성 자체는 됩니다.
  (`Play Console` 은 업로드 시 별도 키를 요구합니다.)

## 구조

```
app/src/main/java/com/jdene/godwatch/MainActivity.kt   전체 화면 WebView
app/src/main/assets/www/index.html                     게임 본체 (단일 파일)
app/src/main/assets/www/vendor/three.min.js            Three.js r160 (수정 금지)
scripts/ai_coder.py                                    Gemini 코드 수정 (전체 소스 읽기)
scripts/ci.sh                                          빌드 or AI 모드 실행
scripts/publish.sh                                     AI 결과 → 브랜치 → PR
scripts/check_web.sh                                   인라인 스크립트 문법 검사
scripts/smoke_launch.sh                                에뮬레이터 실행 검증 (크래시·웹 부팅 확인)
docs/launch-smoke.yml                                  실행 검증 CI 원문 (.github/workflows/launch-smoke.yml 로 복사)
docs/ci.yml                                            워크플로 원문 (.github/workflows/ci.yml 로 복사)
SPEC.md                                                게임·기술 규칙 (AI도 준수)
```

## 문제가 생기면

| 증상 | 확인할 것 |
| --- | --- |
| 화면이 검게만 나온다 | WebView가 WebGL을 못 켠 경우. 앱 재실행, 크롬 WebView 업데이트 |
| 문명이 초기화된다 | WebView 저장소가 지워졌는지 확인. `domStorageEnabled` 와 `WebViewAssetLoader` 사용 중 |
| APK 설치가 안 된다 | 예전에 다른 키로 설치한 앱이 있으면 먼저 삭제 후 설치 |
| Actions가 PR을 못 만든다 | Settings → Actions → General 의 PR 생성 권한 체크 |
| AI가 파일을 못 고친다 | `GEMINI_API_KEY` 시크릿, 모델 한도(429) 확인 — 3개 모델로 자동 재시도합니다 |
