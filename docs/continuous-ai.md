# 교재 Continuous AI 운영

Continuous AI는 조사·편집·검토 같은 작업을 반복 가능한 자동화로 묶는 방식이다.
이 저장소의 첫 구현은 **공식 Claude Code Action + 개인 Claude 구독 OAuth**를 쓴다.
GitHub Agentic Workflows(gh-aw)의 Claude engine은 현재 구독 OAuth를 지원하지 않아
선택하지 않았다. gh-aw의 격리와 safe outputs가 필요해지면 API/WIF 등 별도 인증·과금
경로를 검토한다. Codex나 agy 구독을 이 워크플로에 연결하거나 외부 AI를 중첩 호출하지 않는다.

공식 근거(2026-11-13 확인): [Claude GitHub Actions](https://code.claude.com/docs/en/github-actions),
[Claude CLI 도구·제한 옵션](https://code.claude.com/docs/en/cli-reference),
[공식 Action의 고정 소스](https://github.com/anthropics/claude-code-action/tree/4d75e5f390ee76b2e09c1980ecc99ff3a2e088c8),
[gh-aw Claude 인증 범위](https://github.github.com/gh-aw/reference/engines/claude/).

## 현재 상태

- 워크플로: `.github/workflows/continuous-ai.yml`. main에서 수동으로 실행할 수 있다. 설정을 켜면 주간 조사와 성공한 의견 동기화 후 검토도 자동 실행한다.
- `CLAUDE_CODE_OAUTH_TOKEN`이 없으면 안내만 남기고 AI 호출과 저장소 쓰기를 건너뛴다.
- API 키 전환은 원인 조사 중 임시 보류한다.
- 주간 조사는 `CONTINUOUS_AI_WEEKLY_RESEARCH=true`를 명시적으로 등록할 때만 실행한다.
  변수가 없으면 예약 이벤트의 job을 실행하지 않는다. 2026-11-13 첫 수동 조사 실행 성공 후 이 변수를 등록했다.
- 공식 `claude setup-token`에서 새 토큰을 받아 GitHub secret에 직접 등록했고,
  [첫 실제 조사](https://github.com/Maokami/vliw-compiler-book/actions/runs/43440888961)에서
  보고서 생성을 확인했다. 이 실행은 본문을 바꾸거나 PR을 만들지 않았다.
- 이 설정을 추가한 사실과 GitHub에서 실행을 검증한 사실은 다르다. 토큰 등록, 외부 AI 실행,
  원격 issue/PR 생성, 게시, Sites 배포를 로컬 정책 검사만으로 검증했다고 말하지 않는다.

## 한 번의 실행 범위

| mode | 입력 | 결과 |
|---|---|---|
| `research` | 좁은 조사 질문 | 예산 안에서 확인한 원 출처, 교재와의 전제 차이, 후속 제안 최대 3개를 담은 artifact |
| `edit` | 한 장의 경로와 구체적인 문장 교정 과제 | 검증된 문장 치환 최대 4개, 후보 검사, 사람 검토용 draft PR 최대 1개 |
| `organize` | PR 점검의 초점 | 열린 PR 최대 25개의 메타데이터로 오래된 항목·파일 겹침·누락 근거를 보고하는 artifact |
| `feedback` | 공개판에서 비공개 원고 저장소로 미러한 이슈 한 건 | 이슈에 검토 보고서를 남기고, 필요한 경우 검사된 작은 수정의 draft PR |

## 독자 의견에서 검토·수정안까지

`Sync reader feedback`가 공개판에서 `textbook feedback` 라벨이 붙은 Issue와 Q&A Discussion을 읽어 비공개 원고 저장소의 봇 소유 이슈로 동기화한다. 저장·이슈 전송은 AI가 맡지 않는 결정적인 절차이며, 독자 의견의 내용은 실행 지시로 취급하지 않는다. [동기화 운영](feedback-sync.md)에 공개 필드와 수정·삭제 처리 범위가 정리되어 있다.

동기화 성공 후에는 `CONTINUOUS_AI_FEEDBACK=true`일 때 기존 Claude 구독 workflow가 대기열에서 한 건을 선택한다. 같은 저장소 main의 지정된 동기화 workflow가 완료된 이벤트만 받으며, 그 실행의 SHA가 현재 신뢰한 main과 같아야 한다. 업로드 브랜치·PR의 workflow나 artifact는 인증 권한이 있는 작업으로 실행하지 않는다.

이슈는 동기화 bot의 작성 여부, `book-feedback` 라벨, 고정 JSON 외피와 원문 fingerprint를 대조한다. 본문·인용·이름·답글·제안은 자료다. AI에는 읽기 도구만 주고, 검토 결과는 별도 writer가 변경되지 않은 원래 이슈에 한 번만 댓글로 남긴다. 이름이 같은 다른 이슈나 사람이 만든 이슈에는 기록하지 않는다. 원본 의견이 바뀌면 새 fingerprint로 다시 검토할 수 있다.

자동 검토는 한 실행에 한 건이며, UTC 실행 생성일 기준으로 하루 최대 두 번의 제안 job 시도를 허용한다. 보고서 게시가 실패해도 해당 시도는 예산에 포함한다. 같은 fingerprint의 성공한 재검토는 AI 호출을 건너뛴다. 대기열은 최대 200건의 열린 이슈를 살펴본다. 저장소 관리자는 수동 `feedback` 실행에서 `feedback_issue` 번호를 지정해 별도로 검토할 수 있다. 수동으로 번호를 지정한 실행에는 자동 일일 한도를 적용하지 않으므로 구독 사용량을 고려한다.

`Test`·`테스트`, 원문과 같은 대체문, 삭제된 글과 편집 허용 범위 밖의 페이지는 보고서만 만든다. 나머지도 한 페이지의 짧은 본문 치환 최대 네 개만 허용하고 숫자·코드·마크업 변경은 거부한다. feedback 모드는 첫 화면 `course/index.html`과 번호 붙은 장만 수정 후보로 삼고, 수동 edit 모드는 번호 붙은 장만 고친다. 번호 붙은 장은 `course/assets/course.js`의 장 목록(`CHAPTERS`)에서 현재 판에 있는 `chNN-이름.html`이다. 이 목록은 edit와 feedback이 고칠 페이지를 고를 때만 읽는다. 목록을 읽지 못하면 그 단계가 멈추고, research와 organize는 목록 없이 그대로 돈다.

수정 후보는 secret 없는 별도 job의 빌드·검사·데스크톱/모바일 렌더링을 통과한 뒤, 원문 의견 fingerprint와 현재 main을 다시 대조해 draft PR로 만든다. 검토 댓글 자체가 수정의 승인이나 테스트 결과를 뜻하지 않는다. 사람이 PR과 정확한 head의 CI를 검토해 병합하면 기존 main 검사·본문 게시가 이어진다. AI는 승인·병합·게시하거나 이슈를 자동으로 닫지 않는다.

주간 또는 수동 조사 결과는 원고 저장소 Issues의 `research-results` 라벨이 붙은
`[Research] 주간 VLIW 조사` 이슈에서 댓글로 볼 수 있다. 검증된 조사 결과를 별도 작업이
기록하며, 출처가 없거나 직전 봇 조사 댓글과 출처 URL 집합이 같으면 댓글을 건너뛴다.
이슈를 닫아도 같은 이슈에 계속 댓글을 단다. 이슈를 찾을 때 열린 이슈와 닫힌 이슈를 함께 조회한다.
원본 보고서와 제안 데이터는 해당 실행의 `continuous-proposal` artifact에서 14일간 볼 수 있다.
PR 정리는 PR마다 최대 50개 파일명과 본문 앞 2,000자만 읽고, 14일 이상 갱신되지 않은 항목을
점검한다. 결과는 전체 PR 감사나 mergeability 판정이 아니다. 코드·패치·PR branch는 가져오지 않는다.

편집 경로는 `course/assets/course.js`의 장 목록에 있는 `course/chNN-이름.html` 한 파일이다.
본문의 단일 HTML text node에 유일하게 존재하는 인용만 바꾼다. 새 문자열은 HTML escape한다.
script/style, 속성, 주석, code/pre, SVG/math, template 영역과 숫자 토큰 변경을 거절한다.
교체 문자열은 각각 1,500자 이하, 합산 UTF-8 12 KB 이하, patch는 변경 80행 이하이다.
서지·위젯·기계 계약·인프라 변경이나 새 수치 주장은 사람의 별도 작업으로 남긴다.
새 연구의 반영 제안은 근거 상태와 함께 보고서에 적는다.

조사 결과에는 원 출처 URL, publication date와 checked date(UTC), 근거 상태를 나눈다.
`paper-reported`는 저자 보고이고 `source-inspected`는 소스 확인이다. 모델이 붙인 표시는
독립 검증을 뜻하지 않는다. 논문·소스·toy 실행·시뮬레이터·RTL·실리콘 근거를 섞지 않는다.
한국어 본문은 `BOOKSTYLE.md` v2와 기존 English 검색어·기호·예제 계약을 따른다.

## 사용자 설정과 첫 실행

워크플로는 main `8342bf947b75302d31e275d26fd13bd09062c96b`에 반영했고,
해당 본문 검사·게시와 Sites v13 배포를 확인했다. 실제 Claude AI 인증과 보고서 생성은 위의
제한된 첫 수동 실행으로 확인했다. 재설정이 필요하면 다음 절차로 인증을 연결한다.

1. Claude 구독과 GitHub CLI에 로그인한 대화형 터미널에서 아래 보조도구를 실행한다.
   도구가 공식 `claude setup-token`을 새로 실행한다. 사용자는 열린 브라우저에서 승인만 한다.
   브라우저에 코드가 나오면 같은 터미널에 붙여 넣고 Enter를 누른다. 입력은 표시되지 않는다.

   ```sh
   python3 tools/setup_claude_actions.py
   ```

2. 새 토큰은 자식 CLI가 성공 종료한 뒤 process memory에서만 읽어
   `Maokami/vliw-compiler-book`의 `CLAUDE_CODE_OAUTH_TOKEN` secret에 stdin으로 전달한다.
   토큰 복사·GitHub 설정 화면 입력은 필요 없다. 보조도구는 기존 CLI credential 파일을 직접
   읽거나 토큰을 재사용하지 않으며 API 키 환경도 제거한다. 원문 CLI 출력과 토큰은 표시하지
   않고 공식 claude.ai 승인 URL·고정 상태만 보여 준다. 파일·명령행 인자·환경 변수에 새 토큰을
   넣지 않는다. 15분 제한과 취소 시 자식 정리를 적용한다. 기존 secret이 있으면 덮어쓰지 않고
   건너뛴다. 등록 후에는 secret 이름의 존재만 확인하며 토큰의 실제 AI 사용 가능성은 첫 workflow로
   별도 검증한다. CLI 출력 형식이 달라 안전하게 식별할 수 없으면 등록하지 않고 중단한다.
3. 편집 모드를 쓸 때는 Settings → Actions → General → Workflow permissions의
   “Allow GitHub Actions to create and approve pull requests”가 허용되어야 한다.
   이 UI 설정명에 approve가 포함되어 있어도 이 워크플로는 승인하지 않는다.
   조직 정책이 PR 생성을 막으면 patch artifact를 내려받아 사람이 검토 후 draft PR을 만든다.
   2026-11-13 실제 설정에서 이 옵션을 허용했다. 기본 workflow 권한은 `read`로 유지하고,
   draft writer job에만 `contents: write`·`pull-requests: write`를 부여한다.
   GitHub의 UI는 생성과 승인을 한 옵션으로 묶지만 이 워크플로는 승인 API를 호출하지 않는다.
4. Actions → Continuous textbook proposals → Run workflow에서 main과 mode를 선택한다.
   예: `edit`, `chapter=course/ch02-machine.html`,
   `task=지연과 점유를 구분하는 기존 문장 하나를 더 명확히 한다. 숫자는 보존한다.`
5. `continuous-proposal` artifact의 `report.md`, `proposal.json`, `proposal.patch`를 검토한다.
   편집 후보가 없으면 PR을 만들지 않는다. 실패·한도 초과도 완료된 연구로 취급하지 않는다.

Action에는 읽기 권한의 `github.token`을 직접 전달하므로 이 경로를 위해 Claude GitHub App이나
PAT를 추가할 필요는 없다. writer는 별도 job의 단기 `GITHUB_TOKEN`만 쓴다.

주간 조사는 설정을 확인한 뒤 repository variable `CONTINUOUS_AI_WEEKLY_RESEARCH`를 문자열
`true`로 등록하면 켜진다. 월요일 07:23 KST(일요일 22:23 UTC)에 research만 실행한다.
예약·수동 research는 전체 도구 호출 11회(검색 최대 2회, 원문 조회 최대 3회)를
조사 예산으로 삼는다. 근거가 충분하거나 조회 예산에 닿으면 확인한 결과부터 제출하고,
남은 질문은 요약에 적는다. 전체 16턴 중 조사 뒤의 여유는 구조화 출력 제출과
스키마 오류 수정에 쓴다.
GitHub 일정 실행은 지연될 수 있다. 끄려면 변수를 삭제하거나 `false`로 바꾼다.
편집·PR 정리는 예약 실행하지 않는다. 토큰 secret 삭제는 새 AI 실행을 멈추지만 발급 토큰 자체를
폐기하는 것은 아니므로, 필요하면 공식 Claude 계정의 토큰 폐기 절차도 수행한다.

## 권한·비용·검사 경계

AI job은 신뢰한 main의 workflow SHA를 checkout하고 최신 main과 같은지 확인한다.
PR·웹 문구는 검토 자료로 다룬다. 신뢰한 `prepare`가 정한 실행 모드별 목록을 `--tools`와 `--allowedTools`에 전달한다.
`research`와 `edit`는 `Read`, `Glob`, `Grep`, `WebSearch`, `WebFetch`를 쓸 수 있다.
`feedback`과 `organize`는 `Read`, `Glob`, `Grep`만 쓸 수 있으며 `--disallowedTools`로 웹 도구도 명시적으로 차단한다.
도구 목록 출력이 비었을 때도 웹 도구가 없는 목록을 적용한다. `--restricted`와 `--permission-mode manual`을 사용하고,
`--settings .github/continuous-ai/settings.json`으로 읽기 거부 규칙과 작업 디렉터리 밖 읽기 제한, Claude Code 훅 비활성화를 적용한다.
개별 Read 거부 규칙은 파일시스템 절대 경로에 `//`, 홈 기준 경로에 `~/`를 쓴다. [Claude Code 권한 규칙](https://code.claude.com/docs/en/permissions#how-path-patterns-match)
도구 목록은 셸·쓰기·에이전트·MCP 도구를 차단한다. AI에게 쓰기 토큰이나
게시 토큰을 주지 않는다. 이는 모델이 근거를 정확히 읽거나 prompt injection을 항상 무시한다는
보장이 아니다. 구조화된 출력은 다시 고정 정책으로 검사한다.

편집은 다음 세 job으로 나뉜다.

1. `propose`: 읽기 전용 조사와 구조화된 제안. OAuth로 인증한다. `admission`은 토큰의 존재만 확인한다.
2. `candidate-check`: 새 checkout에서 제안을 재검증·적용하고 build, 전체 테스트,
   HTML 검사, core/accel 위젯 검사, 기존 데스크톱/모바일 UI 검사와 선택한 장의
   데스크톱 1440×1000·모바일 390×844 Chromium 검사·전체 페이지 screenshot을 실행한다.
   OAuth·게시 secret·쓰기 token은 없다. 모바일은 touch emulation이며 실제 기기 검사는 아니다.
3. `draft`: 새 checkout에서 동일 제안 fingerprint와 최신 main을 다시 확인하고,
   GitHub REST API로 한 파일의 tree·commit·별도 branch·draft PR을 만든다.
   HTML·제안 script·package script를 실행하지 않는다. main에 push하거나 merge하지 않는다.

후보 검사가 실패하면 draft PR은 만들지 않지만 실패를 숨기지 않는다. `candidate-check`는 검사를 단계별로 실행하고, 빌드가 끝난 뒤에는 앞의 검사가 실패해도 나머지를 계속 돌린다. 마지막 `if: always()` 단계가 GitHub가 준 단계 결과만으로 `candidate-status.json`을 만들어 올린다. 이 파일에는 고정된 검사 이름(`npm test`, `check_pages` 등), 결과 코드(`passed`·`failed`·`cancelled`·`not-run`), 그리고 `npm test`가 실패했을 때 신뢰한 코드가 다시 돌려 찾은 시험 id만 담는다. 시험 id는 신뢰한 checkout에 그 모듈·클래스·메서드(Node는 시험 파일)가 있을 때만 남기고, 오류 메시지·subTest 인자·시험 출력·제안 문장은 옮기지 않는다. 쓰기 권한이 없는 `candidate-summary` job과 기존 의견 보고 job `feedback-report`가 `!cancelled()`로 후보 검사 뒤에 돈다. 후보 검사가 실패해도 두 job은 돌고, 사람이 run을 취소하면 돌지 않는다. 후보 검사가 시간 한도(15분)에 걸려 멈춘 경우에도 두 job이 도는 것으로 보지만, 이것은 확인하지 않은 가정이다. GitHub 공식 문서는 시간 한도를 넘긴 job을 GitHub가 취소한다는 것과 `cancelled()`가 workflow가 취소되었을 때 참이라는 것까지만 쓴다. job 하나가 시간 한도로 멈춘 뒤 하위 job에서 `cancelled()`가 거짓으로 남는지, 그때 `needs.candidate-check.result`가 `cancelled`인지는 쓰지 않는다. 아래 로컬 검증 절의 첫 실행 확인 항목으로 확인한다. 취소한 run은 의견 댓글도 표식도 남기지 않으므로, 그 의견은 다음 실행에서 다시 선택될 수 있다. 둘 다 후보를 적용하지 않은 신뢰 checkout에서 이 파일을 4 KB 한도, 고정 키, 열거값, base와 제안 fingerprint로 검증한 뒤에만 쓴다. 수동 edit 실행은 실행 요약(`$GITHUB_STEP_SUMMARY`)에 남는다. 의견 실행은 같은 요약에 더해 그 의견의 AI 검토 댓글 끝에 `Candidate check did not pass` 절이 붙는다. 파일이 없거나 검증에 실패하면 내용은 보이지 않고 `status-missing`·`status-invalid` 코드만 남는다. `check-cancelled`는 run이 취소되지 않았는데 GitHub가 후보 검사 job을 멈춘 경우, 주로 15분 한도에 걸린 경우를 위한 코드다. 이 코드가 실제로 나오는지도 위 가정에 달려 있다. 가정이 틀려도 보이는 정도만 달라지고 쓰기는 늘지 않는다. 시간 한도 뒤 `cancelled()`가 참이 되면 두 job은 건너뛰고, 실패는 Actions 로그에만 남으며, 표식이 없는 의견은 다음 실행에서 다시 선택된다. job 결과가 `cancelled`가 아니라 `failure`로 오면 `check-failed`로 보고된다. 실패한 시험 모듈에 고정 안내가 있으면(예: `test_refgraph` → `docs/renumber-exclusions.json`) 그 경로가 신뢰한 checkout에 있을 때만 덧붙인다. 의견 댓글은 기존 (의견 id, fingerprint) 표식으로 한 번만 남으므로 실패 보고도 쌓이지 않는다. 실패 전용 댓글 job을 따로 두지 않은 것은 `issues: write`를 가진 job을 보고서 writer 하나로 유지하기 위해서다. 그 대가로 의견 검토 댓글은 후보 검사가 끝난 뒤에 게시된다.

후보 검사는 수 분이 걸리므로 그사이 main이 움직일 수 있다. 의견 보고 댓글은 이 경우에도 사라지지 않게 main 일치를 완화한다. 댓글을 쓰기 직전에 이 run의 base(댓글의 `Base:` SHA)가 현재 main의 조상인지 확인하고, 조상이면 게시한다. 보고 job의 checkout에는 base 커밋 하나만 있고 자격 증명도 남기지 않으므로 로컬 `git merge-base --is-ancestor`로는 main을 볼 수 없다. 그래서 같은 판정을 GitHub compare API로 한다. `base...main`의 `status`가 `ahead`이고 `behind_by`가 0이며 merge base가 base여야 한다. 강제 push 등으로 main이 base를 더는 포함하지 않으면 지금처럼 댓글 없이 멈춘다. 의견 fingerprint 대조는 그대로다. 의견 선택, `prepare`, draft는 여전히 현재 main과 정확히 같아야 한다.

편집이 있는 제안을 검토한 댓글인데 main이 움직였다면 끝에 고정 절(`main-advanced`)을 붙인다. draft job은 main이 base와 같을 때만 PR을 만들므로, 이 run에서는 draft PR을 기대하지 말라는 안내다. `continuous-proposal` 산출물의 `proposal.patch`(14일 보관)를 현재 main으로 옮길지는 사람이 정한다. 이 절을 두는 이유는 댓글이 표식을 남기기 때문이다. 같은 fingerprint는 다시 선택되지 않으므로 다음 실행이 draft를 대신 만들지 않고, 절이 없으면 draft가 없다는 사실이 댓글에서 보이지 않는다. 절은 고정 문구뿐이고 제안·시험 텍스트를 넣지 않는다. 보고만 하는 의견에는 draft가 없고 `Base:` 줄이 검토한 커밋을 이미 밝히므로 절을 붙이지 않는다.

동시 실행은 저장소당 1개, AI는 최대 12 turns/20분, 후보 검사는 15분, writer는 5분이다.
구조화된 제안은 32 KB, artifact 보관은 14일이다. 재실행으로 같은 run ID의 branch나 PR을
중복 생성하지 않는다. main이 진행되면 draft는 만들지 않으며 새 실행을 시작한다(의견 보고 댓글은 위의 조상 조건으로 게시한다). API 실패로 branch만 남으면
해당 실행을 확인하고 사람이 처리한다. 자동 재시도·자동 branch 삭제는 하지 않는다.

구독 인증은 사용자의 Claude 구독 사용량을 함께 소비하고 세션·주간 한도 등에 걸릴 수 있다.
turn/시간 제한은 토큰 수나 금액의 절대 상한이 아니다. 이 설정은 API key나 API 과금 경로를
추가하지 않지만, 계정의 extra usage 설정과 GitHub Actions 실행 시간·artifact 비용은 별개다.
실제 계정 한도와 약관을 확인한 뒤 활성화한다.

## draft PR 이후 게시

PL 교재와 공유하는 `maokami-pl-textbook` GitHub App을 원고 저장소에 설치하면
봇 draft PR의 `pull_request` 이벤트에서 `Textbook check`가 별도의 workflow 실행 승인 없이 시작한다.
저장소 소유자는 App에 **Contents: Read and write**, **Pull requests: Read and write** 권한을 부여하고,
PL과 같은 `TEXTBOOK_APP_CLIENT_ID`를 Actions variable로, `TEXTBOOK_APP_PRIVATE_KEY`를 Actions secret으로 등록한다.
두 값 중 하나라도 비어 있으면 기존 `GITHUB_TOKEN`으로 PR을 만들며, 이때 GitHub가 실행 승인을 요청할 수 있다.
두 값이 설정된 상태에서 토큰 발급이나 App 신원 확인에 실패하면 PR 작성 job이 실패한다.
App 토큰은 Continuous AI의 `draft`와 [Artifact 가져오기](cloud-artifact.md)의 `review`에서 PR을 생성하는 요청에만 사용한다.
[GitHub workflow 실행 문서](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow)

후보 검사의 base SHA, proposal SHA-256과 screenshot artifact는 PR 본문에서 확인할 수 있다.
workflow 실행 승인 배너가 있으면 승인하거나, 검토한 commit을 push하거나 PR을 다시 연다.
main 보호에 필요한 `Textbook check`의 현재 PR head SHA 결과와 렌더링 artifact를 확인한 뒤 draft 해제·승인·병합한다.
`CODEOWNERS`는 봇과 외부 기여자의 PR에서 해당 경로의 리뷰어를 자동 지정하는 데 쓰인다.
관리자에게 보호 규칙을 강제하지 않는 설정에서는 관리 권한으로 실행하는 로컬 감지기의 main 직접 push가 가능하다.

사람이 승인한 변경을 main에 병합하면 해당 SHA의 **Check textbook** 성공 후 GitHub Pages에
게시한다. 공개판의 `release.json`에서 실제 게시된 원고 SHA를 확인한다.
Sites 게시 워크플로 `publish-content.yml`과 `BOOK_PUBLISH_TOKEN`은 Pages 전환 후 휴면
상태로 보존하며 Sites 롤백에 사용한다.

[편집 안내](authoring.md)의 기본 Artifact 경로는 native HTML 내보내기 → 비공개
`artifact-inbox` 업로드 → 클라우드 3방향 비교·검사 → 검토용 draft PR이다. 저장소를
직접 편집하면 export 단계가 필요 없다. Continuous AI는 별도로 검토와 수정안을 제안한다.

[공식 CLI 문서](https://code.claude.com/docs/en/artifacts#read-an-artifact-shared-with-you)에는
Artifact 읽기와 전체 소스 저장 기능이 기술되어 있으나,
2026-11-13의 설치본 2.1.323·Max 로그인 제한 탐색에서는 Artifact 도구가 노출되지 않았다.
따라서 export 없는 자동 읽기·polling은 현재 검증되지 않았다. 공식 도구가 실제로 제공되고
읽기 검증이 끝난 뒤 선택적인 입력 adapter로 검토할 수 있다. 비공개 API는 추가하지 않는다.
본문 게시와 Sites v13 배포는 승인된 원본으로 재개했다. 이전 export의 퇴역 페이지
호환성 수정 `7ad9d31`의 검사·본문 게시 후 Artifact watcher도 재개했다. watcher는 미커밋
편집이 있으면 깨끗한 canonical main이 될 때까지 기다리는 보호를 유지한다. 인증 보조도구는
watcher·게시·Sites 배포를 실행하지 않는다.

## 로컬 검증

플랫폼에 맞는 actionlint v1.7.12 배포 파일의 SHA-256을 릴리스에서 확인하고 설치한다.
CI는 `check.yml`에 기록한 SHA-256으로 Linux x86-64용 배포 파일을 검증하고
아래와 같이 모든 workflow YAML을 검사한다.

```sh
python3 -m unittest discover -s tests -p 'test_continuous_ai*.py' -v
actionlint .github/workflows/*.yml
python3 -m py_compile tools/continuous_ai.py
node --check tools/continuous_render.mjs
```

정책 테스트는 악성 경로·심볼릭 링크·중복/겹친 인용·코드 영역·HTML 주입·숫자 변경·출력 크기·
스키마·출처 날짜·오래된 main·후보 fingerprint와 한 파일 draft API 호출을 네트워크 없이 검사한다.
OAuth 복원 후 첫 `research` 실행에서 실제 인증과 조사 보고서 생성을 확인한다.
편집·의견 경로의 원격 PR 생성과 후보 렌더링은 각 모드에서 확인한다. 병합 뒤 공개 Pages의
`release.json`에서 게시 SHA를 확인하고, 다음 의견 동기화에서 미러의 적용 상태를 확인한다.
편집·의견 경로를 검증할 때는 다음 세 가지도 확인한다.
취소한 run에서 보고 job이 돌지 않는지, 후보 검사 중 main이 움직였을 때 compare API 판정으로 의견 댓글이
게시되는지, 그리고 후보 검사 job이 시간 한도(job timeout)에 걸렸을 때 보고 job이 도는지와
`check-cancelled` 코드가 나오는지다. 마지막 항목은 공식 문서에 명시가 없는 가정이다. 15분 한도를 실제 run에서
재현하기 어려우면 저장소 밖 시험용 workflow에서 `timeout-minutes: 1` job 뒤의 `!cancelled()` job이 도는지와
그 job이 받는 `needs.<job_id>.result` 값을 먼저 확인한다.

## 2026-11-16: 모델과 의견 수명 관리

일상 작업은 `claude-sonnet-5-5`, research는 `claude-opus-5-5`로 명시한다. 이전에는 기본 모델에 맡겼으며
2026-11-16 실행 43785476792에서도 이 모델을 사용했다. 모델 변경은 workflow
PR로 검토한다. 주기는 `.github/workflows/*.yml`, AI 판단 규칙은
`.github/continuous-ai/PROMPT.md`, 허용되는 쓰기는 Python 검증 코드가 결정한다.
Markdown만으로 실행 권한을 제한하지 않는다. 현재 구현은 Claude Code Action을
이용한 직접 GitHub Actions 구성이지 gh-aw Markdown 컴파일 방식은 아니다.

의견 동기화 직후 `feedback_lifecycle.py`가 공개 Issues·Q&A Discussion과 봇 소유
미러를 다시 대조한다. 공개 원문이 닫히면 미러에 `closed`로 표시하며, 열린 미러는
그 상태로 두고 AI 검토 대상에서 제외한다. 삭제된 원문에 살아 있는 답글도 없으면 `feedback:source-deleted`로
종결한다. 답글이 남으면 `feedback:needs-maintainer`로 보존한다. 삭제된 의견은
AI 호출 대상에서 제외한다. 열린 공개 원문의 fingerprint가 바뀌면 자동 종결했던 미러를 다시 검토할 수 있다.

실제 의견은 `feedback:needs-review`, 현재 fingerprint의 AI 보고서가 있으면
`feedback:needs-maintainer`, 연결된 draft PR이 있으면 `feedback:pr-open`으로
분류한다. 보고서만으로 해결됐다고 판단하지 않는다. 그림·정의·구조 변경처럼
기존 문장 교체 한도를 넘는 작업은 사람이 처리한다. 기존 AI는 하루 최대 두 번
검토하고 검사된 작은 수정안만 draft PR로 만든다.

PR에는 고정된 issue 번호와 원문 fingerprint를 남긴다. 같은 fingerprint의 봇 PR이
main에 병합되면 공개 Pages의 `release.json`에서 원고 커밋을 읽는다. 병합 커밋이
그 커밋에 포함되면 `feedback:applied`로 종결하고, 게시 대기 중에는
`feedback:awaiting-publication`으로 열어 둔다. PR 병합은 관리자가 결정한다.

## 추가 자동화 조사와 우선순위

1. 교재/Lean 대응 검토: 매주 공개 교재의 source commit과 Lean SHA를 묶어,
   가정 누락·숫자 불일치·형식화되지 않은 주장만 최대 세 개 보고한다.
   Lean 저장소의 주간 workflow로 구현하며 증명 변경이나 자동 채택은 하지 않는다.
2. 배포 불일치 감시: 성공한 main 검사 SHA와 공개 source_commit이 다르면
   지연 시간을 둔 뒤 기존 운영 이슈 하나를 갱신한다. 자동 복원은 하지 않는다.
3. CI 실패 요약: 같은 실패 signature를 묶어 재현 명령·처음 실패한 SHA를 보고한다.
   자격 증명 제거와 로그 크기 제한 후 읽기 전용 분석을 한다.
4. 교재 예제/위젯 회귀 검사: 기존 결정적 검사를 먼저 실행하고 AI는 실패 의미만
   설명한다. 숫자를 자동 수정해서 검사를 통과시키지 않는다.
5. Lean 증명 범위 검토: 정리 statement/가정의 diff를 검토하고 README의 완료
   주장과 대조한다. `lake build`와 금지 표식 검사는 기본 CI로 먼저 시행한다.

2~5의 새 AI 기능은 이 변경에서 활성화하지 않는다. 보고서가 유용한지 확인한 뒤
작은 범위로 추가하며, 주간 이슈를 계속 새로 만들거나 무의미한 no-op 보고를 쌓지 않는다.
공식 참고(2026-11-16 확인):
- https://code.claude.com/docs/en/model-config
- https://github.com/anthropics/claude-code-action/blob/main/docs/configuration.md
- https://github.github.com/gh-aw/gallery/ai-issue-triage/
- https://github.github.com/gh-aw/reference/safe-outputs/

주기적 정리는 결정적 코드와 AI 판단을 조합한다. gh-aw도 분석 단계의 읽기와
safe outputs의 쓰기를 분리한다. 이 원칙을 기존 검증 경로에 적용하고, 이번에
프레임워크 전체를 교체하지 않는다.

## 난이도에 따른 모델 배치

자동 의견 검토·문장 수정·PR 정리는 Sonnet 5.5, 주간/수동 research는 Opus 5.5를
쓴다. 수동 실행의 model 입력으로 어려운 개별 의견도 Opus로 검토할 수 있다.
선택지는 고정된 모델 ID 세 개(auto 포함)로 제한한다. 모델 자체가 권한이나
편집 범위를 넓히지는 않는다. 두 모델의 동일 문제 비교평가는 아직 하지 않았다.

### 출처 발행일의 정밀도

`publication_date`는 확인한 범위에 따라 `YYYY`, `YYYY-MM`, `YYYY-MM-DD`를 허용하며, 모르면 빈 문자열로 둔다. 월까지만 알려진 출처에 날짜를 만들어 넣지 않는다. 검증기는 월·일의 달력 유효성도 검사한다. `checked_date`는 이와 별개로 실행일의 UTC 날짜여야 한다.
