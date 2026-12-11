# SPEC — 신 관전 (God Watch)

플레이어가 **신**이 되어 문명을 지켜보는 3D 샌드박스. 게임은 끝나지 않고, 신은 개입할 수 있는
것이 시간·날씨·은총뿐입니다. 이 문서는 AI Coder(그리고 사람)가 지켜야 하는 규칙입니다.

## 한 줄 정의

로우폴리 섬 위에서 4개 종족이 원시시대부터 미래까지 스스로 발전하고, 싸우고, 가정을 꾸린다.
플레이어는 관전하며 시간 배속·날씨·신의 은총만 건드린다. 문명은 저장되어 다시 열어도 이어진다.

## 구성

| 파일 | 역할 |
| --- | --- |
| `app/src/main/java/com/jdene/godwatch/MainActivity.kt` | 전체 화면 WebView 하나. assets를 `https://appassets.androidplatform.net` 으로 제공(WebViewAssetLoader), 몰입형 전체화면, 뒤로가기/저장 훅 호출 |
| `app/src/main/assets/www/index.html` | 게임 본체. **단일 파일** Three.js 신 관전 샌드박스 (HTML+CSS+JS) |
| `app/src/main/assets/www/vendor/three.min.js` | Three.js r160 배포본. **읽지도 고치지도 않습니다.** |
| `scripts/` | CI·AI Coder 스크립트 |
| `docs/ci.yml` | 워크플로 원문. 웹에서 `.github/workflows/ci.yml` 로 옮겨 설치 |

## 바꾸면 안 되는 것

1. **의존성·권한 금지** — Gradle 의존성, 라이브러리, Android 권한을 추가하지 않습니다.
2. **`vendor/` 불가침** — three.min.js 를 수정·삭제·교체하지 않습니다. CDN 스크립트 태그도 추가하지 않습니다
   (없을 때만 코드 안의 비상 폴백이 동작).
3. **index.html 단일 파일 유지** — 새 JS/CSS 파일, import, 번들러를 만들지 않습니다.
4. **WebView 계약**
   - `window.godwatchBack()` — 팝업/시트를 닫았으면 `true`, 아니면 `false` (앱 종료 허용).
   - `window.godwatchSave()` — 지금 상태를 저장.
   - `window.__godwatch` — 디버깅용 상태 훅 (`state()`, `world`, `weather()`, `bless()`).
5. **패키지/버전** — `applicationId = com.jdene.godwatch`, `minSdk 24`, `targetSdk 35` 를 유지합니다.
   `versionCode`/`versionName` 은 사람이 올립니다 (AI는 손대지 않음).
6. **ES2017 문법** — 옵셔널 체이닝(`?.`), 객체 전개(`{...a}`), 클래스 필드 금지.
   CI가 `node --check` 로 문법을 검사합니다.

## 한국어 문장 규칙 (중요)

이전 프로토타입은 "왕국시대**이** 열렸습니다", "날씨를 비**으로** 바꾸었습니다" 처럼 조사가 깨졌습니다.
그래서 이 저장소는 모든 조사를 `J()` 로 처리합니다.

```js
J(word, '이/가')    // 받침 있으면 이, 없으면 가
J(word, '을/를')
J(word, '은/는')
J(word, '과/와')
J(word, '으로/로')   // 받침 없음·ㄹ받침은 로, 그 외는 으로
```

**변수 이름 뒤에 `'이'`, `'가'`, `'을'`, `'를'`, `'은'`, `'는'`, `'과'`, `'와'`, `'으로'` 를
직접 붙이지 마세요.** 연대기 문장은 `log()` 로만 남기고, 새 문장을 만들 때도 `J()` 를 통과시키세요.

## 게임 규칙

- **시대**: `원시시대 → 고대 → 중세 → 근대 → 미래` (기술 임계값 0 / 130 / 380 / 820 / 1500).
  기술은 인구·지혜 특성·은총으로 쌓입니다. 시대가 오르면 중심 건물과 집 모양이 바뀝니다.
- **종족**: 4개. 종(인간·엘프·드워프·수인·정령족·거인족), 이름, 특성(용맹·지혜·번식·신앙·발명),
  초능력이 모두 무작위입니다.
- **주민**: 이름·역할·나이·초능력(드물게)·수명이 무작위. 농부는 농장 근처로, 전쟁 중이면 국경으로 갑니다.
- **신의 개입**: 시간 배속(정지·1·2·5·10배), 날씨(맑음·비·눈·번개), 은총(풍년·지혜·치유·영감, 각 30년).
  그 외에는 아무것도 바꿀 수 없습니다 (땅·종족·전쟁을 직접 조작하는 기능 금지).
- **연대기**: 하단에 최근 7줄. 종류별 색(시대=금색, 전쟁=붉은색, 신=하늘색, 자연=회색).
- **터치**: 주민 → 개인 정보, 건물 → 건물 정보, 종족 칩 → 종족 정보, 땅 → 지형 정보.

## 저장

`localStorage['godwatch.save.v3']` 에 JSON. 5년마다 자동 저장하고, 앱이 백그라운드로 갈 때
(`visibilitychange`)와 `pagehide` 에도 저장합니다. 형식:

```
{ v:3, seed, year, speed, weather, blessings, nextEventYear, eraAnnounced,
  tribes:[{id,name,species,color,traits,power,food,tech,era,atWar,warUntil,x,z,radius,leaderName,alive}],
  villagers:[{id,name,tribe,role,age,born,x,z,power,lifespan,notable}],
  buildings:[{id,tribe,type,x,z,year,rot}],
  chronicle:[{y,t,k}], seq:{v,b} }
```

스키마를 바꾸면 `v` 를 올리고, 예전 저장이 있으면 **새 세계로 시작**하거나 마이그레이션하세요.
지형은 `seed` 로 다시 만들기 때문에 저장에 좌표 배열을 넣지 않습니다.

## 성능

Galaxy S24 Ultra 기준 60fps 가 목표입니다.

- 주민은 `InstancedMesh` 2개(몸·머리)로 그립니다. 주민마다 `Mesh` 를 만들지 마세요.
- 매 프레임 새 객체/배열을 만들지 마세요 (`new THREE.Vector3()` 를 루프 안에서 쓰지 않기).
- 매 프레임 DOM 을 쓰지 마세요. HUD 는 값이 바뀔 때만 갱신합니다.
- 건물은 종족당 12개 안팎, 나무 460개 안팎을 상한으로 둡니다.

## 테스트

`bash scripts/check_web.sh` — 인라인 스크립트 문법 검사(잘린 파일 검사 포함). CI가 push/PR마다 실행합니다.
