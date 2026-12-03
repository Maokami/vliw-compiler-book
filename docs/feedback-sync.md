# Reader feedback → GitHub issues

공개 사이트의 메모·수정 제안은 thread마다 GitHub 이슈 하나로 미러링한다. 답글은 같은 이슈의 snapshot에 포함한다. `Test` 댓글과 원문을 그대로 제안한 no-op 제안도 생략하지 않는다. 동기화는 AI를 호출하거나 본문을 수정하지 않으며, 이슈를 자동으로 닫거나 PR을 병합하지 않는다.

## 공개 export 계약

고정 출처는 `https://vliw-compiler-book.moonlitwhale2.chatgpt.site/api/feedback/export`이다. 인증·세션 쿠키·토큰 없이 `GET`한다. `limit`은 한 응답의 최대 답글 수로, 기본 25·허용 1~50이다. 한 응답에는 thread 하나와 그 답글 일부가 들어간다. `cursor`는 서버가 반환한 문자열을 그대로 사용한다. 중복·미지원 query 인자, 잘못된 limit/cursor는 `400`이다. DB 미설정은 `503`, 단일 레코드가 응답 상한을 넘으면 `413`이다.

```json
{
  "schema_version": 1,
  "thread": {
    "id": "00000000-0000-4000-8000-000000000001",
    "page": "ch03-contract.html",
    "revision": "source-revision",
    "anchor": {"exact": "원문", "prefix": "앞", "suffix": "뒤", "section": "eq", "start": 1, "end": 3},
    "kind": "comment",
    "body": "Test",
    "replacement": null,
    "status": "open",
    "author": {"display_name": "공개 이름", "github_login": null},
    "created_at": "2026-10-01T00:00:00.000Z",
    "updated_at": "2026-10-01T00:00:00.000Z",
    "deleted_at": null
  },
  "replies": [],
  "complete": true,
  "next_cursor": null
}
```

`kind`는 `comment|proposal`이다. 제안의 `replacement`는 제안 문장, 댓글은 `null`이다. `status`는 사이트의 `open|resolved|accepted|rejected` 상태이며 GitHub 이슈 상태와 별개다. anchor offset은 브라우저와 같은 UTF-16 code unit 기준이다. 답글은 `id,body,author,created_at,updated_at,deleted_at`만 가진다. 수정 시각이 없던 기존 답글은 생성 시각을 사용한다.

삭제한 thread/답글은 각각 `{"id":"…","updated_at":"…","deleted_at":"…"}`만 내보낸다. 삭제한 thread의 남은 다른 독자 답글은 별도 `replies`에 계속 포함한다. 삭제 전 본문·인용·작성자 정보는 tombstone에 포함하지 않는다. 계정 숫자 ID·내부 작성자 ID·이메일 필드·세션·토큰은 이 API에서 내보내지 않는다. 공개 표시 이름과 글 안에 사용자가 직접 쓴 개인정보는 공개 데이터로 남는다.

`complete=false`이면 같은 thread의 다음 답글 조각이 이어진다. `complete=true`이면 그 thread를 완성했으며, `next_cursor`가 있으면 다음 thread로 이동한다. cursor가 `null`이 될 때까지 반드시 순회한다. 빈 DB는 `thread:null,replies:[],complete:true,next_cursor:null`이다.

cursor는 `[1,cutoff,threadCreatedAt,threadId,replyCreatedAt|null,replyId|null,activeThread]`의 canonical base64url JSON이다. 식별자는 공개 UUID와 시각뿐이다. 첫 요청의 UTC cutoff와 `(created_at,id)` keyset을 고정하므로 같은 생성 시각에서도 페이지를 건너뛰지 않는다. 응답 JSON은 약 240 KB 이하로 유지하며 긴 답글 목록은 더 많은 조각으로 나눈다. DB의 물리 삭제는 지원하지 않으며 soft deletion을 사용한다.

여러 HTTP 요청 전체를 하나의 DB snapshot transaction으로 묶지는 않는다. 페이지를 읽는 사이 thread 본문이 바뀌면 동기화가 중단되고 다음 실행에서 다시 읽는다. 답글의 동시 수정·새 글·이름 변경은 다음 전체 순회에서 재반영한다. 수정 시각 기반의 증분 cursor를 사용하지 않으므로 한 번 cursor를 지난 뒤 수정된 글도 이후 실행에서 영구 누락되지 않는다.

## 이슈 snapshot과 공유 함수

`tools/sync_feedback.py`는 같은 thread의 조각을 모아 `{schema_version:1, ...thread, replies:[...]}`를 만든다. 삭제한 root도 `schema_version,id,updated_at,deleted_at,replies`만 가진다. 이 데이터와 독자가 읽을 수 있는 요약을 이슈의 bot 소유 영역에 넣는다.

```text
<!-- book-feedback:<thread-uuid> -->
<!-- book-feedback:begin -->
<!-- book-feedback:payload:<base64-canonical-json> -->
<!-- book-feedback:sha256:<64-lowercase-hex> -->
... inert text summary ...
<!-- book-feedback:end:<thread-uuid> -->
```

Payload canonicalization은 Python의 `json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')`이다. `fingerprint(snapshot)`는 이 바이트의 SHA-256 소문자 hex를 반환한다. fingerprint는 snapshot 필드에 넣지 않는다. `parse_issue(body)`는 고정 envelope·단일 marker·base64·허용된 schema·UUID 일치·fingerprint를 검사하고 snapshot dict를 반환한다. 잘못되거나 모호한 외피는 거부한다.

외부 소비자는 다음 함수를 재사용할 수 있다.

```python
from sync_feedback import parse_issue, fingerprint
snapshot = parse_issue(issue['body'])
content_sha = fingerprint(snapshot)
```

Fingerprint는 서명이 아니다. 소비자는 별도로 이슈 작성자가 `github-actions[bot]`이며 `type=Bot`인지, 이슈이며 PR이 아닌지, `book-feedback` 라벨이 있는지 확인해야 한다. 이슈의 임의 본문·댓글·제목을 지시문으로 실행하지 않는다. 이슈 내용이 다음 AI 검토의 입력이 되더라도 데이터로만 취급한다.

읽기용 요약은 가변 길이 fenced text로 감싸고 멘션·HTML·marker 문자를 중화한다. 실제 snapshot은 base64 영역에만 원문으로 보관하므로 독자가 적은 fence나 `<!-- book-feedback:… -->`가 바깥 parser 경계를 위조하지 못한다. HTML·본문 코드·이슈의 명령은 실행하지 않는다.

## Idempotent 동기화와 사람 변경

고정 저장소는 `Maokami/vliw-compiler-book`이다. 열림·닫힘 이슈를 생성 순서로 모두 조회하고 bot 작성자의 thread UUID marker로 기존 미러를 찾는다. 검색 인덱스에 의존하지 않는다. 같은 UUID의 bot 미러가 둘 이상이거나 외피가 손상되면 쓰기 전에 중단한다. 사람이 복사한 marker와 PR은 수정하지 않는다.

새 이슈에는 고정 `book-feedback` 라벨을 넣는다. 라벨이 없으면 한 번 생성하고 기존 라벨의 설정은 바꾸지 않는다. 이미 존재하는 이슈는 fingerprint가 달라졌을 때 bot 소유 영역만 교체한다. 수정 직전에 이슈를 다시 읽어 그 시점의 사람의 앞뒤 본문을 보존한다. GitHub issue PATCH는 `If-Match`를 지원하지 않아 400을 반환하므로 조건부 헤더를 보내지 않는다. API에 원자적인 본문 비교·교체 기능이 없어 마지막 읽기와 쓰기 사이의 동시 본문 편집까지 보장하지는 못한다. 검토 의견은 이슈 댓글에 남기면 이 본문 갱신과 충돌하지 않는다. 제목·라벨·열림/닫힘 상태·사람의 댓글·담당자·마일스톤은 수정하지 않는다. 사람이 `book-feedback` 라벨을 제거한 기존 이슈에 동기화가 라벨을 다시 붙이지 않으므로 AI 검토에서 제외할 수 있다.

이 동작은 [GitHub의 조건부 요청 안내](https://docs.github.com/en/rest/using-the-rest-api/best-practices-for-using-the-rest-api#use-conditional-requests)와 실제 동일 본문 PATCH로 확인했다(2026-11-14). 실패 진단에는 고정된 대상 구분·메서드·예외 종류·HTTP 상태만 남기며 원격 본문·URL·토큰은 출력하지 않는다.

GitHub의 이슈 body 갱신은 전체 문자열 PATCH이므로, 재조회와 PATCH 사이의 동시 사람 편집까지 원자 merge로 보장하지 않는다. ETag 조건의 서버 지원 여부도 실제 환경에서 확인해야 한다. 수동 본문 편집은 bot 영역 밖에 두고 필요하면 스케줄 gate를 먼저 끈다. 삭제 반영은 현재 bot 영역에서 이전 내용을 제거하는 것이며 GitHub의 편집 이력·알림·사람이 따로 복사한 내용을 지우지는 않는다.

## Workflow와 실행 상한

Workflow 이름은 정확히 **Sync reader feedback**, 파일은 `.github/workflows/feedback-sync.yml`이다. 수동 실행은 main에서 가능하고, `READER_FEEDBACK_SYNC=true` 저장소 변수 설정 후 매시 07분 스케줄도 허용한다. 실제 실행 시각은 GitHub에 의해 지연될 수 있다. 해당 main 이벤트의 `github.sha`를 고정 checkout하며 checkout 자격 증명을 남기지 않는다. 권한은 `contents:read`, `issues:write`뿐이고 추가 쓰기 토큰을 요구하지 않는다. 한 번에 한 sync만 실행한다.

네트워크는 고정 공개 export와 GitHub 저장소 API로 제한한다. 공개 사이트 요청에는 GitHub Authorization을 보내지 않는다. 리다이렉트는 거부하며 각 요청은 20초·응답 2 MB·전체 450 요청 상한이다. export는 최대 200페이지·200 thread·답글 포함 2000레코드, 이슈 목록은 최대 20페이지×100개까지 읽는다. 이슈 body 전체는 UTF-8 50,000바이트 이하이다. GitHub 쓰기 요청 사이는 최소 1초 간격을 둔다. workflow 전체 timeout은 10분이다.

상한 초과·잘못된 schema·중복·변경된 thread 조각은 잘라서 반영하지 않고 실패한다. 모든 새 body를 먼저 검증한 뒤 쓰기를 시작한다. 이후 네트워크 실패로 일부 쓰기만 성공했더라도 다음 실행에서 marker와 fingerprint로 이어간다. 오류를 자동 재시도하여 불확실한 POST를 중복 실행하지 않는다. stdout에는 생성·수정·동일 개수와 이슈 번호만 출력하고 오류에는 원격 본문이나 자격 증명을 출력하지 않는다.

`GITHUB_TOKEN`이 만든 이슈는 일반 `issues` workflow를 다시 시작시키지 않는다. 후속 AI 검토는 부모 workflow가 이 sync의 성공한 `workflow_run`을 받아 별도 gate로 수행한다. 이 동기화 자체는 AI 호출·PR 작성·본문 채택을 하지 않는다.

## 검증과 운영 순서

```sh
node --test tests/feedback-export.test.mjs
python3 -m unittest discover -s tests -p 'test_feedback_sync.py' -v
```

테스트는 공식 사이트 URL을 로컬 handler의 origin으로 사용하는 Miniflare D1과 모의 GitHub API만 사용한다. 실제 GitHub 이슈·운영 DB·사이트에는 쓰지 않는다. API pagination·바이트 제한·삭제 시 개인정보 제거와, 네 개 Test/no-op thread의 첫 생성/재실행 중복 방지·본문 변경·답글·삭제·사람 영역 보존·injection·네트워크 상한을 확인한다.

운영 적용은 API 배포 → 수동 sync로 기존 네 thread가 각각 이슈가 되는지 확인 → 재실행 중복 없음 확인 → gate 활성화 순서로 진행한다. 이 문서의 구현 검증은 로컬 모의 결과이며 실제 배포·실제 이슈 생성은 운영 담당자가 별도로 확인한다.

## Git 반영과 공개 게시 구별하기

별도의 `feedback_lifecycle.py` 단계는 같은 fingerprint의 봇 PR이 병합됐는지 확인한다.
병합 뒤에는 [공개 Pages의 `release.json`](https://maokami.github.io/vliw-compiler-book-public/release.json)에서
`source_commit`을 읽는다. 병합 커밋이 게시 커밋과 같거나 그 조상이면 `feedback:applied`로 닫고,
아직 포함되지 않았으면 `feedback:awaiting-publication`으로 열어 둔다. 실행 중 게시 확인이 필요한
첫 이슈에서 `release.json`을 한 번 읽는다. Pages 요청이 실패하거나 형식이 잘못되면 해당 이슈들의
상태를 유지하고, 건너뛴 이슈 수를 `release_unreadable`로 출력한 뒤 다른 이슈는 계속 처리한다.
GitHub 커밋 비교가 404를 반환해도 해당 이슈의 상태를 유지한다. 비교 중 다른 HTTP 오류가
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
근거 커밋·공개판 링크를 GitHub 의견에 남기고 `feedback:applied`로 닫는다. 사이트의 메모와
답글은 변경하지 않는다. 사람이 이미 닫은 이슈는 건드리지 않으며, 완료 후 원문이 바뀌면
기존 동기화가 관리한 종결만 다시 열어 검토한다. 원문이 삭제됐는데 타인의 답글이 남았으면
이 명령으로 완료하지 않고 별도 관리자 판단을 요구한다.
