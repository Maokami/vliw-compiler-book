# VLIW 컴파일러 교재

한국어 교재 원본, 인터랙티브 위젯, 공개 메모·답글·수정 제안을 관리한다.

- 공개 교재: https://vliw-compiler-book.moonlitwhale2.chatgpt.site/course/
- Claude Artifact: https://claude.ai/artifact/HzuiP7qaqf9orN8op7vUmj
- 구현·실험 저장소: https://github.com/Maokami/vliw-lab (비공개)

`course/`가 교재의 기준 원본이다. 구현 저장소의 Lean 이식과 독립적으로 변경한다. 최초 이전의 커밋·Artifact 해시·충돌 해결은 [migration.json](docs/migration.json)에 기록했다. 문체는 [BOOKSTYLE.md](course/BOOKSTYLE.md)를 따른다.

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

로컬 미리보기는 http://localhost:9160 이다. 로그인·앱 등록·API 키 없이 동작한다. 메모는 표시 이름만 입력해 남긴다. 문단 옆 버튼과 본문 강조로 메모를 찾고, 모바일 하단 패널에서 읽고 쓸 수 있다.

- [댓글·제안 운영](docs/collaboration.md)
- `public/`: 기존 공개 사이트에서 제공하던 구현 다운로드 파일의 스냅샷. 현재 Lean 구현을 가리키는 파일이 아니다.
- `drizzle/`: 댓글·답글 DB의 추가 전용 마이그레이션. 교재 배포 때 기존 댓글을 초기화하지 않는다.

메모와 답글은 공개이며 표시 이름은 본인 인증을 의미하지 않는다. 수정 제안은 저자가 Git에서 검토해 반영한다. 사이트가 외부 AI를 호출하거나 독자의 구독을 대리 사용하지 않는다.
