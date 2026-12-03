# 교재 운영 복구

Actions나 Claude가 멈춘 동안에도 GitHub에서 독자 원문과 비공개 미러를 직접 읽을 수 있다. 아래의 수동 실행과 설정 변경은 저장소 소유자가 운영 복구를 결정한 뒤 수행한다. Actions 수동 실행에서는 원고 저장소의 `main`을 선택한다.

| 증상 | 확인 방법 | 조치 |
|---|---|---|
| Claude가 사용량 한도에서 멈춤 | **Continuous textbook proposals**의 실패 요약과 [Claude Usage](https://claude.ai/settings/usage)에서 세션·주간 한도 및 각각의 재설정 시각을 확인한다. 자동 의견 검토의 UTC 하루 최대 두 번은 **제안 job 시도** 예산이다. 보고 실패도 포함하며, 수동 번호 지정 검토와 조사는 이 예산 밖에서 같은 Claude 구독 사용량을 소비한다. | 해당 구독 한도가 풀릴 때까지 기다리거나 아래 원문을 직접 검토한다. UTC 날짜가 바뀌면 자동 의견 검토 예산이 갱신된다. CI 인증은 `CLAUDE_CODE_OAUTH_TOKEN`을 사용한다. [#59](https://github.com/Maokami/vliw-compiler-book/pull/59) 이후 Actions에서 잔액 오류가 발생해 [#64](https://github.com/Maokami/vliw-compiler-book/pull/64)로 구독 OAuth를 복원했다. |
| Claude 호출이 생략되거나 인증이 실패함 | **Continuous textbook proposals**의 `admission`과 `propose` 요약을 확인한다. OAuth secret 누락 시 AI와 writer를 건너뛴다. 인증 오류와 사용량 오류는 각각의 로그로 확인한다. | 소유자가 secret 이름과 구독 로그인 상태를 확인하고 필요하면 [OAuth 설정 절차](continuous-ai.md#사용자-설정과-첫-실행)를 따른다. |
| 자동 AI를 잠시 멈추거나 재개해야 함 | 원고 저장소 **Settings → Secrets and variables → Actions → Variables**에서 `CONTINUOUS_AI_WEEKLY_RESEARCH`와 `CONTINUOUS_AI_FEEDBACK`을 확인한다. | 주간 조사와 동기화 후 의견 검토를 각각 끄려면 해당 변수를 삭제하거나 `false`로 바꾼다. 재개하려면 해당 변수만 `true`로 설정한다. 기존 실행과 main의 수동 실행은 별도로 관리한다. |
| Actions job이 실패하거나 실행이 보이지 않음 | Actions에서 실행 이벤트, 원고 SHA, 실패 job과 요약을 확인한다. CI는 **Check textbook**의 **Textbook check**에서, 게시와 모델 호출은 각각의 실행에서 확인한다. | 일시 실패를 바로잡은 뒤 같은 SHA 검사가 필요하면 **Re-run failed jobs**를 사용한다. 예전 SHA의 재실행으로 최신 main을 게시할 수 없으므로 SHA가 바뀌었으면 최신 실행을 확인한다. 지속 실패는 해당 job의 검사나 설정을 먼저 점검한다. |
| AI 또는 미러가 멈춰 의견이 보이지 않음 | 공개판 [교정 Issues](https://github.com/Maokami/vliw-compiler-book-public/issues?q=is%3Aissue+label%3A%22textbook+feedback%22)와 [Q&A Discussions](https://github.com/Maokami/vliw-compiler-book-public/discussions/categories/q-a), 비공개 원고의 [book-feedback 이슈](https://github.com/Maokami/vliw-compiler-book/issues?q=is%3Aissue+label%3Abook-feedback)를 읽는다. 미러의 출처 링크로 돌아가 원문과 답글을 대조한다. | 소유자가 원문에서 편집할 문장과 근거를 확인해 통상 PR로 검토한다. 동기화 복구는 `READER_FEEDBACK_SYNC=true` 상태에서 **Sync reader feedback**을 수동 실행한다. 개별 AI 검토가 필요하면 **Continuous textbook proposals**의 `mode=feedback`에 비공개 미러의 `feedback_issue` 번호를 넣는다. [동기화 운영](feedback-sync.md) |
| Pages가 이전 원고를 보여 줌 | 공개 [release.json](https://maokami.github.io/vliw-compiler-book-public/release.json)의 `source_commit`과 현재 main SHA를 비교하고 main push의 **Check textbook** 결과를 확인한다. 아래 읽기 전용 명령으로 보정 판정을 확인할 수 있다. | `BOOK_PUBLISH_TARGET=pages`에서 **Reconcile GitHub Pages publication**을 수동 실행하거나 매일 13:41 KST 보정을 기다린다. SHA 불일치, 현재 main의 push 검사 성공, 커밋 후 10분 경과, 게시 실행 없음 조건에서만 게시를 요청한다. **Publish GitHub Pages edition**을 직접 수동 실행해도 현재 main의 push 검사 성공을 확인한다. 게시 후 공개 SHA를 다시 읽는다. [게시 실패 복구](pages-publication.md#게시-실패-복구) |
| 상태판이 오래됐거나 운영 현황을 한 번에 보고 싶음 | 원고 저장소의 [maintenance-dashboard 이슈](https://github.com/Maokami/vliw-compiler-book/issues?q=is%3Aissue+label%3Amaintenance-dashboard) **[Maintenance] 교재 운영 현황** 본문에서 마지막 성공 시각, PR 검사, 미러와 공개 SHA를 확인한다. | 매일 13:53 KST 예비 실행과 관련 workflow 완료 이벤트가 갱신한다. 필요하면 **Refresh textbook maintenance status**를 수동 실행하고, 실패하면 실행 로그를 확인한다. |
| 주간 조사 결과가 보이지 않음 | 원고 저장소 [research-results 이슈](https://github.com/Maokami/vliw-compiler-book/issues?q=is%3Aissue+label%3Aresearch-results) **[Research] 주간 VLIW 조사** 댓글과 실행의 `continuous-proposal` artifact를 확인한다. 출처가 없거나 직전 댓글과 출처 URL 집합이 같으면 새 댓글을 생략한다. | 월요일 07:23 KST 예약이 누락됐다면 소유자가 **Continuous textbook proposals**를 `mode=research`로 수동 실행할 수 있다. artifact는 14일 보존된다. |
| 봇 draft PR에 CI가 없거나 PR 작성이 실패함 | **Continuous textbook proposals**의 `draft` 또는 **Review cloud Artifact inbox**의 `review`에서 App 토큰 발급 단계를 확인한다. `TEXTBOOK_APP_CLIENT_ID` 변수와 `TEXTBOOK_APP_PRIVATE_KEY` secret 중 하나라도 비면 `GITHUB_TOKEN`을 사용한다. 두 값이 있는데 발급이나 App 신원 확인이 실패하면 PR 작성 job이 실패한다. | 기본 토큰으로 생성된 PR에 실행 승인 배너가 있다면 소유자가 승인하고 현재 head의 **Textbook check**를 확인한다. 발급 실패는 [GitHub App 설정](continuous-ai.md#draft-pr-이후-게시)을 대조한다. |
| 예약 실행이 누락됨 | Actions의 최근 실행과 상태판을 함께 본다. GitHub 일정은 지연되거나 누락될 수 있다. | 동기화는 공개판 이벤트 경로와 매일 12:07 KST 예비 예약이 서로 보완한다. 둘 다 누락되면 **Sync reader feedback**을 사용한다. Artifact 가져오기는 업로드 신호 또는 매일 13:22 KST 예비 예약을 확인하고 필요하면 **Review cloud Artifact inbox**를 수동 실행한다. 조사·게시 보정·상태판은 위 해당 행의 수동 경로를 사용한다. |

GitHub CLI에 로그인한 뒤 원고 저장소 루트에서 조회한다.

```sh
python3 tools/pages_reconcile.py --repo Maokami/vliw-compiler-book --dry-run
python3 tools/maintenance_status.py --dry-run
```
