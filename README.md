# VLIW 컴파일러 교재

한국어 교재 원본, 인터랙티브 위젯, 공개 메모·답글·수정 제안을 관리한다.

- 공개 교재: https://vliw-compiler-book.moonlitwhale2.chatgpt.site/course/
- Claude Artifact: https://claude.ai/artifact/HzuiP7qaqf9orN8op7vUmj

`course/`가 교재의 기준 원본이다. 본문과 브라우저 위젯의 계산을 함께 관리한다. 최초 이전의 커밋·Artifact 해시·충돌 해결은 [migration.json](docs/migration.json)에 기록했다. 문체는 [BOOKSTYLE.md](course/BOOKSTYLE.md)를 따른다.

## Claude로 계속 개선하기

Claude Code에서는 이 저장소를 열고 `course/`를 수정한다. 웹/앱 Artifact에서 수정했다면 이 Mac의 `~/VLIW-교재-동기화` 폴더에 HTML로 내보낸다. 설치된 감지기가 병합·검사·Git 기록을 하고, GitHub 검사 통과 후 본문이 자동 게시된다. 수동으로 가져올 때는 아래 명령을 사용한다. 두 방식은 [편집 안내](docs/authoring.md)에 정리했다.

```sh
python3 tools/artifact_sync.py "내보낸 교재.html"
python3 tools/artifact_sync.py "내보낸 교재.html" --apply
npm ci
npm run build
npm test
```

충돌이 있으면 원본을 쓰지 않고 `build/import-review/`에 비교 결과를 남긴다. 검토한 변경을 Git에 커밋하고 Sites로 게시한다. 검사된 본문은 자동 게시된다. 메모 UI·서버 변경은 별도 Sites 배포를 거친다.

## 개발·연결

```sh
npm ci
npm run build
npm test
npm run dev
```

로컬 미리보기는 http://localhost:9160 이다. 기본 메모 기능은 로그인·앱 등록·API 키 없이 동작한다. 메모는 표시 이름만 입력해 남긴다. 문단 옆 버튼과 본문 강조로 메모를 찾고, 모바일 하단 패널에서 읽고 쓸 수 있다.

- [댓글·제안 운영](docs/collaboration.md)
- [GitHub 선택 로그인 설정](docs/github-login.md): 공개 열람과 이름으로 참여를 유지하며, 연결한 계정으로 다른 기기에서도 본인 메모를 관리한다. 실제 로그인은 GitHub 앱 등록과 서버 환경 변수 설정 후 사용할 수 있다.
- [Continuous AI 운영](docs/continuous-ai.md): Claude 구독을 쓰는 문헌 조사·본문 수정안·PR 현황 보고. AI의 수정안은 검사 후 draft PR로 검토하며 자동 병합하지 않는다. 별도의 Actions 인증 설정이 필요하다.
- `public/`: 교재 첫 화면으로 이동하는 루트 리디렉션.
- `drizzle/`: 댓글·답글 DB의 추가 전용 마이그레이션. 교재 배포 때 기존 댓글을 초기화하지 않는다.

메모와 답글은 공개이며 표시 이름은 본인 인증을 의미하지 않는다. GitHub 연결 표시는 해당 계정을 인증했다는 뜻이다. 수정 제안은 저자가 Git에서 검토해 반영한다. 독자용 AI 질문 기능은 없으며, 유지보수용 Continuous AI는 저장소 관리자가 설정한 구독으로 GitHub Actions에서 별도로 실행한다.
