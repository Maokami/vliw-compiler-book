# 공개판 독자 의견 동기화

공개판에서 `textbook feedback` 라벨이 붙은 issue와 Q&A 범주(slug `q-a`)의 Discussion을 받는다. 원고 저장소의 Actions가 공개판을 다시 읽고, 비공개 원고의 `book-feedback` 이슈에 의견을 보관한다. 공개판 이벤트는 스캔을 깨우는 용도다. 같은 자료를 다시 읽으면 의견 미러에는 쓰지 않으며, 조회를 이어 갈 번호가 바뀌면 체크포인트 이슈를 별도로 갱신한다.

## 원고 저장소에 보관하는 자료

번호, 코드가 만든 공개 URL, 종류, 상태, 제목(200자), 본문(6,000자), 작성자 GitHub login, 생성 시각과 유도한 교재 페이지를 보관한다. Discussion 답글을 포함한 독자 댓글의 ID, login, 생성 시각, 본문(각 2,000자, 최대 50개)도 포함한다. 관리자(OWNER·MEMBER·COLLABORATOR), 봇, 숨김 댓글은 본문과 전체 해시에서 제외한다. 이메일·반응·편집 이력·첨부 파일 자체는 수집하지 않는다. 첨부 URL은 텍스트로만 남는다.

한 항목에서 댓글·답글을 앞 100개까지 읽는다. Discussion은 각 댓글 바로 뒤에 그 답글을 놓는다. 범위 안에서 선별한 독자 댓글의 ID·login·원문과 전체 제목·본문·작성자 login을 해시한다. 100개를 넘으면 snapshot에 `replies_truncated: true`를 남기고 로그에 공개 번호를 출력한다. 101번째 이후에만 생긴 수정은 fingerprint에 반영되지 않는다. 표시 상한을 넘기거나 인코딩과 미리보기를 포함한 이슈 본문이 50,000바이트를 넘으면 `truncated`를 기록한다. 이때 뒤쪽 댓글부터 제외하고 필요한 경우 본문도 줄인다. 읽은 범위 안에서 표시만 생략된 부분의 수정도 새 검토 대상이다. 한글은 인코딩과 미리보기를 합쳐 약 7,000자 분량이므로 본문이 6,000자면 답글이 하나도 표시되지 않을 수 있다. 공개판 교재 URL이나 제목의 장 태그에서 유도한 페이지가 편집 허용 목록에 들어야 AI가 그 페이지 수정안을 제안할 수 있다.

공개 번호에서 만든 UUIDv5가 미러의 키다. 같은 번호의 issue가 Discussion으로 전환돼도 같은 미러를 갱신한다. 본문에는 검증한 schema v2 JSON을 base64로 담고 독자 텍스트·출처 URL은 가변 길이 코드 블록 안에 표시한다. base64는 암호화가 아니다. 제목·라벨·상태에 독자의 명령문을 사용하지 않는다. AI 보고서에서도 feedback 출처를 코드 블록 안에 둔다. 원고 쪽 이슈나 보고서를 공개판에 쓰는 API 호출은 없다. Pages는 교재 소스와 독자용 자산만 게시한다. 사람이 내용을 직접 복사하는 행위는 이 자동화 밖이다.

## 갱신과 실패 처리

공개판 전체 번호 목록과 정본의 기존 미러를 확인한 뒤 번호별 원문을 읽는다. 라벨·범주에서 빠진 미러는 `unlisted`, 공개판이 닫히면 `closed`로 표시한다. 공개판 종결만으로 원고 이슈를 닫지 않는다. 두 종류 모두 번호 조회가 명시적인 NOT_FOUND를 반환해야 삭제 기록을 만든다. 이미 삭제가 확정된 미러가 목록에도 없으면 저장된 tombstone을 사용한다. 보통은 공개 번호 한 번의 조회로 원문과 댓글·답글을 함께 받는다. 2MB 응답 한도를 넘으면 원고 이슈 목록의 페이지 크기를 줄이거나, 공개 댓글 ID 목록을 읽고 앞 100개 본문을 나눠 받아 부모 번호와 저장소를 확인한다. 목록이 불완전하거나 해당 실행에서 읽은 댓글을 검증할 수 없으면 쓰기 전에 중단한다.

쓰기 예산을 남기기 위해 목록 조회를 포함한 누적 요청이 397회에 도달하면 원문 조회를 멈춘다. 남은 53회는 신규 미러 최대 50건, 라벨 조회·생성 최대 2회, 체크포인트 최대 1회를 보장한다. 요청이 남으면 기존 미러를 갱신하며 건마다 최신 미러 조회와 PATCH를 배정한다. 조회 대상이 200개 이하이고 체크포인트 없이 예산 안에 모두 읽을 수 있으면 기존 미러를 먼저 갱신한다. 읽기 예산에 먼저 도달하면 검증을 마친 원문만 반영하고, 읽는 중이던 원문은 다음 실행에서 처음부터 다시 읽는다.

조회 대상이 200개를 넘거나 정본에 체크포인트가 있으면 신규 번호 최대 50개를 오래된 순으로 우선 수신하고 기존 번호는 최대 100개씩 순환해 읽는다. 정본 봇의 `[Maintenance] reader feedback scan cursor`에 순회 상태와 반영을 마친 마지막 기존 번호를 기록한다. 다음 실행은 그 번호 다음부터 이어 읽고 끝에 도달하면 처음으로 돌아간다. 실행 중단 뒤에는 정본 미러의 공개 식별자를 대조하므로 이미 만든 이슈를 중복 생성하지 않는다.

`created`와 `updated`는 실제로 쓰기를 완료한 의견 미러 수다. `checkpoint_writes`는 별도 체크포인트 이슈의 POST 또는 PATCH 횟수다. 미리보기의 `planned`는 실제 쓰기 없이 세운 미러 계획 수다. `deferred_creates`는 아직 생성하지 않은 의견 수, `deferred_updates`는 이번에 읽고도 쓰지 못한 갱신 수, `unscanned_existing`은 이번 실행에서 다시 읽지 않은 기존 의견 수다. lifecycle은 라벨이 있는 열린 미러가 100건을 넘거나 기존 체크포인트가 있으면 최대 45건씩 별도 체크포인트로 순회한다. 종결 후보는 쓰기 직전에 다시 확인하며, 한 번에 처리하지 못한 삭제 종결은 `deferred_deletions`에 남긴다. 공개·정본 목록 페이지, 게시 커밋 비교, 체크포인트 쓰기를 포함해 동기화와 lifecycle 각각 최대 450회 요청을 사용한다. 전체 번호 목록 자체를 이 예산 안에서 읽을 수 없거나 GitHub 한도 오류가 나면 운영자가 로그를 보고 저장소의 남은 호출량과 목록 크기를 확인한다. [GitHub Actions 토큰 한도](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api#primary-rate-limit-for-github_token-in-github-actions)

정규화한 payload가 달라지면 봇 영역만 교체한다. fingerprint는 status와 댓글 수집 범위 표시를 제외하므로 종결이나 관리자 답글만으로 재검토하지 않는다. 관리 종결(`feedback:applied`, `feedback:source-deleted`) 후 내용 fingerprint가 바뀌고 공개 원천이 open이면 미러를 다시 연다. 수동 종결은 보존한다. 업데이트 직전 원고 이슈를 다시 읽어 사람이 덧붙인 텍스트를 보존한다. GitHub issue PATCH에는 원자적인 비교 후 쓰기가 없어 마지막 조회 직후 편집과 경합할 수 있다. 쓰기 도중 API 실패가 발생하면 다음 전체 스캔에서 다시 대조한다.

기존 Sites 메모는 이전 판본에 보관한다. v1 미러의 파싱과 검증은 유지하며 sync와 lifecycle의 갱신 대상에서 제외한다. 이전 Sites export·게시 endpoint는 Pages 운영에서 휴면 상태다.

## 네트워크와 실행

공개판 읽기는 `https://api.github.com/graphql`로 보내는 고정 query뿐이다. 원고 REST API는 미러·라벨·PR·커밋 검증에 사용한다. 쓰기는 고정 원고 저장소에서만 수행한다. Pages에서는 `release.json`만 GET하며 인증을 보내지 않는다. 리디렉션을 따르지 않는다.

- 병합 후 owner가 원고 main의 **Preview reader feedback sync**를 한 번 실행한다. 권한은 contents·issues read다. 기본 GITHUB_TOKEN으로 공개판 Q&A까지 읽을 수 있는지, 계획 건수와 legacy_mirrors를 확인한다. 이 워크플로 이름은 AI 후속 작업을 깨우지 않는다.
- 확인 후 owner가 원고 저장소 하나로 한정한 fine-grained PAT를 발급한다. 이름 예시는 `public-feedback-wakeup`이며 저장소 권한은 Actions write다. 유효 기간은 예를 들어 30일로 설정하고 만료 전에 교체한다. 이 토큰으로 비공개 원고의 실행 로그와 artifact를 읽고, 다른 workflow_dispatch(Continuous AI·Artifact 가져오기·게시 등)를 호출하고, 실행을 재시도·취소·삭제할 수 있다. 해당되는 포크 PR의 실행 승인과 워크플로 비활성화·활성화도 가능하다. [GitHub Actions 권한 표](https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens#repository-permissions-for-actions) repository_dispatch에는 Contents write가 필요하므로 원고 파일 쓰기 권한이 필요 없는 workflow_dispatch를 사용한다. [워크플로 실행 권한](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event) · [저장소 이벤트 권한](https://docs.github.com/en/rest/repos/repos#create-a-repository-dispatch-event)
- owner가 공개판 Actions secret `MANUSCRIPT_FEEDBACK_DISPATCH`에 토큰을 등록하고 검토본 `tools/public-feedback-dispatch.yml`을 공개판 기본 브랜치의 `.github/workflows/public-feedback-dispatch.yml`로 설치한다. 부모 issue에 지정 라벨이 있거나 Discussion 범주 slug가 q-a일 때만 호출한다. 라벨·범주에서 빠진 항목은 다음 전체 스캔에서 확인한다. 이벤트 본문 전달과 checkout 없이 원고 main의 고정 워크플로를 호출한다.
- 토큰 만료·권한 오류 시 공개판 Actions에서 notify 단계가 실패한다. 출력에 응답 본문을 싣지 않는다. 토큰을 교체한 뒤 원고 main의 **Sync reader feedback**을 실행하면 누락된 이벤트도 다시 읽는다. 원고 저장소 변수 `READER_FEEDBACK_SYNC=true`여야 공개판 이벤트, owner 수동 실행과 UTC 03:07 예비 cron에서 동기화 작업이 실행된다. false로 전환하면 세 경로 모두 멈춘다. 수동 실행과 공개판 dispatch는 같은 concurrency 그룹을 사용한다.

## Git 반영과 공개 게시 구별하기

별도의 `feedback_lifecycle.py` 단계는 같은 fingerprint의 봇 PR이 병합됐는지 확인한다.
병합 뒤에는 [공개 Pages의 `release.json`](https://maokami.github.io/vliw-compiler-book-public/release.json)에서
`source_commit`을 읽는다. 병합 커밋이 게시 커밋과 같거나 그 조상이면 `feedback:applied`로 닫고,
아직 포함되지 않았으면 `feedback:awaiting-publication`으로 열어 둔다. 실행 중 게시 확인이 필요한
첫 이슈에서 `release.json`을 한 번 읽는다. Pages 요청이 실패하거나 형식이 잘못되면 해당 이슈들의
상태를 유지하고, 건너뛴 이슈 수를 `release_unreadable`로 출력한 뒤 다른 이슈는 계속 처리한다.
GitHub 커밋 비교가 404를 반환하면 해당 이슈의 상태를 유지하고, 이 사유로 게시 판정을 건너뛴 이슈 수를 `compare_missing`으로 출력한다.
비교 중 다른 HTTP 오류가
발생하면 쓰기 계획을 적용하기 전에 실행을 중단한다.
AI 보고서만 있으면 관리자 검토가 필요하며, 보고서는 채택이나 게시의 증거가 아니다.
이 단계도 PR을 스스로 병합하거나 사이트 본문을 쓰지 않는다.

## 사람이 본문에 직접 반영한 의견 완료하기

`tools/resolve_feedback.py`는 관리자가 검토를 마친 의견을 명시적으로 완료하는 CLI다.
자동 AI 작업에서는 호출하지 않는다. 현재 원격 main에 커밋된 `docs/feedback-resolutions.json`에
의견 번호·정확한 fingerprint·실제 반영 커밋·검토한 본문 커밋·페이지별 article hash·판단 이유를 남긴다.
반영 커밋은 해당 페이지를 실제로 바꿨어야 한다. 검토 커밋이 Pages의 게시 커밋에 포함되는지 확인하고,
`git show <source_commit>:course/<page>`로 읽은 원본 article의 hash를 검토 기록과 대조한다.
게시 커밋의 article을 읽을 수 없으면 최신 main을 가져오고 해당 게시 커밋에 검토 페이지가 있는지 확인한다.
과거 기록은 Git에 남기고, 원문이나 답글이 바뀌면 새 fingerprint로 다시 검토한다.

```sh
python3 tools/resolve_feedback.py --issue 11          # 확인만 수행
python3 tools/resolve_feedback.py --issue 11 --apply  # 검증 뒤 명시적 완료
```

GitHub의 인증된 User이며 저장소 write 이상 권한이 있어야 한다. 봇 자격 증명, AI 보고서,
라벨이나 `Closes #11` 같은 문자열만으로는 완료하지 않는다. 명시적 기록을 검토해 main에 채택한
뒤 이 명령을 실행한다. 코드 반영만 됐고 공개 게시가 안 됐으면 완료를 거부한다.

실행 시 실제 원문과 답글, Git 이력, 공개판을 대조하고 쓰기 직전 다시 확인한다. 성공하면
근거 커밋·공개판 링크를 GitHub 의견에 남기고 `feedback:applied`로 닫는다. 공개판의 의견과 답글은 원천에 보존된다. 사람이 이미 닫은 이슈는 건드리지 않으며, 완료 후 원문이 바뀌면
기존 동기화가 관리한 종결만 다시 열어 검토한다. 원문이 삭제됐는데 타인의 답글이 남았으면
이 명령으로 완료하지 않고 별도 관리자 판단을 요구한다.
