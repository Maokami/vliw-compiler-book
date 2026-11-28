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
2장 `#overlap-reservations`와 6장 `#example-mii-gap`은 집필자가 관리하는 ID다.
같은 정의나 예제를 고칠 때 ID를 유지한다. 일반 문단은 소속 절과 문장으로 ID를
만든다. 문장이 달라지면 소속 절을 열고 개정 사실을 알린다.

## 자동 게시

`main`의 **Check textbook**이 성공하면 **Publish GitHub Pages edition**이 검사한 커밋의
공개 파일을 빌드해 공개 저장소의 `main`에 전달한다. 공개 저장소의 Pages는 `main` 루트를
게시한다. 공개본의 `release.json`과 각 장의 원고 리비전으로 실제 배포본을 확인한다.

공개 저장소 전용 쓰기 deploy key의 비밀키를 원본 저장소의
Actions Secret `PAGES_DEPLOY_KEY`로 등록한다. `BOOK_PUBLISH_TARGET=pages`를
설정한 이후의 검사 성공 커밋부터 Pages만 갱신한다.
공개 저장소의 생성물은 원본에서 갱신하고 독자 글은 Discussions와 Issues에서 관리한다.

기존 Sites 주소는 전환 전 메모·답글과 해당 판본을 찾는 데 사용한다.
새 GitHub 의견에는 공개 원고의 위치와 리비전을 붙인다. 기존 메모를 GitHub에
옮겨 적는 작업은 별도로 취급한다.
