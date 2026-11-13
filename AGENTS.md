# 교재 작업 규칙

- 이 저장소의 `course/`가 교재 기준 원본이다. `vliw-lab`은 별도 구현 저장소이며 Lean 이식과 교재 편집을 독립적으로 진행한다.
- 글을 고칠 때 `course/BOOKSTYLE.md`와 `course/CONTRACT.md`를 읽고 문체·기호·정의 번호·링크·위젯을 보존한다.
- Claude Artifact에서 수정했다면 `docs/authoring.md`의 3방향 가져오기 절차를 쓴다. 전체 내보내기 파일로 사이트 코드를 덮어쓰지 않는다.
- 본문 변경 후 `python3 course/tests/check_pages.py`, `npm run build`, `npm test`를 실행한다. 위젯을 바꾸면 해당 `course/tests/test_*.js`도 실행한다.
- `public/`은 공개 구현의 고정 스냅샷이다. Lean의 최신 코드로 자동 치환하거나 대조 없이 실험 결과를 갱신하지 않는다.
- 댓글·답글·제안은 운영 D1 데이터다. 본문 배포나 복원 시 초기화하지 않는다. DB 스키마는 `drizzle/`에 추가 전용 마이그레이션으로 변경한다.
- 사이트의 읽기는 공개, 팀 논의의 조회·작성과 AI는 회사 인증이 필요하다. 테스트용 인증 우회를 운영 코드에 추가하지 않는다.
- 환경 변수 값·토큰·API 키를 Git, Artifact, 브라우저 코드에 넣지 않는다. 실제 로그인·실제 API 호출·로컬 대체 검사를 구분해 보고한다.
- GitHub push와 운영 게시를 구분한다. 기존 Sites 프로젝트 ID와 audience를 보존하고, 게시 요청 시 Sites 스킬로 배포한다.
