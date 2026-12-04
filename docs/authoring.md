# 교재 편집과 동기화

## 기준 원본

현재 공개판은 [GitHub Pages](https://maokami.github.io/vliw-compiler-book-public/)에 게시한다.
원고 검토와 게시, 새 교정 처리 방법은 [GitHub Pages 교재 게시](pages-publication.md)를 따른다.
아래 Sites 메모와 R2 안내는 이전 판본을 확인할 때 사용한다.

이 저장소의 `course/`가 기준 원본이다. Artifact는 Claude와 함께 읽고 고치는 별도 작업본이다. 댓글·답글·수정 제안은 D1 DB에 저장하고, 원본·기능·스키마는 Git에 기록한다. Git의 본문 복원은 DB의 메모를 삭제하지 않는다.

이전 Sites 판본의 장 제목 아래 `변경 이력`에서는 게시한 판을 읽고 현재 판과 비교할 수 있다.
본문을 게시하면 자동으로 기록되며, 변경 이유와 관련 의견을 덧붙이는 방법은
[교재 버전 이력](version-history.md)에 있다. Git 원본의 작업 이력과 실제 게시 이력은 구분한다.

Claude Code에서 다음처럼 요청할 수 있다.

> 이 저장소의 course/BOOKSTYLE.md를 읽고 3장 도입을 개선해 줘. 도식과 위젯, 정의 번호와 링크를 보존하고 변경분을 검증해 줘.

## 수정이 시작된 곳에 따른 처리

| 시작점 | 할 일 | 자동 처리와 채택 |
| --- | --- | --- |
| 공개판 Issues·Q&A Discussion | 교정은 `textbook feedback` 라벨이 붙은 Issue에, 질문은 Q&A에 장·절 링크와 함께 남긴다. | 비공개 원고 저장소의 봇 소유 이슈로 동기화한다. AI가 한 번에 한 의견을 검토하고, 필요한 작은 본문 수정은 검사 후 draft PR로 제안한다. 사람이 검토·병합한다. |
| GitHub PR | 변경 이유와 대상 장을 적고, 현재 PR head의 검사 결과를 확인한다. | PR 검사는 자동이다. 사람이 main에 병합하면 main 검사 뒤 본문을 자동 게시한다. 일반 PR 전체에 대한 AI 자동 심사는 설정하지 않았다. |
| Claude Artifact | HTML 하나를 [비공개 업로드 화면](https://github.com/Maokami/vliw-compiler-book/upload/artifact-inbox/inbox)에 올린다. | 업로드 직후 3방향 비교·검사 후 draft PR을 만들며, 하루 한 번 예비 검사도 실행한다. 구조 변경·충돌·검사 실패는 원본 HTML과 보고서만 보존하므로 본문으로 바로 병합하지 않는다. |

편집자는 공개 독자에게 전달할 답변을 원래 Issue나 Discussion에 남긴다. 비공개 저장소의
AI 검토와 편집 기록은 접근 권한이 있는 사람만 볼 수 있다. [의견 동기화 안내](feedback-sync.md)에
보관하는 자료와 상태 갱신 기준을 정리했다.

AI 의견 검토는 자동 실행 하루 최대 두 건이다. 즉시 확인하려면 Actions의 **Sync reader feedback**을
수동 실행한다. 특정 이슈를 바로 AI에게 맡기려면 **Continuous textbook proposals**에서
`mode=feedback`, `feedback_issue=이슈 번호`를 지정한다. 번호를 지정한 수동 AI 호출은 자동 일일
한도와 별개다. 의견에 구체적인 지적이 없거나 대체문이 원문과 같으면 검토 보고서만 남길 수 있다.

GitHub PR은 변경 내용·근거·검사를 검토해 채택한다. bot PR에 **Approve workflows to run**이
보이면 저장소 관리자가 workflow 실행을 승인한 뒤 현재 head의 결과를 확인한다. PR 현황 정리가
필요하면 **Continuous textbook proposals**의 `mode=organize`를 수동 실행한다. 이 모드는 PR
메타데이터를 정리하며 패치 전체의 정확성을 심사하지 않는다. 이슈의 AI 댓글이나 PR 생성 자체는
본문 반영을 뜻하지 않는다.

세 경로 모두 본문 채택 뒤 **main 검사 → 해당 커밋의 GitHub Pages 게시**로 합류한다.

Git에서 채택한 내용을 Artifact로 자동 역반영하지는 않는다. Artifact에서 다음 편집을 시작하기 전
아래의 **Git 원본을 다시 Artifact에 반영하기** 절차로 최신 작업본을 맞춘다. `npm run artifact:export`로
파일을 만드는 것과 실제 Artifact를 업데이트하는 것은 별개다. 실제 업데이트를 확인한 뒤에만
공통 기준판을 기록하며, 그 전에 Artifact에서 따로 진행한 변경이 있으면 먼저 가져와 병합한다.

## Mac 없이 HTML을 올리는 클라우드 경로

[GitHub HTML 보관함과 클라우드 가져오기](cloud-artifact.md)를 사용하면 Mac이 꺼져 있어도
native HTML 하나를 비공개 `artifact-inbox/inbox/`에 웹으로 업로드해 3방향 병합·검사·draft PR을
받을 수 있다. 일반 문장 교정은 검사 후 본문 draft PR로, 도식·속성·위젯·자산 구조 변경이나
충돌은 incoming HTML의 `.txt` 사본과 보고서를 담은 검토용 draft PR로 보존한다.
원본 main·사이트 URL·메모 DB는 유지하고, 사람의 채택 뒤 기존 main 검사와 게시 경로를 쓴다.
클라우드 경로를 기본으로 사용한다. 아래 Mac LaunchAgent는 로컬로 전환할 때 쓰는 선택지다.
클라우드 경로를 실제 검증한 뒤에는 로컬 감지기를 중지하며, 두 감지기를 동시에 운영하지 않는다.

## 로컬 대안: Artifact HTML 내보내기 뒤 자동 반영

로컬 방식으로 전환해 `local.vliw-book.artifact-sync` LaunchAgent를 활성화하면 30초마다 `~/VLIW-교재-동기화`의 새 `VLIW*.html`을 확인한다. 설치 전에 있던 파일은 가져오지 않는다. 사용자는 Artifact 제목 메뉴에서 **내보내기 → HTML**만 실행하면 된다. Mac이 켜져 있고 사용자 로그인 상태여야 한다. 휴대폰이나 다른 컴퓨터에서 내려받은 파일은 이 Mac의 `~/VLIW-교재-동기화`로 옮겨야 감지된다. 기본 클라우드 경로에서는 이 로컬 감지기를 사용하지 않는다.

감지 후에는 공통 기준판·현재 원본·새 내보내기를 3방향 병합한다. 깨끗한 main 브랜치일 때만 원본을 반영하고, 빌드·검사·위젯 대조가 통과하면 해당 변경만 Git에 커밋·push한다. 다른 작업자가 편집 중이면 기다린다. 충돌·검사 실패는 `build/artifact-watch-state.json`에 기록하고 게시하지 않는다. 검사에 실패한 자체 변경은 다른 편집을 덮어쓰지 않는 범위에서 복원한다.

GitHub의 **Check textbook** 검사가 통과하면 검증한 원고 커밋을 Pages에 게시한다.
공개판의 `release.json`에서 원고 커밋을 확인한다.

```sh
python3 tools/watch_artifact.py --status
# 수동으로 한 번 확인
python3 tools/watch_artifact.py --once
# 이 Mac에 다시 설치할 때
python3 tools/install_artifact_watch.py
```

LaunchAgent 로그는 `build/artifact-watch.log`, 오류 로그는 `build/artifact-watch-errors.log`다. 충돌 시에는 아래 수동 가져오기 절차로 비교·해결하고 검증·커밋한다. HTML 자동 내보내기 자체나 Artifact 편집 이벤트의 직접 연결은 제공하지 않는다. 개인 Artifact 내용의 자동 다운로드 API는 확인되지 않았으며, 공식 Compliance 내용 API는 Enterprise 데이터용이다.

전용 폴더는 이 Mac의 `~/VLIW-교재-동기화`다. 클라우드 폴더가 아니다. Mac이 켜져 있고 사용자가 로그인한 동안 새 HTML을 감지하며, GitHub에 push된 뒤의 검사·본문 게시는 클라우드에서 실행된다. Mac이 꺼져 있으면 새 내보내기를 가져오는 단계는 다음 실행까지 기다린다.

## Artifact의 수정을 수동으로 가져오기

1. Artifact 제목 메뉴에서 **내보내기 → HTML**을 선택한다. PDF나 Markdown은 위젯·원본 구조를 보존하는 이전 형식이 아니다.
2. `python3 tools/artifact_sync.py "교재.html"`로 비교한다.
3. `build/import-review/report.json`과 `.patch`를 읽는다.
4. 충돌이 없으면 같은 명령에 `--apply`를 붙인다. 이 명령은 마지막 공통 Artifact, 현재 Git 원본, 새 Artifact를 3방향 비교한다.
5. 구조 검사와 `npm run build && npm test` 후 변경분을 커밋하고 게시한다.

충돌은 한쪽이 삭제한 코드 블록을 다른 쪽이 수정한 경우에도 발생한다. 해결본은 별도 디렉터리에 같은 상대 경로로 두고 `--resolved build/resolved --apply`로 반영한다. 충돌 하나라도 남으면 모든 원본과 공통 기준판을 그대로 둔다. 삭제된 장, 새 장, Artifact 전용 탐색 코드의 변경은 수동 검토 대상으로 표시한다.

이전 HTML export의 `14-lab.html`·`apD-code.html`은 퇴역한 페이지로 처리한다. 공통 기준판과 같으면 무시하고, 새 export에서 빠져도 삭제 충돌로 세지 않는다. 기준판과 달라졌거나 기준판에 없는 퇴역 페이지는 `retired:파일명` 충돌로 표시하며 모든 자동 반영을 멈춘다. 이 페이지는 복원하거나 `--resolved`로 자동 적용하지 않는다. 필요한 수정은 사람이 현재 장으로 옮겨 검토한다.

가져오기는 `<article>`과 이름이 정해진 자산만 다룬다. Artifact의 라우터·HTML 포장·변환된 `course.js`가 실제 사이트의 탐색·인증·협업 코드를 덮어쓰지 않는다. 코드 자산을 바꾼 경우 해당 위젯 검사를 함께 실행한다.

## Git 원본을 다시 Artifact에 반영하기

```sh
npm run artifact:export
```

`build/artifact/book.html`이 장별 탐색을 포함한 독립 실행형 교재다. 기존 Artifact를 이 파일로 업데이트하면 같은 Artifact 링크를 유지할 수 있다. 게시가 완료된 뒤 아래 명령으로 양쪽의 공통 기준판을 기록한다.

```sh
python3 tools/artifact_sync.py build/artifact/book.html --record-baseline
```

이 명령은 실제 Artifact를 게시하지 않는다. 게시 전 실행하면 아직 공유하지 않은 내용을 공통 기준으로 착각하므로 게시 후에만 실행한다. Artifact 고유의 댓글은 외부 교재 DB로 자동 이전하지 않는다.

## 구현과의 연결 및 복원

2026-11-13에 현재 판의 Python toy 구현 인용과 다운로드 스냅샷을 제거했다. 예제·수치·브라우저 위젯은 유지한다. Lean 자료는 준비된 뒤 본문의 정의·계산과 대조하여 나중에 연결한다. 이전 판은 이번 제거 작업에서 수정하지 않았으므로, 그 안의 구현 다운로드·삭제된 실습 부록 링크는 더 이상 유효하지 않다.

잘못된 편집은 `git revert <commit>`으로 되돌린 뒤 검사하고 push한다. 새 revert 커밋의
검사 후 Pages가 갱신되면 공개판의 `release.json`에서 게시된 원고 커밋을 확인한다.

### 이전 Sites 판본과 롤백

Sites에서 본문 자동 게시는 새 `/course/` 자산을 기존 Worker 자산에 덧씌운다. 삭제한 다운로드·부록이 기존 Worker에 내장되어 있으면 본문 게시만으로 사라지지 않을 수 있으므로, 운영에서 제거할 때는 이 변경을 포함한 별도 Sites 배포와 본문 게시를 함께 한다. DB의 댓글·답글은 유지한다.

`publish-content.yml`과 `BOOK_PUBLISH_TOKEN`을 사용하는 R2 게시 경로는 Pages 전환 후
휴면 상태이며 Sites 롤백용이다. Sites 배포 이력으로 되돌릴 때는 해당 배포의 원고 커밋을
확인한다. 원래 문장을 다시 찾을 수 없는 댓글은 이전 판 메모로 표시한다.

## 부록 번호와 URL

장·부록 파일명은 표시 번호를 따른다. C안 재구성에서 파일명을 새 번호로 바꿨다.

| 현재 | 파일 | 옛 파일(옛 표시 번호) |
| --- | --- | --- |
| 8장 분기를 넘는 스케줄링 | `ch08-regions.html` | `apC-regions.html`(부록 B, 그 전 부록 C) |
| 12–15장 | `ch12-tiles.html`, `ch13-async.html`, `ch14-trust.html`, `ch15-sota.html` | `ch08-tiles.html` … `ch11-sota.html`(8–11장) |
| 부록 A 커널 하나를 끝까지 | `apA-walkthrough.html` | `apB-walkthrough.html`(부록 A, 그 전 부록 B) |
| 부록 B 종합 실습: C에서 Hexagon packet까지 | `apB-hexagon.html` | 옛 15장(그 전 11장)의 종합 실습 절 |
| 9–11장 | `ch09-loops.html`, `ch10-clusters.html`, `ch11-isa.html` | 새 장 |

옛 파일명은 `docs/page-aliases.json`의 별칭으로 새 이름에 잇는다. 옛 URL은 새 이름으로 301 이동하고,
메모와 판 이력은 두 이름의 것을 함께 보인다([교재 버전 이력](version-history.md)의 "장 파일 이름을 바꿀 때").
절 id는 바꾸지 않는다. 다른 파일로 옮긴 절(15장의 종합 실습)은 옛 쪽에 남긴 빈 앵커가 옛 `#절` 링크를 새
쪽의 같은 절로 보낸다. 본문과 목차·표시 참조는 현재 번호를 쓰고, 역사 판은 그 판의 파일명·번호·자산으로
읽는다(`/editions/<commit>/course/<그 판의 파일명>`). 번호 대응 명세는 `docs/renumber-map.json`, 변환
절차는 [참조 무결성 검사와 장 번호 변환](restructure.md)에 있다.

## 장 목록

장·부록 목록(파일명, 사이드바의 표시 번호와 제목)은 `course/assets/course.js`의 `CHAPTERS` 한 곳에
적는다. 사이드바와 이전/다음 링크가 이 목록을 쓰고, 구조 검사(`course/tests/check_pages.py`),
Artifact 내보내기, Continuous AI의 편집 허용 범위, UI 시험은 `course/tools/chapters.py`·`chapters.mjs`로
같은 목록을 읽는다. 장을 더하거나 파일명을 바꿀 때는 이 목록을 고치고, 본문의 제목과 `index.html`의
차례는 본문에서 따로 고친다. 부록 표시 번호의 브라우저 시험은 `tests/history-ui.mjs`의 `APPENDICES`
표에 따로 둔다.

## 장 번호 참조 검사

"정의 6.2", "8.3절", "부록 B" 같은 번호 언급은 `python3 course/tests/check_refs.py`가 실제 대상과 대조한다
(`npm test`와 CI에서도 실행). 실패하면 고치는 법이 함께 나온다. 특히 다른 책의 번호를 가리는 제외 조각
(`docs/renumber-exclusions.json`) 안의 낱말을 고치면 조각도 함께 고친다. 다른 책·이전 판의 번호와 장 재구성 때
쓰는 번호 변환(`npm run restructure:check`, 전환 때만)은 [참조 무결성 검사와 장 번호 변환](restructure.md)에 있다.

## 배포 checkout과 로컬 감지기

- 사용자가 2026-11-13 GitHub 로그인·Continuous AI 설정과 push·배포·감지기 재개를 승인했다. 기존 `/Users/jaeho/projects/vliw-lab/sites/vliw-compiler-book` 작업 트리는 계속 건드리지 않고, 별도로 연 배포 checkout을 사용한다.
- 클라우드 가져오기를 검증한 뒤 `local.vliw-book.artifact-sync`는 중지 상태로 유지한다. 로컬 방식으로 전환할 때만 명시적으로 재개하고, 두 감지기를 동시에 운영하지 않는다. 충돌이나 다른 편집자의 미커밋 변경은 덮어쓰지 않는다.
