# GitHub Pages 교재 게시

기준 원고는 이 저장소의 `course/`다. 공개 저장소
[`vliw-compiler-book-public`](https://github.com/Maokami/vliw-compiler-book-public)에는
빌드한 교재와 위젯을 게시하고 독자 질문과 교정 요청을 받는다.

## 게시본 미리 보기

```sh
npm run build:pages
python3 -m http.server 9166 --bind 127.0.0.1 --directory build/pages
```

목차에서 장을 열고 문장 선택 또는 **문단 고르기**로 링크를 만든다.
2장 `#overlap-reservations`와 6장 `#mii-gap-ii-2`는 집필자가 관리하는 ID다.
같은 정의나 예제를 고칠 때 ID를 유지한다. 일반 문단은 소속 절과 문장으로 ID를
만든다. 이미 공유된 문단에 고정 ID를 붙일 때 `data-former-passage`로 기존
주소를 지정하면 같은 내용으로 이어진다. 연결할 대상을 확인할 수 없을 때는 소속 절을 연다.

## 자동 게시

`main`의 **Check textbook**이 성공하면 **Publish GitHub Pages edition**이 검사한 커밋의
공개 파일을 빌드해 공개 저장소의 `main`에 전달한다. 공개 저장소의 Pages는 `main` 루트를
게시한다. 공개본의 `release.json`과 각 장의 원고 리비전으로 실제 배포본을 확인한다.

공개 저장소 전용 쓰기 deploy key의 비밀키를 원본 저장소의
Actions Secret `PAGES_DEPLOY_KEY`로 등록한다. `BOOK_PUBLISH_TARGET=pages`를
설정한 이후의 검사 성공 커밋부터 Pages만 갱신한다.
Sites의 `publish-content.yml`과 `BOOK_PUBLISH_TOKEN` 게시 경로는 Pages 전환 후
휴면 상태로 보존하며 Sites 롤백에 사용한다.

공개 저장소의 생성물은 원본에서 갱신하고 독자 글은 Discussions와 Issues에서 관리한다.

게시 작업은 기본 Actions 토큰으로 [GitHub `/meta`](https://docs.github.com/en/rest/meta/meta#get-github-meta-information)에서
현재 SSH 호스트 키를 받아 `known_hosts`를 만들고 엄격한 호스트 키 검증을 켠다.
403·429·5xx 또는 연결 오류가 나면 1초, 2초 간격으로 최대 세 번 호출한다. 조회에 실패하면
게시를 중단하고 URL, 인증 여부, HTTP 상태, curl 종료 코드와 응답에 있는 남은 호출 한도를 기록한다.

## 교정 접수와 확인

공개 Pages에서 질문·수정 제안 작성 창을 활성화하는 절차는 [의견 접수 운영](reader-intake.md)을 따른다.

1. 독자는 장·절 링크, 인용문, 원고 리비전과 변경 이유를 공개 `textbook feedback` Issue에
   남긴다. 질문은 공개 Discussions의 Q&A에서 받는다.
2. 동기화 봇은 공개 원문과 출처 링크를 비공개 원고 저장소의 `book-feedback` 이슈에
   보관한다. 공개 원문이 닫히면 `closed`로 표시하고 열린 미러는 열어 둔다. [동기화 운영](feedback-sync.md)
3. Continuous AI는 미러를 검토하고, 작은 본문 수정이 필요하면 검사 후 draft PR을 제안한다.
   편집자는 해당 장의 식과 위젯 및 PR 검사 결과를 확인한 뒤 병합을 결정한다.
4. 공개 `release.json`의 `source_commit`에 같은 fingerprint의 봇 PR 병합 커밋이 포함되면
   다음 동기화에서 미러를 `feedback:applied`로 닫는다. 게시를 기다리는 미러는 열린 상태로 둔다.
5. 편집자는 게시를 확인한 뒤 적용된 문단 링크와 변경 내용을 공개 Issue에 적고 직접 닫는다.
   수정하지 않기로 결정한 경우에도 공개 Issue에 이유를 남긴다.

## 게시 실패 복구

공개 [`release.json`](https://maokami.github.io/vliw-compiler-book-public/release.json)의
`source_commit`을 원고 저장소 `main`의 현재 SHA와 비교한다. 로컬에서 GitHub CLI에
로그인한 상태라면 아래 명령으로 보정기의 판정과 이유를 JSON 한 줄로 확인할 수 있다.

```sh
python3 tools/pages_reconcile.py --repo Maokami/vliw-compiler-book --dry-run
```

**Reconcile GitHub Pages publication**은 매일 13:41 KST에 예약되어 있으며 Actions에서
`main`을 선택해 수동으로도 시작할 수 있다. 두 SHA가 다르고, 현재 `main`의 push에서
**Check textbook**이 성공했고, 커밋 후 10분이 지났으며, 진행 중이거나 대기 중인 게시
실행이 없으면 게시를 한 번 요청한다. 공개 `release.json`을 읽을 수 없으면 이유를 기록하고
건너뛴다.

직접 복구하려면 Actions에서 **Publish GitHub Pages edition**의 **Run workflow**를 열고
`main`을 선택한다. 현재 `main`의 push 검사 결과가 성공일 때 게시하며, 게시 실행에서
같은 SHA가 공개 `release.json`에 제공되는지 확인한다. 검사가 실패했다면 먼저 검사
실행을 확인한다. 독자 의견의 상태는 별도의 **Sync reader feedback** 실행마다
다시 계산한다.

기존 Sites 주소는 전환 전 메모·답글과 해당 판본을 찾는 데 사용한다.
새 GitHub 의견에는 공개 원고의 위치와 리비전을 붙인다. 기존 메모를 GitHub에
옮겨 적는 작업은 별도로 취급한다.

## 교재 운영 상태판

원고 저장소 Issues의 `maintenance-dashboard` 라벨에서 **[Maintenance] 교재 운영 현황**을
찾을 수 있다. **Refresh textbook maintenance status**는 독자 의견 동기화, Artifact
가져오기, Continuous AI, Pages 게시·보정이 끝날 때와 매일 13:53 KST에 상태를 읽는다.
Actions의 수동 실행도 `main`에서 지원한다.

상태판은 열린 PR의 현재 head에 대한 **Textbook check** 실행, 열린·닫힌 독자 의견
미러의 상태별 합계, 공개 Q&A 미답 건수, 자동화의 최근 실행 결과와 마지막 성공 시각,
원고 `main`과 공개 `release.json`의 SHA를 보여 준다. 미답 건수는 열린 봇 미러에
기록된 공개 Q&A 가운데 공개 API에서도 열린 Q&A이며 채택된 답변이 없는 항목을 센다.
공개 Discussion은 인증 없이 번호별로 조회하므로 미러가 많아지면 API 요청 한도에
걸려 갱신이 실패할 수 있다.
주간 연구의 실행 이력은 Continuous AI의 예약 실행만 집계한다.

마지막 성공이 48시간을 넘긴 독자 의견 동기화·Artifact 가져오기·Continuous AI·Pages
게시 보정과 8일을 넘긴 주간 연구를 경고한다. 최근 실행 실패와 운영자 판단 대기 의견도
표시한다. 이벤트로 실행되는 Pages 게시는 공개 SHA가 다르면 불일치를 표시하고, 현재
`main` 커밋의 committer 시각으로부터 1시간이 넘으면 지연 경고를 추가한다.

첫 쓰기 실행은 라벨이 없으면 만든 뒤 이슈를 하나 만들고, 이후 실행은 같은 이슈의
본문만 관리한다. 저장소 소유자가 이슈를 닫아도 같은 이슈의 본문을 계속 갱신한다.
상태가 같으면 쓰기가 없고 조회가 실패하면 기존 본문이 보존된다.
같은 제목이나 라벨을 쓰는 이슈가 더 있거나 제목과 라벨이 서로 다른 이슈를 가리키면
실패한다. Actions에서 오류를 확인하고 이슈의 제목과 라벨을 정리한 뒤 다시 실행한다.
이슈 댓글에는 운영자가 메모를 남긴다. GitHub CLI에 로그인한 pod에서는 아래 명령으로
쓰기 없이 실제 조회 결과를 확인한다.

```sh
python3 tools/maintenance_status.py --dry-run
```
