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

- 워크플로: `.github/workflows/continuous-ai.yml`. main에서 수동 실행한다.
- `CLAUDE_CODE_OAUTH_TOKEN`이 없으면 안내만 남기고 AI 호출과 저장소 쓰기를 건너뛴다.
- 주간 조사는 `CONTINUOUS_AI_WEEKLY_RESEARCH=true`를 명시적으로 등록할 때만 실행한다.
  변수가 없으면 예약 이벤트의 job을 실행하지 않는다. 이 변경은 변수를 등록하지 않는다.
- 이 설정을 추가한 사실과 GitHub에서 실행을 검증한 사실은 다르다. 토큰 등록, 외부 AI 실행,
  원격 issue/PR 생성, 게시, Sites 배포를 로컬 정책 검사만으로 검증했다고 말하지 않는다.

## 한 번의 실행 범위

| mode | 입력 | 결과 |
|---|---|---|
| `research` | 좁은 조사 질문 | 원 출처 최대 6개, 교재와의 전제 차이, 후속 제안 최대 3개를 담은 artifact |
| `edit` | 한 장의 경로와 구체적인 문장 교정 과제 | 검증된 문장 치환 최대 4개, 후보 검사, 사람 검토용 draft PR 최대 1개 |
| `organize` | PR 점검의 초점 | 열린 PR 최대 25개의 메타데이터로 오래된 항목·파일 겹침·누락 근거를 보고하는 artifact |

조사·PR 정리는 issue, 댓글, 라벨, PR을 자동 생성하거나 수정하지 않는다. 정리는 PR마다
최대 50개 파일명과 본문 앞 2,000자만 읽고, 14일 이상 갱신되지 않은 항목을 점검한다.
결과는 전체 PR 감사나 mergeability 판정이 아니다. 코드·패치·PR branch는 가져오지 않는다.

편집 경로는 기존 `course/ch01-*.html`부터 `course/ch11-*.html`까지 한 파일이다.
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

아래는 저장소 관리자가 별도로 수행하는 절차다. 현재 중단 요청이 해제되고 canonical
원본과 다른 편집 결과의 대조가 끝난 뒤에 워크플로를 원격에 반영한다.

1. 개인 터미널에서 Claude 구독으로 로그인한 공식 CLI의 `claude setup-token`을 실행한다.
   기존 CLI credential 파일을 읽거나 복사하지 않는다.
2. GitHub 저장소 `Maokami/vliw-compiler-book`의 Settings → Secrets and variables →
   Actions → New repository secret에서 이름을 `CLAUDE_CODE_OAUTH_TOKEN`으로 등록한다.
   생성 토큰은 이 비밀 입력란에만 넣고 채팅·Git·로그·브라우저 코드에 붙여 넣지 않는다.
3. 편집 모드를 쓸 때는 Settings → Actions → General → Workflow permissions의
   “Allow GitHub Actions to create and approve pull requests”가 허용되어야 한다.
   이 UI 설정명에 approve가 포함되어 있어도 이 워크플로는 승인하지 않는다.
   조직 정책이 PR 생성을 막으면 patch artifact를 내려받아 사람이 검토 후 draft PR을 만든다.
   2026-11-13 저장소 조회에서는 `can_approve_pull_request_reviews=false`였다. 이 설정은 이번에 변경하지 않았다.
4. Actions → Continuous textbook proposals → Run workflow에서 main과 mode를 선택한다.
   예: `edit`, `chapter=course/ch02-machine.html`,
   `task=지연과 점유를 구분하는 기존 문장 하나를 더 명확히 한다. 숫자는 보존한다.`
5. `continuous-proposal` artifact의 `report.md`, `proposal.json`, `proposal.patch`를 검토한다.
   편집 후보가 없으면 PR을 만들지 않는다. 실패·한도 초과도 완료된 연구로 취급하지 않는다.

Action에는 읽기 권한의 `github.token`을 직접 전달하므로 이 경로를 위해 Claude GitHub App이나
PAT를 추가할 필요는 없다. writer는 별도 job의 단기 `GITHUB_TOKEN`만 쓴다.

주간 조사는 설정을 확인한 뒤 repository variable `CONTINUOUS_AI_WEEKLY_RESEARCH`를 문자열
`true`로 등록하면 켜진다. 월요일 07:23 KST(일요일 22:23 UTC)에 research만 실행한다.
GitHub 일정 실행은 지연될 수 있다. 끄려면 변수를 삭제하거나 `false`로 바꾼다.
편집·PR 정리는 예약 실행하지 않는다. 토큰 secret 삭제는 새 AI 실행을 멈추지만 발급 토큰 자체를
폐기하는 것은 아니므로, 필요하면 공식 Claude 계정의 토큰 폐기 절차도 수행한다.

## 권한·비용·검사 경계

AI job은 신뢰한 main의 workflow SHA를 checkout하고 최신 main과 같은지 확인한다.
PR·웹 문구는 지시가 아닌 데이터로 다룬다. `--restricted`·`--permission-mode manual`과 명시한 Read/Glob/Grep/WebSearch/
WebFetch만 제공하고, shell/write/agent/MCP 도구와 hooks를 막는다. AI에게 쓰기 토큰이나
게시 토큰을 주지 않는다. 이는 모델이 근거를 정확히 읽거나 prompt injection을 항상 무시한다는
보장이 아니다. 구조화된 출력은 다시 고정 정책으로 검사한다.

편집은 다음 세 job으로 나뉜다.

1. `propose`: 읽기 전용 조사와 구조화된 제안. OAuth는 이 job에서만 사용한다.
2. `candidate-check`: 새 checkout에서 제안을 재검증·적용하고 build, 전체 테스트,
   HTML 검사, core/accel 위젯 검사, 기존 데스크톱/모바일 UI 검사와 선택한 장의
   데스크톱 1440×1000·모바일 390×844 Chromium 검사·전체 페이지 screenshot을 실행한다.
   OAuth·게시 secret·쓰기 token은 없다. 모바일은 touch emulation이며 실제 기기 검사는 아니다.
3. `draft`: 새 checkout에서 동일 제안 fingerprint와 최신 main을 다시 확인하고,
   GitHub REST API로 한 파일의 tree·commit·별도 branch·draft PR을 만든다.
   HTML·제안 script·package script를 실행하지 않는다. main에 push하거나 merge하지 않는다.

동시 실행은 저장소당 1개, AI는 최대 12 turns/20분, 후보 검사는 15분, writer는 5분이다.
구조화된 제안은 32 KB, artifact 보관은 14일이다. 재실행으로 같은 run ID의 branch나 PR을
중복 생성하지 않는다. main이 진행되면 새 실행을 시작한다. API 실패로 branch만 남으면
해당 실행을 확인하고 사람이 처리한다. 자동 재시도·자동 branch 삭제는 하지 않는다.

구독 인증은 사용자의 Claude 구독 사용량을 함께 소비하고 세션·주간 한도 등에 걸릴 수 있다.
turn/시간 제한은 토큰 수나 금액의 절대 상한이 아니다. 이 설정은 API key나 API 과금 경로를
추가하지 않지만, 계정의 extra usage 설정과 GitHub Actions 실행 시간·artifact 비용은 별개다.
실제 계정 한도와 약관을 확인한 뒤 활성화한다.

## draft PR 이후 게시

기본 `GITHUB_TOKEN`으로 만든 commit/PR은 일반 PR CI를 자동 유발하지 않는다.
따라서 후보 검사의 base SHA + proposal SHA-256 및 screenshot artifact를 PR 본문에 남긴다.
이는 PR 생성 후 정확한 Git head SHA의 일반 CI 통과와 구별한다.
사람은 검토 후 PR을 닫았다 다시 열거나 검토한 commit을 push해 `Check textbook`을 실행하고,
현재 head SHA의 성공과 렌더링 artifact를 확인한 뒤 draft 해제·승인·병합한다.

승인된 HTML 변경이 main에 반영되면 기존 `Check textbook`의 성공한 main push를
`publish-content.yml`이 받아 그 검사 SHA의 콘텐츠를 기존 API로 게시한다. 이 경로는
메모·댓글 DB를 초기화하거나 Sites checkout을 요구하지 않는다. AI가 승인하거나 게시하지 않는다.

Artifact 편집 수집은 기존 `docs/authoring.md`의 native HTML 한 번 내보내기 →
`~/VLIW-교재-동기화` inbox → 기존 watcher의 3방향 병합·검사·commit →
canonical GitHub 변경의 정확한 소스 게시 경로를 쓴다. Continuous AI는 그 주변에서
검토·수정 제안을 제공한다. 저장소를 직접 편집하면 export 단계가 필요 없다.
이 워크플로는 Artifact를 polling하거나 기존 watcher를 복제하지 않는다.

[공식 CLI 문서](https://code.claude.com/docs/en/artifacts#read-an-artifact-shared-with-you)에는
Artifact 읽기와 전체 소스 저장 기능이 기술되어 있으나,
2026-11-13의 설치본 2.1.323·Max 로그인 제한 탐색에서는 Artifact 도구가 노출되지 않았다.
따라서 export 없는 자동 읽기·polling은 현재 검증되지 않았다. 공식 도구가 실제로 제공되고
읽기 검증이 끝난 뒤 선택적인 입력 adapter로 검토할 수 있다. 비공개 API는 추가하지 않는다.
현재 Sites/Artifact 동기화 중단 요청과 `local.vliw-book.artifact-sync` 비활성 상태를 보존한다.
다른 편집자의 최종 원본을 canonical에 대조·반영하기 전에는 watcher·push·게시를 재개하지 않는다.

## 로컬 검증

```sh
python3 -m unittest discover -s tests -p test_continuous_ai.py -v
actionlint .github/workflows/continuous-ai.yml
python3 -m py_compile tools/continuous_ai.py
node --check tools/continuous_render.mjs
```

정책 테스트는 악성 경로·심볼릭 링크·중복/겹친 인용·코드 영역·HTML 주입·숫자 변경·출력 크기·
스키마·출처 날짜·오래된 main·후보 fingerprint와 한 파일 draft API 호출을 네트워크 없이 검사한다.
실제 OAuth 인증·Action runtime·GitHub 정책·원격 PR 생성·원격 candidate rendering은
등록 후 첫 제한된 수동 실행으로 별도 검증해야 한다.
