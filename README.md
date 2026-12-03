# VLIW 컴파일러 교재

한국어 교재 원본, 인터랙티브 위젯, 공개판 빌드와 검사를 관리한다.

- [공개 교재](https://maokami.github.io/vliw-compiler-book-public/) · [독자 이용 안내](https://maokami.github.io/vliw-compiler-book-public/course/reader-guide.html)
- [공개 질문·교정 저장소](https://github.com/Maokami/vliw-compiler-book-public)
- [이전 Sites 판본과 메모](https://vliw-compiler-book.moonlitwhale2.chatgpt.site/course/) · [Claude Artifact 작업본](https://claude.ai/artifact/HzuiP7qaqf9orN8op7vUmj)

`course/`가 교재의 기준 원본이다. 본문과 브라우저 위젯의 계산을 함께 관리한다. 최초 이전의 커밋·Artifact 해시·충돌 해결은 [migration.json](docs/migration.json)에 기록했다. 문체는 [BOOKSTYLE.md](course/BOOKSTYLE.md)를 따른다.

## Claude로 계속 개선하기

Claude Code에서는 이 저장소를 열고 `course/`를 수정한다. 웹/앱 Artifact에서 수정했다면 HTML을 내보내 [비공개 GitHub 보관함](https://github.com/Maokami/vliw-compiler-book/upload/artifact-inbox/inbox)에 올린다. 클라우드가 3방향 병합·검사 후 검토용 draft PR을 만들고, 사람이 병합하면 GitHub 검사 통과 후 본문이 게시된다. 이 경로는 Mac이 꺼져 있어도 동작한다. 기존 로컬 폴더를 쓰는 방법과 수동 가져오기는 [편집 안내](docs/authoring.md)에 정리했다.

```sh
python3 tools/artifact_sync.py "내보낸 교재.html"
python3 tools/artifact_sync.py "내보낸 교재.html" --apply
npm ci
npm run build
npm test
```

충돌이 있으면 `build/import-review/`에 비교 결과를 남긴다. 사람이 원본 `main`에 병합한 뒤 검사가 통과하면 공개판을 GitHub Pages에 자동 게시한다. 게시본의 원고 커밋은 [release.json](https://maokami.github.io/vliw-compiler-book-public/release.json)에서 확인한다.

## 개발·연결

- [GitHub Pages 게시 경로와 미리 보기](docs/pages-publication.md)

```sh
npm ci
npm run build
npm test
npm run dev
```

로컬 미리보기는 http://localhost:9160 이다. 기본 메모 기능은 로그인·앱 등록·API 키 없이 동작한다. 메모는 표시 이름만 입력해 남긴다. 문단 옆 버튼과 본문 강조로 메모를 찾고, 모바일 하단 패널에서 읽고 쓸 수 있다.

- [댓글·제안 운영](docs/collaboration.md)
- 공개판 Issues·Q&A의 의견을 비공개 원고 저장소에 미러하고 Continuous AI의 보고서·수정안과 연결한다. [독자 의견 동기화](docs/feedback-sync.md)
- [클라우드 HTML 가져오기](docs/cloud-artifact.md): main과 분리된 데이터 전용 보관함, 3방향 병합·검사·draft PR.
- [GitHub 선택 로그인 설정](docs/github-login.md): 공개 열람과 이름으로 참여를 유지하며, 연결한 계정으로 다른 기기에서도 본인 메모를 관리한다. 실제 로그인은 GitHub 앱 등록과 서버 환경 변수 설정 후 사용할 수 있다.
- [Continuous AI 운영](docs/continuous-ai.md): Anthropic API 키를 쓰는 문헌 조사·본문 수정안·PR 현황 보고. AI의 수정안은 검사 후 draft PR로 검토하며 자동 병합하지 않는다. 별도의 Actions 인증 설정이 필요하다.
- `public/`: 교재 첫 화면으로 이동하는 루트 리디렉션.
- `drizzle/`: 댓글·답글 DB의 추가 전용 마이그레이션. 교재 배포 때 기존 댓글을 초기화하지 않는다.

메모와 답글은 공개이며 표시 이름은 본인 인증을 의미하지 않는다. GitHub 연결 표시는 해당 계정을 인증했다는 뜻이다. 수정 제안은 저자가 Git에서 검토해 반영한다. 독자용 AI 질문 기능은 없으며, 유지보수용 Continuous AI는 저장소 관리자가 등록한 Anthropic API 키로 GitHub Actions에서 별도로 실행한다.
