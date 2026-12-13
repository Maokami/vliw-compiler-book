# 공개 교재 의견 접수

공개 Pages의 장과 부록에서 질문과 수정 제안을 작성할 수 있다. 작성 창은 한국어와 영어를 지원하며 두 언어 모두 VLIW 원문의 같은 위치를 인용한다. 공개에 동의하고 Turnstile 확인을 마치면 전용 봇이 [공개 교재 저장소](https://github.com/Maokami/vliw-compiler-book)에 `textbook feedback` Issue를 만든다. 질문에는 `question` 라벨도 붙고 해당 장의 최근 질문에 표시된다. 같은 패널의 GitHub Discussions 링크에서 장별 토론을 찾을 수 있다. GitHub가 발급한 번호와 링크는 같은 창에 표시한다. GitHub의 직접 교정 요청과 Q&A도 기존 수신 대상으로 남는다.

## 게시와 수신 경로

같은 저장소의 `main` 검사 → **Publish GitHub Pages edition** → Pages artifact 배포 → [공개 Pages](https://maokami.github.io/vliw-compiler-book/) 순서다. 공개 빌드가 내보내는 위치 목록은 장별 `course/locations/<장>.json`의 리비전과 앵커다. Worker는 제출된 장의 이 공개 JSON만 조회하고, 확인한 위치에서 공개 링크를 구성한다. 이슈 접수는 App 설치 토큰을 사용한다.

공개 App Issue는 사람의 `textbook feedback` Issue와 같은 기존 [동기화](feedback-sync.md)에 들어간다. 이번 운영 기준에서 공개 저장소에 즉시 dispatch 워크플로가 없으므로 같은 저장소의 **Sync reader feedback** 예약 또는 수동 실행으로 수신한다.

기존 `vliw-reader-intake` Worker·GitHub App·Turnstile 위젯을 재사용한다. 같은 Worker의 Durable Object 이름을 `textbook`에서 `vliw-compiler-book`으로 바꿔 새 저장소의 영수증을 분리한다. 기존 객체의 영수증과 합성 접수 3건은 보존한다.

## 계정 담당자의 활성화 순서

1. 기존 GitHub App 설치의 선택 저장소에 `Maokami/vliw-compiler-book`을 추가한다. 설치 토큰은 이 저장소의 Issues 쓰기로 제한한다. 기존 GitHub App 키와 설치 ID를 사용한다.
2. 독립 리뷰·CI·병합 및 공개 전환 승인 후 Pages를 게시한다. 위치 목록과 [공개 리비전](https://maokami.github.io/vliw-compiler-book/release.json)이 같은 main SHA인지 확인한다. 저장소의 `textbook feedback`, `question` 라벨과 Q&A 범주를 준비한다.
3. 전환 시간 동안 독자에게 직접 Issues/Q&A 접수를 안내한다. 새 Pages의 위치 목록이 준비되면 검토한 커밋에서 `npx --yes wrangler@4.171.0 deploy --config reader-intake/wrangler.toml`로 기존 Worker를 제자리 재배포한다. 기존 rate-limit namespace 107, Worker bindings, Turnstile sitekey와 secret을 유지한다. 허용 Origin은 `https://maokami.github.io`이며 Turnstile은 같은 호스트와 `vliw-feedback` 액션을 확인한다.
4. Pages 변수 `READER_INTAKE_ENDPOINT=https://vliw-reader-intake.almost97sloth.workers.dev/submit`과 `READER_INTAKE_SITEKEY`는 기존 값을 유지한다. 모바일·데스크톱에서 한국어 질문과 영어 교정을 합성 표기로 접수해 반환된 번호·링크·App·라벨·리비전을 확인한다. 같은 제출을 재확인해도 같은 번호여야 한다.
5. 전환 후 기존 판본의 탭에서는 위치 검증이 실패할 수 있다. 새 Pages로 이동하도록 안내하고, 새 저장소의 접수와 예약 동기화를 확인한 뒤 기존 App 설치 대상에서 옛 미러를 제거한다.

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

정본 동기화와 lifecycle의 요청 상한은 각각 450회다. 이는 위 표의 접수 전용 GitHub App 및 Cloudflare 호출과 별도로 같은 저장소의 Actions 토큰을 사용한다. 최근 질문을 열거나 다시 불러오면 브라우저가 공개 질문 Issue를 최신 갱신 순으로 최대 두 페이지 읽는다. 조회 범위가 더 넓으면 GitHub에서 이전 질문을 찾을 수 있다고 표시한다. 목록을 펼친 상태에서 질문이 접수되면 새로 읽는다. [동기화의 요청 예산과 체크포인트](feedback-sync.md#갱신과-실패-처리)
