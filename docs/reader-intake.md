# 공개 교재 의견 접수

공개 Pages의 장과 부록에서 질문과 수정 제안을 작성할 수 있다. 작성 창은 한국어와 영어를 지원하며 두 언어 모두 VLIW 원문의 같은 위치를 인용한다. 공개에 동의하고 Turnstile 확인을 마치면 전용 봇이 [공개 교재 저장소](https://github.com/Maokami/vliw-compiler-book)에 `textbook feedback` Issue를 만든다. 질문에는 `question` 라벨도 붙고 해당 장의 최근 질문에서 GitHub Q&A와 함께 조회된다. GitHub가 발급한 번호와 링크는 같은 창에 표시한다. GitHub의 직접 교정 요청과 Q&A도 기존 수신 대상으로 남는다.

## 게시와 수신 경로

같은 저장소의 `main` 검사 → **Publish GitHub Pages edition** → Pages artifact 배포 → [공개 Pages](https://maokami.github.io/vliw-compiler-book/) 순서다. 공개 빌드가 내보내는 위치 목록은 장별 `course/locations/<장>.json`의 리비전과 앵커다. Worker는 제출된 장의 이 공개 JSON만 조회하고, 확인한 위치에서 공개 링크를 구성한다. 같은 저장소나 Sites의 D1에 접근할 자격 증명이 필요 없다.

공개 App Issue는 사람의 `textbook feedback` Issue와 같은 기존 [동기화](feedback-sync.md)에 들어간다. 이번 운영 기준에서 공개 저장소에 즉시 dispatch 워크플로가 없으므로 같은 저장소의 **Sync reader feedback** 예약 또는 수동 실행으로 수신한다.

기존 판본과 영수증이 섞이지 않도록 새 Worker 이름과 독립 Durable Object를 사용한다. 기존 전용 Worker의 설치·키·저장은 옛 판본의 검증 기간 동안 유지한다.

## 계정 담당자의 활성화 순서

1. 독립 리뷰와 CI 후 정본을 병합하고 [공개 리비전](https://maokami.github.io/vliw-compiler-book/release.json)을 확인한다. **Sync reader feedback**의 `READER_FEEDBACK_SYNC=true`와 공개 저장소의 `textbook feedback`, `question` 라벨을 확인한다.
2. Webhook을 끄고 Issues read/write 및 자동 부여된 Metadata read만 갖는 VLIW 전용 GitHub App을 만든다. 설치 범위를 `Maokami/vliw-compiler-book` 한 곳으로 제한한다. PL 키와 draft PR App은 별도로 관리한다. Worker는 설치 토큰의 저장소와 Issues 권한도 명시적으로 제한한다. [GitHub 설치 토큰](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-as-a-github-app-installation)
3. Workers Free 계정에 VLIW용 Managed Turnstile 위젯을 만들고 `maokami.github.io`를 추가한다. Pre-clearance는 끈다. Worker는 이 위젯의 Secret으로 호스트와 `vliw-feedback` 액션을 확인한다. 같은 호스트에 게시된 프로젝트마다 별도 위젯과 자격 증명을 사용한다. [Turnstile 위젯 설정](https://developers.cloudflare.com/turnstile/get-started/widget-management/dashboard/)
4. 검토한 정본에서 `npx --yes wrangler@4.171.0 deploy --config reader-intake/wrangler.toml`로 전용 `vliw-reader-intake-pages` Worker와 SQLite Durable Object를 배포한다. Worker의 Text 변수에 `GITHUB_APP_CLIENT_ID`, `GITHUB_INSTALLATION_ID`, `GITHUB_APP_SLUG`를, Secrets에 `TURNSTILE_SECRET`, `GITHUB_APP_PRIVATE_KEY`를 등록한다. Worker는 PKCS#8 PEM을 읽는다. GitHub 키가 PKCS#1이면 비밀을 관리하는 장치에서 `openssl pkcs8 -topk8 -nocrypt`로 변환한다. [Workers Secrets](https://developers.cloudflare.com/workers/configuration/secrets/)
5. 공개 전환 전 운영자 브라우저의 DevTools Local Overrides로 한 장을 시험한다. `#reader-tools`에 `data-intake-endpoint`와 `data-intake-sitekey`를 추가하고, 장의 `head`에 `assets/intake.js`를 `defer`로 로드하며, `#reader-tools` 안에 `class="reader-compose"`인 컨테이너 및 `data-compose="question"` 버튼을 추가한다. 위치 목록과 `release.json`이 같은 SHA를 서비스하는 상태에서 `[Synthetic]` 제목으로 제출해 번호·앱·라벨·리비전·원문 링크를 확인한다. 예약 검토와 겹치지 않도록 명시적인 시험 시간에 동기화까지 확인한 뒤 합성 공개 Issue를 닫고 미러를 정리한다.
6. 정본 저장소의 Actions Variables에 공개 값 `READER_INTAKE_ENDPOINT=https://vliw-reader-intake-pages.<계정 서브도메인>.workers.dev/submit`과 `READER_INTAKE_SITEKEY`를 넣는다. **Publish GitHub Pages edition**을 `main`에서 수동 실행한다. 리비전 일치와 함께 장 HTML에 두 값과 작성 창이 실제로 제공되는지 확인한다. 같은 SHA에서 설정만 바꿔도 `release.json`은 같을 수 있다. 공개 모바일·데스크톱에서 한국어와 영어 접수, 같은 창의 번호, 실제 저장소와 수신까지 확인한다.

두 Pages 변수를 제거하고 재게시하면 기존 GitHub 링크 방식으로 돌아간다. 열린 탭에서 이미 시작한 접수를 확인할 수 있도록 Worker와 Durable Object를 보존한다. 전송 결과가 불명일 때 같은 탭에서는 제목과 본문을 고정하고 같은 ID로 재확인한다. Worker가 GitHub에서 번호를 찾지 못하면 결과 불명으로 남긴다. 운영자가 앱 작성자·제목·시간으로 확인하며, 미확인 상태에서 새 제출을 안내하면 중복이 생길 수 있다. 닫힌 탭의 세션 초안은 브라우저가 복원하는 범위에 따른다.

## Free 계정 합산

PL의 가정과 같은 프로젝트당 일 20회 제출·5회 재확인을 적용하면 VLIW는 Worker 최대 50회(OPTIONS 포함), Turnstile·Durable Object 최대 25회씩, GitHub 최대 50회다. PL, VLIW, Lean 4, 템플릿 생성본 1개가 같은 계정에서 이 수준으로 운영되면 총 Worker 200회/일, Durable Object 100회/일, 위젯 4개다. 예시는 다른 Cloudflare 서비스와 추가 생성본의 사용량을 포함하지 않는다. 실제 계정이 공유하는 기존 사용량을 더해 확인한다.

| 항목 | VLIW 경로 | Free 계정 한도 |
| --- | --- | --- |
| Workers | POST당 Worker, Siteverify, Durable Object 각 최대 1회. OPTIONS 캐시 10분 | Worker 100,000 요청/일, 10 ms CPU/호출, 외부 하위 요청 50회/호출 |
| Turnstile | VLIW 전용 위젯 1개, 호스트 1개 | 계정당 위젯 20개, 위젯당 호스트 10개, 확인 횟수 무제한 |
| SQLite Durable Objects | 신규 시도 5회/분·40회/UTC일, 결과 불명 GitHub 조회 120회/UTC일. 하루 40개 영수증에 접수당 1 KiB 가정 시 VLIW 연 약 15 MB | 100,000 요청/일, 13,000 GB-s/일, 500만 행 읽기/일, 10만 행 쓰기/일, SQLite 총 5 GB |
| GitHub | 설치 토큰 발급 포함 최대 320 요청/UTC일. 영수증이 확인된 ID의 재확인은 GitHub를 호출하지 않음 | 설치 토큰 기본 5,000 요청/시간. 콘텐츠 생성과 엔드포인트에 별도 제한 적용 |

IP당 8회/분은 Cloudflare 위치별 근사 제한이다. 프로젝트 배포자는 공개 전후 Worker 요청과 CPU, Durable Object 요청·저장량, Turnstile 사용량을 계정 대시보드에서 합산한다. 위 가정은 로컬 추산이다. 실제 계정 여유, 운영 CPU, 서비스 간 전송은 활성화 때 측정한다. [Workers](https://developers.cloudflare.com/workers/platform/limits/) · [Durable Objects](https://developers.cloudflare.com/durable-objects/platform/pricing/) · [Turnstile](https://developers.cloudflare.com/turnstile/plans/) · [GitHub API](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)

정본 동기화와 lifecycle의 요청 상한은 각각 450회다. 이는 위 표의 접수 전용 GitHub App 및 Cloudflare 호출과 별도로 같은 저장소의 Actions 토큰을 사용한다. 최근 질문을 열거나 다시 불러오면 브라우저가 공개 Issue와 Discussions를 각각 최대 두 페이지 읽는다. 조회 범위가 더 넓으면 GitHub에서 이전 질문을 찾을 수 있다고 표시한다. 목록을 펼친 상태에서 질문이 접수되면 새로 읽는다. [동기화의 요청 예산과 체크포인트](feedback-sync.md#갱신과-실패-처리)
