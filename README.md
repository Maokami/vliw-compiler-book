# VLIW 컴파일러 교재

한국어 교재 원본, 인터랙티브 위젯, 팀 메모·답글·수정 제안 및 AI 질문을 관리한다.

- 공개 교재: https://vliw-compiler-book.moonlitwhale2.chatgpt.site/course/
- Claude Artifact: https://claude.ai/artifact/HzuiP7qaqf9orN8op7vUmj
- 구현·실험 저장소: https://github.com/Maokami/vliw-lab (비공개)

`course/`가 교재의 기준 원본이다. 구현 저장소의 Lean 이식과 독립적으로 변경한다. 최초 이전의 커밋·Artifact 해시·충돌 해결은 [migration.json](docs/migration.json)에 기록했다. 문체는 [BOOKSTYLE.md](course/BOOKSTYLE.md)를 따른다.

## Claude로 계속 개선하기

Claude Code에서는 이 저장소를 열고 `course/`를 수정한다. 웹/앱 Artifact에서 수정했다면 HTML로 내보내 아래 명령으로 변경분을 가져온다. 두 방식은 [편집 안내](docs/authoring.md)에 정리했다.

```sh
python3 tools/artifact_sync.py "내보낸 교재.html"
python3 tools/artifact_sync.py "내보낸 교재.html" --apply
npm ci
npm run build
npm test
```

충돌이 있으면 원본을 쓰지 않고 `build/import-review/`에 비교 결과를 남긴다. 검토한 변경을 Git에 커밋하고 Sites로 게시한다. GitHub에 push하는 것만으로 Sites가 자동 배포되지는 않는다.

## 개발·연결

```sh
npm ci
npm run build
npm test
npm run dev
```

로컬 미리보기는 http://localhost:9160 이다. `.env.example`의 설정을 `.dev.vars`에 넣으면 회사 로그인과 AI를 연결할 수 있다. 실제 키가 없어도 공개 읽기, 선택 메뉴와 준비 상태를 확인할 수 있다.

- [Microsoft 앱 등록 및 연결](docs/microsoft-setup.md)
- [댓글·제안·AI 운영](docs/collaboration.md)
- `public/`: 기존 공개 사이트에서 제공하던 구현 다운로드 파일의 스냅샷. 현재 Lean 구현을 가리키는 파일이 아니다.
- `drizzle/`: 댓글·답글 DB의 추가 전용 마이그레이션. 교재 배포 때 기존 댓글을 초기화하지 않는다.

실제 회사 로그인과 실제 AI 호출은 회사 앱 등록·API 자격 증명을 연결한 뒤 검증한다. 자격 증명 없는 상태에서 로그인이나 AI가 작동한 것으로 표시하지 않는다.
